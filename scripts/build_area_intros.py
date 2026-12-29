"""Collect short Wikipedia introductions for every country (static/countries.json) and region
(static/regions.json) so country and region cards open without calling Wikipedia's API.

    python scripts/build_area_intros.py              collect what is missing
    python scripts/build_area_intros.py --refresh    refresh all ~838 intros
    python scripts/build_area_intros.py --dry-run    only say how much there is to do

Uses Wikipedia's MediaWiki extracts API in batches of 20 (same clean sentence shortening as
scripts/collect_place_pages.py and scripts/build_intros.py). Texts are under CC BY-SA 4.0.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts.collect_place_pages import WIKIPEDIA, Asker, by_title, shorten  # noqa: E402

COUNTRIES_FILE = ROOT / "static" / "countries.json"
REGIONS_FILE = ROOT / "static" / "regions.json"
BATCH = 20


def tidy(text: str) -> str:
    return shorten(text).replace(" — ", " - ").replace("—", " - ")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--refresh", action="store_true")
    parser.add_argument("--per-minute", type=float, default=120)
    parser.add_argument("--user-agent", default="photo-address-collector/1.0 (https://pictureatlas.org) Python-urllib")
    options = parser.parse_args()

    countries = json.loads(COUNTRIES_FILE.read_text(encoding="utf-8"))
    regions = json.loads(REGIONS_FILE.read_text(encoding="utf-8"))

    targets: list[tuple[dict, str]] = []
    for entry in countries.values():
        if (article := entry.get("article")) and (options.refresh or not entry.get("intro")):
            targets.append((entry, article))
    for atlas_regions in regions.values():
        for entry in atlas_regions.values():
            if (article := entry.get("article")) and (options.refresh or not entry.get("intro")):
                targets.append((entry, article))

    unique_titles = sorted({article for _, article in targets})
    print(
        f"{len(countries)} countries, {sum(len(v) for v in regions.values())} regions; "
        f"{len(unique_titles)} unique articles to fetch ({(len(unique_titles) + BATCH - 1) // BATCH} batches)",
        flush=True,
    )
    if options.dry_run or not unique_titles:
        return

    ask = Asker(options.per_minute, options.user_agent)
    fetched: dict[str, str] = {}
    for idx, at in enumerate(range(0, len(unique_titles), BATCH), 1):
        batch = unique_titles[at : at + BATCH]
        found = by_title(
            batch,
            ask(
                WIKIPEDIA,
                {
                    "prop": "extracts",
                    "exintro": 1,
                    "explaintext": 1,
                    "exlimit": BATCH,
                    "redirects": 1,
                    "titles": "|".join(batch),
                },
            ),
        )
        for title in batch:
            fetched[title] = tidy(found[title].get("extract") or "")
        if idx % 10 == 0 or at + BATCH >= len(unique_titles):
            print(f"area intros {min(at + BATCH, len(unique_titles))} of {len(unique_titles)}", flush=True)

    for entry, article in targets:
        if text := fetched.get(article):
            entry["intro"] = text

    COUNTRIES_FILE.write_text(json.dumps(countries, ensure_ascii=False, separators=(",", ":")), encoding="utf-8", newline="\n")
    REGIONS_FILE.write_text(json.dumps(regions, ensure_ascii=False, separators=(",", ":")), encoding="utf-8", newline="\n")
    c_ok = sum(bool(v.get("intro")) for v in countries.values())
    r_ok = sum(bool(v.get("intro")) for m in regions.values() for v in m.values())
    print(
        f"Done. Countries with intro: {c_ok}/{len(countries)} ({COUNTRIES_FILE.stat().st_size / 1024:.1f} KB); "
        f"Regions with intro: {r_ok}/{sum(len(v) for v in regions.values())} ({REGIONS_FILE.stat().st_size / 1024:.1f} KB).",
        flush=True,
    )


if __name__ == "__main__":
    main()
