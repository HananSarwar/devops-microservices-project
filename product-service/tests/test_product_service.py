import os
import sys

import pytest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app import create_app, db, validate_product  # noqa: E402


@pytest.fixture
def client():
    app = create_app({"TESTING": True, "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:"})
    with app.test_client() as client:
        yield client
    with app.app_context():
        db.drop_all()


def test_health_endpoint(client):
    res = client.get("/health")
    assert res.status_code == 200
    assert res.get_json()["service"] == "product-service"


def test_readiness_checks_database(client):
    res = client.get("/health/ready")
    assert res.status_code == 200
    assert res.get_json()["status"] == "ready"


def test_seed_books_are_listed(client):
    res = client.get("/products")
    assert res.status_code == 200
    assert len(res.get_json()) == 5


def test_get_single_product(client):
    res = client.get("/products/1")
    assert res.status_code == 200
    assert res.get_json()["title"] == "Clean Code"


def test_get_missing_product_returns_404(client):
    assert client.get("/products/999").status_code == 404


def test_create_product(client):
    res = client.post("/products", json={"title": "Site Reliability Engineering", "author": "Betsy Beyer", "price": 42.5, "stock": 10})
    assert res.status_code == 201
    assert res.get_json()["id"] == 6
    assert len(client.get("/products").get_json()) == 6


def test_create_product_validation(client):
    res = client.post("/products", json={"title": "", "author": "X", "price": -1})
    assert res.status_code == 400
    assert "Title is required" in res.get_json()["error"]


def test_duplicate_title_is_rejected(client):
    res = client.post("/products", json={"title": "Clean Code", "author": "Someone", "price": 10, "stock": 1})
    assert res.status_code == 409


def test_reserve_reduces_stock(client):
    res = client.post("/products/1/reserve", json={"quantity": 3})
    assert res.status_code == 200
    assert res.get_json()["stock"] == 97


def test_reserve_more_than_stock_fails(client):
    res = client.post("/products/1/reserve", json={"quantity": 1000})
    assert res.status_code == 409


def test_reserve_invalid_quantity(client):
    assert client.post("/products/1/reserve", json={"quantity": 0}).status_code == 400


def test_metrics_endpoint_exposes_request_counter(client):
    client.get("/products")
    body = client.get("/metrics").get_data(as_text=True)
    assert "http_requests_total" in body
    assert "http_request_duration_seconds" in body


def test_validate_product_helper():
    assert validate_product({"title": "A", "author": "B", "price": 5, "stock": 1}) == []
    assert "Price must be a number" in validate_product({"title": "A", "author": "B", "price": "abc"})
