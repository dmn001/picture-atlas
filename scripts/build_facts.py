"""Collect facts of all places from Wikidata into data/facts.json: height, length, floors, architects, style and so on.

    python scripts/build_facts.py --raw facts.sqlite               ask for what is missing (stop and start again at any
                                                                   time), then make the file
    python scripts/build_facts.py --raw facts.sqlite --offline     only make the file again, from what was collected

--raw is a file of its own outside the repository, with the answers as they came. scripts/build_collections.py reads the kinds
of places from it. There are some 1,400 requests. Wikimedia refuses more than a few a minute from a script that does not say
who runs it: give a contact address with --user-agent, and then --pause 1. data/fact-fixes.json corrects what is wrong there: {"Title": {"height": 330, "length": null}}.
"""

from __future__ import annotations

import argparse
import gzip
import json
import re
import sqlite3
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pipeline.facts import FACTS_FILE  # noqa: E402
from pipeline.place_pages import load_places  # noqa: E402

FIXES_FILE = FACTS_FILE.with_name("fact-fixes.json")
WIKIPEDIA = "https://en.wikipedia.org/w/api.php"
SPARQL = "https://query.wikidata.org/sparql"
KIND, HEIGHT, LENGTH, FLOORS, ARCHITECT, STYLE, ELEVATION, SEATS, DEPTH, AREA = WANTED = "P31 P2048 P2043 P1101 P84 P149 P2044 P1083 P4511 P2046".split()
METERS = {"Q11573": 1, "Q3710": 0.3048, "Q828224": 1000, "Q174728": 0.01, "Q253276": 1609.344, "Q174789": 0.001}
SQUARE_KM = {"Q712226": 1, "Q35852": 0.01, "Q81292": 0.0040468564, "Q25343": 1e-6, "Q232291": 2.589988}
PART, UNTIL = "P518", "P582"  # of only a part of the place, or not any more

# What a number can be. Anything else is a mistake, or of something else: the height of a painting in a church
LIMITS = {"height": (2, 1000), "length": (20, 700_000), "floors": (4, 200), "elevation": (1, 8849), "seats": (500, 300_000), "depth": (1, 1700), "area": (0.01, 1_000_000)}


def ask(agent: str, address: str, query: dict) -> dict:
    for attempt in range(8):
        try:
            request = urllib.request.Request(address, urllib.parse.urlencode({**query, "format": "json"}).encode(), {"User-Agent": agent, "Accept-Encoding": "gzip"})
            with urllib.request.urlopen(request, timeout=80) as answer:
                body = answer.read()
                return json.loads(gzip.decompress(body) if answer.headers.get("Content-Encoding") == "gzip" else body)
        except urllib.error.HTTPError as error:
            print(error, flush=True)
            time.sleep(min(300, int(error.headers.get("Retry-After") or 0)))
        except (OSError, ValueError) as error:
            print(error, flush=True)
        time.sleep(6 * (attempt + 1))
    raise SystemExit("No answer. Start again later to go on")


def find_numbers(db: sqlite3.Connection, titles: list[str], agent: str, pause: float) -> None:
    """The number of each article in Wikidata, such as Q243 for the Eiffel Tower"""
    done = {title for title, in db.execute("select title from numbers")}
    missing = [title for title in titles if title not in done]
    print(f"{len(missing):,} numbers to ask for", flush=True)
    for at in range(0, len(missing), 50):
        part = missing[at:at + 50]
        found = ask(agent, WIKIPEDIA, dict(action="query", prop="pageprops", ppprop="wikibase_item", titles="|".join(part), redirects=1, formatversion=2))["query"]
        numbers = {page["title"]: page.get("pageprops", {}).get("wikibase_item", "") for page in found["pages"]}
        rows = []
        for title in part:
            now = title
            for step in ("normalized", "redirects"):
                now = next((change["to"] for change in found.get(step, []) if change["from"] == now), now)
            rows.append((title, numbers.get(now, "")))
        db.executemany("insert or replace into numbers values (?, ?)", rows)
        db.commit()
        time.sleep(pause)


def collect(db: sqlite3.Connection, agent: str, pause: float) -> None:
    """The facts, 250 places at a time: [value, or number and unit; p if preferred, else n; what it says about it]"""
    wanted = "".join(f"(p:{prop} ps:{prop} psv:{prop})" for prop in WANTED)
    end = lambda answer: answer["value"].split("/")[-1]  # noqa: E731
    while missing := db.execute("select title, qid from numbers where qid != '' and title not in (select title from facts) limit 250").fetchall():
        query = f"""SELECT ?i ?p ?v ?u ?rank ?part ?until WHERE {{ VALUES ?i {{ {" ".join(f"wd:{qid}" for _, qid in missing)} }} VALUES (?p ?ps ?psv) {{ {wanted} }}
            ?i ?p ?s . ?s ?ps ?v ; wikibase:rank ?rank . OPTIONAL {{ ?s ?psv ?n . ?n wikibase:quantityUnit ?u }}
            BIND(EXISTS {{ ?s pq:{PART} [] }} AS ?part) BIND(EXISTS {{ ?s pq:{UNTIL} [] }} AS ?until) }}"""
        found = defaultdict(lambda: defaultdict(list))
        for row in ask(agent, SPARQL, {"query": query})["results"]["bindings"]:
            if row["v"]["type"] == "bnode" or "Deprecated" in row["rank"]["value"]:
                continue
            value = [row["v"]["value"], end(row["u"])] if "u" in row else end(row["v"]) if row["v"]["type"] == "uri" else row["v"]["value"]
            about = [prop for prop, name in ((PART, "part"), (UNTIL, "until")) if row[name]["value"] == "true"]
            found[end(row["i"])][end(row["p"])].append([value, "p" if "Preferred" in row["rank"]["value"] else "n", about])
        db.executemany("insert or replace into facts values (?, ?, ?)", [(title, qid, json.dumps(found.get(qid, {}))) for title, qid in missing])
        db.commit()
        time.sleep(pause)


def find_labels(db: sqlite3.Connection, agent: str, pause: float) -> None:
    wanted = set()
    for claims, in db.execute("select claims from facts"):
        for prop in (KIND, ARCHITECT, STYLE):
            wanted |= {value for value, *_ in json.loads(claims).get(prop, []) if isinstance(value, str) and re.fullmatch(r"Q\d+", value)}
    missing = sorted(wanted - {qid for qid, in db.execute("select qid from labels")})
    print(f"{len(missing):,} names to ask for", flush=True)
    for at in range(0, len(missing), 400):
        part = missing[at:at + 400]
        query = f"""SELECT ?i ?name WHERE {{ VALUES ?i {{ {" ".join(f"wd:{qid}" for qid in part)} }} ?i rdfs:label ?name FILTER(LANG(?name) = "en" || LANG(?name) = "mul") }}"""
        names = {row["i"]["value"].split("/")[-1]: row["name"]["value"] for row in ask(agent, SPARQL, {"query": query})["results"]["bindings"]}
        db.executemany("insert or replace into labels values (?, ?)", [(qid, names.get(qid, "")) for qid in part])
        db.commit()
        time.sleep(pause)


def best(claims: list, units: dict | None) -> float | None:
    """The number of a place: the preferred one if there is one, else the first. In meters or km², or as it is"""
    whole = [claim for claim in claims if isinstance(claim[0], list) and not {PART, UNTIL} & set(claim[2])]  # without "unknown"
    for value, *_ in sorted(whole, key=lambda claim: claim[1] != "p"):
        amount, unit = value
        if units is None:
            return float(amount)
        if unit in units:
            return float(amount) * units[unit]
    return None


def named(claims: list, labels: dict[str, str]) -> list[str]:
    preferred = [claim for claim in claims if claim[1] == "p"] or claims
    found = [labels.get(claim[0], "") for claim in preferred if UNTIL not in claim[2]]
    return list(dict.fromkeys(name for name in found if name and not re.fullmatch(r"Q\d+", name)))


def fact_of(place: dict, claims: dict, labels: dict[str, str]) -> dict:
    nature = place["category"] == "natural"
    kinds = {value for value, *_ in claims.get(KIND, [])}
    heights = bool(kinds & {"Q8502", "Q8072", "Q169358", "Q46831", "Q133056", "Q54050", "Q207326", "Q212057", "Q674775", "Q332614"})  # mountains, volcanoes, passes, hills
    fact = {}
    if nature and heights and ELEVATION in claims:
        fact["elevation"] = best(claims[ELEVATION], METERS)
    if HEIGHT in claims and not heights:
        fact["height"] = best(claims[HEIGHT], METERS)
        if fact["height"] is None:  # often only "of the spire" or "of the statue": then the highest, or the preferred one
            parts = [claim for claim in claims[HEIGHT] if isinstance(claim[0], list) and claim[0][1] in METERS and UNTIL not in claim[2]]
            parts = [claim for claim in parts if claim[1] == "p"] or parts
            fact["height"] = max((float(claim[0][0]) * METERS[claim[0][1]] for claim in parts), default=None)
    if LENGTH in claims and SEATS not in claims and (nature or place["category"] in ("engineering", "modern", "ancient", "castle")):
        fact["length"] = best(claims[LENGTH], METERS)
    if FLOORS in claims and not nature:
        fact["floors"] = best(claims[FLOORS], None)
    if AREA in claims and nature:
        fact["area"] = best(claims[AREA], SQUARE_KM)
    if DEPTH in claims and nature:
        fact["depth"] = best(claims[DEPTH], METERS)
    if SEATS in claims and not nature:
        fact["seats"] = best(claims[SEATS], None)
    # The areas there are often ten or a hundred times too large or small. Only one that fits the length of a lake is right
    if nature and (area := fact.get("area")) and not (fact.get("length") and 0.02 <= area / (fact["length"] / 1000) ** 2 <= 0.6):
        del fact["area"]
    fact = {key: round(value, 2) for key, value in fact.items() if value is not None and LIMITS[key][0] <= value <= LIMITS[key][1]}
    if not nature:
        if 1 <= len(architects := named(claims.get(ARCHITECT, []), labels)) <= 3:
            fact["architects"] = architects
        if styles := named(claims.get(STYLE, []), labels):
            fact["style"] = styles[0]
    return fact


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--raw", type=Path, required=True)
    parser.add_argument("--offline", action="store_true")
    parser.add_argument("--pause", type=float, default=6, help="seconds between requests")
    parser.add_argument("--user-agent", default="landmark-facts/1.0 (Python urllib)")
    options = parser.parse_args()
    db = sqlite3.connect(options.raw)
    db.execute("create table if not exists facts (title text primary key, qid text, claims text)")
    db.execute("create table if not exists numbers (title text primary key, qid text)")
    db.execute("create table if not exists labels (qid text primary key, label text)")
    places = load_places()
    if not options.offline:
        find_numbers(db, sorted(places), options.user_agent, options.pause)
        collect(db, options.user_agent, options.pause)
        find_labels(db, options.user_agent, options.pause)
    labels = dict(db.execute("select qid, label from labels"))
    fixes = json.loads(FIXES_FILE.read_text(encoding="utf-8")) if FIXES_FILE.exists() else {}
    facts = {}
    for title, claims in db.execute("select title, claims from facts order by title"):
        if title in places:
            fact = {**fact_of(places[title], json.loads(claims), labels), **fixes.get(title, {})}
            if fact := {key: value for key, value in fact.items() if value is not None}:
                facts[title] = fact
    rows = ",\n".join(f"{json.dumps(title, ensure_ascii=False)}: {json.dumps(fact, ensure_ascii=False)}" for title, fact in facts.items())
    FACTS_FILE.write_text(f"{{\n{rows}\n}}\n", encoding="utf-8", newline="\n")
    print(f"{len(facts):,} of {len(places):,} places have facts")


if __name__ == "__main__":
    main()
