"""Make the collections, such as the tallest skyscrapers, for the Collections button: static/collections.json.

    python scripts/build_collections.py --raw facts.sqlite [--show slug]

Most are counted from data/facts.json, or are the best-known places of a kind. The kinds come from the file with the
answers of Wikidata that scripts/build_facts.py keeps. data/collections.json has the others, chosen by hand, and what is
to be left out of the counted ones or added. Numbers at the top of a list are what people see first: look at them with --show.
"""

from __future__ import annotations

import argparse
import json
import re
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pipeline.facts import distance, load_facts, number  # noqa: E402
from pipeline.place_pages import COLLECTIONS_FILE, PlacePages, photo_url  # noqa: E402

BY_HAND = Path(__file__).resolve().parent.parent / "data" / "collections.json"
HIGHEST, OLD, KINDS, MAKERS = "Highest, longest, deepest", "Old and remarkable", "Kinds of places", "Architects"

# slug, name, group, the fact, how it is written, words in the kind of place, how many, text
COUNTED = [
    ("tallest-skyscrapers", "Tallest skyscrapers", "height", "{} m", r"skyscraper", 50, "The tallest skyscrapers in the atlas that are finished."),
    ("tallest-towers", "Tallest towers", "height", "{} m", r"observation tower|television tower|TV tower|radio tower|communication|^tower$|lookout tower", 30, "The tallest towers for television, radio and the view."),
    ("longest-bridges", "Longest bridges", "length", "distance", r"bridge|viaduct", 40, "The longest bridges and viaducts in the atlas."),
    ("highest-mountains", "Highest mountains", "elevation", "{} m", r"mountain$|^summit|peak|eight-thousander", 50, "The highest mountains in the atlas."),
    ("highest-volcanoes", "Highest volcanoes", "elevation", "{} m", r"volcano", 40, "The highest volcanoes in the atlas."),
    ("tallest-waterfalls", "Tallest waterfalls", "height", "{} m", r"waterfall", 40, "The tallest waterfalls in the atlas."),
    ("deepest-lakes", "Deepest lakes", "depth", "{} m", r"\blake\b", 30, "The deepest lakes in the atlas."),
    ("tallest-dams", "Tallest dams", "height", "{} m", r"\bdam\b", 30, "The tallest dams in the atlas."),
    ("tallest-lighthouses", "Tallest lighthouses", "height", "{} m", r"lighthouse", 30, "The tallest lighthouses in the atlas."),
    ("tallest-churches", "Tallest churches", "height", "{} m", r"church|cathedral|basilica|minster", 40, "The tallest churches and cathedrals in the atlas."),
    ("tallest-statues", "Tallest statues", "height", "{} m", r"statue|daibutsu|Buddharupa", 30, "The tallest statues in the atlas."),
    ("biggest-stadiums", "Biggest stadiums", "seats", "{} seats", r"stadium|venue|cricket ground", 40, "The stadiums with the most seats."),
]
# slug, name, words in the kind of place, how many, text
BEST_KNOWN = [
    ("castles", "Castles", r"castle|château fort|Burg\b|fortress", 60, "The best-known castles and fortresses in the atlas."),
    ("palaces", "Palaces", r"palace|royal residence", 50, "The best-known palaces in the atlas."),
    ("ancient-cities", "Ancient cities", r"ancient city|city-state|^polis|Roman city|lost city|Maya site|former city", 60, "Cities of long ago, from Babylon to the Maya."),
    ("caves", "Caves", r"\bcave\b|grotto", 40, "The best-known caves in the atlas."),
    ("lighthouses", "Lighthouses", r"lighthouse", 40, "The best-known lighthouses in the atlas."),
    ("opera-houses", "Opera houses", r"opera house|opera hall", 40, "The best-known opera houses in the atlas."),
    ("libraries", "Great libraries", r"library", 40, "The best-known libraries in the atlas."),
    ("botanical-gardens", "Gardens", r"botanical garden|^garden$|Japanese garden|landscape garden|arboretum", 40, "The best-known gardens in the atlas."),
    ("theme-parks", "Theme parks", r"amusement park|theme park|water park", 40, "The best-known theme parks in the atlas."),
    ("islands", "Islands", r"\bisland\b|islands|archipelago|atoll", 50, "The best-known islands in the atlas."),
]
# slug, architect in Wikidata, text
ARCHITECTS = [
    ("antoni-gaudi", "Antoni Gaudí"), ("frank-lloyd-wright", "Frank Lloyd Wright"), ("zaha-hadid", "Zaha Hadid"), ("frank-gehry", "Frank Gehry"),
    ("le-corbusier", "Le Corbusier"), ("oscar-niemeyer", "Oscar Niemeyer"), ("norman-foster", "Norman Foster"), ("renzo-piano", "Renzo Piano"),
]
STONE_AGE = -2600  # when the first pyramids of Giza were built


def kept_trending(path: Path) -> list[dict]:
    """The Trending collections are made by scripts/build_trends.py, so they are kept as they are"""
    if not path.exists():
        return []
    return [one for one in json.loads(path.read_text(encoding="utf-8")) if one["slug"].startswith("trending-")]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--raw", type=Path, required=True)
    parser.add_argument("--show")
    options = parser.parse_args()
    db = sqlite3.connect(options.raw)
    labels = dict(db.execute("select qid, label from labels"))
    kinds = {title: [labels.get(kind, "") for kind, *_ in json.loads(claims).get("P31", [])] for title, claims in db.execute("select title, claims from facts")}
    facts, pages = load_facts(), PlacePages()
    places = {title: place for title, place in pages.places.items() if place["status"] in ("standing", "ruined")}
    hand = json.loads(BY_HAND.read_text(encoding="utf-8"))
    leave_out = {slug: set(titles) for slug, titles in hand["leaveOut"].items()}
    made = []

    def of_kind(words: str, slug: str) -> list[str]:
        return [title for title in places if title not in leave_out.get(slug, ()) and any(re.search(words, kind) for kind in kinds.get(title, []))]

    def add(slug: str, name: str, group: str, text: str, titles: list[str], numbers: list[str] | None = None, ranked: bool = False, cover: str | None = None) -> None:
        cover = hand["covers"].get(slug) or cover or next(title for title in titles if photo_url(pages.pages.get(title, {}), 330))
        if not photo_url(pages.pages[cover], 330):
            raise SystemExit(f"{slug}: the photo of {cover} has no license that is known")
        rows = [[pages.places[title]["id"], *([numbers[at]] if numbers else [])] for at, title in enumerate(titles)]
        made.append({"slug": slug, "name": name, "group": group, "text": text, "ranked": ranked, "cover": pages.pages[cover]["photo"], "coverId": pages.places[cover]["id"], "places": rows})
        if options.show in (slug, "all"):
            print(f"\n{name}: " + " | ".join(f"{title}{f' {numbers[at]}' if numbers else ''}" for at, title in enumerate(titles)))

    for slug, name, fact, form, words, most, text in COUNTED:
        titles = [title for title in {*of_kind(words, slug), *hand["also"].get(slug, [])} if fact in facts.get(title, {}) and places[title]["status"] == "standing"]
        titles = sorted(titles, key=lambda title: -facts[title][fact])[:most]
        add(slug, name, HIGHEST, text, titles, [distance(facts[title][fact]) if form == "distance" else form.format(number(facts[title][fact])) for title in titles], ranked=True)

    for one in hand["byHand"]:
        missing = [title for title in one["places"] if title not in pages.places]
        if missing:
            print(f"{one['slug']}: not in the atlas: {missing}")
        add(one["slug"], one["name"], OLD, one["text"], [title for title in one["places"] if title in pages.places])
    old = [title for title, place in places.items() if place["built"] <= STONE_AGE and place["category"] != "natural" and re.search(r"\d", place["yearDisplay"])]
    old = sorted((title for title in old if title not in leave_out.get("older-than-the-pyramids", ()) and places[title]["notability"] >= 45), key=lambda title: places[title]["built"])
    add("older-than-the-pyramids", "Older than the pyramids", OLD, "What people built before the pyramids of Giza, the oldest first.", old, [places[title]["yearDisplay"] for title in old])

    for slug, name, words, most, text in BEST_KNOWN:
        add(slug, name, KINDS, text, sorted(of_kind(words, slug), key=lambda title: -places[title]["notability"])[:most])
    for slug, architect in ARCHITECTS:
        titles = sorted((title for title in places if title not in leave_out.get(slug, ()) and architect in facts.get(title, {}).get("architects", [])), key=lambda title: -places[title]["notability"])
        add(slug, architect, MAKERS, f"Buildings by {architect}.", titles)

    made = kept_trending(COLLECTIONS_FILE) + made
    lines = ",\n".join(json.dumps(one, ensure_ascii=False, separators=(",", ":")) for one in made)
    COLLECTIONS_FILE.write_text(f"[\n{lines}\n]\n", encoding="utf-8", newline="\n")
    print(f"\n{len(made)} collections, {sum(len(one['places']) for one in made):,} places")


if __name__ == "__main__":
    main()
