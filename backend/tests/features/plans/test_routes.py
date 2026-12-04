"""GET /api/plans and /api/plans/{plan_id}."""

from fastapi.testclient import TestClient

from app.main import create_app
from tests.clerk_test_keys import auth_header

client = TestClient(create_app(), headers=auth_header())


def test_catalogue():
    response = client.get("/api/plans")
    assert response.status_code == 200
    body = response.json()
    assert body["draft"] is True
    assert [p["id"] for p in body["plans"]] == [
        "free", "starter", "pro_pack", "pro_monthly", "pro_yearly"
    ]
    assert body["plans"][0]["agents"] == ["strategist", "cmo", "funding_finder"]
    assert [t["price_inr"] for t in body["tokens"]] == [19, 49, 79]


def test_one_plan():
    body = client.get("/api/plans/starter").json()
    assert (body["price_inr"], body["billing"]) == (299, "one_time")


def test_unknown_plan_is_404():
    response = client.get("/api/plans/gold")
    assert (response.status_code, response.json()["code"]) == (404, "not_found")


def test_old_stage_endpoints_are_gone():
    assert client.get("/api/stages").status_code == 404


def test_sign_in_required():
    assert TestClient(create_app()).get("/api/plans").status_code == 401
