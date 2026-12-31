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
from .config import SAME_PLACES
from .facts import lines as fact_lines, load_facts
from .naming import _TAKES_THE, FULL_REGION_NAMES

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
PAGES_FILE = DATA_DIR / "place-pages.json"
TEMPLATE = ROOT / "templates" / "place.html"
LIST_TEMPLATE = ROOT / "templates" / "places.html"  # of a country, and of all countries
SITE = "https://pictureatlas.org"  # the address that search engines and link previews get
PHOTO_WIDTHS = (960, 330)  # sizes that Wikimedia has ready
COLLECTIONS_FILE = ROOT / "static" / "collections.json"
REGIONS_FILE = ROOT / "static" / "regions.json"
MIN_REGION_PLACES = 3  # skip empty or 1-2 landmark provinces so search engines never see thin pages
REGION_UNITS = {
    "australia": "By state & territory",
    "brazil": "By state",
    "canada": "By province & territory",
    "china": "By province",
    "france": "By region",
    "germany": "By state",
    "india": "By state & territory",
    "indonesia": "By province",
    "iran": "By province",
    "italy": "By region",
    "japan": "By region",
    "mexico": "By state",
    "russia": "By region",
    "spain": "By region",
    "turkey": "By province",
    "uk": "By county",
    "us": "By state",
}
NEAR = 6
SAME_TIME = 6  # built around the same time in the country, within so many years:
SAME_TIME_YEARS = 60
COUNTRY_CARDS = 24  # with a photo on the page of a country. The others are names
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
        names[doc["slug"]] = FULL_REGION_NAMES.get(doc["name"], doc["name"])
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


def in_country(country: str) -> str:
    """The name after "in": in the United States, in Egypt"""
    return f"the {country}" if _TAKES_THE.match(country) else country


def photo_project(short: str) -> str:
    """Where the file is: "commons", or "en" for one that only the English Wikipedia has. Many modern buildings and statues are there"""
    return "en" if short.startswith("en/") or re.match(r"https://(?:upload|thumb)\.wikimedia\.org/wikipedia/en/", short) else "commons"


def photo_file(short: str) -> str | None:
    """The file name on Wikimedia Commons or in the English Wikipedia, or None for a picture that is elsewhere"""
    short = short.removeprefix("en/")
    if short.startswith("https://"):
        found = re.match(r"https://(?:upload|thumb)\.wikimedia\.org/wikipedia/(?:commons|en)/(?:thumb/)?[0-9a-f]/[0-9a-f]{2}/([^/?#]+)", short)
        return urllib.parse.unquote(found[1]).replace("_", " ") if found else None
    if short.count("/") != 1:
        return None
    return urllib.parse.unquote(short.split("/")[1]).replace("_", " ")


def photo_url(page: dict, width: int) -> str | None:
    """The photo at about this width, at the address that Wikimedia itself gives. Only photos whose license is known are shown"""
    stored = page.get("photo") or ""
    if not photo_file(stored) or not page.get("license"):
        return None
    project = photo_project(stored)
    if stored.startswith("https://"):
        small = stored.split("?")[0]  # some have a name of their own, such as those of very long file names
        short = re.search(rf"/{project}/(?:thumb/)?[0-9a-f]/([0-9a-f]{{2}}/[^/]+)", small)[1]
    else:
        short = stored.removeprefix("en/")
        folder, name = short.split("/")
        small = f"https://thumb.wikimedia.org/wikipedia/{project}/thumb/{folder[0]}/{folder}/{name}/330px-{name}{'.png' if name.lower().endswith('.svg') else ''}"
    if "/thumb/" not in small or width <= 330 < page.get("width", 0):
        return small
    if page.get("width", 0) > width or short.lower().endswith(".svg"):
        return re.sub(r"/((?:lossy-|lossless-)?(?:page1-)?)\d+px-(?=[^/]*$)", rf"/\g<1>{width}px-", small)
    if short.lower().endswith((".jpg", ".jpeg", ".png", ".gif", ".webp")):
        return f"https://upload.wikimedia.org/wikipedia/{project}/{short[0]}/{short}"  # it is not larger than this
    return small


def kilometers(a: dict, b: dict) -> float:
    lat1, lat2 = math.radians(a["lat"]), math.radians(b["lat"])
    part = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(math.radians(b["lng"] - a["lng"]) / 2) ** 2
    return 12742 * math.asin(math.sqrt(min(1, part)))


def how_far(distance: float) -> str:
    if distance < 0.025:
        return "same spot"
    if distance < 0.95:
        return f"{round(distance * 100) * 10} m away"
    return f"{distance:.1f} km away" if distance < 10 else f"{distance:,.0f} km away"


def map_link(place: dict, atlas: str = "world") -> str:
    """Into the map, with the card of the place open. The format is in static/links.js"""
    tile = ""
    if place.get("extra"):
        x = min(71, math.floor((place["lng"] + 180) / TILE_DEGREES))
        tile = f"&tile={x}_{min(35, math.floor((place['lat'] + 90) / TILE_DEGREES))}"
    return f"/#{atlas}/{place['regionSlug']}?at={place['lat']:.4f},{place['lng']:.4f},11&place={urllib.parse.quote(place['id'], safe='')}{tile}"


def count_words(n: int) -> str:
    if n >= 1_000_000_000:
        return f"{n / 1_000_000_000:.2f} billion"
    if n >= 1_000_000:
        return f"{n / 1_000_000:.0f} million" if n >= 10_000_000 else f"{n / 1_000_000:.1f} million"
    return f"{n:,}"


class PlacePages:
    """All that the pages need, read once"""

    def __init__(self):
        self.places = load_places()
        stored = json.loads(PAGES_FILE.read_text(encoding="utf-8")) if PAGES_FILE.exists() else {}
        self.pages = {title: page for title, page in stored.items() if title in self.places}
        self.by_slug = {page["slug"]: title for title, page in self.pages.items()}
        # Pages of places that were in the atlas twice send people on to the other one
        self.moved = {slugify(old): self.pages[kept]["slug"] for old, kept in SAME_PLACES.items() if old not in self.pages and kept in self.pages}
        self.template = TEMPLATE.read_text(encoding="utf-8")
        self.facts = load_facts()
        self.collections = json.loads(COLLECTIONS_FILE.read_text(encoding="utf-8")) if COLLECTIONS_FILE.exists() else []
        self.by_id = {place["id"]: title for title, place in self.places.items()}
        self.list_template = LIST_TEMPLATE.read_text(encoding="utf-8")
        self.countries = defaultdict(list)  # the best known first
        for title in sorted(self.pages, key=lambda title: (-self.places[title]["notability"], title)):
            self.countries[self.places[title]["regionSlug"]].append(title)
        index = json.loads((DATA_DIR / "world" / "regions_index.json").read_text(encoding="utf-8"))["regions"]
        self.continents = {region["slug"]: region["nation"] for region in index}
        self.cells = defaultdict(list)
        for title in self.pages:
            self.cells[self.cell(self.places[title])].append(title)
        self.ranks = {}
        by_country = defaultdict(list)
        for title, place in self.places.items():
            by_country[place["regionSlug"]].append((-place["notability"], place["built"], title))
        for ranked in by_country.values():
            self.ranks |= {title: number for number, (*_, title) in enumerate(sorted(ranked), 1)}
        self.regions: dict[tuple[str, str], dict] = {}
        self.regions_by_country: dict[str, list[tuple[str, str, str, int]]] = defaultdict(list)
        self.place_region: dict[str, tuple[str, str, str]] = {}
        self._load_regions()

    def _load_regions(self) -> None:
        if not REGIONS_FILE.exists():
            return
        meta_all = json.loads(REGIONS_FILE.read_text(encoding="utf-8"))
        for atlas, reg_map in sorted(meta_all.items()):
            country_slug = {"us": "united-states-of-america", "uk": "united-kingdom"}.get(atlas, atlas)
            idx_path = DATA_DIR / "uk" / "counties_index.json" if atlas == "uk" else DATA_DIR / atlas / "regions_index.json"
            if not idx_path.exists():
                continue
            idx_doc = json.loads(idx_path.read_text(encoding="utf-8"))
            groups = {r["slug"]: r.get("nation", "") for r in (idx_doc.get("counties") if atlas == "uk" else idx_doc.get("regions"))}
            reg_dir = DATA_DIR / "uk" / "counties" if atlas == "uk" else DATA_DIR / atlas / "regions"
            by_slug: dict[str, list[dict]] = defaultdict(list)
            seen: dict[str, set[str]] = defaultdict(set)
            for path in sorted(reg_dir.glob("*.json")):
                doc = json.loads(path.read_text(encoding="utf-8"))
                rslug = doc["slug"]
                for lm in doc.get("landmarks", []):
                    key = title_of(lm.get("wikipediaUrl")) or lm["id"]
                    if key not in seen[rslug]:
                        seen[rslug].add(key)
                        by_slug[rslug].append({**lm, "regionSlug": rslug, "extra": False})
            extras_path = DATA_DIR / atlas / "extras.json"
            if extras_path.exists():
                ex_doc = json.loads(extras_path.read_text(encoding="utf-8"))
                fields = ex_doc["fields"]
                for row in ex_doc["places"]:
                    lm = dict(zip(fields, row))
                    rslug = lm.get("regionSlug")
                    if not rslug:
                        continue
                    key = title_of(lm.get("wikipediaUrl")) or lm["id"]
                    if key not in seen[rslug]:
                        seen[rslug].add(key)
                        by_slug[rslug].append({**lm, "extra": True})
            for rslug, info in sorted(reg_map.items()):
                landmarks = sorted(by_slug.get(rslug, []), key=lambda x: (-x.get("notability", 0), x["name"]))
                if len(landmarks) < MIN_REGION_PLACES:
                    continue
                name = info["name"]
                self.regions[(atlas, rslug)] = {
                    "atlas": atlas,
                    "slug": rslug,
                    "country_slug": country_slug,
                    "name": name,
                    "group": groups.get(rslug, ""),
                    "meta": info,
                    "landmarks": landmarks,
                }
                self.regions_by_country[country_slug].append((atlas, rslug, name, len(landmarks)))
                for lm in landmarks:
                    if title := title_of(lm.get("wikipediaUrl")):
                        self.place_region.setdefault(title, (atlas, rslug, name))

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

    def same_time(self, title: str, but: set[str]) -> list[str]:
        """What was built in the country at around the same time, the nearest in years first"""
        place = self.places[title]

        def dated(one: dict) -> bool:
            return one["category"] != "natural" and one["status"] not in FUTURE_TEXTS and bool(re.search(r"\d", one["yearDisplay"] or ""))

        if not dated(place):
            return []
        others = [
            (abs(self.places[other]["built"] - place["built"]), -self.places[other]["notability"], other)
            for other in self.countries[place["regionSlug"]] if other != title and other not in but and dated(self.places[other])
        ]
        found = [other for gap, _, other in sorted(others)[:SAME_TIME] if gap <= SAME_TIME_YEARS]
        return found if len(found) >= 3 else []

    def card(self, title: str, note: str) -> str:
        page, place = self.pages[title], self.places[title]
        picture = photo_url(page, PHOTO_WIDTHS[1])
        image = f'<img src="{html.escape(picture)}" alt="" loading="lazy" />' if picture else ""
        return f'<li><a href="/place/{page["slug"]}">{image}<span><b>{html.escape(place["name"])}</b><small>{html.escape(note)}</small></span></a></li>'

    def addresses(self) -> list[str]:
        """Every page, for the list that search engines get"""
        return [
            "/",
            "/countries",
            "/collections",
            *(f"/collection/{one['slug']}" for one in self.collections),
            *(f"/country/{slug}" for slug in sorted(self.countries)),
            *(f"/region/{atlas}/{slug}" for atlas, slug in sorted(self.regions)),
            *(f"/place/{slug}" for slug in sorted(self.by_slug)),
        ]

    def sitemap(self) -> str:
        rows = "\n".join(f"<url><loc>{SITE}{address}</loc></url>" for address in self.addresses())
        return f'<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n{rows}\n</urlset>\n'

    @staticmethod
    def fill(template: str, values: dict) -> str:
        return re.sub(r"\{\{ (\w+) \}\}", lambda found: values[found[1]], template)

    def render_country(self, slug: str) -> str | None:
        titles = self.countries.get(slug)
        if not titles:
            return None
        e, country = html.escape, self.places[titles[0]]["country"]
        cards = "\n        ".join(self.card(title, self.places[title]["yearDisplay"]) for title in titles[:COUNTRY_CARDS])
        lists = f'<section>\n      <h2>The best known</h2>\n      <ul class="cards">\n        {cards}\n      </ul>\n    </section>'
        if subregions := self.regions_by_country.get(slug):
            heading = REGION_UNITS.get(subregions[0][0], "By region")
            reg_links = "\n        ".join(
                f'<li><a href="/region/{atlas}/{rslug}">{e(rname)}</a> <small>{count:,}</small></li>'
                for atlas, rslug, rname, count in sorted(subregions, key=lambda x: x[2].lower())
            )
            lists += f'\n    <section>\n      <h2>{e(heading)}</h2>\n      <ul class="names">\n        {reg_links}\n      </ul>\n    </section>'
        if rest := titles[COUNTRY_CARDS:]:
            names = "\n        ".join(
                f'<li><a href="/place/{self.pages[title]["slug"]}">{e(self.places[title]["name"])}</a></li>' for title in sorted(rest, key=lambda title: self.places[title]["name"].lower())
            )
            lists += f'\n    <section>\n      <h2>More landmarks</h2>\n      <ul class="names">\n        {names}\n      </ul>\n    </section>'
        first = [self.places[title]["name"] for title in titles[:3]]
        known = " and ".join(filter(None, [", ".join(first[:-1]), first[-1]]))
        where = in_country(country)
        total = sum(place["regionSlug"] == slug for place in self.places.values())
        image = next((url for title in titles if (url := photo_url(self.pages[title], PHOTO_WIDTHS[0]))), f"{SITE}/preview.jpg?v=3")
        return self.fill(self.list_template, {
            "title": e(f"Landmarks in {where}"),
            "description": e(
                f"The best-known landmarks in {where}, such as {known}, with photos. The map has {total:,} places there." if len(titles) > 3
                else f"{known} in {where}, with photos and on the map."
            ),
            "address": f"{SITE}/country/{slug}", "image": e(image), "map": f"/#world/{slug}", "before": "", "after": "", "lists": lists,
        })

    def render_region(self, atlas: str, slug: str) -> str | None:
        reg = self.regions.get((atlas, slug))
        if not reg:
            return None
        e = html.escape
        name, country_slug, group, meta, landmarks = reg["name"], reg["country_slug"], reg["group"], reg["meta"], reg["landmarks"]
        country_titles = self.countries.get(country_slug) or []
        country = self.places[country_titles[0]]["country"] if country_titles else FULL_REGION_NAMES.get(country_slug, country_slug.replace("-", " ").title())
        with_page, map_only = [], []
        for lm in landmarks:
            title = title_of(lm.get("wikipediaUrl"))
            if title and title in self.pages:
                with_page.append((title, lm))
            else:
                map_only.append(lm)
        sections = []
        if with_page:
            cards = "\n        ".join(self.card(title, lm.get("yearDisplay") or "") for title, lm in with_page[:COUNTRY_CARDS])
            sections.append(f'<section>\n      <h2>The best known</h2>\n      <ul class="cards">\n        {cards}\n      </ul>\n    </section>')
        rest_items = [
            (lm["name"], f'/place/{self.pages[title]["slug"]}') for title, lm in with_page[COUNTRY_CARDS:]
        ] + [
            (lm["name"], map_link(lm, atlas)) for lm in map_only
        ]
        if rest_items:
            heading = "More landmarks" if with_page else "Landmarks"
            names = "\n        ".join(
                f'<li><a href="{e(href)}">{e(place_name)}</a></li>'
                for place_name, href in sorted(rest_items, key=lambda x: x[0].lower())
            )
            sections.append(f'<section>\n      <h2>{heading}</h2>\n      <ul class="names">\n        {names}\n      </ul>\n    </section>')
        first = [lm["name"] for lm in landmarks[:3]]
        known = " and ".join(filter(None, [", ".join(first[:-1]), first[-1]]))
        total = len(landmarks)
        desc = (
            f"The best-known landmarks in {name}, {country}, such as {known}, with photos. The map has {total:,} places there."
            if total > 3
            else f"{known} in {name}, {country}, on the map."
        )
        image = next((url for title, _ in with_page if (url := photo_url(self.pages[title], PHOTO_WIDTHS[0]))), f"{SITE}/preview.jpg?v=3")
        fact_items = []
        if meta.get("capital"):
            fact_items.append(f"Capital: {meta['capital']}")
        if meta.get("people"):
            fact_items.append(f"{count_words(meta['people'][0])} people")
        if meta.get("area"):
            fact_items.append(f"{meta['area']:,} km²")
        fact_items.append(f"{total:,} landmarks")
        where_tail = f" · {e(group)}" if group and group != country else ""
        before = f'<p class="where"><a href="/country/{country_slug}">{e(country)}</a>{where_tail}</p>\n      '
        after = '\n      <p class="facts">' + "".join(f"<span>{e(item)}</span>" for item in fact_items) + "</p>"
        return self.fill(self.list_template, {
            "title": e(f"Landmarks in {name}, {country}"),
            "description": e(desc),
            "address": f"{SITE}/region/{atlas}/{slug}",
            "image": e(image),
            "map": f"/#{atlas}/{slug}",
            "before": before,
            "after": after,
            "lists": "\n    ".join(sections),
        })

    def render_collection(self, slug: str) -> str | None:
        one = next((one for one in self.collections if one["slug"] == slug), None)
        if not one:
            return None
        cards = []
        for id_, *number in one["places"]:
            title = self.by_id[id_]
            place = self.places[title]
            note = " · ".join([*number, place["country"]])
            if title in self.pages:
                cards.append(self.card(title, note))
            else:
                cards.append(f'<li><a href="{html.escape(map_link(place))}"><span><b>{html.escape(place["name"])}</b><small>{html.escape(note)}</small></span></a></li>')
        rows = "\n        ".join(cards)
        cover_image = photo_url(self.pages[self.by_id[one["coverId"]]], PHOTO_WIDTHS[0]) or f"{SITE}/preview.jpg?v=3"
        return self.fill(self.list_template, {
            "title": html.escape(one["name"]), "description": html.escape(one["text"]), "address": f"{SITE}/collection/{slug}",
            "image": html.escape(cover_image), "map": f"/#world?kind=c-{slug}",
            "before": "", "after": "",
            "lists": f'<section>\n      <ul class="cards">\n        {rows}\n      </ul>\n    </section>',
        })

    def render_collections(self) -> str:
        groups = defaultdict(list)
        for one in self.collections:
            photo = photo_url(self.pages[self.by_id[one["coverId"]]], PHOTO_WIDTHS[1])
            img = f'<img src="{html.escape(photo)}" alt="" loading="lazy" />' if photo else ""
            groups[one["group"]].append(
                f'<li><a href="/collection/{one["slug"]}">{img}<span><b>{html.escape(one["name"])}</b><small>{len(one["places"])} places</small></span></a></li>'
            )
        lists = "\n    ".join(f'<section>\n      <h2>{html.escape(name)}</h2>\n      <ul class="cards">\n        ' + "\n        ".join(cards) + "\n      </ul>\n    </section>" for name, cards in groups.items())
        return self.fill(self.list_template, {
            "title": "Collections of landmarks", "description": "The tallest, the highest, the oldest, and the most remarkable places in the world, with photos and on the map.",
            "address": f"{SITE}/collections", "image": f"{SITE}/preview.jpg?v=3", "map": "/", "before": "", "after": "", "lists": lists,
        })

    def render_countries(self) -> str:
        groups = defaultdict(list)
        for slug, titles in self.countries.items():
            groups[self.continents[slug]].append((self.places[titles[0]]["country"], slug, len(titles)))
        lists = "\n    ".join(
            f"<section>\n      <h2>{html.escape(name)}</h2>\n      <ul class=\"names\">\n        "
            + "\n        ".join(f'<li><a href="/country/{slug}">{html.escape(country)}</a> <small>{number:,}</small></li>' for country, slug, number in sorted(countries))
            + "\n      </ul>\n    </section>"
            for name, countries in sorted(groups.items())
        )
        return self.fill(self.list_template, {
            "title": "Landmarks by country", "description": f"The best-known landmarks of {len(self.countries)} countries and territories, with photos.",
            "address": f"{SITE}/countries", "image": f"{SITE}/preview.jpg?v=3", "map": "/", "before": "", "after": "", "lists": lists,
        })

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
            site = "en.wikipedia.org" if photo_project(page["photo"]) == "en" else "commons.wikimedia.org"
            where = f"https://{site}/wiki/File:{urllib.parse.quote(file.replace(' ', '_'))}"
            terms = f'<a href="{e(page["licenseUrl"])}" rel="license noopener">{e(page["license"])}</a>' if page.get("licenseUrl", "").startswith("http") else e(page["license"])
            credit = f'Photo: <a href="{e(where)}" rel="noopener">{e(re.sub(r"(?<=[(]) | (?=[),;])", "", page.get("author") or "Wikimedia Commons"))}</a>, {terms}'
        near = self.near(title)
        cards = [
            self.card(other, f"{self.places[other]['yearDisplay']} · {how_far(distance)}") for distance, other in near
        ]
        same = "\n        ".join(self.card(other, self.places[other]["yearDisplay"]) for other in self.same_time(title, {other for _, other in near}))
        data = {
            "@context": "https://schema.org", "@type": "Place", "name": name, "description": text, "url": f"{SITE}/place/{slug}", "sameAs": place["wikipediaUrl"],
            "geo": {"@type": "GeoCoordinates", "latitude": place["lat"], "longitude": place["lng"]}, "address": {"@type": "PostalAddress", "addressCountry": country},
            **({"image": large} if large else {}),
        }
        what = place["condition"].rstrip(".")
        sub = self.place_region.get(title)
        where_links = (
            f'<a href="/region/{sub[0]}/{sub[1]}">{e(sub[2])}</a> · <a href="/country/{place["regionSlug"]}">{e(country)}</a>'
            if sub
            else f'<a href="/country/{place["regionSlug"]}">{e(country)}</a>'
        )
        values = {
            "title": e(f"{name}, {country}" if country.lower() not in name.lower() else name),
            "name": e(name),
            "country": e(country),
            "where_links": where_links,
            "year": e(year or ""),
            "rank": f"{self.ranks[title]:,}",
            "what": e(what[:1].upper() + what[1:]),
            "description": e(re.sub(r"\s+", " ", text)[:300]),
            "text": e(text),
            "facts": f'<p class="measures">{e(" · ".join(facts))}</p>\n        ' if (facts := fact_lines(self.facts.get(title, {}))) else "",
            "wikipedia": e(place["wikipediaUrl"]),
            "address": f"{SITE}/place/{slug}",
            "image": e(large or f"{SITE}/preview.jpg?v=3"),
            "photo": f'<figure><img src="{e(large)}" alt="{e(name)}" /><figcaption>{credit}</figcaption></figure>' if large else "",
            "map": e(map_link(place)),
            "near": "\n        ".join(cards),
            "region": place["regionSlug"],
            "where": e(in_country(country)),
            "data": json.dumps(data, ensure_ascii=False).replace("<", "\\u003c"),
            "sametime": f'<section>\n      <h2>Built around the same time in {e(in_country(country))}</h2>\n      <ul class="cards">\n        {same}\n      </ul>\n    </section>' if same else "",
        }
        return self.fill(self.template, values)


@lru_cache(maxsize=1)
def place_pages() -> PlacePages:
    return PlacePages()
