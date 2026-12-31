"""Shared helpers for data-collection scripts (Wikidata/Wikimedia API, Commons paths, JSON writers)."""

from __future__ import annotations

import hashlib
import json
import time
import urllib.parse
import urllib.request
from pathlib import Path

AGENT = "PictureAtlas/1.0 (https://pictureatlas.org)"


def ask(host: str, *, agent: str = AGENT, **query) -> dict:
    url = f"https://{host}/w/api.php?format=json&maxlag=5&{urllib.parse.urlencode(query)}"
    for wait in (2, 5, 10, None):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": agent}), timeout=60) as answer:
                doc = json.loads(answer.read())
            if "error" not in doc:
                return doc
            problem = doc["error"].get("info")
        except OSError as error:
            problem = error
        if wait is None:
            raise SystemExit(f"Nothing written: {host} does not answer: {problem}")
        time.sleep(wait)


def entities(ids: list[str], props: str, *, sleep: float = 0.3, agent: str = AGENT) -> dict:
    found = {}
    unique = sorted(set(ids))
    for i in range(0, len(unique), 50):
        found |= ask(
            "www.wikidata.org",
            agent=agent,
            action="wbgetentities",
            ids="|".join(unique[i : i + 50]),
            props=props,
            languages="en",
            sitefilter="enwiki",
        )["entities"]
        if sleep > 0:
            time.sleep(sleep)
    return found


def best(claims: dict, prop: str) -> list:
    """The values that hold now: the preferred ones if there are any, and none that have ended."""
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
    """Where Commons keeps a file: a folder from its checksum, then the name, as in data/photos.json."""
    name = name.replace(" ", "_")
    sum_ = hashlib.md5(name.encode()).hexdigest()
    return f"{sum_[:2]}/{urllib.parse.quote(name)}"


def preserve_intros(rows: dict, existing_path: Path, *, nested: bool = False) -> int:
    """Copy cached `intro` fields from an existing countries.json / regions.json into `rows`."""
    if not existing_path.exists():
        return 0
    existing = json.loads(existing_path.read_text(encoding="utf-8"))
    kept = 0
    if nested:
        for atlas, reg_map in rows.items():
            old_map = existing.get(atlas, {})
            for slug, row in reg_map.items():
                if not row.get("intro") and (intro := old_map.get(slug, {}).get("intro")):
                    row["intro"] = intro
                    kept += 1
    else:
        for slug, row in rows.items():
            if not row.get("intro") and (intro := existing.get(slug, {}).get("intro")):
                row["intro"] = intro
                kept += 1
    return kept


def write_countries_json(path: Path, rows: dict[str, dict]) -> None:
    text = ",\n".join(
        f"{json.dumps(slug)}: {json.dumps(row, ensure_ascii=False, separators=(',', ':'))}"
        for slug, row in rows.items()
    )
    path.write_text("{\n" + text + "\n}\n", encoding="utf-8", newline="\n")


def write_regions_json(path: Path, rows: dict[str, dict[str, dict]]) -> None:
    parts = []
    for atlas, reg_map in rows.items():
        inner = ",\n".join(
            f"  {json.dumps(slug)}: {json.dumps(row, ensure_ascii=False, separators=(',', ':'))}"
            for slug, row in reg_map.items()
        )
        parts.append(f"{json.dumps(atlas)}: {{\n{inner}\n}}")
    path.write_text("{\n" + ",\n".join(parts) + "\n}\n", encoding="utf-8", newline="\n")
