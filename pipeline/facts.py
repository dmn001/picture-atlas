"""Facts of places, such as "330 m high · designed by Stephen Sauvestre", for the card of a place and for its page.

data/facts.json has them by the title of the article. scripts/build_facts.py collects them from Wikidata. The map loads
them when a card opens, from one of 256 small files: see shard, and factsOf in static/app.js.
"""

from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path

FACTS_FILE = Path(__file__).resolve().parent.parent / "data" / "facts.json"
INTROS_FILE = Path(__file__).resolve().parent.parent / "data" / "intros.json"
CREDITS_FILE = Path(__file__).resolve().parent.parent / "data" / "credits.json"
PHOTOS_FILE = Path(__file__).resolve().parent.parent / "data" / "photos.json"
PAGES_FILE = Path(__file__).resolve().parent.parent / "data" / "place-pages.json"
SHARDS = 256
MOST = 4  # facts on a card
MIN_STYLE_PLACES = 5
MIN_ARCHITECT_PLACES = 3

# Wikidata splits a handful of styles between "<Name>" and "<Name> architecture".
# Merge the colliding pairs into one canonical name while keeping standalone "... architecture" labels unambiguous.
STYLE_MERGES = {
    "Baroque architecture": "Baroque",
    "Renaissance architecture": "Renaissance",
    "Art Deco architecture": "Art Deco",
    "Rococo architecture": "Rococo",
    "Streamline Moderne architecture": "Streamline Moderne",
    "French Renaissance architecture": "French Renaissance",
    "Italian Renaissance architecture": "Italian Renaissance",
    "Hindu temple": "Hindu temple architecture",
}


def canonical_style(raw: str) -> str:
    styled = raw[:1].upper() + raw[1:]
    return STYLE_MERGES.get(styled, styled)


def load_facts() -> dict[str, dict]:
    return json.loads(FACTS_FILE.read_text(encoding="utf-8")) if FACTS_FILE.exists() else {}


def number(value: float) -> str:
    """1,234 and 8.5, but 330 for 330.0"""
    return f"{value:,.0f}" if value >= 100 or value == round(value) else f"{value:,.1f}".removesuffix(".0")


def distance(meters: float) -> str:
    return f"{number(meters / 1000)} km" if meters >= 2000 else f"{number(meters)} m"


def names(people: list[str]) -> str:
    return people[0] if len(people) == 1 else f"{', '.join(people[:-1])} and {people[-1]}"


def lines(fact: dict) -> list[str]:
    """The facts in words, the most telling first"""
    found = []
    if "elevation" in fact:
        found.append(f"{number(fact['elevation'])} m above sea level")
    if "height" in fact:
        found.append(f"{number(fact['height'])} m high")
    if "floors" in fact:
        found.append(f"{number(fact['floors'])} floors")
    if "length" in fact:
        found.append(f"{distance(fact['length'])} long")
    if "area" in fact:  # km²
        found.append(f"{number(fact['area'])} km²")
    if "depth" in fact:
        found.append(f"up to {number(fact['depth'])} m deep")
    if "seats" in fact:
        found.append(f"{number(fact['seats'])} seats")
    if "architects" in fact:
        found.append(f"designed by {names(fact['architects'])}")
    if "style" in fact:
        found.append(canonical_style(fact["style"]))
    return found[:MOST]


def shard(title: str) -> int:
    """Which file a place is in. Keep in sync with factsOf in static/app.js"""
    total = 0
    units = title.encode("utf-16-le")
    for i in range(0, len(units), 2):
        total = (total * 31 + units[i] + 256 * units[i + 1]) % 65521
    return total % SHARDS


def load_intros() -> dict[str, str]:
    intros: dict[str, str] = {}
    if INTROS_FILE.exists():
        intros = json.loads(INTROS_FILE.read_text(encoding="utf-8"))
    if PAGES_FILE.exists():
        pages = json.loads(PAGES_FILE.read_text(encoding="utf-8"))
        for title, page in pages.items():
            if not intros.get(title) and (text := page.get("text")):
                intros[title] = text
    return intros


def load_credits() -> dict[str, list[str]]:
    if not CREDITS_FILE.exists() or not PHOTOS_FILE.exists():
        return {}
    by_photo = json.loads(CREDITS_FILE.read_text(encoding="utf-8"))
    photos = json.loads(PHOTOS_FILE.read_text(encoding="utf-8")).get("photos", {})
    out: dict[str, list[str]] = {}
    for title, short in photos.items():
        if short and (credit := by_photo.get(short)) and (credit[0] or credit[1]):
            out[title] = credit
    return out


def shards() -> list[dict]:
    files = defaultdict(dict)
    for title, fact in load_facts().items():
        if words := lines(fact):
            bucket = files[shard(title)]
            bucket[title] = words
            if (architects := fact.get("architects")) and any(w.startswith("designed by ") for w in words):
                bucket.setdefault("_a", {})[title] = architects
    for title, text in load_intros().items():
        if text:
            files[shard(title)].setdefault("_t", {})[title] = text
    for title, credit in load_credits().items():
        files[shard(title)].setdefault("_c", {})[title] = credit
    return [files[at] for at in range(SHARDS)]


def fact_index() -> dict[str, list]:
    """Searchable index of architectural styles and architects -> Wikipedia article titles."""
    styles: dict[str, list[str]] = defaultdict(list)
    architects: dict[str, list[str]] = defaultdict(list)
    for title, fact in load_facts().items():
        if style := fact.get("style"):
            styles[canonical_style(style)].append(title)
        for architect in fact.get("architects", []):
            architects[architect].append(title)
    return {
        "styles": sorted(([name, sorted(titles)] for name, titles in styles.items() if len(titles) >= MIN_STYLE_PLACES), key=lambda x: (-len(x[1]), x[0])),
        "architects": sorted(([name, sorted(titles)] for name, titles in architects.items() if len(titles) >= MIN_ARCHITECT_PLACES), key=lambda x: (-len(x[1]), x[0])),
    }
