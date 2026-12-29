"""Collect the facts for the card of each region inside a split country into static/regions.json,
from Wikipedia and Wikidata (CC0).

For every region of the 17 split countries (US states, UK counties, Canadian provinces, French
regions, German states, etc.): its name, Wikipedia article, flag (or coat of arms), capital,
population with its year, and area. The introduction is not stored: the app asks Wikipedia for it,
just like for countries and landmarks.

    python scripts/build_regions.py [--dry-run]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import time
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
OUT = ROOT / "static" / "regions.json"
AGENT = "PictureAtlas/1.0 (https://pictureatlas.org)"

# Expected Wikidata country QIDs (P17) for validation
COUNTRY_QIDS = {
    "australia": {"Q408"},
    "brazil": {"Q155"},
    "canada": {"Q16"},
    "china": {"Q148"},
    "france": {"Q142"},
    "germany": {"Q183"},
    "india": {"Q668"},
    "indonesia": {"Q252"},
    "iran": {"Q794"},
    "italy": {"Q38"},
    "japan": {"Q17"},
    "mexico": {"Q96"},
    "russia": {"Q159"},
    "spain": {"Q29"},
    "turkey": {"Q43"},
    "uk": {"Q145"},
    "us": {"Q30"},
}

# Explicit Wikipedia article overrides where the plain name would hit a city, country, or disambiguation page
ARTICLES: dict[tuple[str, str], str] = {
    # Australia
    ("australia", "victoria"): "Victoria (state)",
    # Brazil
    ("brazil", "acre"): "Acre (state)",
    ("brazil", "amazonas"): "Amazonas (Brazilian state)",
    ("brazil", "federal-district"): "Federal District (Brazil)",
    ("brazil", "parana"): "Paraná (state)",
    ("brazil", "rio-de-janeiro"): "Rio de Janeiro (state)",
    ("brazil", "santa-catarina"): "Santa Catarina (state)",
    ("brazil", "sao-paulo"): "São Paulo (state)",
    # China
    ("china", "tibet"): "Tibet Autonomous Region",
    # France
    ("france", "brittany"): "Brittany (administrative region)",
    ("france", "normandy"): "Normandy (administrative region)",
    ("france", "corsica"): "Corsica",
    # Germany
    ("germany", "bremen"): "Bremen (state)",
    # India
    ("india", "jammu-and-kashmir"): "Jammu and Kashmir (union territory)",
    ("india", "puducherry"): "Puducherry (union territory)",
    ("india", "punjab"): "Punjab, India",
    # Indonesia
    ("indonesia", "maluku"): "Maluku (province)",
    ("indonesia", "papua"): "Papua (province)",
    ("indonesia", "west-papua"): "West Papua (province)",
    ("indonesia", "yogyakarta"): "Special Region of Yogyakarta",
    # Italy
    ("italy", "trentino-alto-adige"): "Trentino-Alto Adige/Südtirol",
    # Japan
    ("japan", "chubu"): "Chūbu region",
    ("japan", "chugoku"): "Chūgoku region",
    ("japan", "hokkaido"): "Hokkaido",
    ("japan", "kansai"): "Kansai region",
    ("japan", "kanto"): "Kantō region",
    ("japan", "kyushu"): "Kyushu",
    ("japan", "okinawa"): "Okinawa Prefecture",
    ("japan", "shikoku"): "Shikoku",
    ("japan", "tohoku"): "Tōhoku region",
    # Mexico
    ("mexico", "aguascalientes"): "Aguascalientes (state)",
    ("mexico", "campeche"): "Campeche (state)",
    ("mexico", "chihuahua"): "Chihuahua (state)",
    ("mexico", "colima"): "Colima (state)",
    ("mexico", "durango"): "Durango (state)",
    ("mexico", "guanajuato"): "Guanajuato (state)",
    ("mexico", "hidalgo"): "Hidalgo (state)",
    ("mexico", "mexico-city"): "Mexico City",
    ("mexico", "oaxaca"): "Oaxaca",
    ("mexico", "puebla"): "Puebla (state)",
    ("mexico", "queretaro"): "Querétaro",
    ("mexico", "san-luis-potosi"): "San Luis Potosí (state)",
    ("mexico", "state-of-mexico"): "State of Mexico",
    ("mexico", "tlaxcala"): "Tlaxcala",
    ("mexico", "veracruz"): "Veracruz",
    ("mexico", "zacatecas"): "Zacatecas",
    # Russia (republics, autonomous okrugs, federal cities)
    ("russia", "adygea"): "Adygea",
    ("russia", "altai-krai"): "Altai Krai",
    ("russia", "altai-republic"): "Altai Republic",
    ("russia", "bashkortostan"): "Bashkortostan",
    ("russia", "buryatia"): "Buryatia",
    ("russia", "chechnya"): "Chechnya",
    ("russia", "chukotka"): "Chukotka Autonomous Okrug",
    ("russia", "chuvashia"): "Chuvashia",
    ("russia", "dagestan"): "Dagestan",
    ("russia", "ingushetia"): "Ingushetia",
    ("russia", "jewish-autonomous-oblast"): "Jewish Autonomous Oblast",
    ("russia", "kabardino-balkaria"): "Kabardino-Balkaria",
    ("russia", "kalmykia"): "Kalmykia",
    ("russia", "karachay-cherkessia"): "Karachay-Cherkessia",
    ("russia", "karelia"): "Republic of Karelia",
    ("russia", "khakassia"): "Khakassia",
    ("russia", "khanty-mansi"): "Khanty-Mansi Autonomous Okrug",
    ("russia", "komi-republic"): "Komi Republic",
    ("russia", "leningrad-oblast"): "Leningrad Oblast",
    ("russia", "mari-el"): "Mari El",
    ("russia", "mordovia"): "Mordovia",
    ("russia", "moscow"): "Moscow",
    ("russia", "moscow-oblast"): "Moscow Oblast",
    ("russia", "nenets"): "Nenets Autonomous Okrug",
    ("russia", "north-ossetia"): "North Ossetia–Alania",
    ("russia", "saint-petersburg"): "Saint Petersburg",
    ("russia", "sakha-republic"): "Sakha Republic",
    ("russia", "tatarstan"): "Tatarstan",
    ("russia", "tuva"): "Tuva",
    ("russia", "udmurtia"): "Udmurtia",
    ("russia", "yamalo-nenets"): "Yamalo-Nenets Autonomous Okrug",
    # Spain
    ("spain", "basque-country"): "Basque Country (autonomous community)",
    ("spain", "galicia"): "Galicia (Spain)",
    ("spain", "la-rioja"): "La Rioja (Spain)",
    ("spain", "madrid"): "Community of Madrid",
    ("spain", "murcia"): "Region of Murcia",
    # UK
    ("uk", "aberdeen-city"): "Aberdeen",
    ("uk", "angus"): "Angus, Scotland",
    ("uk", "antrim"): "County Antrim",
    ("uk", "armagh"): "County Armagh",
    ("uk", "city-of-edinburgh"): "Edinburgh",
    ("uk", "down"): "County Down",
    ("uk", "dundee-city"): "Dundee",
    ("uk", "durham"): "County Durham",
    ("uk", "fermanagh"): "County Fermanagh",
    ("uk", "glasgow-city"): "Glasgow",
    ("uk", "gwent"): "Gwent (county)",
    ("uk", "highland"): "Highland (council area)",
    ("uk", "londonderry"): "County Londonderry",
    ("uk", "orkney-islands"): "Orkney",
    ("uk", "outer-hebrides"): "Outer Hebrides",
    ("uk", "outer-hebrides-eilean-siar"): "Outer Hebrides",
    ("uk", "shetland-islands"): "Shetland",
    ("uk", "stirling"): "Stirling (council area)",
    ("uk", "tyrone"): "County Tyrone",
    ("uk", "west-midlands"): "West Midlands (county)",
    # US
    ("us", "district-of-columbia"): "Washington, D.C.",
    ("us", "georgia"): "Georgia (U.S. state)",
    ("us", "new-york"): "New York (state)",
    ("us", "washington"): "Washington (state)",
}

CAPITALS: dict[tuple[str, str], str] = {
    ("spain", "castile-and-leon"): "Valladolid",
    ("turkey", "istanbul"): "Istanbul",
    ("us", "alaska"): "Juneau",
}


def guess_article(atlas: str, slug: str, name: str) -> str:
    if (atlas, slug) in ARTICLES:
        return ARTICLES[(atlas, slug)]
    if atlas == "turkey":
        return f"{name} Province"
    if atlas == "iran":
        return f"{name} province"
    if atlas == "russia":
        if any(word in name for word in ("Krai", "Republic", "Oblast")):
            return name
        return f"{name} Oblast"
    return name


def ask(host: str, **query) -> dict:
    url = f"https://{host}/w/api.php?format=json&maxlag=5&{urllib.parse.urlencode(query)}"
    for wait in (2, 5, 10, None):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": AGENT}), timeout=60) as answer:
                doc = json.loads(answer.read())
            if "error" not in doc:
                return doc
            problem = doc["error"].get("info")
        except OSError as error:
            problem = error
        if wait is None:
            raise SystemExit(f"Nothing written: {host} does not answer: {problem}")
        time.sleep(wait)


def resolve_wiki(titles: list[str]) -> dict[str, tuple[str, str | None, bool]]:
    """Map requested title -> (canonical enwiki title, Wikidata QID, is_disambiguation)."""
    found: dict[str, tuple[str, str | None, bool]] = {}
    unique = sorted(set(titles))
    for i in range(0, len(unique), 50):
        batch = unique[i : i + 50]
        doc = ask(
            "en.wikipedia.org",
            action="query",
            titles="|".join(batch),
            prop="pageprops",
            ppprop="wikibase_item|disambiguation",
            redirects=1,
        )["query"]
        norm = {row["from"]: row["to"] for row in doc.get("normalized", [])}
        redir = {row["from"]: row["to"] for row in doc.get("redirects", [])}
        pages = {}
        for page in doc["pages"].values():
            if "missing" not in page:
                pp = page.get("pageprops", {})
                pages[page["title"]] = (pp.get("wikibase_item"), "disambiguation" in pp)
        for req in batch:
            cur = req
            for _ in range(5):
                cur = norm.get(cur, cur)
                cur = redir.get(cur, cur)
            if cur in pages:
                found[req] = (cur, pages[cur][0], pages[cur][1])
        time.sleep(0.35)
    return found


def entities(ids: list[str], props: str) -> dict:
    found = {}
    ids = sorted(set(ids))
    for i in range(0, len(ids), 50):
        found |= ask(
            "www.wikidata.org",
            action="wbgetentities",
            ids="|".join(ids[i : i + 50]),
            props=props,
            languages="en",
            sitefilter="enwiki",
        )["entities"]
        time.sleep(0.25)
    return found


def best(claims: dict, prop: str) -> list:
    rows = [
        c
        for c in claims.get(prop, [])
        if c["rank"] != "deprecated"
        and "P582" not in c.get("qualifiers", {})
        and c["mainsnak"].get("datavalue")
    ]
    return [c for c in rows if c["rank"] == "preferred"] or rows


def value(claim: dict):
    return claim["mainsnak"]["datavalue"]["value"]


def year(claim: dict) -> int:
    times = claim.get("qualifiers", {}).get("P585", [])
    return int(times[0]["datavalue"]["value"]["time"][1:5]) if times and times[0].get("datavalue") else 0


def commons_path(name: str) -> str:
    name = name.replace(" ", "_")
    sum_ = hashlib.md5(name.encode()).hexdigest()
    return f"{sum_[:2]}/{urllib.parse.quote(name)}"


def load_all_regions() -> list[tuple[str, dict]]:
    items: list[tuple[str, dict]] = []
    for atlas in sorted(COUNTRY_QIDS):
        idx_file = DATA_DIR / "uk" / "counties_index.json" if atlas == "uk" else DATA_DIR / atlas / "regions_index.json"
        doc = json.loads(idx_file.read_text(encoding="utf-8"))
        rows = doc.get("counties") if atlas == "uk" else doc.get("regions")
        for r in rows:
            items.append((atlas, r))
    return items


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", type=Path, default=OUT)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    regions = load_all_regions()
    requests = [(atlas, r, guess_article(atlas, r["slug"], r["name"])) for atlas, r in regions]
    wiki = resolve_wiki([title for _, _, title in requests])

    missing = [(a, r["slug"], t) for a, r, t in requests if t not in wiki or not wiki[t][1]]
    disambig = [(a, r["slug"], t, wiki[t][0]) for a, r, t in requests if t in wiki and wiki[t][2]]
    if missing:
        print(f"MISSING ({len(missing)}):", missing[:30])
    if disambig:
        print(f"DISAMBIGUATION ({len(disambig)}):", disambig[:30])

    qids = [wiki[t][1] for _, _, t in requests if t in wiki and wiki[t][1]]
    wd = entities(qids, "claims|labels|sitelinks")
    print(f"Read {len(wd)} Wikidata entities", flush=True)

    capital_ids = [
        value(c)["id"]
        for e in wd.values()
        for c in best(e.get("claims", {}), "P36")
        if isinstance(value(c), dict) and "id" in value(c)
    ]
    named = entities(capital_ids, "labels")
    label = lambda q: named.get(q, {}).get("labels", {}).get("en", {}).get("value", "")  # noqa: E731

    wrong_country = []
    out: dict[str, dict[str, dict]] = {}
    stats = {"total": 0, "flag": 0, "arms": 0, "capital": 0, "people": 0}

    for atlas, r, guessed in requests:
        slug = r["slug"]
        title, qid, _ = wiki.get(guessed, (guessed, None, False))
        e = wd.get(qid, {}) if qid else {}
        claims = e.get("claims", {})

        countries = {
            value(c)["id"]
            for c in claims.get("P17", [])
            if c["rank"] != "deprecated" and c["mainsnak"].get("datavalue") and isinstance(value(c), dict)
        }
        if countries and not (countries & COUNTRY_QIDS[atlas]):
            wrong_country.append((atlas, slug, guessed, title, qid, sorted(countries)))

        capitals = [label(value(c)["id"]) for c in best(claims, "P36") if isinstance(value(c), dict) and "id" in value(c)]
        capital = CAPITALS.get((atlas, slug)) or " and ".join(dict.fromkeys(c for c in capitals if c)) or None

        flag = next((value(c) for c in best(claims, "P41") if isinstance(value(c), str)), None)
        arms = None if flag else next((value(c) for c in best(claims, "P94") if isinstance(value(c), str)), None)

        all_counts = [
            c
            for c in claims.get("P1082", [])
            if c["rank"] != "deprecated" and c["mainsnak"].get("datavalue")
        ]
        counts = [c for c in all_counts if "P518" not in c.get("qualifiers", {})] or all_counts
        latest = max(counts, key=lambda c: (year(c), c["rank"] == "preferred"), default=None)
        people = None
        if latest:
            amt = int(float(value(latest)["amount"]))
            yr = year(latest)
            people = [amt, yr] if yr else [amt]

        row = {
            k: v
            for k, v in {
                "name": r["name"],
                "article": title,
                "flag": commons_path(flag) if flag else None,
                "arms": commons_path(arms) if arms else None,
                "capital": capital,
                "people": people,
                "area": r.get("area"),
            }.items()
            if v is not None
        }
        out.setdefault(atlas, {})[slug] = row
        stats["total"] += 1
        for k in ("flag", "arms", "capital", "people"):
            if k in row:
                stats[k] += 1

    print("Stats:", stats)
    if wrong_country:
        print(f"WRONG COUNTRY ({len(wrong_country)}):")
        for item in wrong_country:
            print(" ", item)

    if args.dry_run:
        print("Dry run: nothing written")
        return

    parts = []
    for atlas, reg_map in out.items():
        inner = ",\n".join(
            f"  {json.dumps(slug)}: {json.dumps(row, ensure_ascii=False, separators=(',', ':'))}"
            for slug, row in reg_map.items()
        )
        parts.append(f"{json.dumps(atlas)}: {{\n{inner}\n}}")
    args.out.write_text("{\n" + ",\n".join(parts) + "\n}\n", encoding="utf-8", newline="\n")
    print(f"Wrote {args.out} ({args.out.stat().st_size:,} bytes)")


if __name__ == "__main__":
    main()
