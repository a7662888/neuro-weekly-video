#!/usr/bin/env python3
"""Orchestrate the full weekly neuroscience broadcast video + Shorts pipeline."""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS))
from plan_validation import normalize_plan  # noqa: E402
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
    ap.add_argument("--skip-upload", action="store_true", help=argparse.SUPPRESS)
    ap.add_argument("--preview-dir", required=True, help="Downloaded Friday preview artifact directory")
    ap.add_argument("--short-rank", type=int, choices=(1, 2, 3), default=1)
    ap.add_argument("--keep-audio", action="store_true")
    args = ap.parse_args()

    preview = Path(args.preview_dir).resolve(strict=True)
    for f in ("EVIDENCE_REGISTRY.json", "episode_plan.json", "narration.json", "shorts_candidates.json"):
        if not (preview / f).is_file():
            ap.error(f"Friday preview is incomplete: {f}")
    candidates = json.loads((preview / "shorts_candidates.json").read_text(encoding="utf-8"))
    if not isinstance(candidates, list) or len(candidates) != 3:
        ap.error("Friday preview must contain exactly three candidates")
    compact_d = args.date.replace("-", "")
    # Workflow passes a relative --project-dir (output/review-draft).
    # Resolve once here so every downstream manifest/stage/concat path is
    # absolute; Path.as_uri() raises ValueError on relative paths.
    proj = Path(args.project_dir).resolve() if args.project_dir else (ROOT / "output" / f"{compact_d}_神經前沿週報")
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
    for f in ("EVIDENCE_REGISTRY.json", "episode_plan.json", "narration.json", "shorts_candidates.json"):
        shutil.copy2(preview / f, d01 / f)

    # Repair deterministic source_id alias errors in the immutable Friday
    # preview artifact (e.g. PM_<pmid> written for a RADAR_<pmid> article)
    # before the strict fact audit. Unknown ids with no alias still block.
    _reg = json.loads(reg.read_text(encoding="utf-8"))
    _plan = json.loads(plan.read_text(encoding="utf-8"))
    _changes = normalize_plan(_plan, _reg)
    if _changes:
        for _c in _changes:
            print(f"[plan-normalize] {_c}")
        plan.write_text(json.dumps(_plan, ensure_ascii=False, indent=2), encoding="utf-8")
        _by_scene = {sc.get("id"): sc.get("source_ids", []) for sc in _plan.get("scenes", [])}
        _narr_path = d01 / "narration.json"
        _narr = json.loads(_narr_path.read_text(encoding="utf-8"))
        for _ln in _narr:
            if _ln.get("scene_id") in _by_scene:
                _ln["source_ids"] = _by_scene[_ln["scene_id"]]
        _narr_path.write_text(json.dumps(_narr, ensure_ascii=False, indent=2), encoding="utf-8")

    long_url = args.long_url.strip()
    if args.mode in ("full", "long_only"):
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

    if args.mode in ("full", "shorts_only"):
        short_mp4 = d03 / f"神經前沿週報_Shorts_{compact_d}.mp4"
        short_srt = d03 / f"神經前沿週報_Shorts_{compact_d}.srt"
        short_yt_doc = d03 / "YouTube_Shorts上傳資料.md"

        short_args = [
            "--registry", str(reg),
            "--preview-candidates", str(d01 / "shorts_candidates.json"),
            "--preview-rank", str(args.short_rank),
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

    print(f"\n=== Private review draft rendered (no upload) ({args.mode}): {proj} ===")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
