#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
ربات تلگرام - نسخه پایدار با لاگ کامل
"""

import sys
import time
import os
import threading
import traceback
import feedparser
import telebot
import requests
from datetime import datetime
from dateutil import parser as date_parser
from flask import Flask

# جلوگیری از بافر شدن لاگ
sys.stdout.reconfigure(line_buffering=True)
sys.stderr.reconfigure(line_buffering=True)

print("=" * 60, flush=True)
print("شروع بارگذاری ربات...", flush=True)

# ==================== تنظیمات ====================
BOT_TOKEN = "8849761551:AAFeQb24l5btt5ruzfMVzG4eupYGccN5l9c"
TELEGRAM_CHANNEL = "@FilmVidReaction"

YOUTUBE_CHANNELS = {
    "FilmVidReaction": "UC5n9MslnBrfE47nk3HZvz4Q",
    "RAMRCTV": "UC6I2PhiFlgeg9YkctOo8-SQ",
    "AnimeVidReaction": "UC34UC6T2pd7BX7J7UfW2jyA",
    "ALIRAMDISH": "UCtepKE5h2LbYQLngBdCEZeQ",
}

CHECK_INTERVAL = 300

JSONBIN_ID = "6ab4fa99ac6210605af05e47"
JSONBIN_KEY = "$2a$10$hwRQ7ooZi5kcfK7iY.cE4.qlT8.jN1mihqGXoeP.I8e0mQyrr4svy"
JSONBIN_URL = f"https://api.jsonbin.io/v3/b/{JSONBIN_ID}"
MAX_SEEN_IDS = 300
# =================================================

print("در حال ساخت ربات تلگرام...", flush=True)
bot = telebot.TeleBot(BOT_TOKEN, threaded=False)
app = Flask(__name__)
bot_thread_alive = True
last_check_time = "هنوز چک نشده"


@app.route("/")
def health_check():
    status = f"Bot is running ✅ | آخرین چک: {last_check_time}" if bot_thread_alive else "Bot thread is DOWN ❌"
    return status, 200


@app.route("/health")
def health():
    return "OK", 200


def run_flask():
    port = int(os.environ.get("PORT", 10000))
    print(f"Flask در حال اجرا روی پورت {port}...", flush=True)
    app.run(host="0.0.0.0", port=port, use_reloader=False)


def load_seen():
    print("در حال خواندن لیست از jsonbin...", flush=True)
    try:
        headers = {"X-Master-Key": JSONBIN_KEY}
        r = requests.get(f"{JSONBIN_URL}/latest", headers=headers, timeout=20)
        print(f"پاسخ jsonbin: {r.status_code}", flush=True)
        if r.status_code == 200:
            data = r.json()
            record = data.get("record", {})
            if isinstance(record, list):
                seen = set(record)
            elif isinstance(record, dict):
                seen = set(record.get("seen", record.get("seen_videos", [])))
            else:
                seen = set()
            print(f"✅ لیست seen لود شد ({len(seen)} مورد)", flush=True)
            return seen
        else:
            print(f"⚠️ خطا در خواندن jsonbin: {r.status_code} - {r.text[:150]}", flush=True)
    except Exception as e:
        print(f"⚠️ خطا در اتصال به jsonbin: {e}", flush=True)
    return set()


def save_seen(seen):
    try:
        seen_list = list(seen)[-MAX_SEEN_IDS:]
        payload = {"seen": seen_list}
        headers = {
            "X-Master-Key": JSONBIN_KEY,
            "Content-Type": "application/json"
        }
        r = requests.put(JSONBIN_URL, json=payload, headers=headers, timeout=20)
        if r.status_code in (200, 201):
            print(f"💾 لیست seen ذخیره شد ({len(seen_list)} مورد)", flush=True)
        else:
            print(f"⚠️ خطا در ذخیره jsonbin: {r.status_code}", flush=True)
    except Exception as e:
        print(f"⚠️ خطا در ذخیره jsonbin: {e}", flush=True)


def get_rss_url(channel_id):
    return f"https://www.youtube.com/feeds/videos.xml?channel_id={channel_id}"


def parse_published(entry):
    try:
        published = entry.get("published") or entry.get("updated")
        if published:
            return date_parser.parse(published)
    except Exception:
        pass
    return None


def get_current_video_ids():
    ids = set()
    for name, channel_id in YOUTUBE_CHANNELS.items():
        try:
            feed = feedparser.parse(get_rss_url(channel_id))
            for entry in feed.entries[:10]:
                video_id = getattr(entry, "yt_videoid", None) or entry.id.split(":")[-1]
                ids.add(video_id)
        except Exception as e:
            print(f"خطا در گرفتن IDهای {name}: {e}", flush=True)
    return ids


def check_new_videos(seen):
    new_videos = []
    for name, channel_id in YOUTUBE_CHANNELS.items():
        try:
            feed = feedparser.parse(get_rss_url(channel_id))
            for entry in feed.entries[:8]:
                video_id = getattr(entry, "yt_videoid", None) or entry.id.split(":")[-1]
                if video_id in seen:
                    continue
                title = entry.title
                link = entry.link
                published_dt = parse_published(entry)
                thumbnail = None
                if hasattr(entry, "media_thumbnail") and entry.media_thumbnail:
                    thumbnail = entry.media_thumbnail[0]["url"]
                    thumbnail = thumbnail.replace("hqdefault.jpg", "maxresdefault.jpg")
                new_videos.append({
                    "id": video_id,
                    "title": title,
                    "link": link,
                    "channel": name,
                    "published": published_dt.isoformat() if published_dt else "",
                    "thumbnail": thumbnail,
                })
        except Exception as e:
            print(f"[{datetime.now()}] خطا در چک کردن {name}: {e}", flush=True)
    return new_videos


def send_to_telegram(video):
    caption = (
        f"🎬 <b>{video['title']}</b>\n\n"
        f"📺 کانال: <b>{video['channel']}</b>\n"
        f"🔗 {video['link']}"
    )
    try:
        if video.get("thumbnail"):
            bot.send_photo(
                TELEGRAM_CHANNEL,
                photo=video["thumbnail"],
                caption=caption,
                parse_mode="HTML"
            )
        else:
            bot.send_message(
                TELEGRAM_CHANNEL,
                caption,
                parse_mode="HTML",
                disable_web_page_preview=False
            )
        print(f"[{datetime.now()}] ✅ ارسال شد: {video['title'][:60]}...", flush=True)
        return True
    except Exception as e:
        print(f"[{datetime.now()}] ❌ خطا در ارسال: {e}", flush=True)
        try:
            bot.send_message(
                TELEGRAM_CHANNEL,
                caption,
                parse_mode="HTML",
                disable_web_page_preview=False
            )
            print(f"[{datetime.now()}] ✅ به صورت متن ارسال شد.", flush=True)
            return True
        except Exception as e2:
            print(f"[{datetime.now()}] ❌ خطای کامل: {e2}", flush=True)
            return False


def bot_loop():
    global bot_thread_alive, last_check_time

    while True:
        try:
            bot_thread_alive = True
            print("=" * 60, flush=True)
            print(f"[{datetime.now()}] 🚀 حلقه ربات شروع شد", flush=True)
            print(f"کانال مقصد: {TELEGRAM_CHANNEL}", flush=True)
            print("=" * 60, flush=True)

            print("در حال تست اتصال به تلگرام...", flush=True)
            try:
                me = bot.get_me()
                print(f"✅ ربات متصل شد: @{me.username}", flush=True)
            except Exception as e:
                print(f"❌ خطا در اتصال به تلگرام: {e}", flush=True)
                time.sleep(30)
                continue

            seen = load_seen()
            print(f"تعداد ویدیوهای ذخیره‌شده: {len(seen)}", flush=True)

            if len(seen) == 0:
                print("⚠️ لیست seen خالی است. ویدیوهای فعلی را فقط علامت می‌زنم...", flush=True)
                current_ids = get_current_video_ids()
                seen.update(current_ids)
                save_seen(seen)
                print(f"✅ {len(current_ids)} ویدیوی فعلی ذخیره شد.", flush=True)
            else:
                print("در حال چک اولیه برای ویدیوهای جدید...", flush=True)
                new_videos = check_new_videos(seen)
                if new_videos:
                    print(f"در چک اولیه {len(new_videos)} ویدیوی جدید پیدا شد.", flush=True)
                    for video in reversed(new_videos):
                        if send_to_telegram(video):
                            seen.add(video["id"])
                            save_seen(seen)
                        time.sleep(3)
                else:
                    print("ویدیوی جدیدی برای ارسال وجود ندارد.", flush=True)

            print("ورود به حلقه اصلی چک کردن...", flush=True)
            while True:
                time.sleep(CHECK_INTERVAL)
                last_check_time = str(datetime.now())
                print(f"\n[{datetime.now()}] در حال چک کردن ویدیوهای جدید...", flush=True)
                new_videos = check_new_videos(seen)
                if new_videos:
                    print(f"🎯 {len(new_videos)} ویدیوی جدید پیدا شد!", flush=True)
                    for video in reversed(new_videos):
                        if send_to_telegram(video):
                            seen.add(video["id"])
                            save_seen(seen)
                        time.sleep(3)
                else:
                    print("ویدیوی جدیدی نیست.", flush=True)

        except Exception as e:
            bot_thread_alive = False
            print(f"\n[{datetime.now()}] ❌❌ حلقه ربات کرش کرد:", flush=True)
            print(traceback.format_exc(), flush=True)
            print("⏳ ۱۰ ثانیه صبر می‌کنم و دوباره راه‌اندازی می‌کنم...", flush=True)
            time.sleep(10)


def main():
    print("شروع main()...", flush=True)
    t = threading.Thread(target=bot_loop, daemon=True)
    t.start()
    print("ترد ربات شروع شد. حالا Flask را اجرا می‌کنم...", flush=True)
    run_flask()


if __name__ == "__main__":
    main()
