#!/usr/bin/env python3
"""Plan an 8-12 minute Yan-style weekly neuroscience broadcast episode from EVIDENCE_REGISTRY.json."""

from __future__ import annotations

import argparse
import json
import os
import re
import ssl
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
from plan_validation import normalize_plan, validate_plan  # noqa: E402


def get_env_or_win_user(name: str) -> str:
    val = os.environ.get(name, "").strip()
    if val:
        return val
    if os.name == "nt":
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as k:
                v, _ = winreg.QueryValueEx(k, name)
                return str(v).strip()
        except Exception:
            pass
    return ""


def call_anthropic(api_key: str, system_prompt: str, user_prompt: str, model: str) -> str:
    payload = {
        "model": model,
        "max_tokens": 8192,
        "temperature": 0.3,
        "system": system_prompt,
        "messages": [{"role": "user", "content": user_prompt}],
    }
    req = urllib.request.Request(
        "https://api.anthropic.com/v1/messages",
        data=json.dumps(payload).encode("utf-8"),
        method="POST",
        headers={
            "x-api-key": api_key,
            "anthropic-version": "2023-06-01",
            "content-type": "application/json",
        },
    )
    with urllib.request.urlopen(req, timeout=120, context=ssl.create_default_context()) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    return "".join(b.get("text", "") for b in data.get("content", []) if b.get("type") == "text")


def call_gemini(api_key: str, system_prompt: str, user_prompt: str, model: str) -> str:
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    payload = {
        "systemInstruction": {"parts": [{"text": system_prompt}]},
        "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
        "generationConfig": {
            "temperature": 0.3,
            "maxOutputTokens": 16384,
            "responseMimeType": "application/json",
        },
    }
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        method="POST",
        headers={
            "x-goog-api-key": api_key,
            "content-type": "application/json",
        },
    )
    with urllib.request.urlopen(req, timeout=120, context=ssl.create_default_context()) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    cands = data.get("candidates", [])
    if not cands:
        raise RuntimeError(f"Gemini returned no candidates: {data}")
    parts = cands[0].get("content", {}).get("parts", [])
    return "".join(p.get("text", "") for p in parts)


def compact_registry_for_prompt(reg: dict) -> dict:
    all_news = reg.get("news_items", [])
    global_news = [n for n in all_news if n.get("region") == "global"][:8]
    taiwan_news = [n for n in all_news if n.get("region") == "taiwan"][:8]
    papers = sorted(
        reg.get("pubmed_papers", []),
        key=lambda p: (1 if p.get("is_oa") else 0, len(p.get("abstract", ""))),
        reverse=True,
    )[:10]

    return {
        "week_start": reg["week_start"],
        "week_end": reg["week_end"],
        "radar_url": reg["radar_url"],
        "subscribe_url": reg["subscribe_url"],
        "global_news": global_news,
        "taiwan_news": taiwan_news,
        "pubmed_papers": [
            {
                "source_id": p["source_id"],
                "pmid": p["pmid"],
                "pmcid": p.get("pmcid", ""),
                "doi": p.get("doi", ""),
                "journal": p["journal"],
                "pub_date": p["pub_date"],
                "title": p["title"],
                "first_author": p.get("first_author", ""),
                "is_oa": p.get("is_oa", False),
                "oa_license": p.get("oa_license", ""),
                "abstract": p.get("abstract", "")[:1400],
                "url": p["url"],
            }
            for p in papers
        ],
        "radar_articles": [
            {
                "source_id": r["source_id"],
                "date": r["date"],
                "pmid": r["pmid"],
                "doi": r.get("doi", ""),
                "title": r["title"],
                "title_zh": r.get("title_zh", ""),
                "journal": r.get("journal", ""),
                "summary_zh": r.get("summary_zh", ""),
                "clinical_meaning": r.get("clinical_meaning", ""),
                "is_oa": r.get("is_oa", False),
                "url": r["url"],
            }
            for r in reg.get("radar_articles", [])[:10]
        ],
    }


SYSTEM_PROMPT = """你是台灣醫學大學神經科學教授頻道《神經前沿週報》的總編輯與影音編劇。
請嚴格參照《言選週報》的敘事節奏與編輯台視覺規格，根據提供的 EVIDENCE_REGISTRY JSON 產出一集 8–12 分鐘（約 2,200–2,700 繁體中文字）的完整週報腳本與分鏡 JSON。

【不可違反的鐵律】
1. 只能使用 EVIDENCE_REGISTRY 內真實存在的數字、百分比、HR、OR、p 值、PMID、機構與人名；嚴禁猜測或捏造任何未出現的數據。
2. 全文使用「台灣繁體中文」，專有名詞可在首次出現時附英文，禁止出現簡體字。
3. 觀察性研究禁止使用「證明導致」「根治」「完全預防」，一律用「相關」「風險較低／較高」「觀察到」。
4. 標題與封面文案不得出現處方藥商品名（如 Leqembi、Kisunla）或「神藥」「保證有效」「最強突破」等醫療廣告招徠字眼。
5. 每個 scene 必須註明 `source_ids`（對應 EVIDENCE_REGISTRY 裡的 source_id，必須原樣複製：radar_articles 是 `RADAR_<PMID>`、pubmed_papers 是 `PM_<PMID>`，兩種前綴不可互換或自行改寫），且 `source_spotlight` 必須從該筆文獻摘要或新聞內文挑選一段真實存在的英文或中文短句作為 `highlight_quote`（3–8 個字/詞），以便程式在 PDF 或網頁截圖上精準畫出黃色螢光筆與紅框。
6. 第五章 `ch5` 結尾必須介紹「神經前沿每日文獻雷達」（https://a7662888.github.io/neurology-literature-alert/）並引導觀眾掃描畫面 QR code 訂閱「每日日報」或「每週週報」電子報。
7. 版型與長度要求：
   - 總字數務必達 **2,100–2,700 繁體中文字**（約 12–16 個 scenes，確保 Edge-TTS `+8%` 成片落在 8–12 分鐘）。
   - 至少安排 1 個 `source_spotlight` 使用 `asset_type: "pdf_page"`（優先挑選 `is_oa: true` 的論文，提供該篇摘要真實存在的短英文句或數字作為 `highlight_quote`）。
   - 至少安排 1–2 個 `source_spotlight` 使用 `asset_type: "webpage"`（涵蓋全球新聞如 FDA 或台灣新聞如中央社腦中風新聞）。
   - 至少安排 1 個 `bar_chart`、1 個 `term_explainer`、1 個 `portrait_spotlight`、1 個 `big_statement`（本週一句話）與結尾 `newsletter_cta`。
8. 輸出必須是合法 JSON，不要加 markdown code fence。

【可用 scene component 類型（共 8 種）】
- `headline_ledger`：data={eyebrow, rows:[{left, sub_left, right, tone:"gold"|"mint"|"coral"}]}
- `toc_reveal`：data={title, items:[{num, label, desc}]}
- `portrait_spotlight`：data={person_query:"英文人名(供Wikimedia查合法肖像, 若無特定公眾人物可填機構或疾病關鍵字)", eyebrow, headline, subtext, caption}
- `source_spotlight`：data={source_id, asset_type:"pdf_page"|"webpage", highlight_quote, eyebrow, headline, takeaway, source_label}
- `bar_chart`：data={title, subtitle, unit, bars:[{label, value:number, display, tone:"gold"|"mint"|"coral"}]}
- `term_explainer`：data={term, plain_zh, example}
- `big_statement`：data={kicker, statement, subtext}
- `newsletter_cta`：data={title, bullets:[string], url_label}

【輸出 JSON Schema】
{
  "episode_date": "YYYY-MM-DD",
  "titles": ["推薦標題1(含主要關鍵字，<=42字)", "備選標題2", "備選標題3"],
  "thumbnail": {
    "badge": "神經前沿週報｜YYYY.MM.DD",
    "headline": "3至5字超大白字主標",
    "subheadline": "6至10字金黃疑問副標？",
    "pill_1": "短數據膠囊1",
    "pill_2": "短數據膠囊2",
    "portrait_query": "Wikimedia 搜尋用的英文人名或關鍵字",
    "source_id": "對應的 source_id"
  },
  "scenes": [
    {
      "id": "S01",
      "chapter": "intro" | "ch1" | "ch2" | "ch3" | "ch4" | "ch5",
      "component": "headline_ledger" | "toc_reveal" | "portrait_spotlight" | "source_spotlight" | "bar_chart" | "term_explainer" | "big_statement" | "newsletter_cta",
      "source_ids": ["..."],
      "data": {},
      "lines": [
        { "id": "L01", "text": "畫面字幕與口播稿（繁體中文）", "pause": 0.25 }
      ]
    }
  ]
}"""


def extract_json(raw: str) -> dict:
    raw = raw.strip()
    m = re.search(r"\{.*\}", raw, re.DOTALL)
    if m:
        raw = m.group(0)
    return json.loads(raw)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--registry", required=True, help="Path to EVIDENCE_REGISTRY.json")
    ap.add_argument("--out-dir", required=True, help="Output directory (01_查核與腳本)")
    ap.add_argument("--model", default="", help="Override LLM model")
    args = ap.parse_args()

    reg = json.loads(Path(args.registry).read_text(encoding="utf-8"))
    compact = compact_registry_for_prompt(reg)
    user_prompt = (
        "以下是本週已驗證的 EVIDENCE_REGISTRY JSON，請依規格規劃完整 8–12 分鐘週報分鏡與逐字稿：\n\n"
        + json.dumps(compact, ensure_ascii=False, indent=2)
    )

    ant_key = get_env_or_win_user("ANTHROPIC_API_KEY")
    gem_key = get_env_or_win_user("GEMINI_API_KEY")

    plan = None
    backend_used = ""
    last_err = None
    if ant_key:
        model = args.model or os.environ.get("ANTHROPIC_MODEL", "claude-sonnet-5")
        raw_text = call_anthropic(ant_key, SYSTEM_PROMPT, user_prompt, model)
        backend_used = f"anthropic:{model}"
        plan = extract_json(raw_text)
    elif gem_key:
        candidates = [args.model] if args.model else [
            os.environ.get("GEMINI_MODEL", "gemini-2.5-flash"),
            "gemini-2.5-pro",
            "gemini-3.8-flash",
        ]
        for m in candidates:
            if not m:
                continue
            for attempt in range(2):
                try:
                    raw_text = call_gemini(gem_key, SYSTEM_PROMPT, user_prompt, m)
                    plan = extract_json(raw_text)
                    backend_used = f"gemini:{m}"
                    break
                except Exception as exc:
                    last_err = exc
            if plan is not None:
                break
        if plan is None:
            raise RuntimeError(f"All Gemini models failed: {last_err}")
    else:
        raise SystemExit("Neither ANTHROPIC_API_KEY nor GEMINI_API_KEY is available.")

    plan["_generator"] = backend_used
    # Deterministic repair (PM_/RADAR_ prefix swaps, empty source_ids) then
    # fail at preview time instead of Saturday render time.
    for change in normalize_plan(plan, reg):
        print(f"[plan-normalize] {change}", file=sys.stderr)
    issues = validate_plan(plan, reg)
    if issues:
        raise SystemExit("Episode plan failed preview-time fact validation:\n" + "\n".join(issues))

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "episode_plan.json").write_text(
        json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    narration = []
    for sc in plan.get("scenes", []):
        for ln in sc.get("lines", []):
            narration.append({
                "id": ln["id"],
                "scene_id": sc["id"],
                "chapter": sc["chapter"],
                "text": ln["text"],
                "pause": float(ln.get("pause", 0.2)),
                "source_ids": sc.get("source_ids", []),
            })
    (out_dir / "narration.json").write_text(
        json.dumps(narration, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    total_chars = sum(len(x["text"]) for x in narration)
    print(json.dumps({
        "backend": backend_used,
        "scenes": len(plan.get("scenes", [])),
        "lines": len(narration),
        "total_chars": total_chars,
        "est_minutes": round(total_chars / 250.0, 1),
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
