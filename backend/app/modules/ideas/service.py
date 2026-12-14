import re
from urllib.parse import urlparse

import httpx

from .schemas import IdeaPlatform

YOUTUBE_OEMBED = "https://www.youtube.com/oembed?format=json&url={url}"


def detect_platform(url: str) -> IdeaPlatform:
    host = urlparse(url).netloc.lower()
    if "youtube.com" in host or "youtu.be" in host:
        return IdeaPlatform.YOUTUBE
    if "instagram.com" in host:
        return IdeaPlatform.INSTAGRAM
    if "tiktok.com" in host:
        return IdeaPlatform.TIKTOK
    return IdeaPlatform.GENERIC


async def fetch_youtube_metadata(url: str) -> dict:
    async with httpx.AsyncClient(timeout=15.0) as http:
        resp = await http.get(YOUTUBE_OEMBED.format(url=url))
    if resp.status_code != 200:
        return {}
    data = resp.json()
    return {
        "title": data.get("title"),
        "author": data.get("author_name"),
        "thumbnail_url": data.get("thumbnail_url"),
    }


async def fetch_og_metadata(url: str) -> dict:
    async with httpx.AsyncClient(timeout=15.0, follow_redirects=True) as http:
        resp = await http.get(url, headers={"User-Agent": "YoteiBot/0.1"})
    html = resp.text

    def og(prop: str) -> str | None:
        match = re.search(
            r"<meta[^>]+property=[\"']og:" + prop + r"[\"'][^>]+content=[\"']([^\"']+)",
            html,
        )
        return match.group(1) if match else None

    return {
        "title": og("title"),
        "description": og("description"),
        "thumbnail_url": og("image"),
    }


async def fetch_metadata(url: str, platform: IdeaPlatform) -> dict:
    if platform == IdeaPlatform.YOUTUBE:
        meta = await fetch_youtube_metadata(url)
        if meta.get("title"):
            return meta
    return await fetch_og_metadata(url)
