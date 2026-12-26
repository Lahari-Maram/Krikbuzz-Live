from fastapi.testclient import TestClient


def test_health_exact_contract(client: TestClient) -> None:
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
    assert list(response.json().keys()) == ["status"]
