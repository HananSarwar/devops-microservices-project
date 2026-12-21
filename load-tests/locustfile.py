"""Locust workload for the Book Store.

A simulated customer browses the catalogue most of the time, sometimes
looks at orders, and occasionally places an order - so all three
microservices and the database receive traffic.

Run (headless):
  locust -f locustfile.py --headless -u 100 -r 10 -t 5m --host http://<frontend-url>
"""
import random

from locust import HttpUser, between, task


class BookstoreCustomer(HttpUser):
    wait_time = between(0.5, 1.5)

    @task(6)
    def browse_books(self):
        self.client.get("/", name="GET / (book list)")

    @task(2)
    def view_orders(self):
        self.client.get("/orders", name="GET /orders")

    @task(2)
    def open_order_page(self):
        self.client.get(f"/order/{random.randint(1, 5)}", name="GET /order/[id]")

    @task(1)
    def place_order(self):
        book_id = random.randint(1, 5)
        self.client.post(
            f"/order/{book_id}",
            data={"customer_name": f"load-user-{random.randint(1, 9999)}", "quantity": "1"},
            name="POST /order/[id]",
        )
