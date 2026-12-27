"""Take out places that are in the atlas twice, under two articles: data/same-places.json has the article that goes and the one that stays.

The name of the one that goes can still be searched for, and its page, /place/<slug>, sends people on to the other one.
pipeline/export_atlas.py leaves the same ones out. Running this again changes nothing. To undo it, take the former data out of Git.

    python scripts/apply_same_places.py [--dry-run]
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from apply_future_places import UkAtlas  # noqa: E402
from build_city_states import Atlas  # noqa: E402

from pipeline.config import SAME_PLACES  # noqa: E402
from pipeline.export_atlas import article_of  # noqa: E402
from pipeline.place_pages import DATA_DIR, PAGES_FILE  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    for slug in sorted(path.parent.name for path in DATA_DIR.glob("*/extras.json")):
        atlas = UkAtlas() if slug == "uk" else Atlas(slug)
        docs = [atlas.region(region["slug"]) for region in atlas.index["regions"]]
        rows = [place for doc in docs for place in doc["landmarks"]] + atlas.extras
        found = {article_of(place["wikipediaUrl"]): place for place in rows if place.get("wikipediaUrl")}
        out = set()
        for old, kept in SAME_PLACES.items():
            if old not in found:
                continue
            if kept not in found:
                print(f"{slug}: {old} stays, as {kept} is not there")
                continue
            name, place = found[old]["name"], found[kept]
            names = [part for part in (place.get("aliases") or "").split("; ") if part]
            if name not in names and name != place["name"]:
                place["aliases"] = "; ".join([*names, name])
            out.add(found[old]["id"])
            print(f"{slug}: {old} -> {kept}")
        for doc in docs:
            doc["landmarks"] = [place for place in doc["landmarks"] if place["id"] not in out]
        atlas.extras = [row for row in atlas.extras if row["id"] not in out]
        if out and not args.dry_run:
            atlas.write()
    pages = json.loads(PAGES_FILE.read_text(encoding="utf-8"))
    gone = [title for title in SAME_PLACES if title in pages]
    print(f"{len(gone)} pages send people on from now")
    if gone and not args.dry_run:
        rows = ",\n".join(f"{json.dumps(title, ensure_ascii=False)}: {json.dumps(page, ensure_ascii=False)}" for title, page in pages.items() if title not in SAME_PLACES)
        PAGES_FILE.write_text(f"{{\n{rows}\n}}\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
