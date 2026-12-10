import os

os.environ["DATABASE_URL"] = "sqlite:///./test.db"
os.environ["LLM_MODE"] = "mock"

import pytest
from fastapi.testclient import TestClient

from app.database import Base, engine
from app.main import app


@pytest.fixture()
def client():
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    with TestClient(app) as c:
        yield c


def make_order(c, **kw):
    body = {"title": "Бот", "brief": "Нужен телеграм-бот", "rate": 1000, **kw}
    return c.post("/api/orders", json=body).json()


def test_health(client):
    assert client.get("/api/health").json()["status"] == "ok"


def test_create_and_list_order(client):
    o = make_order(client)
    assert o["status"] == "new" and o["price"] == 0
    assert len(client.get("/api/orders").json()) == 1


def test_price_is_hours_times_rate(client):
    o = make_order(client, rate=1500)
    client.post(f"/api/orders/{o['id']}/stages", json={"title": "A", "hours": 2})
    client.post(f"/api/orders/{o['id']}/stages", json={"title": "B", "hours": 4})
    got = client.get(f"/api/orders/{o['id']}").json()
    assert got["total_hours"] == 6 and got["price"] == 9000


def test_validation_rejects_negative_hours(client):
    o = make_order(client)
    r = client.post(f"/api/orders/{o['id']}/stages", json={"title": "A", "hours": -1})
    assert r.status_code == 422


def test_order_not_found(client):
    assert client.get("/api/orders/999").status_code == 404


def test_update_status_and_summary(client):
    o = make_order(client)
    client.post(f"/api/orders/{o['id']}/stages", json={"title": "A", "hours": 3})
    assert client.get("/api/summary").json() == {"paid": 0, "pending": 3000}
    client.patch(f"/api/orders/{o['id']}", json={"status": "paid"})
    assert client.get("/api/summary").json() == {"paid": 3000, "pending": 0}


def test_invalid_status_rejected(client):
    o = make_order(client)
    r = client.patch(f"/api/orders/{o['id']}", json={"status": "nonsense"})
    assert r.status_code == 422


def test_analyze_does_not_apply(client):
    o = make_order(client)
    r = client.post(f"/api/orders/{o['id']}/analyze")
    assert r.status_code == 200
    assert client.get(f"/api/orders/{o['id']}").json()["stages"] == []


def test_apply_creates_stages_and_history(client):
    o = make_order(client)
    gid = client.post(f"/api/orders/{o['id']}/analyze").json()["generation_id"]
    got = client.post(f"/api/orders/{o['id']}/apply/{gid}").json()
    assert len(got["stages"]) == 4
    assert len(client.get("/api/ai/history").json()) == 1


def test_analyze_empty_brief(client):
    o = make_order(client, brief="  ")
    assert client.post(f"/api/orders/{o['id']}/analyze").status_code == 422


def test_delete_order_removes_stages(client):
    o = make_order(client)
    client.post(f"/api/orders/{o['id']}/stages", json={"title": "A", "hours": 1})
    assert client.delete(f"/api/orders/{o['id']}").status_code == 204
    assert client.get(f"/api/orders/{o['id']}").status_code == 404