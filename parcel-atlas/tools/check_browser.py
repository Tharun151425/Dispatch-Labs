"""Exercise real button clicks against a running local server with Chrome."""
import argparse

from playwright.sync_api import sync_playwright


def exercise(browser, url, width):
    page = browser.new_page(viewport={"width": width, "height": 940})
    errors, calls, results = [], [], {}
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.on("request", lambda request: calls.append(request.post_data_json["phase"])
            if request.url.endswith("/api/planner") else None)
    page.goto(url, wait_until="networkidle")
    assert not calls
    assert page.locator(".phase-toggle:disabled").count() == 4

    for step in range(1, 6):
        button = page.locator(f'form[data-run="{step}"] button[type=submit]')
        if not button.is_visible():
            page.locator(f'[data-phase="{step}"] .phase-toggle').click()
        if step < 5:
            with page.expect_response(lambda r: r.url.endswith("/api/planner"), timeout=90000) as response:
                button.click()
            data = response.value.json()
            assert "result" in data, data
            results[step] = data["result"]
        else:
            button.click()
        page.wait_for_function("step => document.querySelector('#progress-count').textContent.trim().startsWith(String(step))", arg=step)
        assert calls == list(range(1, min(step, 4) + 1)), calls
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        assert not errors, errors
        if step == 4:
            orders = results[2]["orders"]
            routing = results[4]
            routes = routing["routes"]
            assert sorted(order for route in routes for order in route["orderIds"]) == sorted(
                order["id"] for order in orders
            )
            latest = max(eta for route in routes for eta in route["etas"])
            assert latest <= float(page.locator("#solve-minutes").input_value())
            page.locator("#delivery-outcome").wait_for()
            assert f"{len(orders)} / {len(orders)}" in page.locator("#delivery-outcome").inner_text()
            assert "Latest handover" in page.locator("#delivery-outcome").inner_text()
            assert page.locator(".route-detail").count() == len(routes)
            first_route = page.locator(".route-detail").first
            first_route.locator("summary").click()
            assert first_route.get_by_text("Handover at", exact=False).count() == len(routes[0]["orderIds"])
            first_route.get_by_role("button", name="Show on map").click()
            assert page.locator("#all-routes").is_visible()
            assert "Estimated cost" in page.locator(".comparison-table").inner_text()
            print(f"{width}px wave: {len(orders)} orders, {len(results[3]['active'])} active warehouses, "
                  f"{routing['status']} routing, {latest:.2f} min latest handover")
            for policy in ("baseline", "optimized"):
                print(f"  {policy}: {routing[policy]}")

    with page.expect_download() as download:
        page.locator("#export-scenario").click()
    saved = download.value.path()
    page.locator("#reset").click()
    page.locator("#notes").click()
    page.locator("#replay-file").set_input_files(saved)
    page.locator("#export-scenario").wait_for()
    assert calls == [1, 2, 3, 4]
    assert not errors, errors
    # A stricter deadline must reuse the pins and clear downstream results.
    page.locator('[data-phase="3"] .phase-toggle').click()
    page.locator("#solve-minutes").fill("5")
    with page.expect_response(lambda r: r.url.endswith("/api/planner")) as response:
        page.locator('form[data-run="3"] button[type=submit]').click()
    assert response.value.json()["result"]["status"] == "INFEASIBLE"
    assert calls == [1, 2, 3, 4, 3]
    assert not page.locator("#export-scenario").count()
    assert not page.locator("#delivery-outcome").count()
    page.locator("#reset").click()
    page.locator("#mode").select_option("instamart")
    assert page.locator("#warehouse-count").input_value() == "11"
    with page.expect_response(lambda r: r.url.endswith("/api/planner")) as response:
        page.locator('form[data-run="1"] button[type=submit]').click()
    assert len(response.value.json()["result"]["warehouses"]) == 11
    assert not errors, errors
    page.close()
    print(f"Passed at {width}px")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://127.0.0.1:8750/")
    args = parser.parse_args()
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="chrome")
        for width in (1440, 390):
            exercise(browser, args.url, width)
        browser.close()
