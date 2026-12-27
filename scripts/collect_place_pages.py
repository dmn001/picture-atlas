"""Choose the places that get a page of their own, and collect what the page needs, into data/place-pages.json.

A place gets a page from notability 50 on, if it is among the best 20 of its country, or if it is in a collection. It keeps it from then on, and its
address never changes: shared links have to go on working, also when Wikipedia renames the article.

    python scripts/collect_place_pages.py                what is missing (stop and start again at any time)
    python scripts/collect_place_pages.py --refresh      ask again for the texts, and for the photos that have changed
    python scripts/collect_place_pages.py --dry-run      only say how much there is to do

Each entry has the title of the article and:

    slug      the address: /place/<slug>
    text      the first sentences of the article in the English Wikipedia, under CC BY-SA 4.0
    photo     the stored address of its photo, as in data/photos.json, when the rest was collected
    width     of the original photo: a smaller one is not shown larger than it is
    author, license, licenseUrl    of the photo

Only article titles and file names are sent, 20 and 50 at a time. For the rate see scripts/build_photos.py.
"""

from __future__ import annotations

import argparse
import html
import json
import re
import sys
import time
import urllib.parse
import urllib.request
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pipeline.place_pages import COLLECTIONS_FILE, PAGES_FILE, load_places, load_photos, photo_file, photo_project, slugify  # noqa: E402

NOTABLE, BEST_OF_COUNTRY = 50, 20
WIKIPEDIA = "https://en.wikipedia.org/w/api.php"
COMMONS = "https://commons.wikimedia.org/w/api.php"
TEXT_LENGTH = 520


def choose(places: dict[str, dict]) -> list[str]:
    by_country = defaultdict(list)
    for title, place in places.items():
        by_country[place["regionSlug"]].append((place["notability"], title))
    chosen = {title for title, place in places.items() if place["notability"] >= NOTABLE}
    for ranked in by_country.values():
        chosen |= {title for _, title in sorted(ranked, reverse=True)[:BEST_OF_COUNTRY]}
    if COLLECTIONS_FILE.exists():
        by_id = {place["id"]: title for title, place in places.items()}
        chosen |= {by_id[spot[0]] for one in json.loads(COLLECTIONS_FILE.read_text(encoding="utf-8")) for spot in one["places"] if spot[0] in by_id}
    return sorted((title for title in chosen if places[title]["status"] != "never-built"), key=lambda title: (-places[title]["notability"], title))


def clean(value: str | None) -> str:
    text = html.unescape(re.sub(r"<[^>]+>", " ", re.sub(r"<(style|script)\b.*?</\1>", "", value or "", flags=re.S)))
    return re.sub(r"\s+", " ", text).strip()


# Names in other languages and how to say them: "(French: Tour Eiffel [tuʁ ɛfɛl])". They belong in Wikipedia, and hide the sentence here
FOREIGN = re.compile(r"[\u0250-\u02ff\u0370-\u1fff\u2c00-\uffff\[]|^\W*$|\b[A-Z][\w -]+: |pronunciation|pronounced|romani[sz]ed|\blit\.|[A-Z]{2,}-[a-z]|[a-z]-[A-Z]{2,}")


def without_names(text: str) -> str:
    """The text without such brackets in the first sentences"""
    at = 0
    while (start := text.find("(", at)) != -1 and start < 300:
        depth, end = 0, start
        for end in range(start, len(text)):
            depth += {"(": 1, ")": -1}.get(text[end], 0)
            if not depth:
                break
        if depth:
            break
        if FOREIGN.search(text[start + 1 : end]):
            text, at = text[:start].rstrip() + text[end + 1 :], start
        else:
            at = end + 1
    return text


def shorten(text: str) -> str:
    """Whole sentences, some two or three"""
    text = without_names(re.sub(r"\s+", " ", text)).strip()
    text = re.sub(r"\(\s*[;,]\s*", "(", text).replace(" ,", ",").replace(" .", ".")
    if len(text) <= TEXT_LENGTH:
        return text
    ends = [match.end() for match in re.finditer(r"(?<![A-Z])(?<!\b(?:St|Mt|Dr|No|ca))[.!?](?=\s+[A-Z0-9\"“])", text) if match.end() <= TEXT_LENGTH]
    return text[: ends[-1]] if ends else text[: text.rfind(" ", 0, TEXT_LENGTH)] + "…"


def free_license(meta: dict[str, str]) -> str:
    """The license, as Commons writes it. Nothing for a picture that Wikipedia shows as fair use: the pages leave it out"""
    name = meta.get("LicenseShortName", "")
    if meta.get("NonFree") or re.search(r"fair use|non-free|copyrighted", name, re.I):
        return ""
    return "Public domain" if name.startswith("PD") else re.sub(r"^CC[- ]BY((?:-SA)?)-(\d\.\d)", lambda found: f"CC BY{found[1].upper()} {found[2]}", name, flags=re.I)


class Asker:
    def __init__(self, per_minute: float, user_agent: str):
        self.gap, self.agent, self.last = 60 / per_minute, user_agent, 0.0

    def __call__(self, api: str, query: dict) -> dict:
        for wait in (10, 30, 60, None):
            time.sleep(max(0, self.last + self.gap - time.monotonic()))
            self.last = time.monotonic()
            data = urllib.parse.urlencode({"action": "query", "format": "json", "formatversion": 2, "maxlag": 5, **query}).encode()
            try:
                with urllib.request.urlopen(urllib.request.Request(api, data=data, headers={"User-Agent": self.agent}), timeout=60) as answer:
                    doc = json.load(answer)
                if "query" in doc:
                    return doc["query"]
                problem = json.dumps(doc)[:200]
            except OSError as error:
                problem = str(error)
            if not wait:
                raise SystemExit(f"No answer: {problem}")
            print(f"{problem}: again in {wait} s", flush=True)
            time.sleep(wait)


def by_title(titles: list[str], answer: dict) -> dict[str, dict]:
    moved = {step["from"]: step["to"] for key in ("normalized", "redirects") for step in answer.get(key, [])}
    pages = {page["title"]: page for page in answer.get("pages", [])}
    found = {}
    for title in titles:
        name = title
        for _ in range(4):
            name = moved.get(name, name)
        found[title] = pages.get(name, {})
    return found


def save(pages: dict[str, dict]) -> None:
    lines = ",\n".join(f"{json.dumps(title, ensure_ascii=False)}: {json.dumps(pages[title], ensure_ascii=False)}" for title in sorted(pages))
    temporary = PAGES_FILE.with_suffix(".tmp")
    temporary.write_text("{\n" + lines + "\n}\n", encoding="utf-8", newline="\n")
    temporary.replace(PAGES_FILE)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--refresh", action="store_true")
    parser.add_argument("--per-minute", type=float, default=8)
    parser.add_argument("--user-agent", default="photo-address-collector/1.0 (Python urllib)")
    options = parser.parse_args()

    places, photos = load_places(), load_photos()
    pages = json.loads(PAGES_FILE.read_text(encoding="utf-8")) if PAGES_FILE.exists() else {}
    taken = {page["slug"] for page in pages.values()}
    new = [title for title in choose(places) if title not in pages]
    for title in new:
        slug = base = slugify(title) or slugify(places[title]["name"])
        number = 1
        while slug in taken:
            number += 1
            slug = f"{base}-{number}"
        taken.add(slug)
        pages[title] = {"slug": slug}
    gone = [title for title in pages if title not in places]
    print(f"{len(pages):,} pages, {len(new):,} of them new. No longer in the atlas: {gone or 'none'}")

    texts = [title for title, page in pages.items() if options.refresh or "text" not in page]
    credits = [title for title, page in pages.items() if page.get("photo") != photos.get(title, "") or ("license" not in page and photo_project(photos.get(title, "")) == "en")]
    print(f"{len(texts):,} texts and {len(credits):,} photos to ask for", flush=True)
    if options.dry_run:
        return
    save(pages)
    ask = Asker(options.per_minute, options.user_agent)

    batches = [mine[at : at + 50] for project in ("commons", "en") if (mine := [title for title in credits if photo_project(photos.get(title, "")) == project]) for at in range(0, len(mine), 50)]
    for number, batch in enumerate(batches, 1):
        api = WIKIPEDIA if photo_project(photos.get(batch[0], "")) == "en" else COMMONS
        files = {title: photo_file(photos.get(title, "")) for title in batch}
        wanted = sorted({f"File:{name}" for name in files.values() if name})
        found = by_title(wanted, ask(api, {
            "prop": "imageinfo", "iiprop": "extmetadata|size", "iiextmetadatafilter": "Artist|LicenseShortName|LicenseUrl|NonFree", "titles": "|".join(wanted),
        })) if wanted else {}
        for title, name in files.items():
            info = (found.get(f"File:{name}", {}).get("imageinfo") or [None])[0] if name else None
            for key in ("width", "author", "license", "licenseUrl"):
                pages[title].pop(key, None)
            pages[title]["photo"] = photos.get(title, "")
            if info:
                meta = {key: clean(value.get("value")) if key != "LicenseUrl" else value.get("value") for key, value in (info.get("extmetadata") or {}).items()}
                author = re.sub(r"^(?:Author|Photographer)\s*:\s*", "", meta.get("Artist", ""), flags=re.I)
                author = re.sub(r"^(.+?) \1$", r"\1", author)  # "Unknown author Unknown author": one of them is hidden there
                pages[title] |= {"width": info.get("width", 0), "author": author[:120], "license": free_license(meta), "licenseUrl": meta.get("LicenseUrl") or ""}
        if number % 20 == 0:
            save(pages)
            print(f"photos {number * 50:,} of {len(credits):,}", flush=True)
    save(pages)

    for at in range(0, len(texts), 20):
        batch = texts[at : at + 20]
        found = by_title(batch, ask(WIKIPEDIA, {"prop": "extracts", "exintro": 1, "explaintext": 1, "exlimit": 20, "redirects": 1, "titles": "|".join(batch)}))
        for title in batch:
            if "extract" in found[title] or title not in pages or "text" not in pages[title]:
                pages[title]["text"] = shorten(found[title].get("extract") or "")
        if at // 20 % 40 == 39:
            save(pages)
            print(f"texts {at + 20:,} of {len(texts):,}", flush=True)
    save(pages)
    print(f"Done. Without a text: {sum(not page.get('text') for page in pages.values()):,}; with a photo and its license: {sum(bool(page.get('license')) for page in pages.values()):,}")


if __name__ == "__main__":
    main()
