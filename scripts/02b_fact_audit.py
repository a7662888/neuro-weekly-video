#!/usr/bin/env python3
"""Fact-audit episode_plan.json and narration.json against EVIDENCE_REGISTRY.json."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from plan_validation import BRAND_NAMES, FORBIDDEN_AD_WORDS, FORBIDDEN_CAUSAL  # noqa: E402


def build_source_corpus(reg: dict) -> tuple[set[str], str]:
    ids = set()
    chunks = [reg.get("week_start", ""), reg.get("week_end", ""), reg.get("radar_url", "")]
    for bucket in ("radar_articles", "pubmed_papers", "news_items"):
        for item in reg.get(bucket, []):
            sid = item.get("source_id")
            if sid:
                ids.add(sid)
            chunks.append(json.dumps(item, ensure_ascii=False))
    return ids, "\n".join(chunks).lower()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--registry", required=True)
    ap.add_argument("--plan", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--strict", action="store_true")
    args = ap.parse_args()

    reg = json.loads(Path(args.registry).read_text(encoding="utf-8"))
    plan = json.loads(Path(args.plan).read_text(encoding="utf-8"))
    valid_ids, corpus = build_source_corpus(reg)

    issues: list[str] = []
    warnings: list[str] = []

    # 1. Check source_ids existence
    for sc in plan.get("scenes", []):
        sids = sc.get("source_ids", [])
        if sc.get("component") in ("source_spotlight", "bar_chart") and not sids:
            issues.append(f"[MISSING_SOURCE] Scene {sc.get('id')} ({sc.get('component')}) has no source_ids.")
        for sid in sids:
            if sid not in valid_ids:
                issues.append(f"[UNKNOWN_SOURCE_ID] Scene {sc.get('id')} references unknown source_id `{sid}`.")

    # 2. Check titles & thumbnail against Pharmaceutical Affairs Act §67/§70
    title_texts = list(plan.get("titles", []))
    thumb = plan.get("thumbnail", {})
    title_texts.extend([str(thumb.get("headline", "")), str(thumb.get("subheadline", ""))])
    for t in title_texts:
        tl = t.lower()
        for w in FORBIDDEN_AD_WORDS:
            if w in t:
                issues.append(f"[PHARMA_AD_RISK] 標題/封面含招徠字眼「{w}」: {t}")
        for b in BRAND_NAMES:
            if b in tl:
                issues.append(f"[BRAND_NAME_RISK] 標題/封面含處方藥商品名「{b}」: {t}")

    # 3. Check narration lines for causal overclaim & unverified statistics (HR/OR/percentages/p-values)
    stat_re = re.compile(r"(?:HR|OR|RR)\s*[:=]?\s*\d+(?:\.\d+)?|\d+(?:\.\d+)?\s*%|\bp\s*[<≤=]\s*0?\.\d+", re.IGNORECASE)
    verified_stats = 0
    for sc in plan.get("scenes", []):
        for ln in sc.get("lines", []):
            txt = ln.get("text", "")
            for fc in FORBIDDEN_CAUSAL:
                if fc in txt:
                    issues.append(f"[CAUSAL_OVERCLAIM] {ln.get('id')}: 出現禁用因果詞「{fc}」")
            for m in stat_re.finditer(txt):
                token = m.group(0)
                num_m = re.search(r"\d+(?:\.\d+)?", token)
                if num_m:
                    num_str = num_m.group(0)
                    if num_str in corpus:
                        verified_stats += 1
                    else:
                        warnings.append(f"[STAT_CHECK] {ln.get('id')} 提及 `{token}`，請人工複核是否為換算值（如 1-HR={num_str}%）或來源原文數字。")

    report = [
        f"# 腳本事實查核與法規稽核報告（{plan.get('episode_date', '')}）",
        "",
        f"- **已驗證統計數字命中數**：{verified_stats}",
        f"- **阻擋性錯誤（Issues）**：{len(issues)}",
        f"- **待複核提醒（Warnings）**：{len(warnings)}",
        "",
        "## 阻擋性錯誤",
    ]
    report.extend([f"- {x}" for x in issues] or ["- 無（0 項）"])
    report.extend(["", "## 待複核提醒（含風險差換算檢查）"])
    report.extend([f"- {x}" for x in warnings] or ["- 無（0 項）"])

    Path(args.out).write_text("\n".join(report) + "\n", encoding="utf-8")
    print(json.dumps({"issues": len(issues), "warnings": len(warnings), "verified_stats": verified_stats}))
    for issue in issues:
        print(f"ISSUE {issue}", file=sys.stderr)
    for warning in warnings:
        print(f"WARNING {warning}", file=sys.stderr)
    if args.strict and issues:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
