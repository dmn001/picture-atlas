"""Collect short Wikipedia introductions for every landmark in the atlas into data/intros.json.

    python scripts/build_intros.py              collect what is missing (stop and start again at any time)
    python scripts/build_intros.py --refresh    ask again for every place
    python scripts/build_intros.py --dry-run    only say how much there is to do

Seeds automatically from data/place-pages.json so existing landmark-page texts do not need to be
re-fetched. Uses Wikipedia's MediaWiki extracts API (20 titles per request, plain text, shortened
to ~520 characters of whole sentences with foreign pronunciation brackets removed — matching
scripts/collect_place_pages.py). Texts are under Wikipedia's CC BY-SA 4.0 license and shown with
attribution on the landmark card.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from pipeline.facts import INTROS_FILE, PAGES_FILE  # noqa: E402
from scripts.build_photos import all_titles  # noqa: E402
from scripts.collect_place_pages import WIKIPEDIA, Asker, by_title, shorten  # noqa: E402

BATCH = 20


def save(intros: dict[str, str]) -> None:
    lines = ",\n".join(
        f"{json.dumps(title, ensure_ascii=False)}: {json.dumps(intros[title], ensure_ascii=False)}"
        for title in sorted(intros)
    )
    temporary = INTROS_FILE.with_suffix(".tmp")
    temporary.write_text("{\n" + lines + "\n}\n", encoding="utf-8", newline="\n")
    temporary.replace(INTROS_FILE)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--refresh", action="store_true")
    parser.add_argument("--per-minute", type=float, default=120)
    parser.add_argument("--user-agent", default="photo-address-collector/1.0 (https://pictureatlas.org) Python-urllib")
    options = parser.parse_args()

    titles = all_titles()
    title_set = set(titles)
    intros: dict[str, str] = json.loads(INTROS_FILE.read_text(encoding="utf-8")) if INTROS_FILE.exists() else {}

    # Seed from existing data/place-pages.json so we never re-fetch those 12,400+ texts unnecessarily
    seeded = 0
    if not options.refresh and PAGES_FILE.exists():
        pages = json.loads(PAGES_FILE.read_text(encoding="utf-8"))
        for title, page in pages.items():
            if title in title_set and title not in intros and page.get("text"):
                intros[title] = page["text"]
                seeded += 1

    # Prune stale entries no longer in the atlas
    stale = [title for title in intros if title not in title_set]
    for title in stale:
        del intros[title]

    wanted = titles if options.refresh else [title for title in titles if title not in intros]
    print(
        f"{len(titles):,} total places; {len(intros):,} cached ({seeded:,} seeded from place-pages, "
        f"{len(stale):,} pruned); {len(wanted):,} to fetch ({(len(wanted) + BATCH - 1) // BATCH:,} batches)",
        flush=True,
    )
    if options.dry_run:
        return

    if seeded or stale or not INTROS_FILE.exists():
        save(intros)
    if not wanted:
        print("Nothing to fetch.", flush=True)
        return

    ask = Asker(options.per_minute, options.user_agent)
    total_batches = (len(wanted) + BATCH - 1) // BATCH
    for idx, at in enumerate(range(0, len(wanted), BATCH), 1):
        batch = wanted[at : at + BATCH]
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
            text = shorten(found[title].get("extract") or "")
            if text or title not in intros:
                intros[title] = text
        if idx % 40 == 0 or idx == total_batches:
            save(intros)
            done = min(at + BATCH, len(wanted))
            print(f"intros {done:,} of {len(wanted):,} ({done * 100 / len(wanted):.1f}%)", flush=True)

    empty = sum(not v for v in intros.values())
    print(f"Done. Stored {len(intros):,} intros ({len(intros) - empty:,} with text, {empty:,} empty).", flush=True)


if __name__ == "__main__":
    main()
