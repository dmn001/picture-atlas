"""Collect the routes of the railways, roads and tunnels in data/future-places.json from OpenStreetMap into static/routes.json.

The map draws them when such a place is selected, and all of them with the Future button. What is being built, or already
there, is a whole line ("built"); what is only planned is a dashed one ("planned"). Some lines that are being built are still
planned in OpenStreetMap from end to end: those are whole lines too.

    python scripts/build_routes.py               ask OpenStreetMap, and write static/routes.json
    python scripts/build_routes.py --move-pins   also put the pins of these places on their route, in data/future-places.json;
                                                 run apply_future_places.py after it

The routes are (c) OpenStreetMap contributors, under the Open Database License. So is static/routes.json.
"""

from __future__ import annotations

import argparse
import json
import math
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FUTURE = ROOT / "data" / "future-places.json"
OUT = ROOT / "static" / "routes.json"
API = "https://overpass-api.de/api/interpreter"
AGENT = "landmark-route-collector/1.0"
SIMPLER = 0.0002  # degrees, some 20 m: the detail that shows when a tunnel fills the screen

# Article -> relations, or ways with this name within so many km of a spot. "without" leaves out parts by name
SOURCES: dict[str, dict] = {
    "High Speed 2": {"relations": [1986960]},
    "Mumbai–Ahmedabad high-speed rail corridor": {"relations": [8304354]},
    "California High-Speed Rail": {"relations": [9466653, 9466656, 7739486, 15573920, 15570755], "without": "Alterna", "shared": True},
    "Chūō Shinkansen": {"relations": [12373739]},
    "Brightline West": {"relations": [14039872], "without": "Siding"},
    "Metro Manila Subway": {"relations": [9312512]},
    "North–South Commuter Railway": {"named": ("^(PNR )?North.South Commuter Railway$", 14.62, 120.98, 75)},
    "Ontario Line": {"relations": [21473288]},
    "Suburban Rail Loop": {"relations": [18182747, 18182748, 18182749]},
    "MRL East Coast Rail Link": {"relations": [12852777, 22915713]},
    "Johor Bahru–Singapore Rapid Transit System": {"relations": [19927885, 19927886]},
    "Rail Baltica": {"relations": [12646139]},
    "Grand Paris Express": {"relations": [14262489]},
    "Cross Island Line": {"relations": [9627859, 14639612, 14639599]},
    "Sydney Metro West": {"relations": [11591890]},
    "Sydney Metro Western Sydney Airport": {"relations": [13594210]},
    "Melbourne Airport Rail": {"relations": [15617757]},
    "Bogotá Metro": {"relations": [21824714], "without": "Línea [23]"},
    "Cross River Rail": {"named": ("Cross River Rail", -27.47, 153.03, 9)},
    "Bangkok–Nong Khai high-speed railway": {"relations": [17456762]},
    "Sichuan–Tibet railway": {"relations": [12149467]},
    "China–Kyrgyzstan–Uzbekistan railway": {"relations": [22304626]},
    "Abidjan Metro": {"relations": [19131817]},
    "Purple Line (Maryland)": {"wikidata": True},
    "Blue Line (Dubai Metro)": {"relations": [18514622]},
    "North East Link": {"relations": [14751489]},
    "Quebec City tramway": {"wikidata": True},
    "Green Line (Calgary)": {"named": ("^Green Line( Phase.*)?$", 51.0, -114.03, 25)},
    "Line D (Prague Metro)": {"named": ("^Metro D$", 50.03, 14.45, 8)},
    "Line 4 (Athens Metro)": {"named": ("^Μετρό Αθήνας Γραμμή 4$", 38.0, 23.75, 12)},
    "CDG Express": {"relations": [15421932]},
    "Mutiara Line": {"relations": [20257324]},
    "Rishikesh–Karnaprayag line": {"relations": [8771455]},
    "Sivok–Rangpo line": {"relations": [14496557]},
    "Hurontario LRT": {"wikidata": True},
    "Jurong Region Line": {"relations": [8312419]},
    "Qosh Tepa Canal": {"wikidata": True},
    "Rogfast": {"relations": [20039852]},
    "Fehmarnbelt tunnel": {"relations": [19557301]},
    "Brenner Base Tunnel": {"wikidata": True},
    "Semmering Base Tunnel": {"relations": [5917174]},
    "Mont d'Ambin Base Tunnel": {"wikidata": True},
    "Lower Thames Crossing": {"named": ("^Lower Thames Crossing$", 51.46, 0.4, 14)},
    "Western Harbour Tunnel": {"relations": [16730165]},
    "Stuttgart 21": {"wikidata": True},
    "Rastatt Tunnel": {"wikidata": True},
    "Toyo Tunnel": {"named": ("Túnel del Toyo", 6.66, -76.05, 25)},
    "Zoji-la Tunnel": {"wikidata": True},
    "Gaoligongshan Tunnel": {"wikidata": True},
    "Woodsmith Mine Tunnel": {"wikidata": True, "untagged": True},
    "Second Qingdao Jiaozhou Bay Tunnel": {"named": ("^青岛胶州湾第二海底隧道$", 36.07, 120.27, 12)},
    "Genoa Subport Tunnel": {"relations": [18298749]},
    "Ligerz Tunnel": {"relations": [13470007]},
}


def ask(url: str, data: dict) -> dict:
    request = urllib.request.Request(url, data=urllib.parse.urlencode(data).encode(), headers={"User-Agent": AGENT})
    with urllib.request.urlopen(request, timeout=90) as answer:
        return json.load(answer)


def overpass(query: str) -> list[dict]:
    for wait in (15, 30, 60, None):
        try:
            return ask(API, {"data": f"[out:json][timeout:80];{query}"})["elements"]
        except urllib.error.HTTPError as error:
            if error.code not in (429, 504) or not wait:
                raise
            print(f"The server is busy, trying again in {wait} s")
            time.sleep(wait)


def wikidata_ids(titles: list[str]) -> dict[str, str]:
    query = {"action": "wbgetentities", "sites": "enwiki", "titles": "|".join(titles), "props": "sitelinks", "format": "json"}
    found = ask("https://www.wikidata.org/w/api.php", query)["entities"]
    return {entity["sitelinks"]["enwiki"]["title"]: qid for qid, entity in found.items() if "sitelinks" in entity}


def kind_of(tags: dict, source: dict) -> str | None:
    """built, planned or None for what is not the line itself: building sites, platforms, footpaths and side tunnels"""
    if source.get("without") and re.search(source["without"], tags.get("name", "")):
        return None
    way = tags.get("railway") or tags.get("highway") or tags.get("waterway")
    if way == "proposed" or not way and ("proposed:railway" in tags or "proposed" in tags):
        return "planned"
    if way in ("construction", "canal"):
        return "built"
    if way in ("rail", "subway", "light_rail", "tram", "motorway", "trunk", "primary"):
        return "planned" if source.get("shared") else "built"  # tracks of other trains, which it is to use one day
    return "built" if source.get("untagged") else None


def length(line: list) -> float:
    return sum(math.hypot((b[0] - a[0]) * math.cos(math.radians(a[1])), b[1] - a[1]) for a, b in zip(line, line[1:])) * 111


def joined(lines: list) -> list:
    """Pieces that meet become one line, without the points that do not show"""
    from shapely.geometry import LineString
    from shapely.ops import linemerge

    merged = linemerge([LineString(line) for line in lines]) if len(lines) > 1 else LineString(lines[0])
    parts = merged.geoms if merged.geom_type == "MultiLineString" else [merged]
    return [[[round(x, 4), round(y, 4)] for x, y in part.simplify(SIMPLER).coords] for part in parts]


def collect() -> dict[str, dict]:
    by_id = [title for title, source in SOURCES.items() if "wikidata" in source]
    ids = wikidata_ids(by_id)
    numbers = sorted({number for source in SOURCES.values() for number in source.get("relations", [])})
    linked = "".join(f'nwr["wikidata"="{ids[title]}"];' for title in by_id)
    # All in three questions: the server is free, and asks for few
    found = overpass(f"(rel(id:{','.join(map(str, numbers))});{linked})->.a;(.a;rel(r.a);)->.b;.b out body;(way.b;way(r.b););out tags geom;")
    near = "".join(
        f'way(around:{km * 1000},{lat},{lng})[~"^(railway|highway)$"~"."][name~"{name}"];'
        for name, lat, lng, km in (source["named"] for source in SOURCES.values() if "named" in source)
    )
    by_name = overpass(f"({near});out tags geom;")
    ways = {e["id"]: e for e in found if e["type"] == "way" and "geometry" in e}
    relations = {e["id"]: e for e in found if e["type"] == "relation"}

    def named(name: str, lat: float, lng: float, km: float) -> list:
        spot = [lng, lat]
        return [
            way for way in by_name
            if re.search(name, way["tags"]["name"]) and length([spot, [way["geometry"][0]["lon"], way["geometry"][0]["lat"]]]) < km * 1.5
        ]

    def linked_to(qid: str) -> list:
        lines = [way for way in ways.values() if way.get("tags", {}).get("wikidata") == qid]
        return lines + [way for number, e in relations.items() if e["tags"].get("wikidata") == qid for way in ways_of(number)]

    def ways_of(relation: int, seen: tuple = ()) -> list:
        found = []
        for member in relations.get(relation, {}).get("members", []):
            if member["type"] == "way" and "platform" not in member["role"] and member["ref"] in ways:
                found.append(ways[member["ref"]])
            elif member["type"] == "relation" and member["ref"] not in seen:
                found += ways_of(member["ref"], (*seen, relation))
        return found

    routes = {}
    for title, source in SOURCES.items():
        if "named" in source:
            mine = named(*source["named"])
        elif "wikidata" in source:
            mine = linked_to(ids[title])
        else:
            mine = [way for number in source["relations"] for way in ways_of(number)]
        parts = {"built": [], "planned": []}
        for way in {way["id"]: way for way in mine}.values():
            kind = kind_of(way.get("tags", {}), source)
            line = [[point["lon"], point["lat"]] for point in way.get("geometry", [])]
            if kind and len(line) > 1 and line[0] != line[-1]:
                parts[kind].append(line)
        total = {kind: sum(map(length, lines)) for kind, lines in parts.items()}
        if not sum(total.values()):
            print(f"NOTHING: {title}")
            continue
        if total["built"] < 0.1 * total["planned"]:
            parts = {"built": parts["built"] + parts["planned"], "planned": []}
        routes[title] = {kind: joined(lines) for kind, lines in parts.items() if lines}
        print(f"{title}: {total['built']:.0f} km of track or lane, {total['planned']:.0f} km planned")
    return routes


def move_pins(routes: dict[str, dict]) -> None:
    from shapely.geometry import MultiLineString, Point
    from shapely.ops import nearest_points

    places = json.loads(FUTURE.read_text(encoding="utf-8"))
    for title, route in routes.items():
        place = places[title]
        lat, lng = place["at"]
        spot = nearest_points(MultiLineString(route["built"]), Point(lng, lat))[0]
        if length([[lng, lat], [spot.x, spot.y]]) > 0.05:
            print(f"{title}: the pin moves {length([[lng, lat], [spot.x, spot.y]]):.1f} km")
            place |= {"at": [round(spot.y, 5), round(spot.x, 5)], "moved": True}
    lines = (f"{json.dumps(title, ensure_ascii=False)}: {json.dumps(place, ensure_ascii=False)}" for title, place in sorted(places.items()))
    FUTURE.write_text("{\n" + ",\n".join(lines) + "\n}\n", encoding="utf-8", newline="\n")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--move-pins", action="store_true")
    args = parser.parse_args()
    routes = collect()
    note = "Routes (c) OpenStreetMap contributors, Open Database License: https://www.openstreetmap.org/copyright"
    rows = (f"{json.dumps(title, ensure_ascii=False)}: {json.dumps(route, separators=(',', ':'))}" for title, route in sorted(routes.items()))
    OUT.write_text('{"note": ' + json.dumps(note) + ',\n"routes": {\n' + ",\n".join(rows) + "\n}}\n", encoding="utf-8", newline="\n")
    print(f"{len(routes)} of {len(SOURCES)} routes, {OUT.stat().st_size // 1024} KB")
    if args.move_pins:
        move_pins(routes)


if __name__ == "__main__":
    main()
