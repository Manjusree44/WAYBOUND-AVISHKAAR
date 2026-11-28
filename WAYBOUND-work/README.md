# WAYBOUND integrated backend

This project contains one FastAPI application for catalog data, nearby and
route-corridor discovery, community submissions, SQLite persistence, and
source/data verification. The supplied frontend is in `frontend/` and calls
this API for catalog loading, nearby results, and destination submissions.

## Run locally

Use Python 3.10 or later. From this directory, open one terminal for the API:

```powershell
Set-Location C:\Users\manju\Downloads\WAYBOUND-integration\final_backend
python -m pip install -r requirements.txt
$env:ADMIN_TOKEN = "replace-with-a-private-local-token"
python -m uvicorn main:app --reload
```

Open a second terminal and serve the frontend:

```powershell
Set-Location C:\Users\manju\Downloads\WAYBOUND-integration\final_backend
python -m http.server 5500 --directory frontend --bind 127.0.0.1
```

Open `http://127.0.0.1:5500` for WAYBOUND and
`http://127.0.0.1:8000/docs` for Swagger UI. The default frontend API base is
`http://127.0.0.1:8000`; it can be overridden by setting
`window.WAYBOUND_API_BASE` before `script.js` loads. CORS already allows the
local frontend origins on port 5500.

Set a non-empty `ADMIN_TOKEN` before using protected admin endpoints. Never
commit the token or an `.env` file.

## Frontend/API integration

- `GET /api/catalog` loads canonical datasets and approved community
  submissions. Submissions linked to canonical records are shown as
  unverified contributions rather than duplicate destination entries.
- `GET /api/discover` loads nearby destinations, food, crafts, and cultural
  experiences for the selected location. The current backend limit is 50 km;
  distances are geometric straight-line distances, not road detours.
- `POST /api/submissions` sends the existing Add a Place destination form for
  admin review. The pending receipt is shown for the current page session.
  Pending records are not presented publicly. Photo URLs are preview-only and
  are not sent to or stored by the API.
- Trip selections and interests remain in browser localStorage. Photon is
  still used directly for external geocoding; Leaflet uses OpenStreetMap
  tiles. Neither is a WAYBOUND API endpoint.
- The frontend currently draws a straight line between start and end. It
  does not have road-route geometry and does not call
  `POST /api/discover/route`; route-corridor discovery requires real route coordinates.

The current Add a Place screen submits destinations only. The API supports
food, craft, and cultural-experience submissions, but this existing frontend
does not yet provide forms for those types.

## API

| Method | Endpoint | Purpose |
|---|---|---|
| GET | `/health` | Health check |
| GET | `/api/catalog` | Canonical datasets and public approved community listings |
| GET | `/api/destinations` | Filter destinations by state, district, category |
| GET | `/api/food` | Filter food by state and district |
| GET | `/api/crafts` | Filter crafts by state and district |
| GET | `/api/cultural-experiences` | Filter cultural experiences |
| GET | `/api/gi-products` | Filter GI products |
| GET | `/api/discover` | Nearby discovery by destination or coordinates |
| POST | `/api/discover/route` | Search canonical and approved community records near a supplied route |
| POST | `/api/submissions` | Create a pending destination, food, craft, or cultural experience |
| GET | `/api/submissions/pending` | List pending submissions; requires `X-Admin-Token` |
| GET | `/api/submissions/approved` | Public approved submissions; excludes private contact |
| PATCH | `/api/submissions/{submission_id}/approve` | Approve; requires `X-Admin-Token`; optional `canonical_record_id` |
| PATCH | `/api/submissions/{submission_id}/reject` | Reject; requires `X-Admin-Token` |

Community submissions are stored in SQLite at `data/submissions.db`, separate
from the generated canonical-data database `data/waybound.db`. The first
initialization imports legacy records from `data/submissions.json` when present.
Override paths with `WAYBOUND_SUBMISSIONS_DB` and `WAYBOUND_SUBMISSIONS_JSON`.
SQLite uses WAL mode, a busy timeout, and immediate transactions for review
updates.

Approved community information remains
`community_approved_unverified`; approval is moderation, not source
verification. Public responses omit the submitter's private `contact` field.
Route proximity is geometric distance to the supplied polyline, not a road
detour distance or travel time. No popularity statistics are inferred;
`hidden_gem` requires explicit evidence in
`metadata/low_visibility_evidence.json`.

## Data pipeline and tests

The CSVs in `data/` are canonical. Generated JSON exports and `waybound.db`
can be rebuilt from them:

```powershell
python storage.py
python verify_data.py
python -m pytest -q
```

`storage.py` exports JSON and rebuilds the canonical SQLite database.
`verify_data.py` checks dataset structure, relationships, geographic values,
and source references. Community submissions use a separate SQLite file and
are not overwritten by that pipeline.
