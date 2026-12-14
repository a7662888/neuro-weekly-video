#!/usr/bin/env python3
"""Build a 42-56s 9:16 YouTube Short from weekly registry, voiced by ElevenLabs 大豪2 (with Edge-TTS fallback)."""

from __future__ import annotations

import argparse
import asyncio
import importlib.util
import json
import os
import re
import shutil
import ssl
import subprocess
import sys
import urllib.error
import urllib.request
import wave
from pathlib import Path

import numpy as np
import yaml
from PIL import Image, ImageDraw
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
CFG_PATH = ROOT / "config" / "channels.yaml"
PRON_PATH = ROOT / "config" / "pron_dict.json"
TPL_DIR = ROOT / "templates"


def load_mod(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, str(path))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


PLAN_MOD = load_mod("plan_mod", ROOT / "scripts" / "02_plan_episode.py")
ASSET_MOD = load_mod("asset_mod", ROOT / "scripts" / "03_capture_assets.py")
RENDER_MOD = load_mod("render_mod", ROOT / "scripts" / "04_render_video.py")

SHORT_SYSTEM_PROMPT = """你是神經科學教授頻道《神經前沿週報》的短影音主編。
請從提供的 EVIDENCE_REGISTRY 中，挑選本週**近 30 天內最新高影響力研究、當週全球或台灣神經新聞熱度、且具備反常識／高轉傳爆款潛力的單一焦點**（嚴禁挑選數年前的老舊教科書衛教舊題；視覺必須採電影級寫實人物情境或發光微觀神經視覺，嚴禁非真人卡通繪本與 AI 假醫師），撰寫一支 **45–54 秒（嚴格限制總字數 185–225 繁體中文字）** 的 YouTube Shorts 腳本與 4 場景分鏡 JSON。

【鐵律】
1. 只能使用 EVIDENCE_REGISTRY 內真實存在的數字、PMID、機構與新聞事實，嚴禁捏造。
2. 繁體中文，觀察性研究禁用「證明導致／根治／完全預防」，標題禁放處方藥商品名與「神藥／最強突破」等招徠字眼。
3. `title` 必須包含 `#Shorts` 且 <= 45 字。
4. 嚴格輸出以下 4 個場景（`short_hook` → `short_evidence` → `short_stat` → `short_cta`），輸出合法 JSON（勿加 code fence）：

{
  "title": "吸睛但嚴謹的繁中標題 #Shorts",
  "source_id": "對應 EVIDENCE_REGISTRY 的單一主要 source_id",
  "highlight_quote": "該來源原文中真實存在的 3-8 字短句（供螢光筆定位）",
  "scenes": [
    {
      "id": "SH1",
      "component": "short_hook",
      "data": { "eyebrow": "短眉標", "headline": "12-18字吸睛問句或破題", "pill_1": "短數據1", "pill_2": "短數據2" },
      "lines": [{ "id": "SL1", "text": "開場鉤子台詞（約35-45字）", "pause": 0.15 }]
    },
    {
      "id": "SH2",
      "component": "short_evidence",
      "data": { "headline": "12-16字新聞或論文結論", "takeaway": "25-35字臨床重點", "source_label": "期刊/機構 + 年份/PMID" },
      "lines": [{ "id": "SL2", "text": "背景與真實來源說明（約50-65字）", "pause": 0.15 }]
    },
    {
      "id": "SH3",
      "component": "short_stat",
      "data": {
        "eyebrow": "核心實證數據",
        "title": "10-16字圖表標題",
        "bars": [
          { "label": "指標1", "value": 79, "display": "HR 0.79", "tone": "mint" },
          { "label": "指標2", "value": 83, "display": "HR 0.83", "tone": "gold" }
        ]
      },
      "lines": [{ "id": "SL3", "text": "核心數據與嚴謹解讀（約50-65字）", "pause": 0.15 }]
    },
    {
      "id": "SH4",
      "component": "short_cta",
      "data": { "title": "完整 10 分鐘週報看這支", "body": "完整數據與文獻來源都在下方資訊欄，歡迎免費訂閱日報與週報。" },
      "lines": [{ "id": "SL4", "text": "引導觀看完整長片與訂閱神經前沿電子報（約35-45字）", "pause": 0.2 }]
    }
  ]
}"""


def elevenlabs_quota(api_key: str) -> tuple[int, int]:
    req = urllib.request.Request(
        "https://api.elevenlabs.io/v1/user/subscription",
        headers={"xi-api-key": api_key},
    )
    with urllib.request.urlopen(req, timeout=15, context=ssl.create_default_context()) as resp:
        d = json.loads(resp.read().decode("utf-8"))
    return int(d.get("character_count", 0)), int(d.get("character_limit", 0))


def elevenlabs_synth(api_key: str, voice_id: str, model_id: str, speed: float, text: str, out_mp3: Path) -> None:
    body = {
        "text": text,
        "model_id": model_id,
        "voice_settings": {
            "stability": 0.5,
            "similarity_boost": 0.75,
            "speed": speed,
        },
    }
    req = urllib.request.Request(
        f"https://api.elevenlabs.io/v1/text-to-speech/{voice_id}?output_format=mp3_44100_128",
        data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
        method="POST",
        headers={
            "xi-api-key": api_key,
            "Content-Type": "application/json",
            "Accept": "audio/mpeg",
        },
    )
    with urllib.request.urlopen(req, timeout=45, context=ssl.create_default_context()) as resp:
        out_mp3.write_bytes(resp.read())


def synth_with_edge(text: str, out_mp3: Path) -> None:
    import edge_tts

    async def _run():
        await edge_tts.Communicate(text, "zh-TW-HsiaoChenNeural", rate="+10%").save(str(out_mp3))

    for attempt in range(3):
        try:
            asyncio.run(_run())
            return
        except Exception:
            if attempt == 2:
                raise


def make_short_contact_sheet(frames_dir: Path, out_path: Path, count: int = 12) -> None:
    imgs = sorted(frames_dir.glob("seg_*.jpg"))
    if not imgs:
        return
    step = max(1, len(imgs) // count)
    picks = imgs[::step][:count]
    cols, rows = 4, (len(picks) + 3) // 4
    tw, th = 270, 480
    sheet = Image.new("RGB", (cols * tw, rows * th), (14, 17, 23))
    draw = ImageDraw.Draw(sheet)
    for i, p in enumerate(picks):
        im = Image.open(p).resize((tw, th), Image.Resampling.LANCZOS)
        r, c = divmod(i, cols)
        sheet.paste(im, (c * tw, r * th))
        draw.text((c * tw + 8, r * th + 8), p.stem, fill=(245, 197, 24))
    sheet.save(out_path, quality=90)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--registry", required=True)
    ap.add_argument("--plan", default="")
    ap.add_argument("--manifest", default="")
    ap.add_argument("--assets-dir", required=True)
    ap.add_argument("--out-mp4", required=True)
    ap.add_argument("--out-srt", required=True)
    ap.add_argument("--qa-dir", required=True)
    ap.add_argument("--yt-doc", required=True)
    ap.add_argument("--long-url", default="")
    ap.add_argument("--preview-candidates", default="")
    ap.add_argument("--preview-rank", type=int, choices=(1, 2, 3), default=1)
    ap.add_argument("--voice-engine", default="", choices=["", "elevenlabs", "edge"])
    args = ap.parse_args()

    cfg = yaml.safe_load(CFG_PATH.read_text(encoding="utf-8"))
    scfg = cfg.get("shorts", {})
    pron = json.loads(PRON_PATH.read_text(encoding="utf-8"))
    reg = json.loads(Path(args.registry).read_text(encoding="utf-8"))

    assets_dir = Path(args.assets_dir).resolve()
    assets_dir.mkdir(parents=True, exist_ok=True)
    short_dir = assets_dir / "short_stage"
    audio_dir = assets_dir / "short_audio"
    short_dir.mkdir(parents=True, exist_ok=True)
    audio_dir.mkdir(parents=True, exist_ok=True)

    # 1. Plan Short via Gemini
    gem_key = PLAN_MOD.get_env_or_win_user("GEMINI_API_KEY")
    if not gem_key:
        raise SystemExit("GEMINI_API_KEY is required for planning Short.")
    compact = PLAN_MOD.compact_registry_for_prompt(reg)
    user_prompt = "請根據以下本週已驗證 EVIDENCE_REGISTRY 規劃 1 支 45–54 秒 YouTube Shorts：\n\n" + json.dumps(compact, ensure_ascii=False, indent=2)
    picked = None
    if args.preview_candidates:
        candidates = json.loads(Path(args.preview_candidates).read_text(encoding="utf-8"))
        matches = [c for c in candidates if str(c.get("rank")) == str(args.preview_rank)]
        if len(matches) != 1:
            raise ValueError("The requested Friday Shorts candidate is missing or ambiguous")
        picked = matches[0]
        known = {a.get("source_id") for key in ("radar_articles", "pubmed_papers", "news_items")
                 for a in reg.get(key, [])}
        sid, title = picked.get("source_id"), picked.get("title")
        if not sid or sid not in known or not isinstance(title, str) or "#Shorts" not in title:
            raise ValueError("The selected Friday candidate has no verified source or usable title")
        user_prompt += ("\n本次僅能依下方週五候選規劃，不得重選主題；必須原樣回填其 title 與 source_id。"
                        "\n" + json.dumps(picked, ensure_ascii=False))
    short_plan = None
    last_err = None
    for m in ("gemini-3.8-flash", "gemini-2.5-flash"):
        try:
            raw = PLAN_MOD.call_gemini(gem_key, SHORT_SYSTEM_PROMPT, user_prompt, m)
            planned = PLAN_MOD.extract_json(raw)
            if picked and (planned.get("source_id") != picked["source_id"]
                           or planned.get("title") != picked["title"]):
                raise ValueError("Short plan deviated from the selected Friday title or source")
            short_plan = planned
            break
        except Exception as exc:
            last_err = exc
    if short_plan is None:
        raise RuntimeError(f"Short planning failed: {last_err}")

    plan_out = Path(args.registry).parent / "short_plan.json"
    plan_out.write_text(json.dumps(short_plan, ensure_ascii=False, indent=2), encoding="utf-8")

    # 2. Ensure QR & Evidence Asset
    qr_path = assets_dir / "qr_subscribe.png"
    if not qr_path.exists():
        ASSET_MOD.make_qr(reg["subscribe_url"], qr_path)

    source_map = {}
    for b in ("radar_articles", "pubmed_papers", "news_items"):
        for item in reg.get(b, []):
            source_map[item["source_id"]] = item

    sid = short_plan.get("source_id", "")
    manifest = json.loads(Path(args.manifest).read_text(encoding="utf-8")) if (args.manifest and Path(args.manifest).exists()) else {"scenes": {}}
    chosen_asset = None
    for sc_asset in manifest.get("scenes", {}).values():
        if sc_asset.get("path") and sid and sid in sc_asset["path"] and Path(sc_asset["path"]).exists():
            chosen_asset = sc_asset
            break

    if not chosen_asset:
        src = source_map.get(sid, {})
        ev_img = assets_dir / f"short_ev_{sid or 'src'}.png"
        with sync_playwright() as p:
            browser = p.chromium.launch()
            page = browser.new_page(
                viewport={"width": 1440, "height": 900},
                user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
            )
            chosen_asset = ASSET_MOD.capture_webpage(
                page,
                src.get("url") or reg["radar_url"],
                ev_img,
                short_plan.get("highlight_quote", ""),
                src=src or None,
            )
            browser.close()

    # 3. Voice synthesis (ElevenLabs 大豪2 with quota guard -> Edge-TTS fallback)
    desired_engine = args.voice_engine or scfg.get("voice_engine", "elevenlabs")
    el_key = PLAN_MOD.get_env_or_win_user("ELEVENLABS_API_KEY")
    voice_id = scfg.get("elevenlabs_voice_id", "xrFYwgG0N6iEySwJBwUL")
    voice_name = scfg.get("elevenlabs_voice_name", "大豪2")
    model_id = scfg.get("elevenlabs_model", "eleven_v3")
    speed = float(scfg.get("speed", 1.1))
    min_buf = int(scfg.get("min_quota_buffer", 500))

    all_lines = [ln for sc in short_plan["scenes"] for ln in sc.get("lines", [])]
    total_chars = sum(len(RENDER_MOD.apply_pron(ln["text"], pron)) for ln in all_lines)

    use_eleven = False
    voice_used_label = "Edge-TTS (zh-TW-HsiaoChenNeural)"
    if desired_engine == "elevenlabs":
        if not el_key:
            print("[FALLBACK] ELEVENLABS_API_KEY not found; falling back to Edge-TTS.", file=sys.stderr)
        else:
            try:
                used, limit = elevenlabs_quota(el_key)
                remaining = limit - used
                print(f"[elevenlabs] quota remaining={remaining}/{limit}, needed~={total_chars}")
                if remaining < total_chars + min_buf:
                    print(f"[FALLBACK] ElevenLabs quota low ({remaining} < {total_chars + min_buf}); falling back to Edge-TTS.", file=sys.stderr)
                else:
                    use_eleven = True
                    voice_used_label = f"ElevenLabs ({voice_name})"
            except Exception as exc:
                print(f"[FALLBACK] ElevenLabs quota check failed ({exc}); falling back to Edge-TTS.", file=sys.stderr)

    t = 0.25
    timeline_lines = []
    timeline_scenes = []
    subtitles = []
    for sc in short_plan["scenes"]:
        sc_start = t
        for ln in sc.get("lines", []):
            lid = ln["id"]
            text = ln["text"]
            say = RENDER_MOD.apply_pron(text, pron)
            mp3 = audio_dir / f"{lid}.mp3"
            if use_eleven:
                try:
                    elevenlabs_synth(el_key, voice_id, model_id, speed, say, mp3)
                except Exception as exc:
                    print(f"[FALLBACK] ElevenLabs synth failed at {lid} ({exc}); switching to Edge-TTS.", file=sys.stderr)
                    use_eleven = False
                    voice_used_label = "Edge-TTS (zh-TW-HsiaoChenNeural)"
                    synth_with_edge(say, mp3)
            else:
                synth_with_edge(say, mp3)

            dur = RENDER_MOD.ffprobe_duration(mp3)
            l_start, l_end = t, t + dur
            timeline_lines.append({"id": lid, "start": l_start, "end": l_end, "dur": dur, "text": text})
            chunks = RENDER_MOD.split_subtitle_chunks(text, max_len=13)
            tc = max(1, sum(len(c) for c in chunks))
            cur = l_start
            for c in chunks:
                cd = dur * (len(c) / tc)
                subtitles.append({"start": cur, "end": cur + cd, "text": c})
                cur += cd
            t = l_end + float(ln.get("pause", 0.15))
        timeline_scenes.append({"id": sc["id"], "component": sc["component"], "data": sc.get("data", {}), "start": sc_start, "end": t})

    total_dur = t + 0.35

    # 4. Write SRT
    srt_lines = [f"{i}\n{RENDER_MOD.format_srt_time(s['start'])} --> {RENDER_MOD.format_srt_time(s['end'])}\n{s['text']}\n" for i, s in enumerate(subtitles, 1)]
    Path(args.out_srt).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out_srt).write_text("\n".join(srt_lines), encoding="utf-8")

    # 5. Bundle & Render 1080x1920 frames
    for fn in ("short.html", "short.css", "short.js"):
        shutil.copy2(TPL_DIR / fn, short_dir / fn)

    bundle = {
        "episode_date": reg["week_end"],
        "total_dur": total_dur,
        "scenes": timeline_scenes,
        "subtitles": subtitles,
        "qr_local": qr_path.resolve().as_uri() if qr_path.exists() else "",
        "asset": {
            "box": chosen_asset.get("box"),
            "url_local": (
                Path(chosen_asset["path"]).resolve().as_uri()
                if chosen_asset.get("path") and Path(chosen_asset["path"]).resolve().exists()
                else ""
            ),
        },
    }
    (short_dir / "short_bundle.js").write_text("window.SHORT_BUNDLE = " + json.dumps(bundle, ensure_ascii=False) + ";\n", encoding="utf-8")

    fps = 30
    anim_window = 0.72
    sub_breaks = sorted({round(s["start"], 3) for s in subtitles} | {round(s["end"], 3) for s in subtitles})
    segments = []
    for sc in timeline_scenes:
        s0, s1 = sc["start"], sc["end"]
        anim_end = min(s1, s0 + anim_window)
        n_anim = max(1, int(round((anim_end - s0) * fps)))
        step = (anim_end - s0) / n_anim
        for k in range(n_anim):
            segments.append((s0 + k * step + step * 0.5, step))
        if s1 > anim_end + 0.02:
            pts = [anim_end] + [b for b in sub_breaks if anim_end < b < s1] + [s1]
            for a, b in zip(pts[:-1], pts[1:]):
                if b - a > 0.01:
                    segments.append((a + 0.02, b - a))

    frames_dir = assets_dir / "short_frames"
    if frames_dir.exists():
        shutil.rmtree(frames_dir)
    frames_dir.mkdir(parents=True, exist_ok=True)

    concat_lines = []
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1080, "height": 1920})
        page.goto((short_dir / "short.html").resolve().as_uri())
        page.wait_for_function("window.__ready === true", timeout=20000)
        for idx, (st, dur) in enumerate(segments):
            page.evaluate("t => window.__seek(t)", st)
            img_p = frames_dir / f"seg_{idx:05d}.jpg"
            page.screenshot(path=str(img_p), type="jpeg", quality=92)
            concat_lines.append(f"file '{img_p.as_posix()}'")
            concat_lines.append(f"duration {dur:.4f}")
        if segments:
            concat_lines.append(f"file '{(frames_dir / f'seg_{len(segments)-1:05d}.jpg').as_posix()}'")
        browser.close()

    concat_file = assets_dir / "short_concat.txt"
    concat_file.write_text("\n".join(concat_lines) + "\n", encoding="utf-8")

    wav_path = assets_dir / "short_mix.wav"
    RENDER_MOD.build_audio_wav(timeline_lines, audio_dir, total_dur, wav_path, [sc["start"] for sc in timeline_scenes])

    out_mp4 = Path(args.out_mp4)
    out_mp4.parent.mkdir(parents=True, exist_ok=True)

    # Ensure strictly < 59s for YouTube Shorts
    max_sec = float(scfg.get("max_duration_sec", 57.0))
    speed_factor = 1.0
    if total_dur > max_sec:
        speed_factor = min(1.22, total_dur / max_sec)
        vf = f"setpts={1.0/speed_factor:.5f}*PTS"
        af = f"atempo={speed_factor:.5f},loudnorm=I=-16:TP=-1.5:LRA=11"
        cmd = [
            "ffmpeg", "-y", "-loglevel", "error",
            "-f", "concat", "-safe", "0", "-i", str(concat_file),
            "-i", str(wav_path),
            "-vf", vf, "-af", af,
            "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-pix_fmt", "yuv420p", "-r", "30",
            "-c:a", "aac", "-b:a", "192k", "-shortest", "-movflags", "+faststart",
            str(out_mp4),
        ]
    else:
        cmd = [
            "ffmpeg", "-y", "-loglevel", "error",
            "-f", "concat", "-safe", "0", "-i", str(concat_file),
            "-i", str(wav_path),
            "-af", "loudnorm=I=-16:TP=-1.5:LRA=11",
            "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-pix_fmt", "yuv420p", "-r", "30",
            "-c:a", "aac", "-b:a", "192k", "-shortest", "-movflags", "+faststart",
            str(out_mp4),
        ]
    subprocess.run(cmd, check=True)

    qa_dir = Path(args.qa_dir)
    qa_dir.mkdir(parents=True, exist_ok=True)
    make_short_contact_sheet(frames_dir, qa_dir / "short_contact_sheet.jpg")

    long_line = f"📺 完整 10 分鐘週報解析：{args.long_url}\n\n" if args.long_url else ""
    src_obj = source_map.get(sid, {})
    src_url = src_obj.get("url") or reg["radar_url"]
    yt_md = [
        f"# YouTube Shorts 上傳資料（{reg['week_end']}）",
        "",
        "## 推薦標題",
        f"1. {short_plan.get('title', '神經前沿週報重點 #Shorts')}",
        "",
        "## 說明欄",
        "```text",
        f"{long_line}🔬 免費訂閱「神經前沿每日文獻雷達」日報／週報電子報：",
        f"👉 {reg['subscribe_url']}",
        "",
        f"📚 本集資料來源：{src_url}",
        "",
        f"【揭露】本片僅供醫學新知參考，不構成個別診療建議。旁白語音：{voice_used_label}。",
        "#Shorts #神經科學 #神經科 #醫學新知 #神經前沿週報",
        "```",
    ]
    Path(args.yt_doc).write_text("\n".join(yt_md) + "\n", encoding="utf-8")

    final_dur = RENDER_MOD.ffprobe_duration(out_mp4)
    print(json.dumps({
        "short_mp4": str(out_mp4),
        "duration_sec": round(final_dur, 1),
        "voice": voice_used_label,
        "chars": total_chars,
        "segments": len(segments),
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
