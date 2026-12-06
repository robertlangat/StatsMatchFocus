"""For You feed sources.

Production news comes only from RSS/Atom feeds the operator lists in
``NEWS_FEEDS`` with a recorded ``permission`` (licence, partner agreement or
the publisher's stated terms). The app shows headline, source, time and a link
to the original article; full text is never copied.
"""

from __future__ import annotations

import hashlib
import logging
import xml.etree.ElementTree as ET
from datetime import datetime
from email.utils import parsedate_to_datetime
from typing import Callable

from ..domain.models import NewsItem, Sport
from ..domain.timeutil import parse_iso

log = logging.getLogger(__name__)

ATOM = "{http://www.w3.org/2005/Atom}"


def _fetch(url: str) -> bytes:
    import requests

    resp = requests.get(url, timeout=10, headers={"User-Agent": "StatsMatchFocus/1.0 (+news reader)"})
    resp.raise_for_status()
    return resp.content


def _parse_date(text: str | None) -> datetime | None:
    if not text:
        return None
    try:
        return parse_iso(text)
    except ValueError:
        pass
    try:
        return parsedate_to_datetime(text)
    except (TypeError, ValueError):
        return None


def parse_feed(raw: bytes, feed: dict) -> list[NewsItem]:
    root = ET.fromstring(raw)
    items: list[NewsItem] = []
    entries = root.findall("./channel/item") or root.findall(f"{ATOM}entry")
    for entry in entries:
        if entry.tag == "item":
            title, link = entry.findtext("title"), entry.findtext("link")
            published = _parse_date(entry.findtext("pubDate"))
            summary = entry.findtext("description")
        else:
            title = entry.findtext(f"{ATOM}title")
            link_el = entry.find(f"{ATOM}link")
            link = link_el.get("href") if link_el is not None else None
            published = _parse_date(entry.findtext(f"{ATOM}published") or entry.findtext(f"{ATOM}updated"))
            summary = entry.findtext(f"{ATOM}summary")
        if not title or not link or published is None:
            continue  # without a time and a link we cannot attribute it properly
        if summary and len(summary) > 200:
            summary = summary[:197].rsplit(" ", 1)[0] + "…"
        items.append(NewsItem(
            id="news-" + hashlib.sha1(link.encode()).hexdigest()[:16],
            title=title.strip(), summary=_strip_tags(summary), source_name=feed["name"], url=link.strip(),
            published_at=published,
            kind=feed.get("kind", "headline"), team_ids=tuple(feed.get("team_ids", ())),
            competition_ids=tuple(feed.get("competition_ids", ())),
            sport=Sport(feed["sport"]) if feed.get("sport") else None))
    return items


def _strip_tags(text: str | None) -> str | None:
    if not text:
        return None
    out, depth = [], 0
    for ch in text:
        if ch == "<":
            depth += 1
        elif ch == ">" and depth:
            depth -= 1
        elif not depth:
            out.append(ch)
    cleaned = " ".join("".join(out).split())
    return cleaned or None


class NewsService:
    def __init__(self, feeds: list[dict], fetch: Callable[[str], bytes] = _fetch):
        self.feeds = [f for f in feeds if f.get("permission")]
        skipped = len(feeds) - len(self.feeds)
        if skipped:
            log.warning("Ignoring %d news feed(s) without a recorded 'permission'", skipped)
        self._fetch = fetch

    def fetch_all(self) -> list[NewsItem]:
        items: list[NewsItem] = []
        for feed in self.feeds:
            try:
                items.extend(i for i in parse_feed(self._fetch(feed["url"]), feed)
                             if i.published_at.tzinfo is not None)
            except Exception as exc:  # one broken feed must not empty the page
                log.warning("news feed %s failed: %s", feed.get("name"), exc)
        return items
