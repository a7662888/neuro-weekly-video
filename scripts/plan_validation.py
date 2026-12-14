#!/usr/bin/env python3
"""Deterministic source_id normalization + blocking-issue validation for episode plans.

Shared by 02_plan_episode.py (preview time), run_weekly.py (render time,
repairs already-generated preview artifacts) and 02b_fact_audit.py (constants).

Normalization is deliberately narrow and deterministic: it only rewrites an
unknown ``PM_<pmid>`` / ``RADAR_<pmid>`` id when the *other* prefix form of the
same PMID exists in the registry (the LLM regularly swaps these prefixes,
e.g. RADAR_43167321 written as PM_43167321), and fills an empty
source_spotlight/bar_chart ``source_ids`` from that scene's own
``data.source_id``. Anything else is left untouched for --strict audit to block.
"""

from __future__ import annotations

import re

FORBIDDEN_CAUSAL = ("證明導致", "根治", "完全預防", "百分之百治癒")
FORBIDDEN_AD_WORDS = ("神藥", "保證有效", "最強突破", "唯一救星", "奇蹟療法")
BRAND_NAMES = ("leqembi", "kisunla", "aduhelm")

_ALIAS_RE = re.compile(r"^(PM|RADAR)_(\d+)$")


def valid_source_ids(reg: dict) -> set[str]:
    ids: set[str] = set()
    for bucket in ("radar_articles", "pubmed_papers", "news_items"):
        for item in reg.get(bucket, []):
            sid = item.get("source_id")
            if sid:
                ids.add(sid)
    return ids


def normalize_source_id(sid: str, valid_ids: set[str]) -> str:
    if sid in valid_ids:
        return sid
    m = _ALIAS_RE.match(str(sid))
    if m:
        other = ("RADAR_" if m.group(1) == "PM" else "PM_") + m.group(2)
        if other in valid_ids:
            return other
    return sid


def normalize_plan(plan: dict, reg: dict) -> list[str]:
    """Rewrite deterministic source_id aliases in-place; return change notes."""
    valid_ids = valid_source_ids(reg)
    changes: list[str] = []

    def fix(sid, where: str) -> str:
        fixed = normalize_source_id(str(sid), valid_ids)
        if fixed != sid:
            changes.append(f"{where}: {sid} -> {fixed}")
        return fixed

    thumb = plan.get("thumbnail") or {}
    if thumb.get("source_id"):
        thumb["source_id"] = fix(thumb["source_id"], "thumbnail.source_id")

    for sc in plan.get("scenes", []):
        data = sc.get("data") or {}
        if data.get("source_id"):
            data["source_id"] = fix(data["source_id"], f"Scene {sc.get('id')} data.source_id")
        sids = [fix(s, f"Scene {sc.get('id')} source_ids") for s in sc.get("source_ids", [])]
        # Dedupe, preserving order (alias rewrite can create duplicates).
        seen: set[str] = set()
        deduped = [s for s in sids if not (s in seen or seen.add(s))]
        if not deduped and sc.get("component") in ("source_spotlight", "bar_chart") and data.get("source_id"):
            deduped = [data["source_id"]]
            changes.append(f"Scene {sc.get('id')}: filled empty source_ids from data.source_id")
        sc["source_ids"] = deduped
    return changes


def validate_plan(plan: dict, reg: dict) -> list[str]:
    """Blocking issues, same codes as 02b_fact_audit.py. Does not normalize."""
    valid_ids = valid_source_ids(reg)
    issues: list[str] = []
    for sc in plan.get("scenes", []):
        sids = sc.get("source_ids", [])
        if sc.get("component") in ("source_spotlight", "bar_chart") and not sids:
            issues.append(f"[MISSING_SOURCE] Scene {sc.get('id')} ({sc.get('component')}) has no source_ids.")
        for sid in sids:
            if sid not in valid_ids:
                issues.append(f"[UNKNOWN_SOURCE_ID] Scene {sc.get('id')} references unknown source_id `{sid}`.")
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
    for sc in plan.get("scenes", []):
        for ln in sc.get("lines", []):
            txt = ln.get("text", "")
            for fc in FORBIDDEN_CAUSAL:
                if fc in txt:
                    issues.append(f"[CAUSAL_OVERCLAIM] {ln.get('id')}: 出現禁用因果詞「{fc}」")
    return issues
