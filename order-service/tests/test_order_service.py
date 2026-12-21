import os
import sys

import pytest
import requests

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import app as order_app  # noqa: E402
from app import create_app, db  # noqa: E402


class FakeResponse:
    def __init__(self, status_code, payload):
        self.status_code = status_code
        self._payload = payload

    def json(self):
        return self._payload


@pytest.fixture
def client():
    app = create_app({"TESTING": True, "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
                      "PRODUCT_SERVICE_URL": "http://product-service:5001"})
    with app.test_client() as client:
        yield client
    with app.app_context():
        db.drop_all()


@pytest.fixture
def product_ok(monkeypatch):
    calls = []

    def fake_post(url, json=None, timeout=None):
        calls.append((url, json))
        return FakeResponse(200, {"id": 1, "title": "Clean Code", "price": 35.0, "stock": 98})

    monkeypatch.setattr(order_app.requests, "post", fake_post)
    return calls


def test_health_endpoint(client):
    res = client.get("/health")
    assert res.status_code == 200
    assert res.get_json()["service"] == "order-service"


def test_orders_list_starts_empty(client):
    assert client.get("/orders").get_json() == []


def test_place_order_calls_product_service(client, product_ok):
    res = client.post("/orders", json={"product_id": 1, "quantity": 2, "customer_name": "Hanan"})
    assert res.status_code == 201
    body = res.get_json()
    assert body["total_price"] == 70.0
    assert body["product_title"] == "Clean Code"
    assert product_ok == [("http://product-service:5001/products/1/reserve", {"quantity": 2})]


def test_order_appears_in_list(client, product_ok):
    client.post("/orders", json={"product_id": 1, "quantity": 1, "customer_name": "Ali"})
    orders = client.get("/orders").get_json()
    assert len(orders) == 1
    assert orders[0]["customer_name"] == "Ali"
    assert client.get(f"/orders/{orders[0]['id']}").status_code == 200


def test_missing_customer_name(client, product_ok):
    res = client.post("/orders", json={"product_id": 1, "quantity": 1, "customer_name": " "})
    assert res.status_code == 400


def test_invalid_quantity(client, product_ok):
    assert client.post("/orders", json={"product_id": 1, "quantity": 0, "customer_name": "A"}).status_code == 400
    assert client.post("/orders", json={"product_id": 1, "quantity": "x", "customer_name": "A"}).status_code == 400


def test_out_of_stock_is_passed_through(client, monkeypatch):
    monkeypatch.setattr(order_app.requests, "post",
                        lambda *a, **k: FakeResponse(409, {"error": "Only 1 copies left in stock"}))
    res = client.post("/orders", json={"product_id": 1, "quantity": 5, "customer_name": "A"})
    assert res.status_code == 409
    assert "left in stock" in res.get_json()["error"]


def test_product_service_down_returns_503(client, monkeypatch):
    def boom(*a, **k):
        raise requests.ConnectionError("down")

    monkeypatch.setattr(order_app.requests, "post", boom)
    res = client.post("/orders", json={"product_id": 1, "quantity": 1, "customer_name": "A"})
    assert res.status_code == 503


def test_missing_order_returns_404(client):
    assert client.get("/orders/42").status_code == 404


def test_metrics_endpoint(client):
    client.get("/orders")
    assert "http_requests_total" in client.get("/metrics").get_data(as_text=True)
