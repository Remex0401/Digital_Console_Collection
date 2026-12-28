"""Exercise the browser against a disposable server. Run from the repository root."""

import socket
import tempfile
import threading
from contextlib import contextmanager
from pathlib import Path

import uvicorn
import zxingcpp
from PIL import Image
from playwright.sync_api import expect, sync_playwright

from app.db import Database
from app.main import create_app
from tools.build_demo import build


@contextmanager
def local_server(directory):
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(create_app(directory), log_level="error"))
        thread = threading.Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
        thread.start()
        try:
            for _ in range(100):
                thread.join(0.05)
                if server.started:
                    break
            else:
                raise RuntimeError("Test server failed to start")
            yield f"http://127.0.0.1:{port}"
        finally:
            server.should_exit = True
            thread.join(5)


def exercise(page, base, directory):
    db = Database(directory / "gamevault.sqlite3")
    page.goto(base + "/admin")
    cards = page.locator(".item-card")
    expect(page.locator("#empty-state")).to_be_visible()
    expect(cards).to_have_count(0)
    expect(page.locator("#start-scan")).to_have_text("Skanuj kod")
    page.click("#open-settings")
    page.select_option("#language-select", "en")
    expect(page.locator("html")).to_have_attribute("lang", "en")
    expect(page.locator("#start-scan")).to_have_text("Scan code")
    page.click("#start-scan")
    page.select_option("#lookup-type", "gtin")
    page.fill("#lookup-value", "711719221920")
    page.click("#lookup-local")
    expect(page.locator("#lookup-results")).to_contain_text("Code not found in your catalogue.")
    page.click("#cancel-editor")
    db.add_item({}, product={"kind": "console", "title": "Lista życzeń", "platform": "PS3"})
    page.reload()
    expect(cards.first.locator(".card-title")).to_have_text("Lista życzeń")
    expect(cards.first.locator(".card-meta")).to_have_text("Console")
    cards.first.click()
    expect(page.locator("#choose-own-photo")).to_be_visible()
    photo = directory / "photo.png"
    Image.new("RGB", (32, 32), "blue").save(photo)
    page.set_input_files("#own-photo-input", photo)
    expect(page.locator("#remove-own-photo")).to_be_visible()
    page.goto(base + "/")
    expect(page.locator(".thumbnail-loaded")).to_have_count(1)
    expect(page.locator("#collection-heading")).to_have_text("My collection")
    game = {"kind": "game", "platform": "PS2", "title": "Sample Game", "packaging_language": "Polski"}
    item = db.add_item({}, product=game)
    db.add_item({"from_bundle": True}, product={**game, "title": "Bundle copy"})
    db.add_item({"barcode_not_applicable": True}, product={**game, "title": "No barcode"})
    db.add_item({"status": "wishlist"}, product={**game, "title": "Wish"})
    page.set_viewport_size({"width": 390, "height": 844})
    page.goto(base + "/admin")
    expect(cards).to_have_count(5)
    page.locator('[data-view="review"]').click()
    page.select_option("#filter-review", "barcode")
    expect(cards).to_have_count(1)
    cards.first.click()
    expect(page.locator("#scan-existing")).to_be_visible()
    code = zxingcpp.create_barcode("711719221920", zxingcpp.BarcodeFormat.UPCA)
    image = zxingcpp.write_barcode_to_image(code, scale=4)
    path = directory / "code.png"
    Image.frombytes("L", tuple(image.shape[::-1]), bytes(image)).save(path)
    page.set_input_files("#existing-photo", path)
    page.locator("#existing-results button").click()
    expect(page.locator("#identifiers input[type=checkbox]")).to_be_checked()
    assert not db.get_item(item)["identifiers"]
    page.once("dialog", lambda dialog: dialog.accept())
    page.click("#save-item")
    expect(page.locator("#editor")).to_be_hidden()
    expect(cards).to_have_count(0)
    assert len(db.list_items()) == 5
    assert db.find_identifier("gtin", "0711719221920")[0]["identifier_verified"]

    page.locator('[data-view="wishlist"]').click()
    page.select_option("#filter-offers", "none")
    expect(cards).to_have_count(1)
    cards.first.click()
    expect(page.locator("#offer-search a")).to_have_count(2)
    assert "polska%20ok%C5%82adka" in page.locator("#offer-search a").first.get_attribute("href")
    page.fill("[name=wishlist_links]", "https://shop.example/games/1")
    page.click("#save-item")
    expect(cards).to_have_count(0)
    page.goto(base + "/wishlist")
    page.select_option("#filter-language", "lang:Polski")
    page.select_option("#filter-offers", "linked")
    expect(cards).to_have_count(1)
    expect(cards.first.locator("a")).to_have_attribute("href", "https://shop.example/games/1")
    expect(page.locator("#collection-heading")).to_have_text("Wishlist")
    expect(cards.first).to_contain_text("Packaging language: Polish")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.select_option("#language-select", "pl")
    expect(page.locator("html")).to_have_attribute("lang", "pl")
    expect(cards.first).to_contain_text("Język opakowania: Polski")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")


def exercise_demo(page):
    requests = []
    page.on(
        "request",
        lambda request: requests.append(request.url) if request.url.startswith(("http:", "https:")) else None,
    )
    demo = Path(__file__).resolve().parents[1] / "demo" / "index.html"
    assert demo.read_text(encoding="utf-8") == build(), "Rebuild the demo with python tools/build_demo.py"
    page.goto(demo.as_uri())
    cards = page.locator("article.item-card")
    expect(cards).to_have_count(3)
    expect(page.locator(".thumbnail-loaded")).to_have_count(3)
    expect(page.locator("h1")).to_have_text("My collection")
    page.set_viewport_size({"width": 1440, "height": 900})
    assert 170 <= cards.first.bounding_box()["width"] <= 172
    page.fill("#filter-query", "apex")
    expect(cards).to_have_count(1)
    page.select_option("#filter-platform", "PS4")
    expect(page.locator("#empty-state")).to_be_visible()
    page.fill("#filter-query", "")
    expect(cards).to_have_count(1)
    page.click('[data-kind="console"]')
    expect(page.locator("#empty-state")).to_be_visible()
    page.click('[data-kind="game"]')
    expect(cards).to_have_count(1)
    page.select_option("#theme-select", "dark")
    page.click('nav a[href="?view=wishlist"]')
    expect(page.locator("h1")).to_have_text("Wishlist")
    page.select_option("#language-select", "pl")
    expect(page.locator("h1")).to_have_text("Lista życzeń")
    expect(page.locator("html")).to_have_attribute("data-theme", "dark")
    page.select_option("#filter-language", "lang:Polski")
    expect(page.locator("#result-count")).to_have_text("Wyniki: 1 z 2")
    expect(cards).to_have_count(1)
    page.click('nav a[href="?view=collection"]')
    expect(page.locator("h1")).to_have_text("Moja kolekcja")
    page.set_viewport_size({"width": 390, "height": 844})
    expect(cards).to_have_count(3)
    assert cards.first.bounding_box()["width"] == 178
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    assert not requests, requests


def main():
    with tempfile.TemporaryDirectory() as temp, local_server(temp) as base, sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome")
        page = browser.new_page(locale="pl-PL", viewport={"width": 1390, "height": 680}, color_scheme="dark")
        page.set_default_timeout(6000)
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        exercise(page, base, Path(temp))
        preview = browser.new_page(locale="en-US", color_scheme="light")
        preview.on("pageerror", lambda error: errors.append(str(error)))
        exercise_demo(preview)
        browser.close()
        assert not errors, errors
    print("Browser checks passed")


if __name__ == "__main__":
    main()
