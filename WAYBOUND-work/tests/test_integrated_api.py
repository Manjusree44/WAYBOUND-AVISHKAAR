"""Integration checks for catalog, route discovery, submissions, and frontend data."""

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.services.submission_service import SubmissionStore, get_store
from config import settings
from main import app

ADMIN_HEADERS = {"X-Admin-Token": "integration-test-token"}

@pytest.fixture
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("ADMIN_TOKEN", "integration-test-token")
    store = SubmissionStore(
        tmp_path / "submissions.db",
        legacy_path=tmp_path / "legacy-submissions.json",
    )
    app.dependency_overrides[get_store] = lambda: store
    try:
        yield TestClient(app)
    finally:
        app.dependency_overrides.clear()


def _create_and_approve(
    client: TestClient, body: dict, canonical_record_id: str | None = None
) -> dict:
    created = client.post("/api/submissions", json=body)
    assert created.status_code == 201, created.text
    approved = client.patch(
        f"/api/submissions/{created.json()['id']}/approve",
        headers=ADMIN_HEADERS,
        json=(
            {"canonical_record_id": canonical_record_id}
            if canonical_record_id is not None
            else None
        ),
    )
    assert approved.status_code == 200, approved.text
    return approved.json()


def test_health_catalog_and_discovery_api(client: TestClient):
    assert client.get("/health").json()["status"] == "ok"
    catalog = client.get("/api/catalog")
    assert catalog.status_code == 200
    data = catalog.json()
    assert len(data["destinations"]) == 45
    assert len(data["food"]) == 15
    assert len(data["crafts"]) == 20
    assert len(data["cultural_experiences"]) == 13
    assert len(data["gi_products"]) == 40
    assert len(data["media_assets"]) == 12
    assert len(data["sources_reference"]) == 321
    assert client.get("/api/destinations?state=Telangana").status_code == 200
    assert client.get("/api/food?district=Hyderabad").status_code == 200
    assert client.get("/api/crafts?district=Jangaon").status_code == 200
    assert client.get("/api/cultural-experiences?experience_type=festival").status_code == 200
    assert client.get("/api/gi-products?state=Telangana").status_code == 200
    assert client.get("/api/discover?destination=DST-TG-0001&radius_km=10").status_code == 200
    custom_nearby = client.get(
        "/api/discover?latitude=17.6895&longitude=79.11758&radius_km=10&category=attractions"
    )
    assert custom_nearby.status_code == 200
    assert custom_nearby.json()["selected_location"]["search_center"]["source"] == "custom"


def test_frontend_origin_is_allowed_by_cors(client: TestClient):
    response = client.options(
        "/api/catalog",
        headers={
            "Origin": "http://127.0.0.1:5500",
            "Access-Control-Request-Method": "GET",
        },
    )
    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == "http://127.0.0.1:5500"


def test_route_discovery_merges_approved_listings_without_false_verification(
    client: TestClient,
):
    community_destination = _create_and_approve(
        client,
        {
            "name": "Pembarthi Test Duplicate",
            "description": "TEST community listing linked to a canonical destination.",
            "submission_type": "destination",
            "state": "Telangana",
            "district": "Jangaon",
            "latitude": 17.6895,
            "longitude": 79.11758,
        },
        canonical_record_id="DST-TG-0001",
    )
    community_food = _create_and_approve(
        client,
        {
            "name": "TEST Pembarthi Meal",
            "description": "TEST community food entry linked to Pembarthi.",
            "submission_type": "food",
            "state": "Telangana",
            "district": "Jangaon",
            "destination_id": "DST-TG-0001",
            "ingredients": "TEST ingredients",
            "contact": "private-test-contact@example.invalid",
        },
    )
    pending = client.post(
        "/api/submissions",
        json={
            "name": "TEST pending craft",
            "description": "Must remain hidden until approval.",
            "submission_type": "craft",
            "state": "Telangana",
            "district": "Jangaon",
            "destination_id": "DST-TG-0001",
            "materials": "TEST material",
        },
    ).json()

    route_request = {
        "starting_town": {"name": "Hyderabad"},
        "popular_destination": {"destination_id": "DST-AP-0003"},
        "route_geometry": {
            "type": "LineString",
            "coordinates": [
                [78.4867, 17.3850],
                [79.11758, 17.6895],
                [82.8667, 18.3333],
            ],
        },
        "corridor_width_km": 25,
    }
    response = client.post("/api/discover/route", json=route_request)
    assert response.status_code == 200, response.text
    result = response.json()

    canonical = next(
        item
        for item in result["results"]["destinations"]
        if item["record"].get("destination_id") == "DST-TG-0001"
    )
    assert canonical["popularity_status"] == "not_assessed"
    assert canonical["hidden_gem"] is False
    assert any(
        item["submission_id"] == community_destination["id"]
        for item in canonical["record"]["community_contributions"]
    )

    food_hit = next(
        item
        for item in result["results"]["food"]
        if item["record"].get("id") == community_food["id"]
    )
    assert food_hit["record"]["ingredients"] == "TEST ingredients"
    assert "contact" not in food_hit["record"]
    assert food_hit["record"]["verification_status"] == "community_approved_unverified"
    assert food_hit["record"]["verified"] is False
    assert food_hit["hidden_gem"] is False
    assert pending["id"] not in {
        item["record"].get("id") for item in result["results"]["crafts"]
    }

    catalog = client.get("/api/catalog").json()
    public_community = next(
        item
        for item in catalog["approved_community_submissions"]
        if item["id"] == community_food["id"]
    )
    assert "contact" not in public_community
    assert public_community["verification_status"] == "community_approved_unverified"

    filtered = client.post(
        "/api/discover/route",
        json={**route_request, "experience_categories": ["food"]},
    )
    assert filtered.status_code == 200, filtered.text
    filtered_results = filtered.json()["results"]
    assert filtered_results["crafts"] == []
    assert filtered_results["cultural_experiences"] == []


def test_admin_is_protected_and_route_validation_is_enforced(client: TestClient):
    assert client.get("/api/submissions/pending").status_code == 401

    invalid_route = {
        "starting_town": {"name": "TEST town"},
        "popular_destination": {"destination_id": "DST-AP-0003"},
        "route_geometry": {
            "type": "LineString",
            "coordinates": [[181, 10], [182, 11]],
        },
        "corridor_width_km": 25,
    }
    assert client.post("/api/discover/route", json=invalid_route).status_code == 422
    assert client.post(
        "/api/discover/route",
        json={
            **invalid_route,
            "route_geometry": {
                "type": "LineString",
                "coordinates": [[78, 17], [79, 18]],
            },
            "corridor_width_km": 101,
        },
    ).status_code == 422


def test_hidden_gem_label_requires_complete_evidence(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    evidence_path = tmp_path / "visibility-evidence.json"
    monkeypatch.setattr(settings, "LOW_VISIBILITY_EVIDENCE_PATH", evidence_path)
    route_request = {
        "starting_town": {"name": "TEST Hyderabad"},
        "popular_destination": {"destination_id": "DST-AP-0003"},
        "route_geometry": {
            "type": "LineString",
            "coordinates": [[78.4867, 17.385], [79.11758, 17.6895], [82.8667, 18.3333]],
        },
        "corridor_width_km": 25,
    }

    evidence_path.write_text(
        json.dumps(
            {
                "DST-TG-0001": {
                    "low_visibility_evidence_url": "https://example.org/test-evidence",
                    "low_visibility_note": "TEST-only illustrative evidence.",
                }
            }
        ),
        encoding="utf-8",
    )
    with_evidence = client.post("/api/discover/route", json=route_request).json()
    pembarthi = next(
        item
        for item in with_evidence["results"]["destinations"]
        if item["record"].get("destination_id") == "DST-TG-0001"
    )
    assert pembarthi["hidden_gem"] is True
    assert pembarthi["popularity_status"] == "not_assessed"

    evidence_path.write_text(
        json.dumps(
            {
                "DST-TG-0001": {
                    "low_visibility_note": "URL intentionally missing.",
                }
            }
        ),
        encoding="utf-8",
    )
    without_complete_evidence = client.post(
        "/api/discover/route", json=route_request
    ).json()
    pembarthi = next(
        item
        for item in without_complete_evidence["results"]["destinations"]
        if item["record"].get("destination_id") == "DST-TG-0001"
    )
    assert pembarthi["hidden_gem"] is False
