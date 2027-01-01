"""Regression tests for code-review fixes: high-latitude dedup, structured architect shards,
collection page None-photo guards, Flask route hardening, script intro preservation, and templates."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from pipeline.curate import CuratedLandmark, deduplicate_nearby, haversine_meters
from pipeline.facts import load_facts, shard, shards
from pipeline.place_pages import PlacePages
from scripts.common import preserve_intros, write_countries_json, write_regions_json


def _make_landmark(qid: str, name: str, lat: float, lng: float, score: float, sitelinks: int = 10) -> CuratedLandmark:
    return CuratedLandmark(
        qid=qid,
        name=name,
        description="",
        enwiki_title=name,
        wikipedia_url=f"https://en.wikipedia.org/wiki/{name.replace(' ', '_')}",
        country_qid="Q145",
        lat=lat,
        lng=lng,
        category="historic",
        built=1900,
        demolished=None,
        status="standing",
        is_ruin=False,
        is_unesco=False,
        sitelinks=sitelinks,
        pageviews=1000,
        heritage_boost=1.0,
        score=score,
        themes=[],
    )


class TestHighLatitudeDeduplication(unittest.TestCase):
    def test_merges_east_west_duplicates_at_60n(self):
        # At 60°N, 200 m east-west is ~0.0036° of longitude (~1.6x equatorial 250m cell_deg).
        a = _make_landmark("Q1", "Edinburgh Main", 60.0, 0.0, score=20.0)
        b = _make_landmark("Q2", "Edinburgh Annex", 60.0, 0.0036, score=10.0)
        self.assertLess(haversine_meters(a.lat, a.lng, b.lat, b.lng), 250.0)
        kept = deduplicate_nearby([a, b], radius_meters=250.0)
        self.assertEqual([x.qid for x in kept], ["Q1"])
        self.assertEqual(kept[0].merged_qids, ["Q2"])

    def test_merges_east_west_duplicates_at_75n(self):
        # At 75°N, cos(75°) ~= 0.259, so 200 m east-west is ~0.007° (~3.1x equatorial cell_deg).
        a = _make_landmark("Q1", "Arctic Base", 75.0, 15.0, score=20.0)
        b = _make_landmark("Q2", "Arctic Shed", 75.0, 15.0069, score=10.0)
        self.assertLess(haversine_meters(a.lat, a.lng, b.lat, b.lng), 250.0)
        kept = deduplicate_nearby([a, b], radius_meters=250.0)
        self.assertEqual([x.qid for x in kept], ["Q1"])

    def test_merges_duplicates_across_antimeridian(self):
        # 179.999°E and -179.999°W at equator are ~222 m apart across +/-180°.
        a = _make_landmark("Q1", "West of Date Line", 0.0, 179.999, score=20.0)
        b = _make_landmark("Q2", "East of Date Line", 0.0, -179.999, score=10.0)
        self.assertLess(haversine_meters(a.lat, a.lng, b.lat, b.lng), 250.0)
        kept = deduplicate_nearby([a, b], radius_meters=250.0)
        self.assertEqual([x.qid for x in kept], ["Q1"])

    def test_keeps_distant_points_at_60n(self):
        a = _make_landmark("Q1", "North Place A", 60.0, 0.0, score=20.0)
        b = _make_landmark("Q2", "North Place B", 60.0, 0.01, score=10.0)
        self.assertGreater(haversine_meters(a.lat, a.lng, b.lat, b.lng), 500.0)
        kept = deduplicate_nearby([a, b], radius_meters=250.0)
        self.assertEqual({x.qid for x in kept}, {"Q1", "Q2"})


class TestStructuredArchitectShards(unittest.TestCase):
    def test_firms_with_commas_and_and_are_preserved_in_shards(self):
        raw = load_facts()
        files = shards()
        som_titles = [t for t, f in raw.items() if "Skidmore, Owings and Merrill" in f.get("architects", [])]
        foster_titles = [t for t, f in raw.items() if "Foster and Partners" in f.get("architects", [])]
        self.assertGreater(len(som_titles), 50)
        self.assertGreater(len(foster_titles), 20)

        checked = 0
        for title in som_titles[:10]:
            bucket = files[shard(title)]
            if any(w.startswith("designed by ") for w in bucket.get(title, [])):
                self.assertIn("Skidmore, Owings and Merrill", bucket["_a"][title])
                checked += 1
        self.assertGreater(checked, 0)

        checked_foster = 0
        for title in foster_titles[:10]:
            bucket = files[shard(title)]
            if any(w.startswith("designed by ") for w in bucket.get(title, [])):
                self.assertIn("Foster and Partners", bucket["_a"][title])
                checked_foster += 1
        self.assertGreater(checked_foster, 0)


class TestCollectionNullPhotoGuard(unittest.TestCase):
    def test_collection_pages_handle_missing_cover_photo(self):
        pages = PlacePages()
        first = pages.collections[0]
        cover_title = pages.by_id[first["coverId"]]
        original = pages.pages[cover_title]
        try:
            pages.pages[cover_title] = {**original, "photo": None}
            col_html = pages.render_collection(first["slug"])
            self.assertIsNotNone(col_html)
            self.assertIn("preview.jpg", col_html)
            all_html = pages.render_collections()
            self.assertIn(first["slug"], all_html)
        finally:
            pages.pages[cover_title] = original


class TestFlaskAndTemplateHardening(unittest.TestCase):
    def test_unknown_atlas_borders_returns_404(self):
        import app as web

        client = web.app.test_client()
        res = client.get("/api/atlas/mars/borders")
        self.assertEqual(res.status_code, 404)
        self.assertEqual(res.get_json(), {"error": "Unknown atlas"})

    def test_photos_endpoint_works_via_shared_helper(self):
        import app as web

        client = web.app.test_client()
        res = client.get("/api/atlas/world/photos/france")
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertIsInstance(data, dict)
        self.assertGreater(len(data), 50)
        self.assertEqual(client.get("/api/atlas/world/photos/atlantis").status_code, 404)

    def test_templates_guard_decode_uri_component(self):
        root = Path(__file__).resolve().parent.parent
        for name in ("place.html", "places.html"):
            text = (root / "templates" / name).read_text(encoding="utf-8")
            self.assertIn("try {", text, name)
            self.assertIn("decodeURIComponent(map)", text, name)

    def test_shared_atlas_config_loaded_by_app_and_facts(self):
        import app as web
        from pipeline.facts import STYLE_MERGES

        cfg = json.loads((web.DATA_DIR / "atlas-config.json").read_text(encoding="utf-8"))
        for atlas in ("world", "us", "uk", "vegas"):
            self.assertIn(atlas, web.ATLAS_CONFIG)
            self.assertEqual(web.ATLAS_CONFIG[atlas]["title"], cfg["atlases"][atlas]["title"])
        self.assertEqual(STYLE_MERGES, cfg["styleMerges"])
        self.assertEqual(web.NEW_YEARS, cfg["newYears"])


class TestScriptIntroPreservation(unittest.TestCase):
    def test_preserve_intros_flat_and_nested(self):
        with tempfile.TemporaryDirectory() as tmp:
            countries_path = Path(tmp) / "countries.json"
            write_countries_json(
                countries_path,
                {"france": {"name": "France", "intro": "France is in Western Europe."}},
            )
            rebuilt = {"france": {"name": "France"}, "spain": {"name": "Spain", "intro": "Fresh intro."}}
            kept = preserve_intros(rebuilt, countries_path, nested=False)
            self.assertEqual(kept, 1)
            self.assertEqual(rebuilt["france"]["intro"], "France is in Western Europe.")
            self.assertEqual(rebuilt["spain"]["intro"], "Fresh intro.")

            regions_path = Path(tmp) / "regions.json"
            write_regions_json(
                regions_path,
                {"uk": {"kent": {"name": "Kent", "intro": "Kent is a county in South East England."}}},
            )
            rebuilt_regions = {"uk": {"kent": {"name": "Kent"}}}
            kept_regions = preserve_intros(rebuilt_regions, regions_path, nested=True)
            self.assertEqual(kept_regions, 1)
            self.assertEqual(rebuilt_regions["uk"]["kent"]["intro"], "Kent is a county in South East England.")


if __name__ == "__main__":
    unittest.main()
