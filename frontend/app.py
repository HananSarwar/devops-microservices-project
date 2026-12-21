"""Frontend - the Book Store web UI.

Talks to product-service and order-service over HTTP (Kubernetes Services).
The footer shows the app version and the pod name, which makes rolling
updates and load-balancing across replicas visible in the browser.
"""
import logging
import os
import socket

import requests
from flask import Flask, flash, jsonify, redirect, render_template, request, url_for

from metrics import init_metrics

SERVICE_NAME = "frontend"
APP_VERSION = os.getenv("APP_VERSION", "v1.0")
HTTP_TIMEOUT = float(os.getenv("HTTP_TIMEOUT", "3"))

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger(SERVICE_NAME)


def create_app(test_config=None):
    app = Flask(__name__)
    app.config["SECRET_KEY"] = os.getenv("SECRET_KEY", "dev-secret-change-me")
    app.config["PRODUCT_SERVICE_URL"] = os.getenv("PRODUCT_SERVICE_URL", "http://localhost:5001")
    app.config["ORDER_SERVICE_URL"] = os.getenv("ORDER_SERVICE_URL", "http://localhost:5002")
    if test_config:
        app.config.update(test_config)

    init_metrics(app, SERVICE_NAME)

    @app.context_processor
    def inject_footer():
        return {"app_version": APP_VERSION, "pod_name": socket.gethostname()}

    def products_url(path=""):
        return f"{app.config['PRODUCT_SERVICE_URL']}/products{path}"

    def orders_url(path=""):
        return f"{app.config['ORDER_SERVICE_URL']}/orders{path}"

    def error_message(resp, default):
        try:
            return resp.json().get("error", default)
        except ValueError:
            return default

    @app.route("/health")
    def health():
        return jsonify(status="ok", service=SERVICE_NAME, version=APP_VERSION, pod=socket.gethostname())

    @app.route("/")
    def index():
        books, error = [], None
        try:
            resp = requests.get(products_url(), timeout=HTTP_TIMEOUT)
            resp.raise_for_status()
            books = resp.json()
        except requests.RequestException as exc:
            log.error("Could not load products: %s", exc)
            error = "Book catalogue is currently unavailable."
        return render_template("index.html", books=books, error=error), (503 if error else 200)

    @app.route("/books/new", methods=["GET", "POST"])
    def add_book():
        form = {"title": "", "author": "", "price": "", "stock": ""}
        if request.method == "POST":
            form = {k: request.form.get(k, "").strip() for k in form}
            try:
                resp = requests.post(products_url(), json=form, timeout=HTTP_TIMEOUT)
            except requests.RequestException:
                flash("Product service is unavailable, please try again.", "error")
                return render_template("add_book.html", form=form), 503
            if resp.status_code == 201:
                flash(f"Book '{form['title']}' added successfully.", "success")
                return redirect(url_for("index"))
            flash(error_message(resp, "Could not add the book."), "error")
            return render_template("add_book.html", form=form), 400
        return render_template("add_book.html", form=form)

    @app.route("/order/<int:product_id>", methods=["GET", "POST"])
    def order_book(product_id):
        try:
            resp = requests.get(products_url(f"/{product_id}"), timeout=HTTP_TIMEOUT)
        except requests.RequestException:
            flash("Product service is unavailable, please try again.", "error")
            return redirect(url_for("index"))
        if resp.status_code != 200:
            flash("Book not found.", "error")
            return redirect(url_for("index"))
        book = resp.json()

        form = {"customer_name": "", "quantity": "1"}
        if request.method == "POST":
            form = {k: request.form.get(k, "").strip() for k in form}
            payload = {"product_id": product_id, "quantity": form["quantity"], "customer_name": form["customer_name"]}
            try:
                order_resp = requests.post(orders_url(), json=payload, timeout=HTTP_TIMEOUT)
            except requests.RequestException:
                flash("Order service is unavailable, please try again.", "error")
                return render_template("order.html", book=book, form=form), 503
            if order_resp.status_code == 201:
                order = order_resp.json()
                flash(f"Order #{order['id']} placed: {order['quantity']} x {order['product_title']} "
                      f"(total ${order['total_price']:.2f}).", "success")
                return redirect(url_for("orders"))
            flash(error_message(order_resp, "Could not place the order."), "error")
            return render_template("order.html", book=book, form=form), 400
        return render_template("order.html", book=book, form=form)

    @app.route("/orders")
    def orders():
        items, error = [], None
        try:
            resp = requests.get(orders_url(), timeout=HTTP_TIMEOUT)
            resp.raise_for_status()
            items = resp.json()
        except requests.RequestException as exc:
            log.error("Could not load orders: %s", exc)
            error = "Orders are currently unavailable."
        return render_template("orders.html", orders=items, error=error), (503 if error else 200)

    return app


if __name__ == "__main__":
    create_app().run(host="0.0.0.0", port=int(os.getenv("PORT", "5000")))
