"""Shared Selenium fixtures.

* BASE_URL env var selects the app under test (default http://localhost:5000)
* Chrome runs headless (no display on the Jenkins server)
* When a test fails, a screenshot is saved to reports/screenshots/<test>.png
"""
import os
from datetime import datetime

import pytest
from selenium import webdriver
from selenium.webdriver.chrome.options import Options

BASE_URL = os.getenv("BASE_URL", "http://localhost:5000").rstrip("/")
SCREENSHOT_DIR = os.path.join(os.path.dirname(__file__), "reports", "screenshots")


@pytest.fixture(scope="session")
def base_url():
    return BASE_URL


@pytest.fixture
def driver():
    options = Options()
    options.add_argument("--headless=new")
    options.add_argument("--no-sandbox")
    options.add_argument("--disable-dev-shm-usage")
    options.add_argument("--window-size=1366,900")
    options.add_argument("--disable-gpu")       # no GPU on servers; also silences GPU log noise
    options.add_argument("--log-level=3")       # only fatal Chrome messages
    options.add_experimental_option("excludeSwitches", ["enable-logging"])
    drv = webdriver.Chrome(options=options)
    drv.implicitly_wait(5)
    yield drv
    drv.quit()


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    """Capture a screenshot for every failed test (used for debugging in Jenkins)."""
    outcome = yield
    report = outcome.get_result()
    if report.when == "call" and report.failed:
        drv = item.funcargs.get("driver")
        if drv is not None:
            os.makedirs(SCREENSHOT_DIR, exist_ok=True)
            stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
            path = os.path.join(SCREENSHOT_DIR, f"{item.name}-{stamp}.png")
            drv.save_screenshot(path)
            report.sections.append(("screenshot", f"Saved failure screenshot: {path}"))
            # Embed it in the pytest-html report when that plugin is active
            html = item.config.pluginmanager.getplugin("html")
            if html is not None:
                extras = getattr(report, "extras", [])
                extras.append(html.extras.png(drv.get_screenshot_as_base64()))
                report.extras = extras
