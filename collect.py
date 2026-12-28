"""Collect public data on Indian fitness creators from the YouTube Data API v3.

Why the official API and not scraping YouTube pages?
YouTube's terms and robots.txt don't allow bots on its pages or feeds,
and the API is free, stable and gives exact numbers.

Steps
1. search.list    -> find channels for a few fitness search terms (India region)
2. channels.list  -> subscribers, total views, video count, uploads playlist
3. playlistItems  -> the latest 15 uploads of each channel
4. videos.list    -> views, likes, comments, duration of those videos

Every API response is saved to data/raw/ first, so the analysis can be re-run
without spending quota again. Quota used per run: about 1,000 of the free 10,000 units/day.

Output: data/channels.csv and data/videos.csv
"""

import json
import os
import time
from pathlib import Path

import pandas as pd
import requests

API = "https://www.googleapis.com/youtube/v3/"
RAW_DIR = Path("data/raw")
SEARCH_TERMS = [
    "fitness workout india",
    "home workout hindi",
    "gym workout hindi",
    "yoga for beginners hindi",
    "diet plan weight loss india",
    "bodybuilding india",
    "fat loss diet hindi",
    "calisthenics india",
]
SEARCH_PAGES = 1          # 1 page = 50 channels = 100 quota units
VIDEOS_PER_CHANNEL = 15
MIN_SUBSCRIBERS = 10_000  # below this, too small for brand campaigns
MAX_RETRIES = 3


def load_api_key() -> str:
    """Read YOUTUBE_API_KEY from the environment or a local .env file."""
    if os.environ.get("YOUTUBE_API_KEY"):
        return os.environ["YOUTUBE_API_KEY"]
    env_file = Path(".env")
    if env_file.exists():
        for line in env_file.read_text().splitlines():
            if line.startswith("YOUTUBE_API_KEY="):
                return line.split("=", 1)[1].strip().strip('"')
    raise SystemExit("No API key. Put YOUTUBE_API_KEY=... in a .env file (see README).")


KEY = load_api_key()
session = requests.Session()


def call(endpoint: str, cache_name: str, **params) -> dict:
    """GET an API endpoint, with a file cache and retries on temporary errors."""
    cache = RAW_DIR / f"{cache_name}.json"
    if cache.exists():
        return json.loads(cache.read_text())

    for attempt in range(1, MAX_RETRIES + 1):
        response = session.get(API + endpoint, params={**params, "key": KEY}, timeout=20)
        if response.status_code == 200:
            data = response.json()
            RAW_DIR.mkdir(parents=True, exist_ok=True)
            cache.write_text(json.dumps(data))
            time.sleep(0.1)
            return data
        if response.status_code == 403 and "quota" in response.text.lower():
            raise SystemExit("Daily API quota used up. Try again tomorrow (cached data is kept).")
        if response.status_code >= 500 and attempt < MAX_RETRIES:
            time.sleep(2 ** attempt)
            continue
        # 400/403/404: a real problem with the request, so stop and show it
        raise SystemExit(f"{endpoint} failed ({response.status_code}): {response.text[:300]}")


def chunks(items: list, size: int = 50):
    """The API accepts at most 50 ids per call."""
    for i in range(0, len(items), size):
        yield items[i : i + size]


def find_channels() -> dict[str, str]:
    """Search terms -> {channel_id: search term that found it}."""
    found = {}
    for term in SEARCH_TERMS:
        page_token = None
        for page in range(SEARCH_PAGES):
            data = call(
                "search", f"search_{term.replace(' ', '_')}_{page}",
                part="snippet", q=term, type="channel", regionCode="IN",
                maxResults=50, **({"pageToken": page_token} if page_token else {}),
            )
            for item in data.get("items", []):
                found.setdefault(item["snippet"]["channelId"], term)
            page_token = data.get("nextPageToken")
            if not page_token:
                break
    print(f"Search found {len(found)} unique channels")
    return found


def get_channels(found: dict[str, str]) -> pd.DataFrame:
    rows = []
    for n, batch in enumerate(chunks(list(found))):
        data = call("channels", f"channels_{n}", part="snippet,statistics,contentDetails",
                    id=",".join(batch))
        for ch in data.get("items", []):
            stats = ch["statistics"]
            rows.append({
                "channel_id": ch["id"],
                "name": ch["snippet"]["title"],
                "country": ch["snippet"].get("country", ""),
                "found_by": found[ch["id"]],
                # creators can hide their subscriber count
                "subscribers": None if stats.get("hiddenSubscriberCount") else int(stats.get("subscriberCount", 0)),
                "total_views": int(stats.get("viewCount", 0)),
                "video_count": int(stats.get("videoCount", 0)),
                "uploads_playlist": ch["contentDetails"]["relatedPlaylists"]["uploads"],
                "url": f"https://www.youtube.com/channel/{ch['id']}",
            })
    df = pd.DataFrame(rows)
    keep = (df["subscribers"] >= MIN_SUBSCRIBERS) & (df["country"].isin(["IN", ""]))
    print(f"{keep.sum()} channels have {MIN_SUBSCRIBERS:,}+ subscribers and are India-based or unlisted")
    return df[keep].reset_index(drop=True)


def get_videos(channels: pd.DataFrame) -> pd.DataFrame:
    video_ids, owner = [], {}
    for ch in channels.itertuples():
        data = call("playlistItems", f"uploads_{ch.channel_id}", part="contentDetails",
                    playlistId=ch.uploads_playlist, maxResults=VIDEOS_PER_CHANNEL)
        for item in data.get("items", []):
            vid = item["contentDetails"]["videoId"]
            video_ids.append(vid)
            owner[vid] = ch.channel_id

    rows = []
    for n, batch in enumerate(chunks(video_ids)):
        data = call("videos", f"videos_{n}", part="snippet,statistics,contentDetails",
                    id=",".join(batch))
        for v in data.get("items", []):
            # upcoming premieres / live streams have no duration or final stats yet
            if v["snippet"].get("liveBroadcastContent", "none") != "none" or "duration" not in v["contentDetails"]:
                continue
            stats = v["statistics"]
            rows.append({
                "video_id": v["id"],
                "channel_id": owner[v["id"]],
                "title": v["snippet"]["title"],
                "published_at": v["snippet"]["publishedAt"],
                "duration": v["contentDetails"]["duration"],   # ISO 8601, e.g. PT12M5S
                "views": int(stats.get("viewCount", 0)),
                # None = creator hid likes / turned comments off
                "likes": int(stats["likeCount"]) if "likeCount" in stats else None,
                "comments": int(stats["commentCount"]) if "commentCount" in stats else None,
            })
    print(f"Collected {len(rows)} recent videos")
    return pd.DataFrame(rows)


def main() -> None:
    channels = get_channels(find_channels())
    videos = get_videos(channels)
    channels.drop(columns="uploads_playlist").to_csv("data/channels.csv", index=False)
    videos.to_csv("data/videos.csv", index=False)
    print("Saved data/channels.csv and data/videos.csv")


if __name__ == "__main__":
    main()
