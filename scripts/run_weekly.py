#!/usr/bin/env python3
"""Orchestrate the full weekly neuroscience broadcast video + Shorts pipeline."""

from __future__ import annotations

import argparse
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
TAIPEI = timezone(timedelta(hours=8))


def run_step(script_name: str, args: list[str]) -> None:
    cmd = [sys.executable, "-X", "utf8", str(SCRIPTS / script_name), *args]
    print(f"\n>>> Running {script_name} {' '.join(args)}")
    subprocess.run(cmd, check=True)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", default=datetime.now(TAIPEI).date().isoformat())
    ap.add_argument("--project-dir", default="")
    ap.add_argument("--mode", default="full", choices=["full", "long_only", "shorts_only"])
    ap.add_argument("--long-url", default="")
    ap.add_argument("--skip-upload", action="store_true")
    ap.add_argument("--keep-audio", action="store_true")
    args = ap.parse_args()

    compact_d = args.date.replace("-", "")
    proj = Path(args.project_dir) if args.project_dir else (ROOT / "output" / f"{compact_d}_神經前沿週報")
    d01 = proj / "01_查核與腳本"
    d02 = proj / "02_素材"
    d03 = proj / "03_成片"
    d04 = proj / "04_QA"
    for d in (d01, d02, d03, d04, d03 / "封面"):
        d.mkdir(parents=True, exist_ok=True)

    reg = d01 / "EVIDENCE_REGISTRY.json"
    plan = d01 / "episode_plan.json"
    audit = d01 / "script_fact_audit.md"
    manifest = d02 / "assets_manifest.json"
    credits = d03 / "CREDITS.md"
    mp4 = d03 / f"神經前沿週報_{compact_d}.mp4"
    srt = d03 / f"神經前沿週報_{compact_d}.srt"
    yt_doc = d03 / "YouTube上傳資料.md"
    long_url_file = d03 / "long_url.txt"

    run_step("01_collect_sources.py", ["--date", args.date, "--out-dir", str(d01)])

    long_url = args.long_url.strip()
    if args.mode in ("full", "long_only"):
        run_step("02_plan_episode.py", ["--registry", str(reg), "--out-dir", str(d01)])
        run_step("02b_fact_audit.py", ["--registry", str(reg), "--plan", str(plan), "--out", str(audit), "--strict"])
        run_step("03_capture_assets.py", ["--registry", str(reg), "--plan", str(plan), "--assets-dir", str(d02), "--credits-out", str(credits)])

        render_args = [
            "--plan", str(plan),
            "--registry", str(reg),
            "--manifest", str(manifest),
            "--assets-dir", str(d02),
            "--out-mp4", str(mp4),
            "--out-srt", str(srt),
            "--qa-dir", str(d04),
            "--yt-doc", str(yt_doc),
        ]
        if args.keep_audio:
            render_args.append("--keep-audio")
        run_step("04_render_video.py", render_args)
        run_step("04b_make_thumbnails.py", ["--plan", str(plan), "--manifest", str(manifest), "--out-dir", str(d03 / "封面")])

        if not args.skip_upload:
            run_step("05_upload_youtube.py", [
                "--mp4", str(mp4),
                "--srt", str(srt),
                "--thumb", str(d03 / "封面" / "thumb_1.jpg"),
                "--yt-doc", str(yt_doc),
                "--privacy", "unlisted",
                "--out-url-file", str(long_url_file),
            ])
            if long_url_file.exists():
                long_url = long_url_file.read_text(encoding="utf-8").strip()

    if args.mode in ("full", "shorts_only"):
        short_mp4 = d03 / f"神經前沿週報_Shorts_{compact_d}.mp4"
        short_srt = d03 / f"神經前沿週報_Shorts_{compact_d}.srt"
        short_yt_doc = d03 / "YouTube_Shorts上傳資料.md"

        short_args = [
            "--registry", str(reg),
            "--assets-dir", str(d02),
            "--out-mp4", str(short_mp4),
            "--out-srt", str(short_srt),
            "--qa-dir", str(d04),
            "--yt-doc", str(short_yt_doc),
        ]
        if plan.exists():
            short_args.extend(["--plan", str(plan)])
        if manifest.exists():
            short_args.extend(["--manifest", str(manifest)])
        if long_url:
            short_args.extend(["--long-url", long_url])
        run_step("04c_build_short.py", short_args)

        if not args.skip_upload:
            run_step("05_upload_youtube.py", [
                "--mp4", str(short_mp4),
                "--srt", str(short_srt),
                "--yt-doc", str(short_yt_doc),
                "--privacy", "unlisted",
                "--is-short",
            ])

    print(f"\n=== Pipeline complete ({args.mode}): {proj} ===")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
