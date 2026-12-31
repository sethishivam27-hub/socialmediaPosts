#!/usr/bin/env python3
"""Direct YouTube Data API v3 resumable uploader (zero Composio quota dependency).

Requires environment variables:
  YOUTUBE_CLIENT_ID
  YOUTUBE_CLIENT_SECRET
  YOUTUBE_REFRESH_TOKEN
"""

import json
import os
from pathlib import Path

import requests

TOKEN_URL = "https://oauth2.googleapis.com/token"
UPLOAD_URL = "https://www.googleapis.com/upload/youtube/v3/videos?uploadType=resumable&part=snippet,status"


def get_access_token(client_id: str, client_secret: str, refresh_token: str) -> str:
    resp = requests.post(
        TOKEN_URL,
        data={
            "client_id": client_id,
            "client_secret": client_secret,
            "refresh_token": refresh_token,
            "grant_type": "refresh_token",
        },
        timeout=30,
    )
    resp.raise_for_status()
    token = resp.json().get("access_token")
    if not token:
        raise RuntimeError(f"Missing access_token in OAuth response: {resp.text[:300]}")
    return token


def upload_video_direct(
    video_path: Path,
    title: str,
    description: str,
    tags: list[str] | None = None,
    category_id: str = "27",
    privacy_status: str = "public",
) -> dict:
    client_id = os.getenv("YOUTUBE_CLIENT_ID", "").strip()
    client_secret = os.getenv("YOUTUBE_CLIENT_SECRET", "").strip()
    refresh_token = os.getenv("YOUTUBE_REFRESH_TOKEN", "").strip()
    if not (client_id and client_secret and refresh_token):
        raise RuntimeError("Missing YOUTUBE_CLIENT_ID / YOUTUBE_CLIENT_SECRET / YOUTUBE_REFRESH_TOKEN")

    access_token = get_access_token(client_id, client_secret, refresh_token)
    video_bytes = Path(video_path).read_bytes()

    metadata = {
        "snippet": {
            "title": title[:100],
            "description": description[:5000],
            "tags": (tags or [])[:30],
            "categoryId": str(category_id),
        },
        "status": {
            "privacyStatus": privacy_status,
            "selfDeclaredMadeForKids": False,
        },
    }

    init_resp = requests.post(
        UPLOAD_URL,
        headers={
            "Authorization": f"Bearer {access_token}",
            "Content-Type": "application/json; charset=UTF-8",
            "X-Upload-Content-Length": str(len(video_bytes)),
            "X-Upload-Content-Type": "video/mp4",
        },
        data=json.dumps(metadata),
        timeout=60,
    )
    init_resp.raise_for_status()
    upload_location = init_resp.headers.get("Location")
    if not upload_location:
        raise RuntimeError("Missing Location header from YouTube resumable upload init")

    put_resp = requests.put(
        upload_location,
        headers={
            "Authorization": f"Bearer {access_token}",
            "Content-Type": "video/mp4",
            "Content-Length": str(len(video_bytes)),
        },
        data=video_bytes,
        timeout=180,
    )
    put_resp.raise_for_status()
    data = put_resp.json()
    vid = data.get("id", "")
    return {
        "successful": True,
        "video_id": vid,
        "url": f"https://youtube.com/shorts/{vid}" if vid else "",
        "privacy": (data.get("status") or {}).get("privacyStatus"),
        "title": (data.get("snippet") or {}).get("title"),
    }


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Upload a Short directly to YouTube Data API v3")
    parser.add_argument("--video", required=True, help="Path to MP4 file")
    parser.add_argument("--title", required=True)
    parser.add_argument("--description", default="")
    parser.add_argument("--tags", nargs="*", default=[])
    parser.add_argument("--privacy", default="public")
    args = parser.parse_args()

    res = upload_video_direct(
        Path(args.video),
        title=args.title,
        description=args.description,
        tags=args.tags,
        privacy_status=args.privacy,
    )
    print(json.dumps(res, indent=2))
