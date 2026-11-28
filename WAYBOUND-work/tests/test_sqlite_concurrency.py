"""Persistence checks for migration, WAL mode, and concurrent SQLite access."""

import json
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from app.services.submission_service import (
    SubmissionAlreadyProcessedError,
    SubmissionStore,
)

BASE_SUBMISSION = {
    "name": "TEST community food",
    "description": "TEST-only submission fixture.",
    "submission_type": "food",
    "state": "Telangana",
    "district": "Jangaon",
    "ingredients": "TEST ingredients",
}


def test_legacy_json_migrates_type_fields_without_changing_source(tmp_path: Path):
    legacy = [
        {
            "id": "SUB-LEGACYTEST",
            **BASE_SUBMISSION,
            "status": "pending",
            "created_at": "2024-01-02T03:04:05+00:00",
            "updated_at": "2024-01-02T03:04:05+00:00",
        }
    ]
    legacy_path = tmp_path / "legacy.json"
    original = json.dumps(legacy)
    legacy_path.write_text(original, encoding="utf-8")
    store = SubmissionStore(
        tmp_path / "submissions.db",
        legacy_path=legacy_path,
    )

    migrated = store.list_by_status("pending")
    assert migrated == legacy
    assert migrated[0]["ingredients"] == "TEST ingredients"
    assert legacy_path.read_text(encoding="utf-8") == original


def test_concurrent_independent_stores_do_not_lose_submissions(tmp_path: Path):
    database = tmp_path / "concurrent.db"
    legacy = tmp_path / "missing-legacy.json"

    def create(index: int) -> str:
        store = SubmissionStore(database, legacy_path=legacy)
        return store.create(
            {**BASE_SUBMISSION, "name": f"TEST concurrent {index}"}
        )["id"]

    with ThreadPoolExecutor(max_workers=8) as executor:
        ids = list(executor.map(create, range(24)))

    assert len(set(ids)) == 24
    store = SubmissionStore(database, legacy_path=legacy)
    assert {item["id"] for item in store.list_by_status("pending")} == set(ids)

    with sqlite3.connect(database) as connection:
        assert connection.execute("PRAGMA journal_mode").fetchone()[0].lower() == "wal"


def test_concurrent_approval_and_rejection_are_atomic(tmp_path: Path):
    store = SubmissionStore(
        tmp_path / "submissions.db",
        legacy_path=tmp_path / "missing-legacy.json",
    )
    submission_id = store.create(BASE_SUBMISSION)["id"]

    def transition(status: str):
        independent_store = SubmissionStore(
            store.path,
            legacy_path=store.legacy_path,
        )
        try:
            return independent_store.set_status(submission_id, status, status)
        except SubmissionAlreadyProcessedError:
            return None

    with ThreadPoolExecutor(max_workers=2) as executor:
        outcomes = list(executor.map(transition, ("approved", "rejected")))

    assert sum(outcome is not None for outcome in outcomes) == 1
    final_status = [
        status
        for status in ("approved", "rejected")
        if store.list_by_status(status)
    ]
    assert len(final_status) == 1
