"""Put the corrections in data/place-fixes.json into every atlas: descriptions, types and what became of a place.
Names too: those in pipeline/naming.py, and a capital first letter. A place keeps its id, so that links to it still work.

Each entry has the title of the article and what to change:

    text      a description that says more than the one of Wikidata, such as "Building in Paris". Most are the short
              description of the English Wikipedia article, others its first sentence
    category  "natural" for islands, lakes and mountains that Wikidata only calls a World Heritage Site
    themes    the buttons it belongs to: historic, attraction, nature
    status    "gone" for a place that is not there any more, and ruinedYear since when

pipeline/export_atlas.py uses the same file, so an export from Wikidata has them right from the start. Running this
again changes nothing. To undo it, take the former data out of Git.

    python scripts/apply_place_fixes.py [--dry-run]
"""

from __future__ import annotations

import argparse
import collections
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pipeline.config import PLACE_FIXES
from pipeline.export_atlas import NATURE_YEAR, NATURE_YEAR_TEXT, article_of, era_for_atlas
from pipeline.naming import other_names, place_name, place_text, summary, tidy_condition

DATA_DIR = Path(__file__).resolve().parent.parent / "data"


def fixed(place: dict, atlas: str, region: str) -> dict:
    """The place with its corrections. region is the name of its country, state or province"""
    name = place_name(place["name"], place.get("wikipediaUrl") or "")
    if name != place["name"]:
        old, aliases = place["name"], other_names(name, place.get("wikipediaUrl") or "")
        place = {**place, "name": name}
        if "summary" in place:
            place["summary"] = name + place["summary"].removeprefix(old)
        if aliases and name.lower() != old.lower():
            place["aliases"] = aliases
    fix = PLACE_FIXES.get(article_of(place.get("wikipediaUrl")))
    if not fix:
        return place
    new = {**place, **{key: fix[key] for key in ("category", "themes", "status", "ruinedYear") if key in fix}}
    if "text" in fix:
        text = place_text(fix["text"], region, atlas)
        new["condition"] = tidy_condition(fix["text"]) if "summary" in place else text
        if "summary" in place:
            new["summary"] = summary(place["name"], text)
    if fix.get("category") == "natural":
        new["built"], new["yearDisplay"] = NATURE_YEAR, NATURE_YEAR_TEXT
        new["era"] = era_for_atlas(atlas, NATURE_YEAR)
    return new


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    changes, found, names = collections.Counter(), set(), {}

    def fix(place: dict, atlas: str, region: str) -> dict:
        new = fixed(place, atlas, region)
        if article_of(place.get("wikipediaUrl")) in PLACE_FIXES:
            found.add(article_of(place["wikipediaUrl"]))
        changes.update(key for key in new if new[key] != place.get(key))
        return new

    for path in sorted([*DATA_DIR.glob("*/regions/*.json"), *DATA_DIR.glob("uk/counties/*.json"), *DATA_DIR.glob("us/states/*.json")]):
        text = path.read_text(encoding="utf-8")
        doc, atlas = json.loads(text), path.relative_to(DATA_DIR).parts[0]
        names[atlas, doc["slug"]] = doc["name"]
        places = [fix(place, atlas, doc["name"]) for place in doc["landmarks"]]
        if places != doc["landmarks"] and not args.dry_run:
            end = "\n" if text.endswith("\n") else ""
            path.write_text(json.dumps({**doc, "landmarks": places}, ensure_ascii=False, indent=2) + end, encoding="utf-8", newline="\n")

    for path in sorted(DATA_DIR.glob("*/extras.json")):  # one place on each line
        text = path.read_text(encoding="utf-8")
        fields, atlas = json.loads(text)["fields"], path.relative_to(DATA_DIR).parts[0]
        lines = text.split("\n")
        for number, line in enumerate(lines):
            if not line.startswith("[") or "/wiki/" not in line:
                continue
            place = dict(zip(fields, json.loads(line.removesuffix(","))))
            new = fix(place, atlas, names[atlas, place["regionSlug"]])
            if new != place:
                row = json.dumps([new[field] for field in fields], ensure_ascii=False, separators=(",", ":"))
                lines[number] = row + ("," if line.endswith(",") else "")
        if "\n".join(lines) != text and not args.dry_run:
            path.write_text("\n".join(lines), encoding="utf-8", newline="\n")

    print(f"{len(found):,} of {len(PLACE_FIXES):,} places found.", "Would change:" if args.dry_run else "Changed:", dict(changes))


if __name__ == "__main__":
    main()
