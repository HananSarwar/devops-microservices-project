"""Product Service - manages the book catalogue and stock.

Endpoints
  GET  /health                    liveness probe
  GET  /health/ready              readiness probe (checks the database)
  GET  /products                  list all books
  GET  /products/<id>             get one book
  POST /products                  add a book
  POST /products/<id>/reserve     reduce stock (called by order-service)
  GET  /metrics                   Prometheus metrics
"""
import logging
import os
import socket
import time

from flask import Flask, jsonify, request
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from metrics import init_metrics

SERVICE_NAME = "product-service"
APP_VERSION = os.getenv("APP_VERSION", "v1.0")

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger(SERVICE_NAME)

db = SQLAlchemy()


class Product(db.Model):
    __tablename__ = "products"

    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(200), nullable=False, unique=True)
    author = db.Column(db.String(120), nullable=False)
    price = db.Column(db.Float, nullable=False)
    stock = db.Column(db.Integer, nullable=False, default=0)

    def to_dict(self):
        return {
            "id": self.id,
            "title": self.title,
            "author": self.author,
            "price": round(self.price, 2),
            "stock": self.stock,
        }


SEED_BOOKS = [
    {"title": "Clean Code", "author": "Robert C. Martin", "price": 35.0, "stock": 100},
    {"title": "The Pragmatic Programmer", "author": "Andrew Hunt", "price": 40.0, "stock": 100},
    {"title": "Designing Data-Intensive Applications", "author": "Martin Kleppmann", "price": 45.0, "stock": 100},
    {"title": "Kubernetes in Action", "author": "Marko Luksa", "price": 50.0, "stock": 100},
    {"title": "The DevOps Handbook", "author": "Gene Kim", "price": 30.0, "stock": 100},
]


def get_database_url():
    """DATABASE_URL wins; otherwise build a PostgreSQL URL from DB_* variables."""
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
    return "sqlite:///products.db"


def init_db(app, retries=30, delay=2):
    """Create tables and seed data, waiting for the database to come up."""
    for attempt in range(1, retries + 1):
        try:
            with app.app_context():
                db.create_all()
                if Product.query.count() == 0:
                    for book in SEED_BOOKS:
                        db.session.add(Product(**book))
                    try:
                        db.session.commit()
                        log.info("Seeded %d books", len(SEED_BOOKS))
                    except IntegrityError:
                        # Another replica seeded at the same moment - that's fine.
                        db.session.rollback()
            return
        except Exception as exc:  # database not ready yet
            log.warning("Database not ready (attempt %d/%d): %s", attempt, retries, exc)
            time.sleep(delay)
    raise RuntimeError("Could not connect to the database")


def create_app(test_config=None):
    app = Flask(__name__)
    app.config["SQLALCHEMY_DATABASE_URI"] = get_database_url()
    app.config["SQLALCHEMY_ENGINE_OPTIONS"] = {"pool_pre_ping": True}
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

    @app.route("/products", methods=["GET"])
    def list_products():
        products = Product.query.order_by(Product.id).all()
        return jsonify([p.to_dict() for p in products])

    @app.route("/products/<int:product_id>", methods=["GET"])
    def get_product(product_id):
        product = db.session.get(Product, product_id)
        if product is None:
            return jsonify(error="Product not found"), 404
        return jsonify(product.to_dict())

    @app.route("/products", methods=["POST"])
    def create_product():
        data = request.get_json(silent=True) or {}
        errors = validate_product(data)
        if errors:
            return jsonify(error="; ".join(errors)), 400
        product = Product(
            title=data["title"].strip(),
            author=data["author"].strip(),
            price=float(data["price"]),
            stock=int(data.get("stock", 0)),
        )
        db.session.add(product)
        try:
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            return jsonify(error="A book with this title already exists"), 409
        log.info("Created product %s", product.title)
        return jsonify(product.to_dict()), 201

    @app.route("/products/<int:product_id>/reserve", methods=["POST"])
    def reserve_stock(product_id):
        data = request.get_json(silent=True) or {}
        try:
            quantity = int(data.get("quantity", 0))
        except (TypeError, ValueError):
            quantity = 0
        if quantity <= 0:
            return jsonify(error="Quantity must be a positive whole number"), 400

        product = db.session.get(Product, product_id, with_for_update=True)
        if product is None:
            return jsonify(error="Product not found"), 404
        if product.stock < quantity:
            db.session.rollback()
            return jsonify(error=f"Only {product.stock} copies left in stock"), 409
        product.stock -= quantity
        db.session.commit()
        return jsonify(product.to_dict())

    if not app.config.get("SKIP_DB_INIT"):
        init_db(app)

    return app


def validate_product(data):
    errors = []
    if not str(data.get("title", "")).strip():
        errors.append("Title is required")
    if not str(data.get("author", "")).strip():
        errors.append("Author is required")
    try:
        if float(data.get("price")) <= 0:
            errors.append("Price must be greater than zero")
    except (TypeError, ValueError):
        errors.append("Price must be a number")
    try:
        if int(data.get("stock", 0)) < 0:
            errors.append("Stock cannot be negative")
    except (TypeError, ValueError):
        errors.append("Stock must be a whole number")
    return errors


if __name__ == "__main__":
    create_app().run(host="0.0.0.0", port=int(os.getenv("PORT", "5001")))
