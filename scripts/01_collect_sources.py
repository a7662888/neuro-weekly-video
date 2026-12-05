#!/usr/bin/env python3
"""Collect verified weekly neuroscience sources (Radar, PubMed/OA, Global & Taiwan news)."""

from __future__ import annotations

import argparse
import html
import json
import re
import ssl
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import date, datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
import yaml

ROOT = Path(__file__).resolve().parents[1]
CONFIG_PATH = ROOT / "config" / "channels.yaml"
EUTILS = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/"
EUROPE_PMC = "https://www.ebi.ac.uk/europepmc/webservices/rest/search"
PMC_OA_API = "https://www.ncbi.nlm.nih.gov/pmc/utils/oa/oa.fcgi"
TAIPEI = timezone(timedelta(hours=8))
USER_AGENT = "NeuroWeeklyVideo/1.0 (https://a7662888.github.io/neurology-literature-alert/)"


def http_get(url: str, timeout: int = 20) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    ctx = ssl.create_default_context()
    with urllib.request.urlopen(req, timeout=timeout, context=ctx) as resp:
        return resp.read()


def strip_html(text: str) -> str:
    clean = re.sub(r"<[^>]+>", " ", html.unescape(text or ""))
    return re.sub(r"\s+", " ", clean).strip()


def load_radar_articles(cfg: dict, ref_date: date, lookback: int = 7) -> list[dict]:
    local_path = Path(cfg["series"].get("local_alerts_json", ""))
    data = None
    if local_path.exists():
        data = json.loads(local_path.read_text(encoding="utf-8"))
    else:
        raw = http_get(cfg["series"]["radar_url"].rstrip("/") + "/data/alerts.json")
        data = json.loads(raw.decode("utf-8"))

    cutoff = ref_date - timedelta(days=lookback)
    items = []
    seen = set()
    for iss in sorted(data.get("issues", []), key=lambda x: x.get("date", ""), reverse=True):
        try:
            d = date.fromisoformat(iss["date"])
        except Exception:
            continue
        if d < cutoff or d > ref_date:
            continue
        for art in iss.get("articles", []):
            title_raw = art.get("title") or ""
            title_zh_raw = art.get("titleZh") or ""
            if "abstract supplement" in title_raw.lower() or "摘要增刊" in title_zh_raw:
                continue
            pmid = str(art.get("pmid") or "").strip()
            if pmid in seen:
                continue
            if pmid:
                seen.add(pmid)
            items.append({
                "source_id": f"RADAR_{pmid or len(items)+1}",
                "kind": "radar_paper",
                "region": "global",
                "date": iss["date"],
                "pmid": pmid,
                "doi": str(art.get("doi") or "").strip(),
                "title": art.get("title") or "",
                "title_zh": art.get("titleZh") or "",
                "journal": (art.get("citation") or "").split(". ")[-2] if ". " in (art.get("citation") or "") else "",
                "citation": art.get("citation") or "",
                "summary_zh": art.get("summaryZh") or "",
                "clinical_meaning": art.get("clinicalMeaning") or "",
                "limitations": art.get("limitations") or "",
                "topic": art.get("topic") or "neuroscience",
                "url": f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/" if pmid else cfg["series"]["radar_url"],
            })
    return items


def check_europe_pmc_oa(pmid: str) -> dict:
    if not pmid:
        return {}
    try:
        q = urllib.parse.urlencode({"query": f"EXT_ID:{pmid} AND SRC:MED", "format": "json", "resultType": "core"})
        data = json.loads(http_get(f"{EUROPE_PMC}?{q}", timeout=15).decode("utf-8"))
        results = data.get("resultList", {}).get("result", [])
        if not results:
            return {}
        r = results[0]
        pmcid = r.get("pmcid") or ""
        is_oa = r.get("isOpenAccess") == "Y"
        license_str = r.get("license") or ""
        pdf_url = ""
        if pmcid and is_oa:
            # Check PMC OA service for direct PDF or tar.gz link
            try:
                oa_xml = http_get(f"{PMC_OA_API}?id={urllib.parse.quote(pmcid)}", timeout=15)
                root = ET.fromstring(oa_xml)
                for link in root.findall(".//link"):
                    if link.attrib.get("format") == "pdf":
                        href = link.attrib.get("href", "")
                        if href.startswith("ftp://"):
                            href = "https://" + href[len("ftp://"):]
                        pdf_url = href
                        break
            except Exception:
                pass
            if not pdf_url:
                # Europe PMC direct PDF render endpoint
                pdf_url = f"https://europepmc.org/backend/ptpmcrender.fcgi?accid={pmcid}&blobtype=pdf"
        return {
            "pmcid": pmcid,
            "is_oa": is_oa,
            "oa_license": license_str,
            "oa_pdf_url": pdf_url,
            "abstract": strip_html(r.get("abstractText") or ""),
        }
    except Exception:
        return {}


def _esearch_efetch(term: str, mindate: str, maxdate: str, retmax: int, ref_date: date) -> list[dict]:
    params = urllib.parse.urlencode({
        "db": "pubmed",
        "term": term,
        "datetype": "edat",
        "mindate": mindate,
        "maxdate": maxdate,
        "retmax": str(retmax),
        "retmode": "json",
        "sort": "pub+date",
    })
    try:
        esearch = json.loads(http_get(f"{EUTILS}esearch.fcgi?{params}", timeout=20).decode("utf-8"))
        pmids = esearch.get("esearchresult", {}).get("idlist", [])
    except Exception:
        return []

    if not pmids:
        return []

    ef_params = urllib.parse.urlencode({"db": "pubmed", "id": ",".join(pmids), "retmode": "xml"})
    try:
        xml_bytes = http_get(f"{EUTILS}efetch.fcgi?{ef_params}", timeout=25)
        root = ET.fromstring(xml_bytes)
    except Exception:
        return []

    out = []
    for art in root.findall(".//PubmedArticle"):
        pmid = (art.findtext(".//MedlineCitation/PMID") or "").strip()
        title = strip_html("".join(art.find(".//ArticleTitle").itertext()) if art.find(".//ArticleTitle") is not None else "")
        if "abstract supplement" in title.lower():
            continue
        journal = (art.findtext(".//Journal/ISOAbbreviation") or art.findtext(".//Journal/Title") or "").strip()
        doi = ""
        pmcid = ""
        for aid in art.findall(".//PubmedData/ArticleIdList/ArticleId"):
            if aid.attrib.get("IdType") == "doi":
                doi = (aid.text or "").strip()
            elif aid.attrib.get("IdType") == "pmc":
                pmcid = (aid.text or "").strip()
        abs_parts = [strip_html("".join(p.itertext())) for p in art.findall(".//Abstract/AbstractText")]
        abstract = " ".join(p for p in abs_parts if p)

        first_au = art.find(".//AuthorList/Author[1]")
        au_name = ""
        if first_au is not None:
            ln = first_au.findtext("LastName") or ""
            ini = first_au.findtext("Initials") or ""
            au_name = f"{ln} {ini}".strip()

        pub_y = art.findtext(".//JournalIssue/PubDate/Year") or str(ref_date.year)
        pub_m = art.findtext(".//JournalIssue/PubDate/Month") or ""
        oa = check_europe_pmc_oa(pmid)

        out.append({
            "source_id": f"PM_{pmid}",
            "kind": "journal_paper",
            "region": "global",
            "pmid": pmid,
            "pmcid": oa.get("pmcid") or pmcid,
            "doi": doi,
            "title": title,
            "journal": journal,
            "first_author": au_name,
            "pub_date": f"{pub_y} {pub_m}".strip(),
            "abstract": abstract or oa.get("abstract", ""),
            "is_oa": bool(oa.get("is_oa")),
            "oa_license": oa.get("oa_license", ""),
            "oa_pdf_url": oa.get("oa_pdf_url", ""),
            "url": f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/",
        })
    return out


def fetch_pubmed_high_impact(cfg: dict, ref_date: date) -> list[dict]:
    journals = cfg["pubmed"]["high_impact_journals"]
    j_clause = " OR ".join(f'"{j}"[Journal]' for j in journals)
    topic_clause = (
        '(dementia[Title/Abstract] OR "Alzheimer disease"[Title/Abstract] OR '
        '"Parkinson disease"[Title/Abstract] OR stroke[Title/Abstract] OR '
        'neurology[Title/Abstract] OR neurodegeneration[Title/Abstract] OR '
        'epilepsy[Title/Abstract] OR migraine[Title/Abstract]) '
        'NOT "Abstract Supplement"[Title] NOT "Meeting Abstracts"[Publication Type]'
    )
    end_d = ref_date
    start_d = ref_date - timedelta(days=int(cfg["pubmed"].get("lookback_days", 10)))
    mindate = start_d.strftime("%Y/%m/%d")
    maxdate = end_d.strftime("%Y/%m/%d")
    term_recent = f"({j_clause}) AND {topic_clause}"

    recent = _esearch_efetch(term_recent, mindate, maxdate, int(cfg["pubmed"].get("max_results", 15)), ref_date)

    # Secondary query: ensure CC-BY Open-Access full-text papers from high-impact journals (last 21 days)
    oa_mindate = (ref_date - timedelta(days=21)).strftime("%Y/%m/%d")
    term_oa = f'({j_clause}) AND {topic_clause} AND "pmc cc license"[filter]'
    oa_papers = _esearch_efetch(term_oa, oa_mindate, maxdate, 8, ref_date)

    seen = set()
    merged = []
    for p in oa_papers + recent:
        if p["pmid"] and p["pmid"] not in seen:
            seen.add(p["pmid"])
            merged.append(p)
    return merged


def parse_rss_date(raw: str) -> date | None:
    raw = (raw or "").strip()
    if not raw:
        return None
    try:
        return parsedate_to_datetime(raw).date()
    except Exception:
        pass
    m = re.search(r"(\d{4})-(\d{2})-(\d{2})", raw)
    if m:
        return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    return None


def fetch_news_feeds(cfg: dict, ref_date: date, lookback: int = 14) -> list[dict]:
    keywords = [k.lower() for k in cfg.get("keywords_neuro", [])]
    cutoff = ref_date - timedelta(days=lookback)
    results = []
    idx = 0

    for group in ("global", "taiwan"):
        for feed in cfg.get("news_feeds", {}).get(group, []):
            try:
                raw = http_get(feed["url"], timeout=15)
                root = ET.fromstring(raw)
            except Exception as exc:
                print(f"[warn] RSS fetch failed ({feed['name']}): {exc}")
                continue

            entries = root.findall(".//item") or root.findall(".//{http://www.w3.org/2005/Atom}entry")
            for entry in entries[:30]:
                title = strip_html(
                    entry.findtext("title")
                    or entry.findtext("{http://www.w3.org/2005/Atom}title")
                    or ""
                )
                link = entry.findtext("link") or ""
                if not link:
                    link_el = entry.find("{http://www.w3.org/2005/Atom}link")
                    if link_el is not None:
                        link = link_el.attrib.get("href", "")
                desc = strip_html(
                    entry.findtext("description")
                    or entry.findtext("{http://www.w3.org/2005/Atom}summary")
                    or ""
                )
                pub_raw = (
                    entry.findtext("pubDate")
                    or entry.findtext("{http://www.w3.org/2005/Atom}updated")
                    or entry.findtext("{http://purl.org/dc/elements/1.1/}date")
                    or ""
                )
                pub_d = parse_rss_date(pub_raw)
                if pub_d and (pub_d < cutoff or pub_d > ref_date + timedelta(days=1)):
                    continue

                hay = f"{title} {desc}".lower()
                if not any(kw in hay for kw in keywords):
                    continue

                clean_url = link.strip()
                if clean_url.startswith("http://www.fda.gov/"):
                    clean_url = "https://" + clean_url[len("http://"):]

                idx += 1
                results.append({
                    "source_id": f"NEWS_{group.upper()}_{idx}",
                    "kind": "news",
                    "region": feed["region"],
                    "publisher": feed["publisher"],
                    "feed_name": feed["name"],
                    "headline": title,
                    "published_date": pub_d.isoformat() if pub_d else ref_date.isoformat(),
                    "excerpt": desc[:500],
                    "url": clean_url,
                })
    core_tw = ("腦中風", "失智", "阿茲海默", "巴金森", "神經", "癲癇", "腦癌", "腦部")
    results.sort(
        key=lambda n: (
            1 if (n["region"] == "taiwan" and any(k in (n["headline"] + n["excerpt"]) for k in core_tw)) else 0,
            n.get("published_date", ""),
        ),
        reverse=True,
    )
    return results


def write_markdown_registry(registry: dict, md_path: Path) -> None:
    lines = [
        f"# EVIDENCE REGISTRY — 神經前沿週報（{registry['week_end']}）",
        "",
        f"- **收集時間**：{registry['collected_at']}",
        f"- **涵蓋區間**：{registry['week_start']} ～ {registry['week_end']}",
        f"- **每日文獻雷達**：{len(registry['radar_articles'])} 篇",
        f"- **PubMed 頂刊**：{len(registry['pubmed_papers'])} 篇（OA 全文 {sum(1 for p in registry['pubmed_papers'] if p.get('is_oa'))} 篇）",
        f"- **全球／台灣新聞**：{len(registry['news_items'])} 則",
        "",
        "## 1. PubMed 高影響力期刊",
        "",
    ]
    for p in registry["pubmed_papers"]:
        oa_badge = f"OA ({p['oa_license']})" if p.get("is_oa") else "Abstract only"
        lines.append(f"- **{p['source_id']}** | {p['journal']} ({p['pub_date']}) | {oa_badge}")
        lines.append(f"  - 標題：{p['title']}")
        lines.append(f"  - PMID: `{p['pmid']}` | DOI: `{p['doi']}` | {p['url']}")
        if p.get("oa_pdf_url"):
            lines.append(f"  - OA PDF: {p['oa_pdf_url']}")
    lines.extend(["", "## 2. 全球與台灣新聞", ""])
    for n in registry["news_items"]:
        lines.append(f"- **{n['source_id']}** [{n['region']}] {n['publisher']} ({n['published_date']})：{n['headline']}")
        lines.append(f"  - {n['url']}")
    lines.extend(["", "## 3. 神經前沿每日文獻雷達（本週精選）", ""])
    for r in registry["radar_articles"][:12]:
        lines.append(f"- **{r['source_id']}** ({r['date']}) {r['title_zh'] or r['title']} — PMID `{r['pmid']}`")
    md_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", default=datetime.now(TAIPEI).date().isoformat(), help="Reference end date YYYY-MM-DD")
    ap.add_argument("--out-dir", required=True, help="Output directory (e.g. 01_查核與腳本)")
    args = ap.parse_args()

    cfg = yaml.safe_load(CONFIG_PATH.read_text(encoding="utf-8"))
    ref_date = date.fromisoformat(args.date)
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    radar = load_radar_articles(cfg, ref_date, lookback=7)
    pubmed = fetch_pubmed_high_impact(cfg, ref_date)
    # Enrich radar items with OA check for top 6 if not already in pubmed
    pm_ids = {p["pmid"] for p in pubmed}
    for r in radar[:6]:
        if r.get("pmid") and r["pmid"] not in pm_ids:
            oa = check_europe_pmc_oa(r["pmid"])
            if oa:
                r.update({
                    "pmcid": oa.get("pmcid", ""),
                    "is_oa": bool(oa.get("is_oa")),
                    "oa_license": oa.get("oa_license", ""),
                    "oa_pdf_url": oa.get("oa_pdf_url", ""),
                    "abstract": oa.get("abstract", ""),
                })

    news = fetch_news_feeds(cfg, ref_date, lookback=14)

    registry = {
        "week_start": (ref_date - timedelta(days=6)).isoformat(),
        "week_end": ref_date.isoformat(),
        "collected_at": datetime.now(TAIPEI).isoformat(),
        "radar_url": cfg["series"]["radar_url"],
        "subscribe_url": cfg["series"]["subscribe_url"],
        "radar_articles": radar,
        "pubmed_papers": pubmed,
        "news_items": news,
    }

    (out_dir / "EVIDENCE_REGISTRY.json").write_text(
        json.dumps(registry, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    write_markdown_registry(registry, out_dir / "EVIDENCE_REGISTRY.md")
    print(json.dumps({
        "radar": len(radar),
        "pubmed": len(pubmed),
        "pubmed_oa": sum(1 for p in pubmed if p.get("is_oa")),
        "news": len(news),
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
