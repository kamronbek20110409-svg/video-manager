#!/usr/bin/env python3
"""
AI Video Manager - Instagram Reels avto-joylash (rasmiy Graph API orqali)

Ishlatish:
    python instagram_manager.py post --count 10   # 10 ta video joylash
    python instagram_manager.py status            # bugungi natija
    python instagram_manager.py stop              # to'xtatish (flag)
    python instagram_manager.py start             # qayta yoqish

Talablar: pip install requests python-dotenv
Videolar: videos/ready/ papkasida .mp4 (9:16, 1080x1920, <=90 soniya)
Izoh:     videos/ready/<nom>.txt (ixtiyoriy, caption + hashtaglar)
Videolar internetda ochiq URL orqali ochilishi kerak (VIDEO_BASE_URL).
"""
import argparse
import hashlib
import json
import os
import sys
import time
from datetime import date
from pathlib import Path

import requests
from dotenv import load_dotenv

load_dotenv()

IG_USER_ID = os.environ["IG_USER_ID"]
ACCESS_TOKEN = os.environ["IG_ACCESS_TOKEN"]
VIDEO_BASE_URL = os.environ["VIDEO_BASE_URL"].rstrip("/")  # masalan https://sizning-sayt.uz/videos
TG_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
TG_CHAT = os.getenv("TELEGRAM_CHAT_ID")

API = "https://graph.instagram.com/v21.0"
READY_DIR = Path("videos/ready")
STATE_FILE = Path("state.json")
STOP_FLAG = Path("STOP")
SAFE_DAILY_MAX = 30  # platforma cheklovidan past


# ---------- yordamchilar ----------
def notify(text: str) -> None:
    print(text)
    if TG_TOKEN and TG_CHAT:
        try:
            requests.post(
                f"https://api.telegram.org/bot{TG_TOKEN}/sendMessage",
                json={"chat_id": TG_CHAT, "text": text},
                timeout=15,
            )
        except requests.RequestException:
            pass


def load_state() -> dict:
    if STATE_FILE.exists():
        return json.loads(STATE_FILE.read_text())
    return {"posted_hashes": [], "log": []}


def save_state(state: dict) -> None:
    STATE_FILE.write_text(json.dumps(state, indent=2, ensure_ascii=False))


def file_hash(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def api_call(method: str, path: str, **params) -> dict:
    params["access_token"] = ACCESS_TOKEN
    r = requests.request(method, f"{API}/{path}", params=params, timeout=60)
    data = r.json()
    if r.status_code >= 400 or "error" in data:
        raise RuntimeError(data.get("error", data))
    return data


def remaining_quota() -> int:
    """Instagram API orqali bugungi qolgan joylash limiti."""
    try:
        d = api_call(
            "GET",
            f"{IG_USER_ID}/content_publishing_limit",
            fields="quota_usage,config",
        )
        usage = d["data"][0]["quota_usage"]
        total = d["data"][0]["config"]["quota_total"]
        return total - usage
    except Exception:
        return SAFE_DAILY_MAX


# ---------- joylash ----------
def publish_reel(video: Path) -> str:
    caption_file = video.with_suffix(".txt")
    caption = caption_file.read_text(encoding="utf-8") if caption_file.exists() else ""
    video_url = f"{VIDEO_BASE_URL}/{video.name}"

    container = api_call(
        "POST",
        f"{IG_USER_ID}/media",
        media_type="REELS",
        video_url=video_url,
        caption=caption,
        share_to_feed="true",
    )["id"]

    # Instagram videoni qayta ishlaguncha kutamiz
    for _ in range(60):
        status = api_call("GET", container, fields="status_code")["status_code"]
        if status == "FINISHED":
            break
        if status in ("ERROR", "EXPIRED"):
            raise RuntimeError(f"Konteyner holati: {status}")
        time.sleep(10)
    else:
        raise RuntimeError("Video qayta ishlash vaqti tugadi")

    media_id = api_call("POST", f"{IG_USER_ID}/media_publish", creation_id=container)["id"]
    return api_call("GET", media_id, fields="permalink")["permalink"]


def cmd_post(count: int) -> None:
    if STOP_FLAG.exists():
        notify("⏸ Agent to'xtatilgan (/stop). Yoqish: python instagram_manager.py start")
        return

    state = load_state()
    count = min(count, SAFE_DAILY_MAX, remaining_quota())
    posted_hashes = set(state["posted_hashes"])
    today = str(date.today())
    done = 0

    videos = sorted(READY_DIR.glob("*.mp4"))
    if not videos:
        notify("⚠️ videos/ready/ papkasida video yo'q. Yangi videolar tayyorlang.")
        return

    for video in videos:
        if done >= count:
            break
        h = file_hash(video)
        if h in posted_hashes:
            continue  # takrorlamaslik
        try:
            link = publish_reel(video)
        except Exception as e:
            notify(f"❌ Xatolik ({video.name}): {e}")
            continue
        posted_hashes.add(h)
        state["posted_hashes"] = list(posted_hashes)
        state["log"].append({"date": today, "file": video.name, "link": link})
        save_state(state)
        done += 1
        notify(f"✅ {done}/{count} joylandi: {link}")
        time.sleep(30)  # cheklovlarga hurmat

    notify(f"Yakun: bugun {done} ta video joylandi.")


def cmd_status() -> None:
    state = load_state()
    today = str(date.today())
    items = [x for x in state["log"] if x["date"] == today]
    notify(f"📊 Bugun joylangan: {len(items)} ta. Jami: {len(state['log'])} ta.")
    for x in items:
        print(" -", x["link"])


def main() -> None:
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="cmd", required=True)
    sp = sub.add_parser("post")
    sp.add_argument("--count", type=int, default=10)
    sub.add_parser("status")
    sub.add_parser("stop")
    sub.add_parser("start")
    a = p.parse_args()

    if a.cmd == "post":
        cmd_post(a.count)
    elif a.cmd == "status":
        cmd_status()
    elif a.cmd == "stop":
        STOP_FLAG.touch()
        notify("⏸ To'xtatildi.")
    elif a.cmd == "start":
        STOP_FLAG.unlink(missing_ok=True)
        notify("▶️ Boshlandi.")


if __name__ == "__main__":
    sys.exit(main())
