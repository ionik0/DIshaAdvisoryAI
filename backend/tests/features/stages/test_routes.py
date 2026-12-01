from fastapi.testclient import TestClient

from app.main import create_app
from tests.clerk_test_keys import auth_header

client = TestClient(create_app(), headers=auth_header())


def test_sign_in_required():
    anonymous = TestClient(create_app())
    assert anonymous.get("/api/stages").status_code == 401
    assert anonymous.post("/api/stages/1/fit-check", json={}).status_code == 401


def test_list_stages():
    response = client.get("/api/stages")
    assert response.status_code == 200
    body = response.json()
    assert [s["id"] for s in body] == [1, 2, 3, 4]
    assert body[0]["agents"] == ["strategist", "cmo", "funding_finder"]
    assert body[0]["deep"] is None
    assert body[3]["deep"] == {"max_agents": 11, "debate": "arguer_pairs"}


def test_get_one_stage():
    response = client.get("/api/stages/3")
    assert response.status_code == 200
    assert response.json()["name"] == "Early Traction"


def test_unknown_stage_is_404():
    assert client.get("/api/stages/9").status_code == 404
    assert client.post("/api/stages/9/fit-check", json={}).status_code == 404


def test_fit_check():
    response = client.post("/api/stages/1/fit-check", json={"team_size": 12})
    assert response.status_code == 200
    body = response.json()
    assert body["fits"] is False
    assert body["warnings"][0]["field"] == "team_size"


def test_fit_check_rejects_negative_numbers():
    assert client.post("/api/stages/1/fit-check", json={"users": -1}).status_code == 422


def test_fit_check_rejects_unknown_fields():
    # A typo used to be ignored and the answer said "fits". Now it is a 422.
    response = client.post("/api/stages/1/fit-check", json={"teamsize": 12})
    assert response.status_code == 422
    assert response.json()["detail"][0]["type"] == "extra_forbidden"


def test_fit_check_rejects_absurd_numbers():
    assert client.post("/api/stages/1/fit-check", json={"team_size": 10**8}).status_code == 422


def test_health():
    assert client.get("/api/health").json() == {"status": "ok"}
