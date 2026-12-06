#!/usr/bin/env python3
"""Friday 20:00 Asia/Taipei preview: collect fresh weekly sources, plan long video + 3 viral Shorts, and email owner."""

from __future__ import annotations

import argparse
import html
import importlib.util
import json
import os
import re
import ssl
import subprocess
import sys
import urllib.request
from datetime import datetime, timezone, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TPE = timezone(timedelta(hours=8))


def load_mod(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, str(path))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


PLAN_MOD = load_mod("plan_mod", ROOT / "scripts" / "02_plan_episode.py")

SHORTS_PREVIEW_PROMPT = """你是神經科學教授頻道《神經前沿週報》與爆款 Shorts 主編。
請從提供的 EVIDENCE_REGISTRY（含本週全球/台灣新聞、高影響力 PubMed 新論文、以及「神經前沿每日文獻雷達」）中，嚴選 **3 個最有機會爆紅的 YouTube Shorts 候選選題**。

【選題鐵律】
1. **必須是最新新知與新聞熱度**：優先選近 30 天發表的高影響力論文或當週新聞熱點（例如：熱門名人腦科學新聞、突破性新藥/診斷、顛覆常識的睡眠/大腦/失智研究），**嚴禁挑選數年前的老舊衛教常識**。
2. **視覺風格**：一律設計為「電影級寫實人物生活情境 ＋ 發光微觀神經視覺」（禁止非真人卡通/繪本風，嚴禁 AI 假醫師對鏡頭診斷）。
3. **真實可查核**：每個選題必須附上 EVIDENCE_REGISTRY 內真實存在的 `source_id`、真實 PMID 或網址、以及關鍵實證數字。
4. 嚴格輸出合法 JSON（勿加 code fence）：
{
  "candidates": [
    {
      "rank": 1,
      "title": "45字內吸睛但嚴謹的繁中 Shorts 標題 #Shorts",
      "hook_3s": "前 3 秒黃金開場白（一句話製造反差或懸疑）",
      "source_id": "對應 EVIDENCE_REGISTRY 的 source_id",
      "citation": "期刊/機構 + 年份 + PMID 或網址",
      "recency_and_heat": "為何現在有新聞熱度或屬於最新新知",
      "visual_direction": "電影級寫實人物情境與微觀腦部視覺分鏡方向（無AI假醫師）",
      "why_viral": "為何具高完播與轉傳爆款潛力"
    }
  ]
}"""


def run_step(script: str, args: list[str]) -> None:
    cmd = [sys.executable, "-X", "utf8", str(ROOT / "scripts" / script), *args]
    subprocess.run(cmd, check=True)


def generate_shorts_candidates(reg: dict) -> list[dict]:
    compact = PLAN_MOD.compact_registry_for_prompt(reg)
    user_prompt = json.dumps(compact, ensure_ascii=False)
    gemini_key = PLAN_MOD.get_env_or_win_user("GEMINI_API_KEY")
    anthropic_key = PLAN_MOD.get_env_or_win_user("ANTHROPIC_API_KEY")
    raw = ""
    if gemini_key:
        for model in ("gemini-3.8-flash", "gemini-2.5-flash", "gemini-2.5-pro"):
            try:
                raw = PLAN_MOD.call_gemini(gemini_key, SHORTS_PREVIEW_PROMPT, user_prompt, model)
                break
            except Exception as e:
                print(f"[preview] Gemini {model} retry: {e}", file=sys.stderr)
    if not raw and anthropic_key:
        raw = PLAN_MOD.call_anthropic(anthropic_key, SHORTS_PREVIEW_PROMPT, user_prompt, "claude-sonnet-4-5")
    if not raw:
        raise RuntimeError("Neither GEMINI_API_KEY nor ANTHROPIC_API_KEY produced Shorts candidates.")

    cleaned = raw.strip()
    m = re.search(r"\{.*\}", cleaned, re.DOTALL)
    data = json.loads(m.group(0) if m else cleaned)
    return data.get("candidates", [])[:3]


def build_preview_email(ep_plan: dict, shorts: list[dict], now_tpe: datetime) -> tuple[str, str, str]:
    date_str = now_tpe.strftime("%Y-%m-%d")
    ep_title = ep_plan.get("youtube_title") or ep_plan.get("episode_title") or "本週神經前沿週報"
    scenes = ep_plan.get("scenes", [])
    seg_items = []
    for s in scenes[:8]:
        comp = s.get("component", "")
        headline = (s.get("data") or {}).get("headline") or (s.get("data") or {}).get("title") or s.get("id", "")
        if headline:
            seg_items.append(f"<li><strong>[{html.escape(str(comp))}]</strong> {html.escape(str(headline))}</li>")

    shorts_html = []
    shorts_txt = []
    for c in shorts:
        shorts_html.append(
            f"""<div style="margin:14px 0;padding:16px 18px;background:#f8fafc;border-left:4px solid #0b5d53;">
  <div style="font-size:12px;font-weight:700;color:#e46f51;">候選 #{c.get('rank', '')}｜{html.escape(str(c.get('citation', '')))}</div>
  <h3 style="margin:6px 0 8px;color:#073d38;font-size:17px;">{html.escape(str(c.get('title', '')))}</h3>
  <p style="margin:4px 0;"><strong>前 3 秒鉤子：</strong>{html.escape(str(c.get('hook_3s', '')))}</p>
  <p style="margin:4px 0;"><strong>新知／熱度：</strong>{html.escape(str(c.get('recency_and_heat', '')))}</p>
  <p style="margin:4px 0;"><strong>電影寫實視覺：</strong>{html.escape(str(c.get('visual_direction', '')))}</p>
  <p style="margin:4px 0;color:#475569;font-size:13px;"><strong>爆款點：</strong>{html.escape(str(c.get('why_viral', '')))}</p>
</div>"""
        )
        shorts_txt.append(
            f"[候選 #{c.get('rank','')}] {c.get('title','')}\n"
            f"  出處：{c.get('citation','')}\n"
            f"  3秒鉤子：{c.get('hook_3s','')}\n"
            f"  新知熱度：{c.get('recency_and_heat','')}\n"
            f"  電影視覺：{c.get('visual_direction','')}\n"
        )

    subject = f"【週五選題預告 {date_str}】明日神經前沿週報＋3 則爆款 Shorts 規劃"
    body_html = f"""<!doctype html>
<html lang="zh-Hant">
<body style="margin:0;padding:24px;background:#f3f0e8;color:#10201d;font-family:-apple-system,BlinkMacSystemFont,'Noto Sans TC',sans-serif;line-height:1.65;">
  <div style="max-width:680px;margin:0 auto;background:#fffef9;border:1px solid #d7d5cc;padding:28px 32px;">
    <p style="margin:0 0 6px;color:#e46f51;font-size:12px;font-weight:700;letter-spacing:0.12em;">WEEKLY PRODUCTION PREVIEW · {date_str}</p>
    <h1 style="margin:0 0 12px;font-size:22px;color:#073d38;">明日（週六 20:00）上片前選題預告</h1>
    <p style="margin:0 0 18px;font-size:14px;color:#475569;">
      依最新四方規範，本週選題聚焦<strong>近 30 天頂刊新知、新聞熱度與電影級寫實／微觀視覺</strong>（已排除老舊常識與非真人繪本風）。
      若需調整方向，請於明日 20:00 排程啟動前告知或調整。
    </p>

    <h2 style="margin:20px 0 8px;font-size:18px;color:#073d38;border-bottom:2px solid #0b5d53;padding-bottom:6px;">一、週報長片規劃（16:9，Edge-TTS）</h2>
    <p style="margin:6px 0 10px;"><strong>暫定標題：</strong>{html.escape(str(ep_title))}</p>
    <ul style="margin:0 0 18px;padding-left:20px;">{''.join(seg_items)}</ul>

    <h2 style="margin:22px 0 8px;font-size:18px;color:#073d38;border-bottom:2px solid #0b5d53;padding-bottom:6px;">二、3 則爆款 Shorts 候選（9:16，大豪2）</h2>
    {''.join(shorts_html)}

    <hr style="border:0;border-top:1px solid #d7d5cc;margin:22px 0;">
    <p style="margin:0;font-size:12px;color:#64748b;">
      神經前沿自動製片排程（週五 20:00 預告 → 週六 20:00 算圖並上傳為不公開 Unlisted 草稿）。
    </p>
  </div>
</body>
</html>"""

    body_text = (
        f"【週五選題預告 {date_str}】明日神經前沿週報＋3 則爆款 Shorts 規劃\n\n"
        f"長片暫定標題：{ep_title}\n\n"
        + "\n".join(shorts_txt)
    )
    return subject, body_html, body_text


def send_owner_notify(subject: str, html_body: str, text_body: str) -> dict:
    url = os.environ.get("OWNER_NOTIFY_URL", "").strip()
    secret = os.environ.get("OWNER_NOTIFY_SECRET", "").strip()
    if not url or not secret:
        raise RuntimeError("OWNER_NOTIFY_URL and OWNER_NOTIFY_SECRET must be set.")
    req = urllib.request.Request(
        url,
        data=json.dumps({"subject": subject, "html": html_body, "text": text_body}).encode("utf-8"),
        method="POST",
        headers={
            "Authorization": f"Bearer {secret}",
            "Content-Type": "application/json",
            "User-Agent": "NeuroWeeklyPreview/1.0",
        },
    )
    with urllib.request.urlopen(req, timeout=45, context=ssl.create_default_context()) as resp:
        return json.loads(resp.read().decode("utf-8"))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    out_dir = ROOT / "output" / "preview"
    out_dir.mkdir(parents=True, exist_ok=True)
    reg_path = out_dir / "EVIDENCE_REGISTRY.json"
    plan_path = out_dir / "episode_plan.json"

    now_tpe = datetime.now(TPE)
    run_step("01_collect_sources.py", ["--date", now_tpe.date().isoformat(), "--out-dir", str(out_dir)])
    run_step("02_plan_episode.py", ["--registry", str(reg_path), "--out-dir", str(out_dir)])

    reg = json.loads(reg_path.read_text(encoding="utf-8"))
    ep_plan = json.loads(plan_path.read_text(encoding="utf-8"))
    shorts = generate_shorts_candidates(reg)

    now_tpe = datetime.now(TPE)
    subject, body_html, body_text = build_preview_email(ep_plan, shorts, now_tpe)
    (out_dir / "weekly_preview_plan.html").write_text(body_html, encoding="utf-8")
    (out_dir / "weekly_preview_plan.md").write_text(body_text, encoding="utf-8")
    (out_dir / "shorts_candidates.json").write_text(json.dumps(shorts, ensure_ascii=False, indent=2), encoding="utf-8")

    if args.dry_run:
        print(json.dumps({"dry_run": True, "subject": subject, "shorts_count": len(shorts)}, ensure_ascii=False))
        return 0

    res = send_owner_notify(subject, body_html, body_text)
    print(json.dumps({"notified": True, "subject": subject, "shorts_count": len(shorts), "worker_res": res}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
