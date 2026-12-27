"""The page of a landmark: /place/<slug>, with a photo, a few sentences and what is near.

An address after # never reaches a server, so every link into the map has the same preview. These pages give a shared link the
photo and name of its place. scripts/collect_place_pages.py chooses the places, scripts/build_place_pages.py writes the pages
for the hosted version, and app.py makes them when asked for.
"""

from __future__ import annotations

import html
import json
import math
import re
import unicodedata
import urllib.parse
from collections import defaultdict
from functools import lru_cache
from pathlib import Path

from .export_atlas import FUTURE_TEXTS

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
PAGES_FILE = DATA_DIR / "place-pages.json"
TEMPLATE = ROOT / "templates" / "place.html"
SITE = "https://pictureatlas.pages.dev"  # the address that search engines and link previews get
PHOTO_WIDTHS = (960, 330)  # sizes that Wikimedia has ready
NEAR = 6
TILE_DEGREES = 5  # of the lesser places: keep in sync with app.js

# Letters that are one of their own, and not a letter with a mark. Keep in sync with pageSlug in app.js
LETTERS = str.maketrans({
    "ß": "ss", "æ": "ae", "Æ": "ae", "œ": "oe", "Œ": "oe", "ø": "o", "Ø": "o", "đ": "d", "Đ": "d", "ð": "d", "Ð": "d",
    "þ": "th", "Þ": "th", "ł": "l", "Ł": "l", "ı": "i", "ə": "e", "Ə": "e", "ħ": "h", "Ħ": "h", "ŋ": "n",
})


def slugify(title: str) -> str:
    plain = unicodedata.normalize("NFKD", title.translate(LETTERS)).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", plain.replace("'", "")).strip("-")


def title_of(url: str | None) -> str | None:
    if not url or "/wiki/" not in url or "Special:Search" in url:
        return None
    return urllib.parse.unquote(url.split("/wiki/")[1]).replace("_", " ")


def load_photos() -> dict[str, str]:
    return json.loads((DATA_DIR / "photos.json").read_text(encoding="utf-8"))["photos"]


def load_places() -> dict[str, dict]:
    """The places of the world atlas, by article"""
    places, names = {}, {}
    for path in sorted((DATA_DIR / "world" / "regions").glob("*.json")):
        doc = json.loads(path.read_text(encoding="utf-8"))
        names[doc["slug"]] = doc["name"]
        for place in doc["landmarks"]:
            if title := title_of(place.get("wikipediaUrl")):
                places.setdefault(title, {**place, "regionSlug": doc["slug"], "extra": False})
    extras = json.loads((DATA_DIR / "world" / "extras.json").read_text(encoding="utf-8"))
    for row in extras["places"]:
        place = dict(zip(extras["fields"], row))
        if title := title_of(place.get("wikipediaUrl")):
            places.setdefault(title, {**place, "extra": True})
    for place in places.values():
        place["country"] = names[place["regionSlug"]]
    return places


def photo_file(short: str) -> str | None:
    """The file name on Wikimedia Commons, or None for a picture that is not there"""
    if short.startswith("https://"):
        found = re.match(r"https://(?:upload|thumb)\.wikimedia\.org/wikipedia/commons/(?:thumb/)?[0-9a-f]/[0-9a-f]{2}/([^/?#]+)", short)
        return urllib.parse.unquote(found[1]).replace("_", " ") if found else None
    if short.count("/") != 1:
        return None
    return urllib.parse.unquote(short.split("/")[1]).replace("_", " ")


def photo_url(page: dict, width: int) -> str | None:
    """The photo at about this width, at the address that Wikimedia itself gives. Only photos whose license is known are shown"""
    stored = page.get("photo") or ""
    if not photo_file(stored) or not page.get("license"):
        return None
    if stored.startswith("https://"):
        small = stored.split("?")[0]  # some have a name of their own, such as those of very long file names
        short = re.search(r"/commons/(?:thumb/)?[0-9a-f]/([0-9a-f]{2}/[^/]+)", small)[1]
    else:
        short = stored
        folder, name = stored.split("/")
        small = f"https://thumb.wikimedia.org/wikipedia/commons/thumb/{folder[0]}/{folder}/{name}/330px-{name}{'.png' if name.lower().endswith('.svg') else ''}"
    if "/thumb/" not in small or width <= 330 < page.get("width", 0):
        return small
    if page.get("width", 0) > width or short.lower().endswith(".svg"):
        return re.sub(r"/((?:lossy-|lossless-)?(?:page1-)?)\d+px-(?=[^/]*$)", rf"/\g<1>{width}px-", small)
    if short.lower().endswith((".jpg", ".jpeg", ".png", ".gif", ".webp")):
        return f"https://upload.wikimedia.org/wikipedia/commons/{short[0]}/{short}"  # it is not larger than this
    return small


def kilometers(a: dict, b: dict) -> float:
    lat1, lat2 = math.radians(a["lat"]), math.radians(b["lat"])
    part = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(math.radians(b["lng"] - a["lng"]) / 2) ** 2
    return 12742 * math.asin(math.sqrt(min(1, part)))


def map_link(place: dict) -> str:
    """Into the map, with the card of the place open. The format is in static/links.js"""
    tile = ""
    if place["extra"]:
        x = min(71, math.floor((place["lng"] + 180) / TILE_DEGREES))
        tile = f"&tile={x}_{min(35, math.floor((place['lat'] + 90) / TILE_DEGREES))}"
    return f"/#world/{place['regionSlug']}?at={place['lat']:.4f},{place['lng']:.4f},11&place={urllib.parse.quote(place['id'], safe='')}{tile}"


class PlacePages:
    """All that the pages need, read once"""

    def __init__(self):
        self.places = load_places()
        stored = json.loads(PAGES_FILE.read_text(encoding="utf-8")) if PAGES_FILE.exists() else {}
        self.pages = {title: page for title, page in stored.items() if title in self.places}
        self.by_slug = {page["slug"]: title for title, page in self.pages.items()}
        self.template = TEMPLATE.read_text(encoding="utf-8")
        self.cells = defaultdict(list)
        for title in self.pages:
            self.cells[self.cell(self.places[title])].append(title)
        self.ranks = {}
        by_country = defaultdict(list)
        for title, place in self.places.items():
            by_country[place["regionSlug"]].append((-place["notability"], place["built"], title))
        for ranked in by_country.values():
            self.ranks |= {title: number for number, (*_, title) in enumerate(sorted(ranked), 1)}

    @staticmethod
    def cell(place: dict) -> tuple[int, int]:
        return math.floor(place["lat"] / 2), math.floor(place["lng"] / 2)

    def near(self, title: str) -> list[tuple[float, str]]:
        place = self.places[title]
        row, column = self.cell(place)
        for reach in (1, 3, 8, 90):
            if reach == 90:
                around = [other for other in self.pages if other != title]
            else:
                around = [
                    other for r in range(row - reach, row + reach + 1) for c in range(column - reach, column + reach + 1)
                    for other in self.cells.get((r, (c + 90) % 180 - 90), []) if other != title
                ]
            if len(around) >= NEAR * 2 or reach == 90:
                return sorted((kilometers(place, self.places[other]), other) for other in around)[:NEAR]
        return []

    def short_list(self) -> dict:
        """What the map needs to know which places have a page: most follow from the rule, these are the others"""
        ruled = {title for title, place in self.places.items() if place["notability"] >= 50}
        for path in [*DATA_DIR.glob("*/regions/*.json"), *DATA_DIR.glob("uk/counties/*.json")]:  # some places are only in the atlas of their country
            ruled |= {title_of(place.get("wikipediaUrl")) for place in json.loads(path.read_text(encoding="utf-8"))["landmarks"] if place["notability"] >= 50}
        for path in DATA_DIR.glob("*/extras.json"):
            doc = json.loads(path.read_text(encoding="utf-8"))
            link, fame = doc["fields"].index("wikipediaUrl"), doc["fields"].index("notability")
            ruled |= {title_of(row[link]) for row in doc["places"] if row[fame] >= 50}
        ruled.discard(None)
        return {
            "also": sorted(self.pages[title]["slug"] for title in self.pages if title not in ruled),
            "without": sorted(slugify(title) for title in ruled if title not in self.pages),
            "other": {title: page["slug"] for title, page in self.pages.items() if page["slug"] != slugify(title)},
        }

    def render(self, slug: str) -> str | None:
        title = self.by_slug.get(slug)
        if not title:
            return None
        page, place = self.pages[title], self.places[title]
        name, country = place["name"], place["country"]
        year = FUTURE_TEXTS.get(place["status"]) if place["yearDisplay"] == FUTURE_TEXTS.get(place["status"]) else place["yearDisplay"]
        text = page.get("text") or f"{place['condition'].rstrip('.')}."
        large = photo_url(page, PHOTO_WIDTHS[0])
        file = photo_file(page.get("photo") or "")
        e = html.escape
        credit = ""
        if large:
            where = f"https://commons.wikimedia.org/wiki/File:{urllib.parse.quote(file.replace(' ', '_'))}"
            terms = f'<a href="{e(page["licenseUrl"])}" rel="license noopener">{e(page["license"])}</a>' if page.get("licenseUrl", "").startswith("http") else e(page["license"])
            credit = f'Photo: <a href="{e(where)}" rel="noopener">{e(page.get("author") or "Wikimedia Commons")}</a>, {terms}'
        cards = []
        for distance, other in self.near(title):
            its, there = self.pages[other], self.places[other]
            picture = photo_url(its, PHOTO_WIDTHS[1])
            far = f"{distance:.1f} km" if distance < 10 else f"{distance:,.0f} km"
            image = f'<img src="{e(picture)}" alt="" loading="lazy" />' if picture else ""
            cards.append(f'<li><a href="/place/{its["slug"]}">{image}<span><b>{e(there["name"])}</b><small>{e(there["yearDisplay"])} · {far} away</small></span></a></li>')
        what = place["condition"].rstrip(".")
        values = {
            "title": e(f"{name}, {country}" if country.lower() not in name.lower() else name),
            "name": e(name),
            "country": e(country),
            "year": e(year or ""),
            "rank": f"{self.ranks[title]:,}",
            "what": e(what[:1].upper() + what[1:]),
            "description": e(re.sub(r"\s+", " ", text)[:300]),
            "text": e(text),
            "wikipedia": e(place["wikipediaUrl"]),
            "address": f"{SITE}/place/{slug}",
            "image": e(large or f"{SITE}/preview.jpg?v=2"),
            "photo": f'<figure><img src="{e(large)}" alt="{e(name)}" /><figcaption>{credit}</figcaption></figure>' if large else "",
            "map": e(map_link(place)),
            "near": "\n        ".join(cards),
        }
        return re.sub(r"\{\{ (\w+) \}\}", lambda found: values[found[1]], self.template)


@lru_cache(maxsize=1)
def place_pages() -> PlacePages:
    return PlacePages()
