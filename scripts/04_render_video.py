#!/usr/bin/env python3
"""Synthesize Edge-TTS narration, render segmented 1080p frames via Playwright, mix audio, and export MP4 + SRT + QA."""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import wave
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
PRON_PATH = ROOT / "config" / "pron_dict.json"
STYLE_PATH = ROOT / "config" / "style_tokens.json"
TPL_DIR = ROOT / "templates"


def file_uri(value: str | Path | None) -> str:
    """Absolute file URI for a possibly-relative manifest path.

    Returns "" for empty/missing media so the stage degrades gracefully
    instead of raising ValueError on a relative path.
    """
    if not value:
        return ""
    p = Path(value).resolve()
    return p.as_uri() if p.exists() else ""


def find_edge_tts_cmd() -> list[str]:
    try:
        import edge_tts  # noqa: F401
        return [sys.executable, "-m", "edge_tts"]
    except ImportError:
        pass
    win_uv = Path(os.path.expandvars(r"%APPDATA%\uv\tools\edge-tts\Scripts\python.exe"))
    if win_uv.exists():
        return [str(win_uv), "-m", "edge_tts"]
    if shutil.which("edge-tts"):
        return ["edge-tts"]
    return [sys.executable, "-m", "edge_tts"]


def apply_pron(text: str, pron: dict[str, str]) -> str:
    out = text
    for k in sorted(pron.keys(), key=len, reverse=True):
        out = re.sub(rf"\b{re.escape(k)}\b", pron[k], out) if k.isascii() else out.replace(k, pron[k])
    return out


def split_subtitle_chunks(text: str, max_len: int = 22) -> list[str]:
    parts = [p.strip("，。！？；：、 ") for p in re.split(r"[，。！？；：]", text) if p.strip("，。！？；：、 ")]
    chunks: list[str] = []
    for p in parts:
        if len(p) <= max_len:
            chunks.append(p)
        else:
            # Split at '、' or spaces or fixed slice
            sub = [s.strip() for s in re.split(r"[、\s]+", p) if s.strip()]
            cur = ""
            for s in sub:
                if len(cur) + len(s) <= max_len:
                    cur = f"{cur} {s}".strip()
                else:
                    if cur:
                        chunks.append(cur)
                    while len(s) > max_len:
                        chunks.append(s[:max_len])
                        s = s[max_len:]
                    cur = s
            if cur:
                chunks.append(cur)
    if len(chunks) >= 2 and len(chunks[-1]) <= 3:
        chunks[-2] = f"{chunks[-2]} {chunks[-1]}".strip()
        chunks.pop()
    return chunks or [text[:max_len]]


def format_srt_time(sec: float) -> str:
    ms = max(0, int(round(sec * 1000)))
    h, ms = divmod(ms, 3600000)
    m, ms = divmod(ms, 60000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def format_yt_time(sec: float) -> str:
    s = max(0, int(sec))
    m, s = divmod(s, 60)
    h, m = divmod(m, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"


def ffprobe_duration(path: Path) -> float:
    out = subprocess.check_output(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
        text=True,
    ).strip()
    return float(out)


def build_audio_wav(lines: list[dict], audio_dir: Path, total_dur: float, wav_out: Path, chapter_starts: list[float]) -> None:
    sr = 44100
    n = int((total_dur + 0.5) * sr)
    buf = np.zeros(n, dtype=np.float32)

    for ln in lines:
        mp3 = audio_dir / f"{ln['id']}.mp3"
        raw = subprocess.run(
            ["ffmpeg", "-v", "error", "-i", str(mp3), "-f", "f32le", "-ac", "1", "-ar", str(sr), "-"],
            capture_output=True,
            check=True,
        ).stdout
        x = np.frombuffer(raw, dtype=np.float32)
        idx = int(ln["start"] * sr)
        end_idx = min(n, idx + len(x))
        buf[idx:end_idx] += x[: end_idx - idx]

    # Subtle chapter transition swoosh
    rng = np.random.default_rng(7)
    for t_ch in chapter_starts[1:]:
        m = int(0.18 * sr)
        tt = np.arange(m) / sr
        noise = rng.standard_normal(m)
        X = np.fft.rfft(noise)
        fr = np.fft.rfftfreq(m, 1 / sr)
        bp = X * ((fr > 400) & (fr < 2400))
        swoosh = np.fft.irfft(bp, m) * np.sin(np.pi * tt / 0.18) * 0.08
        idx = max(0, int((t_ch - 0.12) * sr))
        end_idx = min(n, idx + m)
        buf[idx:end_idx] += swoosh[: end_idx - idx]

    peak = np.max(np.abs(buf)) or 1.0
    if peak > 0.98:
        buf = buf * (0.95 / peak)
    pcm = (np.clip(buf, -1.0, 1.0) * 32767).astype("<i2")
    with wave.open(str(wav_out), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())


def make_contact_sheet(frames_dir: Path, out_path: Path, count: int = 24) -> None:
    imgs = sorted(frames_dir.glob("seg_*.jpg"))
    if not imgs:
        return
    step = max(1, len(imgs) // count)
    picks = imgs[::step][:count]
    cols, rows = 4, (len(picks) + 3) // 4
    tw, th = 480, 270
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
    ap.add_argument("--plan", required=True)
    ap.add_argument("--registry", required=True)
    ap.add_argument("--manifest", required=True)
    ap.add_argument("--assets-dir", required=True)
    ap.add_argument("--out-mp4", required=True)
    ap.add_argument("--out-srt", required=True)
    ap.add_argument("--qa-dir", required=True)
    ap.add_argument("--yt-doc", required=True)
    ap.add_argument("--voice", default="zh-TW-YunJheNeural")
    ap.add_argument("--rate", default="+8%")
    ap.add_argument("--keep-audio", action="store_true")
    args = ap.parse_args()

    plan = json.loads(Path(args.plan).read_text(encoding="utf-8"))
    reg = json.loads(Path(args.registry).read_text(encoding="utf-8"))
    manifest = json.loads(Path(args.manifest).read_text(encoding="utf-8"))
    pron = json.loads(PRON_PATH.read_text(encoding="utf-8"))
    style = json.loads(STYLE_PATH.read_text(encoding="utf-8"))

    assets_dir = Path(args.assets_dir).resolve()
    audio_dir = assets_dir / "audio"
    audio_dir.mkdir(parents=True, exist_ok=True)
    edge_cmd = find_edge_tts_cmd()

    # 1. Synthesize Edge-TTS per line & compute timeline
    import asyncio
    import edge_tts

    async def _synth_one(text_say: str, voice_name: str, rate_str: str, out_mp3: Path) -> None:
        comm = edge_tts.Communicate(text_say, voice_name, rate=rate_str)
        await comm.save(str(out_mp3))

    active_voice = args.voice
    fallback_voices = [v for v in (args.voice, "zh-TW-HsiaoChenNeural", "zh-TW-HsiaoYuNeural") if v]

    t = 0.45
    timeline_lines: list[dict] = []
    timeline_scenes: list[dict] = []
    subtitles: list[dict] = []
    chapter_starts: dict[str, float] = {}

    for sc in plan.get("scenes", []):
        sc_start = t
        ch = sc.get("chapter", "intro")
        if ch not in chapter_starts:
            chapter_starts[ch] = sc_start

        for ln in sc.get("lines", []):
            lid = ln["id"]
            text = ln["text"]
            say = apply_pron(ln.get("say") or text, pron)
            mp3 = audio_dir / f"{lid}.mp3"
            if not (args.keep_audio and mp3.exists()):
                order = [active_voice] + [v for v in fallback_voices if v != active_voice]
                ok = False
                last_err = None
                for v_try in order:
                    for attempt in range(3):
                        try:
                            asyncio.run(_synth_one(say, v_try, args.rate, mp3))
                            if v_try != active_voice:
                                print(f"[voice-fallback] Switched active voice to {v_try} at {lid}", file=sys.stderr)
                                active_voice = v_try
                            ok = True
                            break
                        except Exception as exc:
                            last_err = exc
                    if ok:
                        break
                if not ok:
                    raise RuntimeError(f"Edge-TTS failed for {lid}: {last_err}")
            dur = ffprobe_duration(mp3)
            l_start = t
            l_end = t + dur
            timeline_lines.append({"id": lid, "start": l_start, "end": l_end, "dur": dur, "text": text})

            chunks = split_subtitle_chunks(text, max_len=22)
            total_c = max(1, sum(len(c) for c in chunks))
            cur = l_start
            for c in chunks:
                cdur = dur * (len(c) / total_c)
                subtitles.append({"start": cur, "end": cur + cdur, "text": c})
                cur += cdur

            t = l_end + float(ln.get("pause", 0.2))

        timeline_scenes.append({
            "id": sc["id"],
            "chapter": ch,
            "component": sc["component"],
            "data": sc.get("data", {}),
            "start": sc_start,
            "end": t,
        })

    total_dur = t + 0.6

    # 2. Write SRT
    srt_lines = []
    for i, s in enumerate(subtitles, 1):
        srt_lines.append(f"{i}\n{format_srt_time(s['start'])} --> {format_srt_time(s['end'])}\n{s['text']}\n")
    Path(args.out_srt).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out_srt).write_text("\n".join(srt_lines), encoding="utf-8")

    # 3. Prepare browser stage bundle
    stage_dir = assets_dir / "stage"
    stage_dir.mkdir(parents=True, exist_ok=True)
    for fn in ("broadcast.html", "broadcast.css", "broadcast.js"):
        shutil.copy2(TPL_DIR / fn, stage_dir / fn)

    bundle_assets = {
        "qr_local": file_uri(manifest.get("qr_subscribe")),
        "radar_site_local": file_uri(manifest.get("radar_site")),
        "portraits": {
            k: {**v, "url_local": file_uri(v.get("path"))}
            for k, v in manifest.get("portraits", {}).items()
        },
        "scenes": {
            k: {**v, "url_local": file_uri(v.get("path"))}
            for k, v in manifest.get("scenes", {}).items()
        },
    }
    bundle = {
        "episode_date": plan.get("episode_date", reg["week_end"]),
        "hud_chapters": style["hud_chapters"],
        "scenes": timeline_scenes,
        "subtitles": subtitles,
        "assets": bundle_assets,
    }
    (stage_dir / "episode_bundle.js").write_text(
        "window.EPISODE_BUNDLE = " + json.dumps(bundle, ensure_ascii=False) + ";\n",
        encoding="utf-8",
    )

    # 4. Compute hybrid animation + static hold segments for fast 1080p30 rendering
    fps = 30
    anim_window = 0.85
    sub_breaks = sorted({round(s["start"], 3) for s in subtitles} | {round(s["end"], 3) for s in subtitles})

    segments: list[tuple[float, float]] = []  # (sample_time, hold_duration)
    for sc in timeline_scenes:
        s0, s1 = sc["start"], sc["end"]
        anim_end = min(s1, s0 + anim_window)
        # Active animation at 30 fps
        n_anim = max(1, int(round((anim_end - s0) * fps)))
        step = (anim_end - s0) / n_anim
        for k in range(n_anim):
            segments.append((s0 + k * step + step * 0.5, step))

        # Static holds split at subtitle boundaries
        if s1 > anim_end + 0.02:
            pts = [anim_end] + [b for b in sub_breaks if anim_end < b < s1] + [s1]
            for a, b in zip(pts[:-1], pts[1:]):
                if b - a > 0.01:
                    segments.append((a + 0.02, b - a))

    frames_dir = assets_dir / "frames"
    if frames_dir.exists():
        shutil.rmtree(frames_dir)
    frames_dir.mkdir(parents=True, exist_ok=True)

    concat_lines = []
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1920, "height": 1080})
        page.goto((stage_dir / "broadcast.html").resolve().as_uri())
        page.wait_for_function("window.__ready === true", timeout=20000)

        for idx, (sample_t, dur) in enumerate(segments):
            page.evaluate("t => window.__seek(t)", sample_t)
            img_path = frames_dir / f"seg_{idx:05d}.jpg"
            page.screenshot(path=str(img_path), type="jpeg", quality=92)
            concat_lines.append(f"file '{img_path.as_posix()}'")
            concat_lines.append(f"duration {dur:.4f}")
        # FFmpeg concat demuxer requires repeating the last file without duration
        if segments:
            last_img = frames_dir / f"seg_{len(segments)-1:05d}.jpg"
            concat_lines.append(f"file '{last_img.as_posix()}'")
        browser.close()

    concat_file = assets_dir / "concat.txt"
    concat_file.write_text("\n".join(concat_lines) + "\n", encoding="utf-8")

    # 5. Build WAV & mux final MP4 with loudnorm
    wav_path = assets_dir / "mix.wav"
    ch_times = [chapter_starts[c["id"]] for c in style["hud_chapters"] if c["id"] in chapter_starts]
    build_audio_wav(timeline_lines, audio_dir, total_dur, wav_path, ch_times)

    out_mp4 = Path(args.out_mp4)
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [
            "ffmpeg", "-y", "-loglevel", "error",
            "-f", "concat", "-safe", "0", "-i", str(concat_file),
            "-i", str(wav_path),
            "-af", "loudnorm=I=-16:TP=-1.5:LRA=11",
            "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-pix_fmt", "yuv420p", "-r", "30",
            "-c:a", "aac", "-b:a", "192k", "-shortest", "-movflags", "+faststart",
            str(out_mp4),
        ],
        check=True,
    )

    # 6. QA contact sheet + key scene full-size grabs
    qa_dir = Path(args.qa_dir)
    qa_dir.mkdir(parents=True, exist_ok=True)
    make_contact_sheet(frames_dir, qa_dir / "contact_sheet.jpg", count=24)

    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1920, "height": 1080})
        page.goto((stage_dir / "broadcast.html").resolve().as_uri())
        page.wait_for_function("window.__ready === true", timeout=20000)
        for sc in timeline_scenes:
            mid = min(sc["end"] - 0.1, sc["start"] + 1.0)
            page.evaluate("t => window.__seek(t)", mid)
            page.screenshot(path=str(qa_dir / f"scene_{sc['id']}_{sc['component']}.jpg"), type="jpeg", quality=92)
        browser.close()

    # 7. Write YouTube upload metadata markdown
    ch_lines = ["00:00 開場重點"]
    for c in style["hud_chapters"]:
        if c["id"] in chapter_starts:
            ch_lines.append(f"{format_yt_time(chapter_starts[c['id']])} {c['label']}")

    src_lines = []
    for p_item in reg.get("pubmed_papers", [])[:5]:
        src_lines.append(f"- {p_item['journal']}｜{p_item['title']}（PMID: {p_item['pmid']}）{p_item['url']}")
    for n_item in reg.get("news_items", [])[:5]:
        src_lines.append(f"- {n_item['publisher']}｜{n_item['headline']}：{n_item['url']}")

    yt_md = [
        f"# YouTube 上傳資料（{plan.get('episode_date', reg['week_end'])}）",
        "",
        "## 推薦標題（第 1 個為預設首選）",
        *[f"{i}. {t}" for i, t in enumerate(plan.get("titles", []), 1)],
        "",
        "## 建議設定",
        "- 可見度：預設 **不公開（Unlisted）**，確認後手動改公開",
        "- 語言：繁體中文（台灣）｜非兒童內容｜啟用合成語音揭露",
        "",
        "## 說明欄（可直接複製）",
        "```text",
        f"本集整理 {reg['week_start']} 至 {reg['week_end']} 全球與台灣神經科學重大新聞與高影響力期刊研究。",
        "",
        "📍 章節",
        *ch_lines,
        "",
        "🔬 神經前沿每日文獻雷達（免費訂閱日報／週報電子報）",
        f"👉 {reg['subscribe_url']}",
        "",
        "📚 主要可追溯資料來源",
        *src_lines,
        "",
        "【免責與揭露聲明】本片僅供醫學新知與學術資訊參考，不構成個別診斷或治療建議，亦不於留言區回覆個人醫療問題。本片旁白採用 AI 台灣神經語音合成。",
        "```",
    ]
    Path(args.yt_doc).write_text("\n".join(yt_md) + "\n", encoding="utf-8")

    print(json.dumps({
        "mp4": str(out_mp4),
        "duration_sec": round(total_dur, 1),
        "segments_rendered": len(segments),
        "subtitles": len(subtitles),
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
