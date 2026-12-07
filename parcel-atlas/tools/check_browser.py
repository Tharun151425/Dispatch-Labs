"""Exercise real button clicks against a running local server with Chrome."""
import argparse

from playwright.sync_api import sync_playwright


def exercise(browser, url, width):
    page = browser.new_page(viewport={"width": width, "height": 940})
    errors, calls = [], []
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
        else:
            button.click()
        page.wait_for_function("step => document.querySelector('#progress-count').textContent.trim().startsWith(String(step))", arg=step)
        assert calls == list(range(1, min(step, 4) + 1)), calls
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        assert not errors, errors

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
