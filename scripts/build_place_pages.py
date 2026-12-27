"""Write the pages of the landmarks, /place/<slug>, for the hosted version. app.py makes them when asked for.

    python scripts/build_place_pages.py <folder>     the build calls this with .build-public
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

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
    (out / "place-pages.json").write_text(json.dumps(pages.short_list(), ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"Built {len(pages.by_slug):,} pages of landmarks")


if __name__ == "__main__":
    main()
