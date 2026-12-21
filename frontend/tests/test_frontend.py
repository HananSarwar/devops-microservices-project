import os
import sys

import pytest
import requests

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import app as frontend_app  # noqa: E402
from app import create_app  # noqa: E402

BOOKS = [
    {"id": 1, "title": "Clean Code", "author": "Robert C. Martin", "price": 35.0, "stock": 10},
    {"id": 2, "title": "Kubernetes in Action", "author": "Marko Luksa", "price": 50.0, "stock": 5},
]


class FakeResponse:
    def __init__(self, status_code, payload):
        self.status_code = status_code
        self._payload = payload

    def json(self):
        return self._payload

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(str(self.status_code))


@pytest.fixture
def client():
    app = create_app({"TESTING": True, "PRODUCT_SERVICE_URL": "http://ps", "ORDER_SERVICE_URL": "http://os"})
    with app.test_client() as client:
        yield client


def fake_get(url, timeout=None):
    if url == "http://ps/products":
        return FakeResponse(200, BOOKS)
    if url == "http://ps/products/1":
        return FakeResponse(200, BOOKS[0])
    if url == "http://os/orders":
        return FakeResponse(200, [{"id": 7, "customer_name": "Hanan", "product_title": "Clean Code",
                                   "quantity": 2, "total_price": 70.0}])
    return FakeResponse(404, {"error": "not found"})


def test_health(client):
    assert client.get("/health").get_json()["service"] == "frontend"


def test_home_lists_books(client, monkeypatch):
    monkeypatch.setattr(frontend_app.requests, "get", fake_get)
    res = client.get("/")
    html = res.get_data(as_text=True)
    assert res.status_code == 200
    assert "Clean Code" in html and "Kubernetes in Action" in html
    assert 'id="app-version"' in html


def test_home_shows_error_when_product_service_down(client, monkeypatch):
    def down(*a, **k):
        raise requests.ConnectionError()

    monkeypatch.setattr(frontend_app.requests, "get", down)
    res = client.get("/")
    assert res.status_code == 503
    assert "currently unavailable" in res.get_data(as_text=True)


def test_add_book_success_redirects(client, monkeypatch):
    sent = {}

    def fake_post(url, json=None, timeout=None):
        sent.update(json)
        return FakeResponse(201, {"id": 3, **json})

    monkeypatch.setattr(frontend_app.requests, "post", fake_post)
    monkeypatch.setattr(frontend_app.requests, "get", fake_get)
    res = client.post("/books/new", data={"title": "New Book", "author": "Me", "price": "10", "stock": "4"},
                      follow_redirects=True)
    assert res.status_code == 200
    assert "added successfully" in res.get_data(as_text=True)
    assert sent["title"] == "New Book"


def test_add_book_shows_validation_error(client, monkeypatch):
    monkeypatch.setattr(frontend_app.requests, "post",
                        lambda *a, **k: FakeResponse(400, {"error": "Price must be greater than zero"}))
    res = client.post("/books/new", data={"title": "X", "author": "Y", "price": "0", "stock": "1"})
    assert res.status_code == 400
    assert "Price must be greater than zero" in res.get_data(as_text=True)


def test_order_page_shows_book(client, monkeypatch):
    monkeypatch.setattr(frontend_app.requests, "get", fake_get)
    res = client.get("/order/1")
    assert res.status_code == 200
    assert "Clean Code" in res.get_data(as_text=True)


def test_place_order_success(client, monkeypatch):
    monkeypatch.setattr(frontend_app.requests, "get", fake_get)
    monkeypatch.setattr(frontend_app.requests, "post", lambda *a, **k: FakeResponse(
        201, {"id": 7, "quantity": 2, "product_title": "Clean Code", "total_price": 70.0}))
    res = client.post("/order/1", data={"customer_name": "Hanan", "quantity": "2"}, follow_redirects=True)
    html = res.get_data(as_text=True)
    assert "Order #7 placed" in html
    assert "Hanan" in html


def test_place_order_out_of_stock(client, monkeypatch):
    monkeypatch.setattr(frontend_app.requests, "get", fake_get)
    monkeypatch.setattr(frontend_app.requests, "post",
                        lambda *a, **k: FakeResponse(409, {"error": "Only 10 copies left in stock"}))
    res = client.post("/order/1", data={"customer_name": "Hanan", "quantity": "50"})
    assert res.status_code == 400
    assert "Only 10 copies left" in res.get_data(as_text=True)


def test_unknown_book_redirects_home(client, monkeypatch):
    monkeypatch.setattr(frontend_app.requests, "get", fake_get)
    res = client.get("/order/99")
    assert res.status_code == 302


def test_metrics(client):
    client.get("/health")
    assert "http_requests_total" in client.get("/metrics").get_data(as_text=True)
