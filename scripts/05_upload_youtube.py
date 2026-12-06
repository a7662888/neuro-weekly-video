#!/usr/bin/env python3
"""Upload rendered weekly episode to YouTube as Unlisted draft, with thumbnail and SRT captions."""

from __future__ import annotations

import argparse
import hashlib
import hmac
import json
import os
import re
from pathlib import Path


def parse_yt_markdown(md_path: Path) -> tuple[str, str]:
    text = md_path.read_text(encoding="utf-8")
    title = "神經前沿週報"
    m_title = re.search(r"^1\.\s+(.+)$", text, re.MULTILINE)
    if m_title:
        title = m_title.group(1).strip()

    desc = ""
    m_desc = re.search(r"```text\s*(.*?)\s*```", text, re.DOTALL)
    if m_desc:
        desc = m_desc.group(1).strip()
    return title[:100], desc[:4900]


def approval_digest(args) -> str:
    """Bind approval to the exact media, captions, text, thumbnail and settings."""
    fields = {
        "schema": 1, "privacy": args.privacy, "short": args.is_short,
        "containsSyntheticMedia": True,
    }
    for key, path in (("video", args.mp4), ("captions", args.srt),
                      ("text", args.yt_doc), ("thumbnail", args.thumb)):
        if path:
            with Path(path).open("rb") as f:
                fields[key] = hashlib.file_digest(f, "sha256").hexdigest()
        else:
            fields[key] = None
    return hashlib.sha256(json.dumps(fields, sort_keys=True).encode("utf-8")).hexdigest()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--mp4", required=True)
    ap.add_argument("--srt", required=True)
    ap.add_argument("--thumb", default="")
    ap.add_argument("--yt-doc", required=True)
    ap.add_argument("--privacy", default="unlisted", choices=["unlisted", "private"])
    ap.add_argument("--is-short", action="store_true")
    ap.add_argument("--synthetic", action="store_true")
    ap.add_argument("--out-url-file", default="")
    ap.add_argument("--dry-run", action="store_true", help="Print metadata and the version to review without uploading")
    ap.add_argument("--approved-sha256", default="", help="Exact digest recorded after approval of this version")
    args = ap.parse_args()

    if not args.dry_run and not args.approved_sha256:
        ap.error("No approval provided; do not upload (including Unlisted).")
    digest = approval_digest(args)
    if not args.dry_run and not hmac.compare_digest(args.approved_sha256.lower(), digest):
        ap.error("Approval digest does not match these exact files and settings; do not upload.")
    title, description = parse_yt_markdown(Path(args.yt_doc))
    tags = ["神經科學", "神經科", "失智症", "阿茲海默症", "巴金森氏症", "腦中風", "醫學新知", "神經前沿週報"]
    if args.is_short:
        tags = ["Shorts", *tags]
        if "#shorts" not in title.lower():
            title = f"{title[:90]} #Shorts"

    payload_meta = {
        "snippet": {
            "title": title,
            "description": description,
            "tags": tags,
            "categoryId": "28",
            "defaultLanguage": "zh-Hant",
            "defaultAudioLanguage": "zh-TW",
        },
        "status": {
            "privacyStatus": args.privacy,
            "selfDeclaredMadeForKids": False,
            "containsSyntheticMedia": True,
        },
    }

    if args.dry_run:
        print(json.dumps({"dry_run": True, "approval_sha256": digest, "meta": payload_meta, "mp4": args.mp4, "thumb": args.thumb}, ensure_ascii=False))
        return 0

    def _get_env(name: str) -> str:
        v = os.environ.get(name, "").strip()
        if v:
            return v
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as reg:
                val, _ = winreg.QueryValueEx(reg, name)
                return str(val).strip()
        except Exception:
            return ""

    client_id = _get_env("YOUTUBE_CLIENT_ID")
    client_secret = _get_env("YOUTUBE_CLIENT_SECRET")
    refresh_token = _get_env("YOUTUBE_REFRESH_TOKEN")
    if not (client_id and client_secret and refresh_token):
        print("YOUTUBE_CLIENT_ID / YOUTUBE_CLIENT_SECRET / YOUTUBE_REFRESH_TOKEN not set; skipping upload.")
        return 0

    from google.oauth2.credentials import Credentials
    from googleapiclient.discovery import build
    from googleapiclient.http import MediaFileUpload

    creds = Credentials(
        token=None,
        refresh_token=refresh_token,
        token_uri="https://oauth2.googleapis.com/token",
        client_id=client_id,
        client_secret=client_secret,
        scopes=[
            "https://www.googleapis.com/auth/youtube.upload",
            "https://www.googleapis.com/auth/youtube.force-ssl",
        ],
    )
    yt = build("youtube", "v3", credentials=creds)

    media = MediaFileUpload(args.mp4, chunksize=8 * 1024 * 1024, resumable=True, mimetype="video/mp4")
    req = yt.videos().insert(part="snippet,status", body=payload_meta, media_body=media)
    resp = None
    while resp is None:
        _, resp = req.next_chunk()

    video_id = resp["id"]
    if args.thumb and not args.is_short and Path(args.thumb).exists():
        yt.thumbnails().set(videoId=video_id, media_body=MediaFileUpload(args.thumb, mimetype="image/jpeg")).execute()

    if Path(args.srt).exists():
        yt.captions().insert(
            part="snippet",
            body={"snippet": {"videoId": video_id, "language": "zh-Hant", "name": "繁體中文", "isDraft": False}},
            media_body=MediaFileUpload(args.srt, mimetype="application/octet-stream"),
        ).execute()

    out_url = f"https://youtube.com/shorts/{video_id}" if args.is_short else f"https://youtu.be/{video_id}"
    if args.out_url_file:
        Path(args.out_url_file).write_text(out_url, encoding="utf-8")

    print(json.dumps({"uploaded": True, "is_short": args.is_short, "video_id": video_id, "url": out_url, "privacy": args.privacy}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
