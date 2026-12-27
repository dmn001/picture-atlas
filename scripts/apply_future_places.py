"""Put the places in data/future-places.json into every atlas: what is being built now, and should be ready in the next ten years,
and what opened lately.

Each entry has the title of the Wikipedia article and what is known about it:

    status    "building"; "planned", "paused" and "never-built" are only for places that the atlas showed as standing;
              and "open" once it is ready: with its year it is then a place like any other
    year      when it should be ready. Left out if nobody says
    text      what the atlas shows for the year, if not "Expected 2031": "Expected 2036-2039"
    name, at, description, category, notability, themes   for a place that is not in the atlas yet

With "moved", which scripts/build_routes.py adds, the pin goes to "at" also for a place that the atlas has. Else a place
that the atlas has keeps its name, location and description (unless "redescribed"); with "renamed" it gets the name given here, where the atlas
had that of an earlier plan. New ones go to the region that they are in: the best known
to its main places, the others to the lesser ones. Railways and roads have one pin, at a station or on the route.

data/added-places.json has well-known places that the atlas lacked, in the same form: all are "open", a natural place has no
year, and one that is gone has its "ruinedYear". "in" names the country of a place far outside its borders on the map.

pipeline/export_atlas.py uses the same files for the places it exports; run this after it to add the others. Running it again
changes nothing. To undo it, take the former data out of Git.

    python scripts/apply_future_places.py [--dry-run]
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from build_city_states import Atlas, patiently, read, write, write_extras  # noqa: E402
from build_ocean_countries import DATA_DIR  # noqa: E402
from pipeline.config import FUTURE_PLACES  # noqa: E402
from pipeline.export_atlas import article_of, era_for_atlas, future_fields, slugify  # noqa: E402
from pipeline.naming import place_text, summary, tidy_condition  # noqa: E402

# How many main places a region has at least, if it can, and from which notability on a place is always one of them
MAIN = {"world": (100, 70), "us": (50, 50), "uk": (60, 50)}
MAIN_OF_COUNTRIES = (50, 70)
FAR_DEGREES = 0.5  # wind farms and islands lie off the coast, but not further than this without a word about it


class UkAtlas(Atlas):
    """The counties have other file names than the regions of the other atlases"""

    def __init__(self):
        self.slug, self.dir, self.regions, self.before = "uk", DATA_DIR / "uk", {}, {}
        self.counties = read(self.dir / "counties_index.json")
        self.index = {"regions": self.counties["counties"]}
        extras = read(self.dir / "extras.json")
        self.extras = [dict(zip(extras["fields"], row)) for row in extras["places"]]

    def region(self, slug: str) -> dict:
        if slug not in self.regions:
            self.regions[slug] = read(self.dir / "counties" / f"{slug}.json")
            self.before[slug] = json.dumps(self.regions[slug])
        return self.regions[slug]

    def write(self) -> None:
        for slug, doc in self.regions.items():
            if json.dumps(doc) == self.before[slug]:
                continue
            doc["landmarks"].sort(key=lambda place: place["built"])
            entry = next(region for region in self.index["regions"] if region["slug"] == slug)
            entry["count"] = len(doc["landmarks"])
            for holder in (entry, doc):
                if "tagline" in holder:
                    holder["tagline"] = re.sub(r"\d+(?= Notable)", str(entry["count"]), holder["tagline"])
            patiently(write, self.dir / "counties" / f"{slug}.json", doc)
        patiently(write, self.dir / "counties_index.json", self.counties)
        patiently(write_extras, self.dir / "extras.json", self.extras)


def updated(place: dict, entry: dict, atlas: str, region: str) -> dict:
    new = {**place, **future_fields(entry, place.get("themes") or [])}
    new["era"] = era_for_atlas(atlas, new["built"])
    if entry.get("moved"):
        new["lat"], new["lng"] = entry["at"]
    if entry.get("renamed") and place["name"] != entry["name"]:
        new["name"] = entry["name"]
        if "summary" in place:
            new["summary"] = summary(new["name"], place_text(place["condition"], region, atlas))
    # "Proposed skyscraper in Dubai" next to "Under construction" would contradict itself
    text = place["condition"]
    if entry.get("redescribed"):
        text = entry["description"]
    elif entry["status"] in ("building", "open"):
        text = without_plans(text, entry["status"] == "open")
    if text != place["condition"]:
        new["condition"] = text
        if "summary" in place:
            new["summary"] = summary(new["name"], place_text(text, region, atlas))
    return new


def without_plans(text: str, ready: bool = False) -> str:
    text = re.sub(r"^(an? )?(proposed|planned|future|upcoming|approved) ", "", text, flags=re.I)
    if ready:
        text = re.sub(r" ?\b(under[- ]construction|being built)\b(?= )", "", text, flags=re.I).strip()
    return text[:1].upper() + text[1:]


def main() -> None:
    from shapely.geometry import Point, shape

    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    totals = Counter()
    of_country = {}  # article -> its country in the world atlas
    slugs = sorted(path.parent.name for path in DATA_DIR.glob("*/extras.json"))
    world_first = ["world", *(slug for slug in slugs if slug != "world")]
    home = {"us": "united-states-of-america", "uk": "united-kingdom"}
    atlases = []
    for slug in world_first:
        atlas = UkAtlas() if slug == "uk" else Atlas(slug)
        atlases.append(atlas)
        borders = read(atlas.dir / ("uk_borders.geojson" if slug == "uk" else "borders.geojson"))
        shapes = {f["properties"]["slug"]: shape(f["geometry"]).buffer(0) for f in borders["features"]}
        names = {region["slug"]: region["name"] for region in atlas.index["regions"]}
        there, ids = set(), set()
        for region in names:
            doc = atlas.region(region)
            for at, place in enumerate(doc["landmarks"]):
                ids.add(place["id"])
                title = article_of(place.get("wikipediaUrl"))
                if title in FUTURE_PLACES:
                    there.add(title)
                    of_country.setdefault(title, region)
                    doc["landmarks"][at] = updated(place, FUTURE_PLACES[title], slug, names[region])
                    totals["changed"] += doc["landmarks"][at] != place
        for at, row in enumerate(atlas.extras):
            ids.add(row["id"])
            title = article_of(row["wikipediaUrl"])
            if title in FUTURE_PLACES:
                there.add(title)
                of_country.setdefault(title, row["regionSlug"])
                atlas.extras[at] = updated(row, FUTURE_PLACES[title], slug, names[row["regionSlug"]])
                totals["changed"] += atlas.extras[at] != row

        size, always = MAIN.get(slug, MAIN_OF_COUNTRIES)
        for title, entry in sorted(FUTURE_PLACES.items(), key=lambda item: (-item[1].get("notability", 0), item[0])):
            if title in there or not entry.get("at") or entry["status"] not in ("building", "open"):
                continue
            if slug != "world" and of_country.get(title) != home.get(slug, slug):
                continue
            lat, lng = entry["at"]
            spot = Point(lng, lat)
            if "in" in entry and slug != "world":
                continue
            region = entry.get("in") or min(shapes, key=lambda name: shapes[name].distance(spot))
            if region not in names:
                print(f"{slug}: {title} is in {region}, which has no places")
                continue
            if (far := shapes[region].distance(spot)) > FAR_DEGREES:
                print(f"{slug}: {title} is {far:.1f} degrees from {region}")
            of_country.setdefault(title, region)
            doc = atlas.region(region)
            place_id = base = f"{region}-{slugify(entry['name'])}"
            number = 1
            while place_id in ids:
                number += 1
                place_id = f"{base}-{number}"
            ids.add(place_id)
            condition = without_plans(tidy_condition(entry["description"]), entry["status"] == "open")
            text = place_text(condition, names[region], slug)
            fields = future_fields(entry, entry.get("themes") or [])
            place = {
                "id": place_id, "name": entry["name"], "built": fields["built"], "yearDisplay": fields["yearDisplay"], "ruinedYear": fields.get("ruinedYear"),
                "status": fields["status"], "category": entry["category"], "themes": fields["themes"], "era": era_for_atlas(slug, fields["built"]),
                "lat": lat, "lng": lng,
            }
            link = {"wikipediaUrl": "https://en.wikipedia.org/wiki/" + title.replace(" ", "_"), "notability": entry["notability"]}
            if len(doc["landmarks"]) < size or entry["notability"] >= always:
                doc["landmarks"].append({
                    **place, "location": f"{names[region]}, {doc.get('nation', '')}".strip(", "), "condition": condition,
                    "summary": summary(entry["name"], text), **link,
                })
                totals[f"{slug}: new, main"] += 1
            else:
                atlas.extras.append({**place, "condition": text, **link, "regionSlug": region, "aliases": ""})
                totals[f"{slug}: new, lesser"] += 1
        if slug == "world":
            print("not in the atlas:", [title for title in FUTURE_PLACES if title not in of_country])

    print(dict(totals))
    if args.dry_run:
        print("Nothing written")
        return
    for atlas in atlases:
        atlas.write()


if __name__ == "__main__":
    main()
