def test_health_v1(client):
    r = client.get("/api/v1/health")
    assert r.status_code == 200
    body = r.json()
    assert body["app"] == "HisabAI"
    assert body["database"] == "ok"
    assert body["status"] == "ok"
    assert body["currency"] == "PKR"
    assert body["timezone"] == "Asia/Karachi"

def test_health_root(client):
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json()["database"] == "ok"

def test_structured_404(client):
    r = client.get("/api/v1/does-not-exist")
    assert r.status_code == 404
    body = r.json()
    assert set(body.keys()) == {"error"}
    assert body["error"]["code"] == "NOT_FOUND"
    assert body["error"]["message"]
    assert "details" in body["error"]
