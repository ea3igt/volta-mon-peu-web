"""Public Enric Adventures chapter index; no account or API key required."""

from __future__ import annotations

import json
import re
import time
import unicodedata
import urllib.request
import xml.etree.ElementTree as ET

CHANNEL_ID = "UCDawX1bxeC4-hZiGnkqevbw"
CHANNEL_URL = "https://www.youtube.com/@EnricAdventures"
FEED_URL = f"https://www.youtube.com/feeds/videos.xml?channel_id={CHANNEL_ID}"
MAX_RESPONSE_BYTES = 8 * 1024 * 1024
MAX_PAGES = 20
MAX_SECONDS = 90


def chapter_days(title: str) -> list[int]:
    normalized = "".join(c for c in unicodedata.normalize("NFKD", title.lower()) if not unicodedata.combining(c))
    if not re.search(r"\bvolta al mon a peu\b", normalized):
        return []
    matches = list(re.finditer(r"\b(?:dia|dies)\s+(\d{1,4}(?:\s*(?:fins al|al|a|i|,|/|&|[-–—])\s*\d{1,4})*)\b", normalized))
    if len(matches) != 1:
        return []
    parts = re.split(r"\s*(fins al|al|a|i|,|/|&|[-–—])\s*", matches[0].group(1))
    days = [int(parts[0])]
    for separator, number in zip(parts[1::2], parts[2::2]):
        value = int(number)
        if separator in ("fins al", "al", "a", "-", "–", "—"):
            if not days[-1] < value <= days[-1] + 31:
                return []
            days.extend(range(days[-1] + 1, value + 1))
        else:
            days.append(value)
    return sorted(set(days)) if all(1 <= day <= 5000 for day in days) else []


def walk(value):
    if isinstance(value, dict):
        yield value
        for item in value.values():
            yield from walk(item)
    elif isinstance(value, list):
        for item in value:
            yield from walk(item)


def page_videos(content) -> list[dict]:
    videos = {}
    for node in walk(content):
        old = node.get("videoRenderer", {})
        model = node.get("lockupViewModel", {})
        video_id = old.get("videoId") or model.get("contentId")
        title_data = old.get("title", {})
        title = title_data.get("simpleText") or "".join(r.get("text", "") for r in title_data.get("runs", []))
        if not title:
            title = model.get("metadata", {}).get("lockupMetadataViewModel", {}).get("title", {}).get("content", "")
        if video_id and re.fullmatch(r"[A-Za-z0-9_-]{11}", video_id) and title:
            videos[video_id] = {"id": video_id, "title": title.strip(), "days": chapter_days(title)}
    return list(videos.values())


def continuation_token(content) -> str | None:
    for node in walk(content):
        renderer = node.get("continuationItemRenderer", {})
        endpoint = renderer.get("continuationEndpoint", {})
        token = endpoint.get("continuationCommand", {}).get("token")
        if token:
            return token
    return None


def selected_content(data):
    tabs = data.get("contents", {}).get("twoColumnBrowseResultsRenderer", {}).get("tabs", [])
    for tab in tabs:
        renderer = tab.get("tabRenderer", {})
        if renderer.get("selected"):
            return renderer.get("content", {})
    raise ValueError("YouTube no retorna la pestanya de vídeos")


def continuation_content(data):
    for action in data.get("onResponseReceivedActions", []) + data.get("onResponseReceivedEndpoints", []):
        append = action.get("appendContinuationItemsAction")
        if append:
            return append.get("continuationItems", [])
    raise ValueError("Resposta de continuació de YouTube no reconeguda")


def read_public(url: str, body: dict | None = None) -> str:
    headers = {"User-Agent": "Mozilla/5.0", "Accept-Language": "ca,en"}
    if body is not None:
        headers["Content-Type"] = "application/json"
    request = urllib.request.Request(url, data=json.dumps(body).encode() if body is not None else None, headers=headers)
    with urllib.request.urlopen(request, timeout=12) as response:
        payload = response.read(MAX_RESPONSE_BYTES + 1)
    if len(payload) > MAX_RESPONSE_BYTES:
        raise ValueError("Resposta de YouTube massa gran")
    return payload.decode("utf-8")


def feed_videos(xml: str) -> list[dict]:
    ns = {"a": "http://www.w3.org/2005/Atom", "yt": "http://www.youtube.com/xml/schemas/2015"}
    root = ET.fromstring(xml)
    # YouTube's Atom feed header can omit UC, while its entries use the full ID.
    if root.findtext("yt:channelId", namespaces=ns) not in (CHANNEL_ID, CHANNEL_ID[2:]):
        raise ValueError("El feed no correspon al canal verificat")
    videos = []
    for entry in root.findall("a:entry", ns):
        video_id = entry.findtext("yt:videoId", namespaces=ns) or ""
        title = entry.findtext("a:title", namespaces=ns) or ""
        if entry.findtext("yt:channelId", namespaces=ns) == CHANNEL_ID and re.fullmatch(r"[A-Za-z0-9_-]{11}", video_id) and title.strip():
            videos.append({"id": video_id, "title": title.strip(), "days": chapter_days(title)})
    return videos


def update_catalog(previous: dict | None = None, *, include_feed: bool = False) -> dict:
    # A failed refresh must never erase a verified historical chapter index.
    previous = previous if previous and previous.get("channel_id") == CHANNEL_ID else {}
    cached = {v["id"]: v for v in previous.get("videos", [])}
    discovered = {}
    complete = previous.get("complete", False)
    started = time.monotonic()
    try:
        html = read_public(CHANNEL_URL + "/videos")
        match = re.search(r"(?:var\s+)?ytInitialData\s*=\s*", html)
        if not match:
            raise ValueError("YouTube no retorna el catàleg públic")
        data, _ = json.JSONDecoder().raw_decode(html[match.end():])
        if data.get("metadata", {}).get("channelMetadataRenderer", {}).get("externalId") != CHANNEL_ID:
            raise ValueError("El canal no coincideix amb Enric Adventures")
        version_match = re.search(r'"INNERTUBE_CLIENT_VERSION"\s*:\s*"([^"\n]+)"', html)
        version = version_match[1] if version_match else None
        content = selected_content(data)
        seen_tokens = set()
        for page in range(MAX_PAGES):
            videos = page_videos(content)
            if not videos:
                raise ValueError("Catàleg de YouTube buit o format desconegut")
            discovered.update((v["id"], v) for v in videos)
            token = continuation_token(content)
            if not token or any(1 in v["days"] for v in videos):
                complete = True
                break
            if complete and any(v["id"] in cached for v in videos):
                break
            if not version or token in seen_tokens or time.monotonic() - started > MAX_SECONDS:
                raise ValueError("Límit de consulta del catàleg de YouTube")
            seen_tokens.add(token)
            response = read_public("https://www.youtube.com/youtubei/v1/browse?prettyPrint=false", {
                "context": {"client": {"clientName": "WEB", "clientVersion": version, "hl": "ca", "gl": "ES"}},
                "continuation": token,
            })
            content = continuation_content(json.loads(response))
        else:
            raise ValueError("Límit de pàgines del catàleg de YouTube")
    except Exception as error:
        print(f"Avís de YouTube: {error}; es conserva el catàleg verificat disponible.")
    if include_feed:
        try:
            for video in feed_videos(read_public(FEED_URL)):
                # The videos page remains authoritative for titles it returned.
                discovered.setdefault(video["id"], video)
        except Exception as error:
            print(f"Avís del feed de YouTube: {error}; es conserva el catàleg verificat.")
    cached.update(discovered)
    # Only public IDs/titles are persisted, never page tokens or visitor data.
    return {
        "channel_id": CHANNEL_ID,
        "channel_url": CHANNEL_URL,
        "complete": complete,
        "videos": sorted(cached.values(), key=lambda v: v["id"]),
    }


def chapter_index(catalog: dict) -> dict[int, dict]:
    candidates = {}
    for video in catalog.get("videos", []):
        # Re-read the title instead of trusting arbitrary stored day numbers.
        if not re.fullmatch(r"[A-Za-z0-9_-]{11}", video.get("id", "")):
            continue
        for day in chapter_days(video.get("title", "")):
            candidates.setdefault(day, {})[video["id"]] = video
    return {day: next(iter(videos.values())) for day, videos in candidates.items() if len(videos) == 1}
