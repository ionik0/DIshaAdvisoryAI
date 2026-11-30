from fastapi.testclient import TestClient

from app.main import create_app

client = TestClient(create_app())


def test_list_stages():
    response = client.get("/api/stages")
    assert response.status_code == 200
    body = response.json()
    assert [s["id"] for s in body] == [1, 2, 3, 4]
    assert body[0]["agents"] == ["strategist", "cmo", "funding_finder"]
    assert body[3]["max_agents_deep"] == 11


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


def test_health():
    assert client.get("/api/health").json() == {"status": "ok"}
