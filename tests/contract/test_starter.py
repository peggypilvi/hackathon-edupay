from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_health_and_shared_demo():
    assert client.get("/health").json() == {"status": "ok"}
    status = client.get("/api/v1/demo/status").json()
    response = client.get("/api/v1/dashboard").json()
    assert response["revision"] == status["revision"]
    assert status["data"]["is_mock"] and response["data"]["is_mock"]
    assert response["data"]["obligations"][0]["gross_amount"] == "16830"


def test_unknown_route_uses_contract_error():
    response = client.get("/api/v1/missing")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "NOT_FOUND"
