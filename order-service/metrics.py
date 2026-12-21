"""Prometheus metrics shared by every microservice.

Exposes:
  http_requests_total            - request counter (throughput / error rate)
  http_request_duration_seconds  - latency histogram (response time)
on the /metrics endpoint, which Prometheus scrapes through a ServiceMonitor.
"""
import time

from flask import Response, g, request
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest

REQUEST_COUNT = Counter(
    "http_requests_total",
    "Total number of HTTP requests",
    ["app", "method", "endpoint", "status"],
)

REQUEST_LATENCY = Histogram(
    "http_request_duration_seconds",
    "HTTP request latency in seconds",
    ["app", "method", "endpoint"],
    buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0),
)


def init_metrics(app, service_name):
    """Attach request timing hooks and a /metrics route to a Flask app."""

    @app.before_request
    def _start_timer():
        g.request_start = time.perf_counter()

    @app.after_request
    def _record_metrics(response):
        if request.path == "/metrics":
            return response
        endpoint = request.url_rule.rule if request.url_rule else "unknown"
        elapsed = time.perf_counter() - getattr(g, "request_start", time.perf_counter())
        REQUEST_LATENCY.labels(service_name, request.method, endpoint).observe(elapsed)
        REQUEST_COUNT.labels(service_name, request.method, endpoint, str(response.status_code)).inc()
        return response

    @app.route("/metrics")
    def metrics():
        return Response(generate_latest(), mimetype=CONTENT_TYPE_LATEST)
