"""Checks on the video links tutors give, so a wrong one is noticed before students see it."""

import asyncio
from urllib.parse import parse_qs, urlsplit

import httpx2

PLACEHOLDER_HOSTS = ("example.com", "example.org", "example.net")
# Only these fixed addresses are ever requested; the tutor's link is just a parameter.
OEMBED = {
    "youtube.com": "https://www.youtube.com/oembed",
    "youtu.be": "https://www.youtube.com/oembed",
    "vimeo.com": "https://vimeo.com/api/oembed.json",
}


def _site(url: str) -> str:
    host = (urlsplit(url).hostname or "").lower()
    return next((s for s in (*OEMBED, *PLACEHOLDER_HOSTS) if host == s or host.endswith(f".{s}")), host)


def video_key(url: str) -> str:
    """The same for every way of writing a link to one YouTube video."""
    parts = urlsplit(url)
    site = _site(url)
    if site == "youtu.be":
        return f"youtube:{parts.path.strip('/')}"
    if site == "youtube.com":
        if video := parse_qs(parts.query).get("v"):
            return f"youtube:{video[0]}"
        kind, _, rest = parts.path.strip("/").partition("/")
        if kind in ("embed", "shorts", "live"):
            return f"youtube:{rest}"
    return url


def refuse_placeholder(url: str) -> None:
    if _site(url) in PLACEHOLDER_HOSTS:
        raise ValueError(f"{url} is an example link. Ask the tutor for the real one.")


async def look_up(urls: list[str]) -> list[dict]:
    async with httpx2.AsyncClient(timeout=6) as client:
        return await asyncio.gather(*(_look_up(client, url) for url in urls))


async def _look_up(client: httpx2.AsyncClient, url: str) -> dict:
    try:
        site = _site(url)
    except ValueError:
        return {"url": url, "status": "not_found", "note": "This isn't a link. Ask the tutor for the right one."}
    if site in PLACEHOLDER_HOSTS:
        return {"url": url, "status": "not_found", "note": "This is an example link. Ask the tutor for the real one."}
    if site not in OEMBED:
        return {"url": url, "status": "not_checked", "note": "Only YouTube and Vimeo can be checked. Ask the tutor what it shows."}
    try:
        resp = await client.get(OEMBED[site], params={"url": url, "format": "json"})
        if resp.status_code == 200:
            data = resp.json()
            return {"url": url, "status": "found", "title": data.get("title"), "channel": data.get("author_name")}
    except (httpx2.HTTPError, ValueError):
        return {"url": url, "status": "not_checked", "note": "The video site didn't answer. Continue, and tell the tutor."}
    if resp.status_code in (401, 403):
        return {"url": url, "status": "restricted", "note": "The video is private or can't be embedded, so students may not be able to play it."}
    if resp.status_code in (400, 404):
        return {"url": url, "status": "not_found", "note": "No such video. Ask the tutor for the right link."}
    return {"url": url, "status": "not_checked", "note": "The video site didn't answer. Continue, and tell the tutor."}
