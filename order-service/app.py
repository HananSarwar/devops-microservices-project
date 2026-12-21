"""Order Service - places and lists customer orders.

Depends on product-service: before saving an order it calls
POST {PRODUCT_SERVICE_URL}/products/<id>/reserve to check and reduce stock.

Endpoints
  GET  /health            liveness probe
  GET  /health/ready      readiness probe (checks the database)
  GET  /orders            list orders (newest first)
  GET  /orders/<id>       get one order
  POST /orders            place an order {product_id, quantity, customer_name}
  GET  /metrics           Prometheus metrics
"""
import logging
import os
import socket
import time
from datetime import datetime, timezone

import requests
from flask import Flask, jsonify, request
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import text

from metrics import init_metrics

SERVICE_NAME = "order-service"
APP_VERSION = os.getenv("APP_VERSION", "v1.0")
PRODUCT_SERVICE_URL = os.getenv("PRODUCT_SERVICE_URL", "http://localhost:5001")
HTTP_TIMEOUT = float(os.getenv("HTTP_TIMEOUT", "3"))

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger(SERVICE_NAME)

db = SQLAlchemy()


class Order(db.Model):
    __tablename__ = "orders"

    id = db.Column(db.Integer, primary_key=True)
    product_id = db.Column(db.Integer, nullable=False)
    product_title = db.Column(db.String(200), nullable=False)
    customer_name = db.Column(db.String(120), nullable=False)
    quantity = db.Column(db.Integer, nullable=False)
    unit_price = db.Column(db.Float, nullable=False)
    total_price = db.Column(db.Float, nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))

    def to_dict(self):
        return {
            "id": self.id,
            "product_id": self.product_id,
            "product_title": self.product_title,
            "customer_name": self.customer_name,
            "quantity": self.quantity,
            "unit_price": round(self.unit_price, 2),
            "total_price": round(self.total_price, 2),
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


def get_database_url():
    url = os.getenv("DATABASE_URL")
    if url:
        return url
    if os.getenv("DB_HOST"):
        return "postgresql+psycopg2://{u}:{p}@{h}:{port}/{n}".format(
            u=os.getenv("DB_USER", "bookstore"),
            p=os.getenv("DB_PASSWORD", "bookstore"),
            h=os.getenv("DB_HOST"),
            port=os.getenv("DB_PORT", "5432"),
            n=os.getenv("DB_NAME", "bookstore"),
        )
    return "sqlite:///orders.db"


def init_db(app, retries=30, delay=2):
    for attempt in range(1, retries + 1):
        try:
            with app.app_context():
                db.create_all()
            return
        except Exception as exc:
            log.warning("Database not ready (attempt %d/%d): %s", attempt, retries, exc)
            time.sleep(delay)
    raise RuntimeError("Could not connect to the database")


def create_app(test_config=None):
    app = Flask(__name__)
    app.config["SQLALCHEMY_DATABASE_URI"] = get_database_url()
    app.config["SQLALCHEMY_ENGINE_OPTIONS"] = {"pool_pre_ping": True}
    app.config["PRODUCT_SERVICE_URL"] = PRODUCT_SERVICE_URL
    if test_config:
        app.config.update(test_config)

    db.init_app(app)
    init_metrics(app, SERVICE_NAME)

    @app.route("/health")
    def health():
        return jsonify(status="ok", service=SERVICE_NAME, version=APP_VERSION, pod=socket.gethostname())

    @app.route("/health/ready")
    def ready():
        try:
            db.session.execute(text("SELECT 1"))
            return jsonify(status="ready")
        except Exception as exc:
            return jsonify(status="not ready", error=str(exc)), 503

    @app.route("/orders", methods=["GET"])
    def list_orders():
        orders = Order.query.order_by(Order.id.desc()).limit(100).all()
        return jsonify([o.to_dict() for o in orders])

    @app.route("/orders/<int:order_id>", methods=["GET"])
    def get_order(order_id):
        order = db.session.get(Order, order_id)
        if order is None:
            return jsonify(error="Order not found"), 404
        return jsonify(order.to_dict())

    @app.route("/orders", methods=["POST"])
    def create_order():
        data = request.get_json(silent=True) or {}
        customer = str(data.get("customer_name", "")).strip()
        try:
            product_id = int(data.get("product_id"))
            quantity = int(data.get("quantity"))
        except (TypeError, ValueError):
            return jsonify(error="product_id and quantity must be whole numbers"), 400
        if not customer:
            return jsonify(error="Customer name is required"), 400
        if quantity <= 0:
            return jsonify(error="Quantity must be at least 1"), 400

        # Service-to-service call: reserve stock in product-service
        url = f"{app.config['PRODUCT_SERVICE_URL']}/products/{product_id}/reserve"
        try:
            resp = requests.post(url, json={"quantity": quantity}, timeout=HTTP_TIMEOUT)
        except requests.RequestException as exc:
            log.error("product-service unreachable: %s", exc)
            return jsonify(error="Product service is unavailable, please try again"), 503

        if resp.status_code != 200:
            try:
                message = resp.json().get("error", "Could not reserve stock")
            except ValueError:
                message = "Could not reserve stock"
            status = resp.status_code if resp.status_code in (400, 404, 409) else 502
            return jsonify(error=message), status

        product = resp.json()
        order = Order(
            product_id=product_id,
            product_title=product["title"],
            customer_name=customer,
            quantity=quantity,
            unit_price=product["price"],
            total_price=product["price"] * quantity,
        )
        db.session.add(order)
        db.session.commit()
        log.info("Order %s placed by %s for %s x %d", order.id, customer, product["title"], quantity)
        return jsonify(order.to_dict()), 201

    if not app.config.get("SKIP_DB_INIT"):
        init_db(app)

    return app


if __name__ == "__main__":
    create_app().run(host="0.0.0.0", port=int(os.getenv("PORT", "5002")))
