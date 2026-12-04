import uuid
from datetime import UTC, datetime, timedelta

import pytest

from app.models import Project, ProjectStatus


def payload(**overrides) -> dict:
    data = {
        "title": "Plateforme de micro-crédit",
        "description": "Une application mobile de micro-crédit pour les PME tunisiennes.",
        "sector": "FinTech",
        "target_market": "PME tunisiennes",
        "budget": 50000,
    }
    data.update(overrides)
    return data


def create(client, **overrides) -> dict:
    response = client.post("/projects", json=payload(**overrides))
    assert response.status_code == 201, response.text
    return response.json()


def set_project(db_session, project_id: str, **fields) -> None:
    project = db_session.get(Project, project_id)
    for key, value in fields.items():
        setattr(project, key, value)
    db_session.commit()


# ---------- create ----------

def test_create_returns_201_with_defaults(client):
    body = create(client)
    assert uuid.UUID(body["id"]).version == 4
    assert body["status"] == "DRAFT"
    assert body["currency"] == "TND"
    assert body["horizon_months"] == 12
    assert body["assumptions"] is None
    for field in ("analysis_id", "report_id", "overall_score", "verdict", "last_error"):
        assert body[field] is None
    created = datetime.fromisoformat(body["created_at"])
    assert created.tzinfo is not None and created.utcoffset() == timedelta(0)


def test_create_strips_whitespace_and_keeps_optional_fields(client):
    body = create(client, title="  Agri Drone  ", currency="EUR", horizon_months=24, assumptions="  Hypothèse  ")
    assert body["title"] == "Agri Drone"
    assert body["currency"] == "EUR"
    assert body["horizon_months"] == 24
    assert body["assumptions"] == "Hypothèse"


def test_create_ignores_server_fields(client):
    body = create(client, status="DONE", overall_score=99, id="not-a-uuid")
    assert body["status"] == "DRAFT"
    assert body["overall_score"] is None
    assert body["id"] != "not-a-uuid"


@pytest.mark.parametrize(
    "overrides",
    [
        {"title": "ab"},
        {"title": "   ab   "},
        {"description": "trop court"},
        {"sector": "F"},
        {"target_market": "x"},
        {"budget": -1},
        {"currency": "tnd"},
        {"currency": "EURO"},
        {"currency": "T1D"},
        {"horizon_months": 0},
        {"horizon_months": 121},
        {"assumptions": "x" * 3001},
    ],
)
def test_create_validation_errors(client, overrides):
    response = client.post("/projects", json=payload(**overrides))
    assert response.status_code == 422
    assert "detail" in response.json()


def test_create_missing_required_field(client):
    data = payload()
    del data["budget"]
    assert client.post("/projects", json=data).status_code == 422


# ---------- get ----------

def test_get_existing(client):
    created = create(client)
    response = client.get(f"/projects/{created['id']}")
    assert response.status_code == 200
    assert response.json() == created


def test_get_unknown_returns_404(client):
    response = client.get(f"/projects/{uuid.uuid4()}")
    assert response.status_code == 404
    assert response.json() == {"detail": "Project not found"}


# ---------- list ----------

def test_list_empty(client):
    assert client.get("/projects").json() == {"items": [], "total": 0}


def test_list_ordering_filters_and_pagination(client, db_session):
    base = datetime(2026, 12, 1, tzinfo=UTC)
    a = create(client, title="Drone agricole", description="Surveillance des cultures par drones autonomes.")
    b = create(client, title="Banque mobile", description="Une néobanque pour les étudiants et les DRONES.")
    c = create(client, title="Livraison verte", description="Livraison urbaine à vélo cargo électrique.")
    set_project(db_session, a["id"], updated_at=base + timedelta(minutes=1))
    set_project(db_session, b["id"], updated_at=base + timedelta(minutes=3), status=ProjectStatus.DONE.value)
    set_project(db_session, c["id"], updated_at=base + timedelta(minutes=2))

    body = client.get("/projects").json()
    assert body["total"] == 3
    assert [p["id"] for p in body["items"]] == [b["id"], c["id"], a["id"]]

    # q: case-insensitive, title OR description
    body = client.get("/projects", params={"q": "drone"}).json()
    assert body["total"] == 2
    assert [p["id"] for p in body["items"]] == [b["id"], a["id"]]
    assert client.get("/projects", params={"q": "VÉLO"}).json()["total"] == 1  # accents, case-insensitive
    assert client.get("/projects", params={"q": "LIVRAISON"}).json()["total"] == 1
    assert client.get("/projects", params={"q": "100%"}).json()["total"] == 0  # LIKE wildcards escaped

    # status
    body = client.get("/projects", params={"status": "DONE"}).json()
    assert body["total"] == 1 and body["items"][0]["id"] == b["id"]
    assert client.get("/projects", params={"status": "DRAFT"}).json()["total"] == 2
    assert client.get("/projects", params={"status": "DONE", "q": "livraison"}).json()["total"] == 0

    # pagination: total stays the full count
    body = client.get("/projects", params={"limit": 2, "offset": 0}).json()
    assert body["total"] == 3 and [p["id"] for p in body["items"]] == [b["id"], c["id"]]
    body = client.get("/projects", params={"limit": 2, "offset": 2}).json()
    assert body["total"] == 3 and [p["id"] for p in body["items"]] == [a["id"]]


@pytest.mark.parametrize(
    "params",
    [{"limit": 0}, {"limit": 101}, {"offset": -1}, {"status": "UNKNOWN"}, {"limit": "abc"}],
)
def test_list_invalid_params(client, params):
    assert client.get("/projects", params=params).status_code == 422


# ---------- update ----------

def test_update_replaces_editable_fields_only(client, db_session):
    created = create(client, assumptions="Ancienne hypothèse")
    set_project(db_session, created["id"], status=ProjectStatus.DONE.value, overall_score=80,
                verdict="GO", analysis_id="a-1", report_id="r-1")

    new = payload(title="Nouveau titre", budget=75000, currency="EUR", horizon_months=36)  # no assumptions
    response = client.put(f"/projects/{created['id']}", json=new)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["title"] == "Nouveau titre"
    assert body["budget"] == 75000
    assert body["currency"] == "EUR"
    assert body["horizon_months"] == 36
    assert body["assumptions"] is None  # full replace
    assert body["status"] == "DONE"
    assert body["overall_score"] == 80
    assert body["verdict"] == "GO"
    assert body["analysis_id"] == "a-1"
    assert body["report_id"] == "r-1"
    assert body["created_at"] == created["created_at"]
    assert datetime.fromisoformat(body["updated_at"]) >= datetime.fromisoformat(created["updated_at"])


def test_update_unknown_returns_404(client):
    assert client.put(f"/projects/{uuid.uuid4()}", json=payload()).status_code == 404


def test_update_invalid_body_returns_422(client):
    created = create(client)
    assert client.put(f"/projects/{created['id']}", json=payload(budget=-5)).status_code == 422


# ---------- 409 while analyzing ----------

def test_update_and_delete_refused_while_analyzing(client, db_session):
    created = create(client)
    set_project(db_session, created["id"], status=ProjectStatus.ANALYZING.value)

    response = client.put(f"/projects/{created['id']}", json=payload(title="Autre titre"))
    assert response.status_code == 409
    assert response.json() == {"detail": "Project is being analyzed"}

    response = client.delete(f"/projects/{created['id']}")
    assert response.status_code == 409
    assert response.json() == {"detail": "Project is being analyzed"}

    assert client.get(f"/projects/{created['id']}").json()["title"] == created["title"]


# ---------- delete ----------

def test_delete_then_404(client):
    created = create(client)
    response = client.delete(f"/projects/{created['id']}")
    assert response.status_code == 204
    assert response.content == b""
    assert client.get(f"/projects/{created['id']}").status_code == 404
    assert client.delete(f"/projects/{created['id']}").status_code == 404
