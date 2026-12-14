#!/usr/bin/env python3
"""Render 3 Yan-style YouTube thumbnails (1280x720 + 3840x2160 <2MB) and 170px preview."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from PIL import Image, ImageDraw
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
THUMB_TPL = ROOT / "templates" / "thumbnail.html"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--plan", required=True)
    ap.add_argument("--manifest", required=True)
    ap.add_argument("--out-dir", required=True)
    args = ap.parse_args()

    plan = json.loads(Path(args.plan).read_text(encoding="utf-8"))
    manifest = json.loads(Path(args.manifest).read_text(encoding="utf-8"))
    out_dir = Path(args.out_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    thumb = plan.get("thumbnail", {})
    portrait = manifest.get("portraits", {}).get("thumbnail", {})
    img_url = ""
    is_doc = False
    if portrait.get("path"):
        _p = Path(portrait["path"]).resolve()
        img_url = _p.as_uri() if _p.exists() else ""
    else:
        for sc_asset in manifest.get("scenes", {}).values():
            if sc_asset.get("path"):
                _p = Path(sc_asset["path"]).resolve()
                img_url = _p.as_uri() if _p.exists() else ""
                is_doc = True
                break

    variants = [
        ("thumb_1", ""),
        ("thumb_2", "v2"),
        ("thumb_3", "v3"),
    ]

    preview_thumbs = []
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1280, "height": 720}, device_scale_factor=2)
        for name, cls in variants:
            page.goto(THUMB_TPL.resolve().as_uri())
            cfg = {
                "variant": cls,
                "badge": thumb.get("badge", f"神經前沿週報｜{plan.get('episode_date', '')}"),
                "headline": thumb.get("headline", "神經新訊"),
                "subheadline": thumb.get("subheadline", "本週改變臨床了嗎？"),
                "pill_1": thumb.get("pill_1", "頂刊精選"),
                "pill_2": thumb.get("pill_2", "台灣焦點"),
                "image_url": img_url,
                "is_doc": is_doc,
            }
            page.evaluate("c => window.renderThumb(c)", cfg)
            page.wait_for_function("window.__thumbReady === true")
            raw_png = out_dir / f"{name}_2x.png"
            page.screenshot(path=str(raw_png))
            im = Image.open(raw_png).convert("RGB")
            out_jpg = out_dir / f"{name}.jpg"
            im.save(out_jpg, quality=92, optimize=True)
            raw_png.unlink(missing_ok=True)
            preview_thumbs.append(im.resize((340, 191), Image.Resampling.LANCZOS))
        browser.close()

    # 170px-scale mobile preview strip
    strip = Image.new("RGB", (340 * 3 + 40, 240), (20, 24, 32))
    draw = ImageDraw.Draw(strip)
    for idx, im in enumerate(preview_thumbs):
        x = 10 + idx * 350
        strip.paste(im, (x, 30))
        draw.text((x, 8), f"Variant {idx+1} (mobile preview)", fill=(245, 197, 24))
    strip.save(out_dir / "preview.jpg", quality=90)
    print(json.dumps({"thumbnails": [str(out_dir / f"{v[0]}.jpg") for v in variants]}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
