"""Write the pages of the landmarks, /place/<slug>, and of the countries for the hosted version. app.py makes them when asked for.

    python scripts/build_place_pages.py <folder>     the build calls this with .build-public
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pipeline.facts import shards  # noqa: E402
from pipeline.place_pages import PlacePages  # noqa: E402


def main() -> None:
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    out = Path(sys.argv[1])
    folder = out / "place"
    folder.mkdir(parents=True, exist_ok=True)
    pages = PlacePages()
    for slug in pages.by_slug:
        (folder / f"{slug}.html").write_text(pages.render(slug), encoding="utf-8", newline="\n")
    (out / "country").mkdir(exist_ok=True)
    for slug in pages.countries:
        (out / "country" / f"{slug}.html").write_text(pages.render_country(slug), encoding="utf-8", newline="\n")
    for atlas, slug in pages.regions:
        reg_dir = out / "region" / atlas
        reg_dir.mkdir(parents=True, exist_ok=True)
        (reg_dir / f"{slug}.html").write_text(pages.render_region(atlas, slug), encoding="utf-8", newline="\n")
    (out / "collection").mkdir(exist_ok=True)
    for one in pages.collections:
        (out / "collection" / f"{one['slug']}.html").write_text(pages.render_collection(one["slug"]), encoding="utf-8", newline="\n")
    (out / "collections.html").write_text(pages.render_collections(), encoding="utf-8", newline="\n")
    (out / "countries.html").write_text(pages.render_countries(), encoding="utf-8", newline="\n")
    # Read by the host: what was at the first address is at the second
    (out / "_redirects").write_text("".join(f"/place/{old} /place/{new} 301\n" for old, new in sorted(pages.moved.items())), encoding="utf-8", newline="\n")
    (out / "sitemap.xml").write_text(pages.sitemap(), encoding="utf-8", newline="\n")
    (out / "facts").mkdir(exist_ok=True)
    for number, facts in enumerate(shards()):
        (out / "facts" / f"{number}.json").write_text(json.dumps(facts, ensure_ascii=False, separators=(",", ":")), encoding="utf-8", newline="\n")
    (out / "place-pages.json").write_text(json.dumps(pages.short_list(), ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"Built {len(pages.by_slug):,} pages of landmarks, {len(pages.countries)} of countries, and {len(pages.regions)} of regions")


if __name__ == "__main__":
    main()
