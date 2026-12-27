"""Facts of places, such as "330 m high · designed by Stephen Sauvestre", for the card of a place and for its page.

data/facts.json has them by the title of the article. scripts/build_facts.py collects them from Wikidata. The map loads
them when a card opens, from one of 64 small files: see shard, and factsOf in static/app.js.
"""

from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path

FACTS_FILE = Path(__file__).resolve().parent.parent / "data" / "facts.json"
SHARDS = 64
MOST = 4  # facts on a card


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
        found.append(fact["style"][:1].upper() + fact["style"][1:])
    return found[:MOST]


def shard(title: str) -> int:
    """Which file a place is in. Keep in sync with factsOf in static/app.js"""
    total = 0
    units = title.encode("utf-16-le")
    for i in range(0, len(units), 2):
        total = (total * 31 + units[i] + 256 * units[i + 1]) % 65521
    return total % SHARDS


def shards() -> list[dict[str, list[str]]]:
    files = defaultdict(dict)
    for title, fact in load_facts().items():
        if words := lines(fact):
            files[shard(title)][title] = words
    return [files[at] for at in range(SHARDS)]
