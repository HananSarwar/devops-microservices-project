"""Functional (end-to-end) tests for the Book Store web application.

They exercise real user workflows through the browser, so the frontend,
product-service, order-service and PostgreSQL must all be running.
"""
import os
import time
import uuid

import pytest
from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait


def wait_for(driver, locator, timeout=10):
    return WebDriverWait(driver, timeout).until(EC.visibility_of_element_located(locator))


def test_home_page_loads(driver, base_url):
    driver.get(base_url + "/")
    assert "Book Store" in driver.title
    assert wait_for(driver, (By.ID, "page-heading")).text == "Available Books"
    assert driver.find_element(By.ID, "app-version").text.startswith("v")


def test_books_are_listed_from_product_service(driver, base_url):
    driver.get(base_url + "/")
    wait_for(driver, (By.ID, "books-table"))
    rows = driver.find_elements(By.CSS_SELECTOR, "tr.book-row")
    assert len(rows) >= 5, "seeded books should be visible"
    titles = [r.find_element(By.CLASS_NAME, "book-title").text for r in rows]
    assert "Clean Code" in titles


def test_navigation_between_pages(driver, base_url):
    driver.get(base_url + "/")
    driver.find_element(By.ID, "nav-add-book").click()
    assert wait_for(driver, (By.ID, "page-heading")).text == "Add a New Book"
    driver.find_element(By.ID, "nav-orders").click()
    assert wait_for(driver, (By.ID, "page-heading")).text == "Orders"
    driver.find_element(By.ID, "nav-books").click()
    assert wait_for(driver, (By.ID, "page-heading")).text == "Available Books"


def test_add_new_book_workflow(driver, base_url):
    title = f"Selenium Book {uuid.uuid4().hex[:6]}"
    driver.get(base_url + "/books/new")
    driver.find_element(By.ID, "title").send_keys(title)
    driver.find_element(By.ID, "author").send_keys("Test Author")
    driver.find_element(By.ID, "price").send_keys("19.99")
    driver.find_element(By.ID, "stock").send_keys("7")
    driver.find_element(By.ID, "submit-book").click()

    flash = wait_for(driver, (By.ID, "flash-message"))
    assert "added successfully" in flash.text
    titles = [e.text for e in driver.find_elements(By.CLASS_NAME, "book-title")]
    assert title in titles


def test_place_order_workflow(driver, base_url):
    # 1. pick the first book and remember its stock
    driver.get(base_url + "/")
    first_row = wait_for(driver, (By.CSS_SELECTOR, "tr.book-row"))
    book_id = first_row.get_attribute("data-id")
    stock_before = int(first_row.find_element(By.CLASS_NAME, "book-stock").text)

    # 2. open the order form and submit it
    driver.find_element(By.ID, f"order-{book_id}").click()
    customer = f"Customer {uuid.uuid4().hex[:5]}"
    driver.find_element(By.ID, "customer_name").send_keys(customer)
    qty = driver.find_element(By.ID, "quantity")
    qty.clear()
    qty.send_keys("2")
    driver.find_element(By.ID, "submit-order").click()

    # 3. we land on the orders page with a success message and our order
    flash = wait_for(driver, (By.ID, "flash-message"))
    assert "placed" in flash.text
    customers = [e.text for e in driver.find_elements(By.CLASS_NAME, "order-customer")]
    assert customer in customers

    # 4. stock was reduced in product-service (service-to-service call worked)
    driver.get(base_url + "/")
    row = wait_for(driver, (By.CSS_SELECTOR, f'tr.book-row[data-id="{book_id}"]'))
    assert int(row.find_element(By.CLASS_NAME, "book-stock").text) == stock_before - 2


def test_order_with_invalid_quantity_shows_error(driver, base_url):
    driver.get(base_url + "/order/1")
    driver.find_element(By.ID, "customer_name").send_keys("Invalid Qty")
    qty = driver.find_element(By.ID, "quantity")
    qty.clear()
    qty.send_keys("0")
    driver.find_element(By.ID, "submit-order").click()
    flash = wait_for(driver, (By.ID, "flash-message"))
    assert "error" in flash.get_attribute("class")
    assert "at least 1" in flash.text


def test_order_more_than_stock_is_rejected(driver, base_url):
    driver.get(base_url + "/order/1")
    driver.find_element(By.ID, "customer_name").send_keys("Greedy Buyer")
    qty = driver.find_element(By.ID, "quantity")
    qty.clear()
    qty.send_keys("100000")
    driver.find_element(By.ID, "submit-order").click()
    flash = wait_for(driver, (By.ID, "flash-message"))
    assert "left in stock" in flash.text


def test_add_book_with_invalid_price_shows_error(driver, base_url):
    driver.get(base_url + "/books/new")
    driver.find_element(By.ID, "title").send_keys(f"Bad Price {uuid.uuid4().hex[:4]}")
    driver.find_element(By.ID, "author").send_keys("Nobody")
    # bypass the browser's min= check so the server-side validation is exercised
    driver.execute_script("document.getElementById('price').removeAttribute('min')")
    driver.find_element(By.ID, "price").send_keys("-5")
    driver.find_element(By.ID, "stock").send_keys("1")
    driver.find_element(By.ID, "submit-book").click()
    flash = wait_for(driver, (By.ID, "flash-message"))
    assert "greater than zero" in flash.text


@pytest.mark.skipif(os.getenv("DEMO_FAILURE") != "1",
                    reason="Set DEMO_FAILURE=1 to see a failing test and its screenshot")
def test_demo_failure_screenshot(driver, base_url):
    """Deliberately fails to demonstrate screenshot capture on failure."""
    driver.get(base_url + "/")
    time.sleep(1)
    assert driver.title == "This title does not exist"
