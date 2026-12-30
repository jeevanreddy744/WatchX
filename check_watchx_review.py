"""Run with Python and Playwright after installing Chromium."""
import json
import os
from pathlib import Path

from playwright.sync_api import sync_playwright


def verify(browser, name, key, expected, custom, answer):
    file = Path(__file__).resolve().parent / f"{name}-V20-Review.html"
    page = browser.new_page(viewport={"width": 375, "height": 770})
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.goto(file.as_uri())
    page.set_default_timeout(3500)
    for text, value in [(None, expected), (custom, answer)]:
        if text:
            page.fill("#data", text)
            assert page.is_disabled("#save")
            page.click("#run")
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        with page.expect_download() as event:
            page.click("#save")
        report = json.loads(event.value.path().read_text(encoding="utf-8"))
        assert report["result"][key] == value
        assert report["example"] == (text is None)
    page.set_viewport_size({"width": 1280, "height": 900})
    for text in ("", "invalid", "<script>alert(1)</script>"):
        page.fill("#data", text)
        page.click("#run")
        assert page.is_disabled("#save")
        assert not page.locator("article").count()
    page.click("#sample")
    assert page.is_enabled("#save")
    assert not errors, errors
    page.close()
    print(name, "passed")


if __name__ == "__main__":
    with sync_playwright() as client:
        browser = client.chromium.launch(executable_path=os.getenv("CHROMIUM_PATH"))
        for project, args in {'WatchX': ['Exact precision', '33.33%', 'XX,xx', '100%']}.items():
            verify(browser, project, *args)
        browser.close()
