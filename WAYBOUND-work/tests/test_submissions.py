"""Community submission workflow tests."""

import json
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.routers.submissions import router
from app.services.submission_service import SubmissionStore, get_store

ADMIN_HEADERS = {"X-Admin-Token": "test-admin-token"}


def make_client(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("ADMIN_TOKEN", "test-admin-token")
    store = SubmissionStore(
        tmp_path / "submissions.db",
        legacy_path=tmp_path / "legacy-submissions.json",
    )
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_store] = lambda: store
    return TestClient(app), store


DESTINATION = {
    "name": "Gandikota",
    "description": "A historic fort above the Pennar gorge.",
    "submission_type": "destination",
    "state": "Andhra Pradesh",
    "district": "YSR Kadapa",
    "latitude": 14.813433,
    "longitude": 78.284757,
    "source": "https://kadapa.ap.gov.in/tourist-place/gandikota/",
}

TYPE_SPECIFIC_SUBMISSIONS = [
    {
        "submission_type": "destination",
        "category": "Heritage",
    },
    {
        "submission_type": "food",
        "origin_place": "Test village",
        "ingredients": "Rice and jaggery",
        "cultural_significance": "Illustrative local tradition",
        "gi_id": "GI-0002",
        "destination_id": "DST-TG-0001",
    },
    {
        "submission_type": "craft",
        "origin_place": "Test village",
        "destination_id": "DST-TG-0001",
        "gi_id": "GI-0140",
        "materials": "Brass",
        "techniques_process": "Hand casting",
        "products": "Decorative items",
        "artisan_community": "Local artisans",
    },
    {
        "submission_type": "cultural_experience",
        "experience_type": "Performance",
        "destination_id": "DST-TG-0001",
        "craft_id": "CRF-TG-0001",
        "months_or_season": "Winter",
        "availability_status": "Unconfirmed",
        "availability_note": "Contact provider",
        "price": "Ask provider",
    },
]


def test_submit_approve_reject_and_persist(tmp_path: Path, monkeypatch):
    client, store = make_client(tmp_path, monkeypatch)
    created = client.post("/api/submissions", json=DESTINATION)
    assert created.status_code == 201
    submission_id = created.json()["id"]
    assert created.json()["status"] == "pending"
    assert client.get("/api/submissions/approved").json() == []

    approved = client.patch(
        f"/api/submissions/{submission_id}/approve", headers=ADMIN_HEADERS
    )
    assert approved.status_code == 200
    assert approved.json()["status"] == "approved"
    assert client.get(
        "/api/submissions/pending", headers=ADMIN_HEADERS
    ).json() == []
    assert client.get("/api/submissions/approved").json()[0]["id"] == submission_id

    reloaded = SubmissionStore(store.path, legacy_path=store.legacy_path)
    assert reloaded.list_by_status("approved")[0]["id"] == submission_id


def test_rejected_submission_is_not_public(tmp_path: Path, monkeypatch):
    client, _ = make_client(tmp_path, monkeypatch)
    created = client.post("/api/submissions", json=DESTINATION)
    submission_id = created.json()["id"]
    rejected = client.patch(
        f"/api/submissions/{submission_id}/reject", headers=ADMIN_HEADERS
    )
    assert rejected.status_code == 200
    assert rejected.json()["status"] == "rejected"
    assert client.get("/api/submissions/approved").json() == []


def test_invalid_coordinates_and_status_are_rejected(tmp_path: Path, monkeypatch):
    client, _ = make_client(tmp_path, monkeypatch)
    invalid = client.post("/api/submissions", json={**DESTINATION, "longitude": None})
    assert invalid.status_code == 422
    forbidden = client.post("/api/submissions", json={**DESTINATION, "status": "approved"})
    assert forbidden.status_code == 422


def test_type_specific_fields_are_preserved_through_submission_lifecycle(
    tmp_path: Path, monkeypatch
):
    client, store = make_client(tmp_path, monkeypatch)

    for index, type_fields in enumerate(TYPE_SPECIFIC_SUBMISSIONS):
        created = client.post(
            "/api/submissions",
            json={**DESTINATION, **type_fields},
        )
        assert created.status_code == 201
        submission_id = created.json()["id"]
        for field, value in type_fields.items():
            assert created.json()[field] == value

        pending = next(
            record
            for record in client.get(
                "/api/submissions/pending", headers=ADMIN_HEADERS
            ).json()
            if record["id"] == submission_id
        )
        for field, value in type_fields.items():
            assert pending[field] == value

        action = "approve" if index % 2 == 0 else "reject"
        changed = client.patch(
            f"/api/submissions/{submission_id}/{action}", headers=ADMIN_HEADERS
        )
        assert changed.status_code == 200
        assert changed.json()["status"] == (
            "approved" if action == "approve" else "rejected"
        )
        for field, value in type_fields.items():
            assert changed.json()[field] == value

        status = "approved" if action == "approve" else "rejected"
        stored = next(
            record
            for record in store.list_by_status(status)
            if record["id"] == submission_id
        )
        for field, value in type_fields.items():
            assert stored[field] == value

        if action == "approve":
            public = next(
                record
                for record in client.get("/api/submissions/approved").json()
                if record["id"] == submission_id
            )
            for field, value in type_fields.items():
                assert public[field] == value


def test_type_specific_fields_for_other_submission_types_are_rejected(
    tmp_path: Path, monkeypatch
):
    client, _ = make_client(tmp_path, monkeypatch)
    invalid_payloads = [
        {**DESTINATION, "submission_type": "food", "materials": "Brass"},
        {**DESTINATION, "submission_type": "craft", "ingredients": "Rice"},
        {**DESTINATION, "submission_type": "cultural_experience", "category": "Heritage"},
        {**DESTINATION, "unexpected_field": "not supported"},
    ]

    for payload in invalid_payloads:
        response = client.post("/api/submissions", json=payload)
        assert response.status_code == 422


def test_type_specific_fields_remain_optional(tmp_path: Path, monkeypatch):
    client, _ = make_client(tmp_path, monkeypatch)
    for submission_type in (
        "destination",
        "food",
        "craft",
        "cultural_experience",
    ):
        response = client.post(
            "/api/submissions",
            json={**DESTINATION, "submission_type": submission_type},
        )
        assert response.status_code == 201, response.text


def test_unknown_and_already_processed_ids(tmp_path: Path, monkeypatch):
    client, _ = make_client(tmp_path, monkeypatch)
    assert client.patch(
        "/api/submissions/SUB-MISSING/approve", headers=ADMIN_HEADERS
    ).status_code == 404
    created = client.post("/api/submissions", json=DESTINATION)
    submission_id = created.json()["id"]
    assert client.patch(
        f"/api/submissions/{submission_id}/approve", headers=ADMIN_HEADERS
    ).status_code == 200
    assert client.patch(
        f"/api/submissions/{submission_id}/approve", headers=ADMIN_HEADERS
    ).status_code == 409


def test_invalid_json_is_not_overwritten(tmp_path: Path):
    store = SubmissionStore(
        tmp_path / "submissions.db",
        legacy_path=tmp_path / "legacy-submissions.json",
    )
    store.legacy_path.write_text("{ bad json", encoding="utf-8")
    original = store.legacy_path.read_text(encoding="utf-8")
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_store] = lambda: store
    client = TestClient(app)
    response = client.post("/api/submissions", json=DESTINATION)
    assert response.status_code == 500
    assert "left unchanged" in response.json()["detail"]
    assert store.legacy_path.read_text(encoding="utf-8") == original
