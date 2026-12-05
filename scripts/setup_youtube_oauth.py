#!/usr/bin/env python3
"""One-time local OAuth helper for the channel owner to authorize YouTube Data API v3."""

from __future__ import annotations

import argparse
import subprocess
import sys
from google_auth_oauthlib.flow import InstalledAppFlow

SCOPES = [
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/youtube.force-ssl",
]


def main() -> int:
    sys.stdout.reconfigure(line_buffering=True)
    ap = argparse.ArgumentParser()
    ap.add_argument("--client-secret", required=True, help="Path to Google Desktop OAuth client_secret_*.json")
    ap.add_argument("--gh-repo", default="", help="Optional owner/repo to set GitHub Actions secrets directly without printing values")
    args = ap.parse_args()

    flow = InstalledAppFlow.from_client_secrets_file(args.client_secret, SCOPES)
    creds = flow.run_local_server(
        port=8769,
        open_browser=True,
        access_type="offline",
        prompt="consent",
        authorization_prompt_message="OAUTH_URL: {url}",
    )
    if args.gh_repo:
        for name, val in [
            ("YOUTUBE_CLIENT_ID", creds.client_id),
            ("YOUTUBE_CLIENT_SECRET", creds.client_secret),
            ("YOUTUBE_REFRESH_TOKEN", creds.refresh_token),
        ]:
            subprocess.run(
                ["gh", "secret", "set", name, "--repo", args.gh_repo, "--body", val],
                check=True,
                capture_output=True,
                text=True,
            )
            print(f"GH_SECRET_SET {name}")
        return 0

    print("\n=== 請將以下三個值複製到 GitHub Repo Secrets ===")
    print(f"YOUTUBE_CLIENT_ID     = {creds.client_id}")
    print(f"YOUTUBE_CLIENT_SECRET = {creds.client_secret}")
    print(f"YOUTUBE_REFRESH_TOKEN = {creds.refresh_token}")
    print("================================================\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
