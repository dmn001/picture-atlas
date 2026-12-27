"""Give the places in data/year-fixes.json the year they were finished or opened, in every atlas.

Wikidata has no founding year for these, so the export calls them "Historic". "from" tells where each year was found.
Most are in at least two of: the info box, the introduction, the history section and the categories of the English
Wikipedia article ("Bridges completed in 1932"), and other dates in Wikidata such as the opening. Some were chosen by
hand and are in the article. The rest have one clear source: a category, the info box, or a sentence such as "It was
built in 1719". It is the year a place opened or was finished, where that is known.
For a range, "year" is the last one, but the first if it took more than 100 years: a cathedral was in use long before.

An entry with "was" corrects a year that Wikidata does have, but which is wrong or the start of building, as 1887 for the
Eiffel Tower. It only applies while the atlas has that year.
"text" is what the atlas shows, which can be a range or a century, and "year" is where that is on the timeline.
pipeline/export_atlas.py uses the same file, so an export from Wikidata has them right from the start.

    python scripts/apply_year_fixes.py [--dry-run]
    python scripts/apply_year_fixes.py --undo     take the years away again
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pipeline.config import YEAR_FIXES
from pipeline.export_atlas import NO_YEAR, NO_YEAR_TEXT, article_of, era_for_atlas

DATA_DIR = Path(__file__).resolve().parent.parent / "data"


def fix(place: dict, atlas: str, undo: bool) -> bool:
    """Whether the place had to change. It does not if its year is another one than expected"""
    year = YEAR_FIXES.get(article_of(place.get("wikipediaUrl")))
    if not year or place["category"] == "natural":
        return False
    was = year.get("was", {"year": NO_YEAR, "text": NO_YEAR_TEXT})
    old, new = (year, was) if undo else (was, year)
    if (place["built"], place["yearDisplay"]) != (old["year"], old["text"]):
        return False
    place["built"], place["yearDisplay"] = new["year"], new["text"]
    place["era"] = era_for_atlas(atlas, place["built"])
    return True


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--undo", action="store_true")
    args = parser.parse_args()
    changed_total, found = 0, set()

    for path in sorted([*DATA_DIR.glob("*/regions/*.json"), *DATA_DIR.glob("uk/counties/*.json"), *DATA_DIR.glob("us/states/*.json")]):
        text = path.read_text(encoding="utf-8")
        doc, atlas = json.loads(text), path.relative_to(DATA_DIR).parts[0]
        changed = [place for place in doc["landmarks"] if fix(place, atlas, args.undo)]
        found |= {article_of(place["wikipediaUrl"]) for place in changed}
        changed_total += len(changed)
        if changed and not args.dry_run:
            end = "\n" if text.endswith("\n") else ""
            path.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + end, encoding="utf-8", newline="\n")

    for path in sorted(DATA_DIR.glob("*/extras.json")):  # one place on each line
        text = path.read_text(encoding="utf-8")
        fields, atlas = json.loads(text)["fields"], path.relative_to(DATA_DIR).parts[0]
        lines, changed = text.split("\n"), 0
        for number, line in enumerate(lines):
            if not line.startswith("[") or "/wiki/" not in line:
                continue
            place = dict(zip(fields, json.loads(line.removesuffix(","))))
            if fix(place, atlas, args.undo):
                changed += 1
                found.add(article_of(place["wikipediaUrl"]))
                row = json.dumps([place[field] for field in fields], ensure_ascii=False, separators=(",", ":"))
                lines[number] = row + ("," if line.endswith(",") else "")
        changed_total += changed
        if changed and not args.dry_run:
            path.write_text("\n".join(lines), encoding="utf-8", newline="\n")

    print(f"{len(found):,} of {len(YEAR_FIXES):,} places, {changed_total:,} entries {'would change' if args.dry_run else 'changed'}")


if __name__ == "__main__":
    main()
