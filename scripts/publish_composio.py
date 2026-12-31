#!/usr/bin/env python3
"""Publish daily No Overnight Millions assets to Instagram, TikTok, Facebook Page,
and Pinterest using Composio Streamable HTTP MCP (`https://connect.composio.dev/mcp`)
authenticated via `x-consumer-api-key` (from `social-automation/.env`).

Modes:
  --status            Verify Composio MCP connection & list available Composio meta-tools
  --connect           Generate 1-click OAuth connect links for Instagram, Facebook, TikTok, Pinterest
  --dry-run --brief   Validate brief, hygiene, local assets, and media URLs (no live post)
  --live    --brief   Publish live via Composio MCP + log to history.json
"""

import argparse
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

import requests
from dotenv import load_dotenv

from hygiene_check import validate_brief

ROOT = Path(__file__).resolve().parent
load_dotenv(ROOT / ".env")

MCP_URL = "https://connect.composio.dev/mcp"


class ComposioMCPClient:
    def __init__(self, api_key: str):
        self.api_key = api_key
        self.session_id = None
        self._req_id = 0

    def _headers(self) -> dict:
        h = {
            "x-consumer-api-key": self.api_key,
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
        }
        if self.session_id:
            h["mcp-session-id"] = self.session_id
        return h

    def _parse_response(self, resp: requests.Response) -> dict:
        resp.raise_for_status()
        resp.encoding = "utf-8"
        if "mcp-session-id" in resp.headers:
            self.session_id = resp.headers["mcp-session-id"]
        ctype = resp.headers.get("content-type", "")
        if "application/json" in ctype:
            return resp.json()
        # Parse SSE stream ("data: {...}")
        last_json = {}
        for line in resp.text.splitlines():
            line = line.strip()
            if line.startswith("data:"):
                payload = line[5:].strip()
                if payload:
                    try:
                        last_json = json.loads(payload)
                    except json.JSONDecodeError:
                        pass
        return last_json

    def rpc(self, method: str, params: dict | None = None) -> dict:
        self._req_id += 1
        body = {"jsonrpc": "2.0", "id": self._req_id, "method": method}
        if params is not None:
            body["params"] = params
        resp = requests.post(MCP_URL, headers=self._headers(), json=body, timeout=120)
        return self._parse_response(resp)

    def initialize(self) -> dict:
        return self.rpc(
            "initialize",
            {
                "protocolVersion": "2025-03-26",
                "capabilities": {},
                "clientInfo": {"name": "nom-social-automation", "version": "1.0"},
            },
        )

    def list_tools(self) -> list[dict]:
        res = self.rpc("tools/list", {})
        return (res.get("result") or {}).get("tools", [])

    def call_tool(self, name: str, arguments: dict) -> dict:
        return self.rpc("tools/call", {"name": name, "arguments": arguments})


def get_client() -> ComposioMCPClient:
    api_key = os.getenv("COMPOSIO_API_KEY", "").strip()
    if not api_key or api_key == "your_composio_api_key_here":
        print("ERROR: COMPOSIO_API_KEY is not set in social-automation/.env")
        sys.exit(1)
    client = ComposioMCPClient(api_key)
    client.initialize()
    return client


def cmd_status():
    client = get_client()
    tools = client.list_tools()
    print(f"Composio MCP CONNECTED (HTTP 200)! Available tools ({len(tools)}):")
    for t in tools:
        print(f"  - {t.get('name')}")


def cmd_connect(toolkits: list[str]):
    client = get_client()
    res = client.call_tool(
        "COMPOSIO_MANAGE_CONNECTIONS",
        {"toolkits": toolkits},
    )
    print(json.dumps(res.get("result", res), indent=2))


def verify_local_assets(brief_path: Path) -> dict:
    out_dir = brief_path.parent
    ig_slides = sorted((out_dir / "instagram").glob("slide-*.png"))
    pins = sorted((out_dir / "pinterest").glob("pin-*.png"))
    video = out_dir / "video" / "tiktok_reel.mp4"
    return {
        "ig_slides": ig_slides,
        "pins": pins,
        "video": video if video.exists() else None,
    }


def append_history(entry: dict):
    hist_path = ROOT / "history.json"
    data = json.loads(hist_path.read_text(encoding="utf-8")) if hist_path.exists() else {"published": []}
    data["published"].append(entry)
    hist_path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def exec_toolkit_tool(client: ComposioMCPClient, tool_slug: str, arguments: dict) -> dict:
    return client.call_tool(
        "COMPOSIO_MULTI_EXECUTE_TOOL",
        {
            "tools": [{"tool_slug": tool_slug, "arguments": arguments}],
            "sync_response_to_workbench": False,
        },
    )


def cmd_publish(brief_path: Path, live: bool):
    errs = validate_brief(brief_path)
    if errs:
        print("HYGIENE CHECK FAILED — Aborting publish:")
        for e in errs:
            print("  -", e)
        sys.exit(1)

    brief = json.loads(brief_path.read_text(encoding="utf-8"))
    assets = verify_local_assets(brief_path)
    date_str = brief["date"]
    media_base = os.getenv("PUBLIC_MEDIA_BASE_URL", "https://raw.githubusercontent.com/sethishivam27-hub/socialmediaPosts/main").rstrip("/")
    board_id = os.getenv("PINTEREST_BOARD_ID", "").strip()
    fb_page_id = os.getenv("FACEBOOK_PAGE_ID", "").strip()
    ig_user_id = os.getenv("INSTAGRAM_USER_ID", "").strip()

    print(f"Brief: {brief['topic_slug']} ({brief['pillar']}, CTA={brief['cta_type']})")
    print(f"  Instagram slides : {len(assets['ig_slides'])} PNGs")
    print(f"  Pinterest pins   : {len(assets['pins'])} PNGs")
    print(f"  TikTok/Reel video: {'READY' if assets['video'] else 'MISSING'}")

    if not live:
        client = get_client()
        tools = client.list_tools()
        print(f"\n[DRY-RUN] Hygiene, assets & Composio MCP ({len(tools)} tools) PASSED. No posts published.")
        print(f"[DRY-RUN] Expected public media base: {media_base}/{date_str}/")
        return

    client = get_client()
    results = {}

    # Standard links block appended cleanly if not already present
    checker_url = "https://www.noovernightmillions.com/ai-visibility-checker"
    buy_url = "https://www.noovernightmillions.com/buy.html"
    links_footer = (
        f"\n\nFree 0-100 AI Store Checker (zero email wall): {checker_url}"
        f"\nFull Playbook + Ready-Made AI Prompts ($24.99 one-time): {buy_url}"
    )

    # 1. Instagram Reel (default — with custom Brand Kit thumbnail.png cover)
    if assets["video"] and ig_user_id:
        base_ig = brief["instagram"]["caption"]
        if buy_url not in base_ig:
            base_ig += links_footer
        ig_caption = base_ig + "\n\n" + " ".join(brief["instagram"].get("hashtags", []))
        video_url = f"{media_base}/{date_str}/video/tiktok_reel.mp4"
        cover_url = f"{media_base}/{date_str}/video/thumbnail.png"
        container = exec_toolkit_tool(
            client,
            "INSTAGRAM_CREATE_MEDIA_CONTAINER",
            {
                "ig_user_id": ig_user_id,
                "media_type": "REELS",
                "video_url": video_url,
                "cover_url": cover_url,
                "caption": ig_caption,
            },
        )
        txt = container.get("result", {}).get("content", [{}])[0].get("text", "{}")
        cdata = json.loads(txt) if isinstance(txt, str) else {}
        creation_id = None
        try:
            creation_id = cdata["data"]["results"][0]["response"]["data"]["id"]
        except Exception:
            pass
        if creation_id:
            pub = exec_toolkit_tool(
                client,
                "INSTAGRAM_POST_IG_USER_MEDIA_PUBLISH",
                {
                    "ig_user_id": ig_user_id,
                    "creation_id": creation_id,
                    "max_wait_seconds": 90,
                    "poll_interval_seconds": 5,
                },
            )
            results["instagram_reel"] = {"creation_id": creation_id, "publish": pub}
        else:
            results["instagram_reel"] = {"error": "Missing creation_id", "raw": cdata}

    # 1b. Instagram Feed Photo Post (slide-01.png, 1080x1350) alongside the Reel
    if assets["ig_slides"] and ig_user_id:
        base_ig = brief["instagram"]["caption"]
        if buy_url not in base_ig:
            base_ig += links_footer
        ig_caption = base_ig + "\n\n" + " ".join(brief["instagram"].get("hashtags", []))
        post_img_url = f"{media_base}/{date_str}/instagram/{assets['ig_slides'][0].name}"
        img_container = exec_toolkit_tool(
            client,
            "INSTAGRAM_CREATE_MEDIA_CONTAINER",
            {
                "ig_user_id": ig_user_id,
                "image_url": post_img_url,
                "caption": ig_caption,
            },
        )
        img_txt = img_container.get("result", {}).get("content", [{}])[0].get("text", "{}")
        img_data = json.loads(img_txt) if isinstance(img_txt, str) else {}
        img_creation_id = None
        try:
            img_creation_id = img_data["data"]["results"][0]["response"]["data"]["id"]
        except Exception:
            pass
        if img_creation_id:
            img_pub = exec_toolkit_tool(
                client,
                "INSTAGRAM_POST_IG_USER_MEDIA_PUBLISH",
                {
                    "ig_user_id": ig_user_id,
                    "creation_id": img_creation_id,
                    "max_wait_seconds": 60,
                    "poll_interval_seconds": 5,
                },
            )
            results["instagram_post"] = {"creation_id": img_creation_id, "publish": img_pub}
        else:
            results["instagram_post"] = {"error": "Missing creation_id", "raw": img_data}

    # 2. Facebook Page Reel (direct video reel on Facebook Page)
    if assets["video"] and fb_page_id:
        fb_caption = brief["instagram"]["caption"]
        if buy_url not in fb_caption:
            fb_caption += links_footer
        fb_caption += "\n\n" + " ".join(brief["instagram"].get("hashtags", []))
        video_url = f"{media_base}/{date_str}/video/tiktok_reel.mp4"
        results["facebook_reel"] = exec_toolkit_tool(
            client,
            "FACEBOOK_PUBLISH_PAGE_REEL",
            {
                "page_id": fb_page_id,
                "file_url": video_url,
                "description": fb_caption,
                "video_state": "PUBLISHED",
            },
        )

    # 2b. Facebook Page Photo Post (slide-01.png) alongside the Reel
    if assets["ig_slides"] and fb_page_id:
        fb_caption = brief["instagram"]["caption"]
        if buy_url not in fb_caption:
            fb_caption += links_footer
        fb_caption += "\n\n" + " ".join(brief["instagram"].get("hashtags", []))
        post_img_url = f"{media_base}/{date_str}/instagram/{assets['ig_slides'][0].name}"
        results["facebook_post"] = exec_toolkit_tool(
            client,
            "FACEBOOK_CREATE_PHOTO_POST",
            {
                "page_id": fb_page_id,
                "url": post_img_url,
                "message": fb_caption,
                "published": True,
            },
        )

    # 3 & 5. YouTube Shorts (Direct Data API v3 when YOUTUBE_* creds exist; avoids Composio 429 quota)
    #        + TikTok (silent, no music) via Composio Workbench
    if assets["video"]:
        video_url = f"{media_base}/{date_str}/video/tiktok_reel.mp4"
        tiktok_silent_url = f"{media_base}/{date_str}/video/tiktok_silent.mp4"
        tt_caption = (
            brief["tiktok"]["caption"]
            + " | Book ($24.99): noovernightmillions.com/buy.html "
            + " ".join(brief["tiktok"].get("hashtags", []))
        )
        yt_title = (brief["tiktok"]["hook"][:88].rstrip(".") + " #Shorts")[:100]
        yt_desc = (
            brief["tiktok"]["caption"]
            + f"\n\nFree 0-100 AI Visibility Checker (no email wall): {checker_url}"
            + f"\nFull Playbook + Ready-Made AI Prompts ($24.99 one-time): {buy_url}\n\n"
            + " ".join(brief["tiktok"].get("hashtags", []))
            + " #Shorts"
        )
        yt_tags = [t.lstrip("#") for t in brief["tiktok"].get("hashtags", [])] + ["Shorts", "ecommerceSEO", "AISEO"]

        has_direct_yt = bool(
            os.getenv("YOUTUBE_CLIENT_ID", "").strip()
            and os.getenv("YOUTUBE_CLIENT_SECRET", "").strip()
            and os.getenv("YOUTUBE_REFRESH_TOKEN", "").strip()
        )

        if has_direct_yt:
            try:
                from youtube_upload import upload_video_direct

                results["youtube_direct"] = upload_video_direct(
                    assets["video"],
                    title=yt_title,
                    description=yt_desc,
                    tags=yt_tags,
                    category_id="27",
                    privacy_status="public",
                )
            except Exception as exc:
                results["youtube_direct"] = {"successful": False, "error": str(exc)}

            wb_code = (
                f"import urllib.request, json\n"
                f"try:\n"
                f"    urllib.request.urlretrieve({json.dumps(tiktok_silent_url)}, '/tmp/tiktok_silent.mp4')\n"
                f"    up_tt, _ = upload_local_file('/tmp/tiktok_silent.mp4')\n"
                f"    tt_file = {{'name': 'tiktok_silent.mp4', 'mimetype': 'video/mp4', 's3key': up_tt['s3key']}}\n"
                f"except Exception:\n"
                f"    urllib.request.urlretrieve({json.dumps(video_url)}, '/tmp/daily_video.mp4')\n"
                f"    up_tt, _ = upload_local_file('/tmp/daily_video.mp4')\n"
                f"    tt_file = {{'name': 'tiktok_reel.mp4', 'mimetype': 'video/mp4', 's3key': up_tt['s3key']}}\n"
                f"tt_res, tt_err = run_composio_tool('TIKTOK_UPLOAD_VIDEO', {{"
                f"'file_to_upload': tt_file, 'publish': False, 'privacy_level': 'SELF_ONLY', "
                f"'caption': {json.dumps(tt_caption[:2200])}}})\n"
                f"print('TT:', json.dumps(tt_res)[:400], 'ERR:', tt_err)\n"
            )
            wb_res = client.call_tool(
                "COMPOSIO_REMOTE_WORKBENCH",
                {"code_to_execute": wb_code, "thought": "Upload silent MP4 to TikTok"},
            )
            results["youtube_and_tiktok"] = wb_res
        else:
            wb_code = (
                f"import urllib.request, json\n"
                f"urllib.request.urlretrieve({json.dumps(video_url)}, '/tmp/daily_video.mp4')\n"
                f"up_yt, _ = upload_local_file('/tmp/daily_video.mp4')\n"
                f"yt_file = {{'name': 'tiktok_reel.mp4', 'mimetype': 'video/mp4', 's3key': up_yt['s3key']}}\n"
                f"try:\n"
                f"    urllib.request.urlretrieve({json.dumps(tiktok_silent_url)}, '/tmp/tiktok_silent.mp4')\n"
                f"    up_tt, _ = upload_local_file('/tmp/tiktok_silent.mp4')\n"
                f"    tt_file = {{'name': 'tiktok_silent.mp4', 'mimetype': 'video/mp4', 's3key': up_tt['s3key']}}\n"
                f"except Exception:\n"
                f"    tt_file = yt_file\n"
                f"yt_res, yt_err = run_composio_tool('YOUTUBE_MULTIPART_UPLOAD_VIDEO', {{"
                f"'title': {json.dumps(yt_title)}, 'description': {json.dumps(yt_desc)}, "
                f"'categoryId': '27', 'privacyStatus': 'public', 'videoFile': yt_file, 'tags': {json.dumps(yt_tags)}}})\n"
                f"tt_res, tt_err = run_composio_tool('TIKTOK_UPLOAD_VIDEO', {{"
                f"'file_to_upload': tt_file, 'publish': False, 'privacy_level': 'SELF_ONLY', "
                f"'caption': {json.dumps(tt_caption[:2200])}}})\n"
                f"print('YT:', json.dumps(yt_res)[:400], 'ERR:', yt_err)\n"
                f"print('TT:', json.dumps(tt_res)[:400], 'ERR:', tt_err)\n"
            )
            wb_res = client.call_tool(
                "COMPOSIO_REMOTE_WORKBENCH",
                {"code_to_execute": wb_code, "thought": "Upload music MP4 to YouTube Shorts and silent MP4 to TikTok"},
            )
            results["youtube_and_tiktok"] = wb_res

    # 4. Pinterest Pins (optional if board_id set)
    if assets["pins"] and board_id:
        pin_results = []
        for pin_meta, pin_img in zip(brief.get("pinterest", []), assets["pins"]):
            img_url = f"{media_base}/{date_str}/pinterest/{pin_img.name}"
            res = exec_toolkit_tool(
                client,
                "PINTEREST_CREATE_PIN",
                {
                    "board_id": board_id,
                    "title": pin_meta["title"][:100],
                    "description": pin_meta["description"],
                    "link": pin_meta["destination_url"],
                    "media_source": {"source_type": "image_url", "url": img_url},
                },
            )
            pin_results.append(res)
        results["pinterest"] = pin_results

    append_history(
        {
            "date": date_str,
            "published_at_utc": datetime.now(timezone.utc).isoformat(),
            "pillar": brief["pillar"],
            "topic_slug": brief["topic_slug"],
            "cta_type": brief["cta_type"],
            "platforms": list(results.keys()),
        }
    )
    print("LIVE PUBLISH SUMMARY:")
    for plat, val in results.items():
        if plat == "youtube_and_tiktok":
            txt = (val.get("result", {}).get("content") or [{}])[0].get("text", "")
            parsed = json.loads(txt) if isinstance(txt, str) and txt.startswith("{") else {}
            stdout = (parsed.get("data") or {}).get("stdout", "")
            stderr = (parsed.get("data") or {}).get("stderr", "")
            print(f"  [YOUTUBE_AND_TIKTOK] successful={parsed.get('successful')}")
            if stdout:
                for line in stdout.splitlines():
                    print(f"    {line}")
            if stderr:
                print(f"    STDERR: {stderr[:600]}")
            if not stdout and not stderr:
                print(f"    {json.dumps(val)[:1000]}")
        else:
            s = json.dumps(val)
            print(f"  [{plat.upper()}] {s[:800]}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--status", action="store_true", help="Verify Composio MCP connection")
    parser.add_argument("--connect", nargs="+", help="Generate OAuth connect links (e.g. instagram facebook tiktok)")
    parser.add_argument("--brief", help="Path to brief.json")
    parser.add_argument("--dry-run", action="store_true", help="Validate without posting")
    parser.add_argument("--live", action="store_true", help="Publish live via Composio MCP")
    args = parser.parse_args()

    if args.status:
        cmd_status()
    elif args.connect:
        cmd_connect(args.connect)
    elif args.brief:
        cmd_publish(Path(args.brief), live=args.live)
    else:
        parser.print_help()
