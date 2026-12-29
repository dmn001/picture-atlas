"""Collect photographer and license credits for every stored landmark photo into data/credits.json.

    python scripts/build_credits.py              collect what is missing (stop and start again at any time)
    python scripts/build_credits.py --refresh    ask again for every stored photo
    python scripts/build_credits.py --dry-run    only say how much there is to do

Keyed by the short photo path in data/photos.json (e.g. "e8/Distaghil_ISS.JPG" -> ["NASA", "Public domain"]).
Seeds automatically from data/place-pages.json so credits already collected for landmark pages do not need
to be re-fetched. Queries Wikimedia Commons and English Wikipedia in batches of 50 files.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from pipeline.facts import CREDITS_FILE, PAGES_FILE  # noqa: E402
from pipeline.place_pages import load_photos, photo_file, photo_project  # noqa: E402
from scripts.collect_place_pages import COMMONS, WIKIPEDIA, Asker, by_title, clean  # noqa: E402

BATCH = 50
UNKNOWN_AUTHOR = re.compile(r"^(?:unknown(?:\s+author)?|anonymous|none|n/a)$", re.I)


def clean_author(raw: str) -> str:
    author = re.sub(r"^(?:Author|Photographer)\s*:\s*", "", clean(raw), flags=re.I)
    author = re.sub(r"^(.+?) \1$", r"\1", author)
    if UNKNOWN_AUTHOR.match(author):
        return ""
    return author[:120]


def clean_license(raw: str) -> str:
    return clean(raw)[:80]


def save(credits_map: dict[str, list[str]]) -> None:
    lines = ",\n".join(
        f"{json.dumps(short, ensure_ascii=False)}: {json.dumps(credits_map[short], ensure_ascii=False)}"
        for short in sorted(credits_map)
    )
    temporary = CREDITS_FILE.with_suffix(".tmp")
    temporary.write_text("{\n" + lines + "\n}\n", encoding="utf-8", newline="\n")
    temporary.replace(CREDITS_FILE)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--refresh", action="store_true")
    parser.add_argument("--per-minute", type=float, default=140)
    parser.add_argument("--user-agent", default="photo-address-collector/1.0 (https://pictureatlas.org) Python-urllib")
    options = parser.parse_args()

    photos = load_photos()
    unique_photos = sorted({short for short in photos.values() if short and photo_file(short)})
    photo_set = set(unique_photos)

    credits_map: dict[str, list[str]] = (
        json.loads(CREDITS_FILE.read_text(encoding="utf-8")) if CREDITS_FILE.exists() else {}
    )

    # Seed from data/place-pages.json when the stored photo matches and has a real credit
    seeded = 0
    if not options.refresh and PAGES_FILE.exists():
        pages = json.loads(PAGES_FILE.read_text(encoding="utf-8"))
        for page in pages.values():
            short = page.get("photo") or ""
            if short in photo_set and short not in credits_map:
                author = clean_author(page.get("author") or "")
                lic = clean_license(page.get("license") or "")
                if author or lic:
                    credits_map[short] = [author, lic]
                    seeded += 1

    stale = [short for short in credits_map if short not in photo_set]
    for short in stale:
        del credits_map[short]

    wanted = unique_photos if options.refresh else [short for short in unique_photos if short not in credits_map]
    batches = [
        mine[at : at + BATCH]
        for project in ("commons", "en")
        if (mine := [short for short in wanted if photo_project(short) == project])
        for at in range(0, len(mine), BATCH)
    ]
    print(
        f"{len(unique_photos):,} unique photos; {len(credits_map):,} cached ({seeded:,} seeded from place-pages, "
        f"{len(stale):,} pruned); {len(wanted):,} to fetch ({len(batches):,} batches)",
        flush=True,
    )
    if options.dry_run:
        return

    if seeded or stale or not CREDITS_FILE.exists():
        save(credits_map)
    if not batches:
        print("Nothing to fetch.", flush=True)
        return

    ask = Asker(options.per_minute, options.user_agent)
    done = 0
    for idx, batch in enumerate(batches, 1):
        api = WIKIPEDIA if photo_project(batch[0]) == "en" else COMMONS
        files = {short: photo_file(short) for short in batch}
        wanted_files = sorted({f"File:{name}" for name in files.values() if name})
        found = (
            by_title(
                wanted_files,
                ask(
                    api,
                    {
                        "prop": "imageinfo",
                        "iiprop": "extmetadata",
                        "iiextmetadatafilter": "Artist|LicenseShortName",
                        "titles": "|".join(wanted_files),
                    },
                ),
            )
            if wanted_files
            else {}
        )
        for short, name in files.items():
            info = (found.get(f"File:{name}", {}).get("imageinfo") or [None])[0] if name else None
            meta = info.get("extmetadata") or {} if info else {}
            author = clean_author((meta.get("Artist") or {}).get("value") or "")
            lic = clean_license((meta.get("LicenseShortName") or {}).get("value") or "")
            credits_map[short] = [author, lic]
        done += len(batch)
        if idx % 20 == 0 or idx == len(batches):
            save(credits_map)
            print(f"credits {done:,} of {len(wanted):,} ({done * 100 / len(wanted):.1f}%)", flush=True)

    with_credit = sum(bool(a or l) for a, l in credits_map.values())
    print(
        f"Done. Stored {len(credits_map):,} photo entries ({with_credit:,} with credit, "
        f"{len(credits_map) - with_credit:,} empty).",
        flush=True,
    )


if __name__ == "__main__":
    main()
