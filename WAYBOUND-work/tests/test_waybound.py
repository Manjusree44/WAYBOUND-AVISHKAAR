"""Automated tests for WAYBOUND data storage, discovery, recommendations, and verification."""

from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import discovery
import storage
import verify_data
from fastapi import FastAPI
from fastapi.testclient import TestClient
from app.routers.submissions import router as submissions_router
from app.services.submission_service import SubmissionStore, get_store


class WayboundDiscoveryTests(unittest.TestCase):
    def test_step1_to_3_counts(self) -> None:
        places = discovery.load_destinations()
        safe = discovery.safe_places(places)
        self.assertEqual(len(places), 45)
        self.assertEqual(len(safe), 13)
        self.assertEqual(len(discovery.filter_places(places, state="Telangana")), 21)
        self.assertEqual(len(discovery.filter_places(safe, state="Telangana")), 7)
        self.assertEqual(len(discovery.load_food()), 15)
        self.assertEqual(len(discovery.load_crafts()), 20)
        self.assertEqual(len(discovery.load_experiences()), 13)
        self.assertEqual(len(discovery.load_gi_products()), 40)
        self.assertEqual(len(discovery.load_media_assets()), 12)
        self.assertEqual(len(discovery.load_sources_reference()), 321)

    def test_filtering_and_search(self) -> None:
        hyderabad_foods = discovery.filter_food(discovery.load_food(), district="Hyderabad", gi_only=True)
        self.assertTrue(any(f["food_id"] == "FOD-TG-0001" for f in hyderabad_foods))

        results = discovery.search_all("Pembarthi", safe_only=True)
        self.assertEqual([d["destination_id"] for d in results["destinations"]], ["DST-TG-0001"])
        self.assertEqual([c["craft_id"] for c in results["crafts"]], ["CRF-TG-0001"])
        self.assertEqual([e["experience_id"] for e in results["experiences"]], ["CEX-TG-0001"])

    def test_relationships_and_nearby_recommendations(self) -> None:
        related = discovery.things_at("DST-TG-0001")
        self.assertEqual(len(related["crafts"]), 1)
        self.assertEqual(len(related["experiences"]), 1)
        self.assertGreaterEqual(len(related["gi_products"]), 1)
        self.assertGreaterEqual(len(related["sources"]), 1)
        self.assertGreaterEqual(len(related["statewide_food"]), 1)

        recs = discovery.recommend_nearby("DST-TG-0001", radius_km=120, limit=5, safe_only=True)
        self.assertTrue(len(recs) >= 1)
        self.assertTrue(all(r["destination_id"] != "DST-TG-0001" for r in recs))
        self.assertEqual(recs, sorted(recs, key=lambda r: r["distance_km"]))

        border_recs = discovery.recommend_nearby(
            "DST-AP-0004", radius_km=150, limit=5, safe_only=True, same_state_only=True
        )
        self.assertTrue(len(border_recs) >= 1)

        details = discovery.get_destination_details("DST-TG-0001")
        self.assertIsNotNone(details)
        self.assertEqual(details["destination"]["name"], "Pembarthi")

    def test_json_and_sqlite_build(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            json_files = storage.export_json(data_dir="data", out_dir=tmp_path / "json")
            self.assertIn("bundle", json_files)
            bundle = json.loads((tmp_path / "json" / "waybound_data.json").read_text(encoding="utf-8"))
            self.assertEqual(bundle["counts"]["destinations"], 45)
            self.assertEqual(bundle["counts"]["food"], 15)
            self.assertEqual(bundle["counts"]["sources_reference"], 321)

            db_path = storage.build_sqlite(data_dir="data", db_path=tmp_path / "waybound.db")
            conn = storage.get_connection(db_path)
            try:
                safe_count = conn.execute(
                    "SELECT COUNT(*) FROM destinations "
                    "WHERE record_kind = 'point_destination' "
                    "AND verification_status = 'verified_official_source'"
                ).fetchone()[0]
                self.assertEqual(safe_count, 13)
                source_reference_count = conn.execute(
                    "SELECT COUNT(*) FROM sources_reference"
                ).fetchone()[0]
                self.assertEqual(source_reference_count, 321)
                joined = conn.execute(
                    "SELECT c.craft_name FROM crafts c "
                    "JOIN destinations d ON c.destination_id = d.destination_id "
                    "WHERE d.destination_id = 'DST-TG-0001'"
                ).fetchall()
                self.assertEqual(len(joined), 1)
            finally:
                conn.close()

    def test_verification_audit_passes(self) -> None:
        report = verify_data.verify_all(data_dir="data", write_report=False)
        self.assertTrue(report["all_checks_passed"], msg=str(report))
        self.assertEqual(report["counts"]["destinations_safe"], 13)

    def test_submission_approval_is_public_but_unverified(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = SubmissionStore(
                Path(tmp) / "submissions.db",
                legacy_path=Path(tmp) / "legacy-submissions.json",
            )
            app = FastAPI()
            app.include_router(submissions_router)
            app.dependency_overrides[get_store] = lambda: store
            with patch.dict(os.environ, {"ADMIN_TOKEN": "integration-test-token"}):
                client = TestClient(app)
                created = client.post("/api/submissions", json={
                    "name": "Community Test Point",
                    "description": "A community-suggested destination.",
                    "submission_type": "destination",
                    "state": "Telangana",
                    "district": "Hyderabad",
                    "latitude": 17.385,
                    "longitude": 78.4867,
                    "source": "https://example.org/community-source",
                })
                self.assertEqual(created.status_code, 201)
                submission_id = created.json()["id"]
                self.assertEqual(created.json()["status"], "pending")
                self.assertEqual(client.get("/api/submissions/approved").json(), [])

                approved = client.patch(
                    f"/api/submissions/{submission_id}/approve",
                    headers={"X-Admin-Token": "integration-test-token"},
                )
                self.assertEqual(approved.status_code, 200)
                public = client.get("/api/submissions/approved").json()
                self.assertEqual(public[0]["id"], submission_id)
                self.assertEqual(public[0]["status"], "approved")

                approved_store_record = public[0]
                self.assertEqual(
                    approved_store_record["verification_status"],
                    "community_approved_unverified",
                )
                self.assertIs(approved_store_record["verified"], False)


if __name__ == "__main__":
    unittest.main()
