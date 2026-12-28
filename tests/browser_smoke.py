"""Exercise the browser against a disposable server. Run from the repository root."""

import argparse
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


def exercise(page, base, directory, screenshot):
    db = Database(directory / "gamevault.sqlite3")
    for title, platform, model, kind in [
        ("PlayStation", "PS1", "SCPH-7502", "console"),
        ("PlayStation 3 Slim", "PS3", "CECH-2004A", "console"),
        ("PlayStation 4 Slim", "PS4", "CUH-2016B", "console"),
        ("PlayStation 5", "PS5", "CFI-1016A", "console"),
        ("PlayStation Move", "PS3", "CECH-ZCM1E", "accessory"),
        ("Sharp Shooter", "PS3", "CECHY-AZRA1E", "accessory"),
    ]:
        db.add_item({}, product={"kind": kind, "title": title, "platform": platform, "model_code": model})

    page.goto(base + "/admin")
    cards = page.locator(".item-card")
    expect(page.locator(".thumbnail-loaded")).to_have_count(6)
    if screenshot:
        page.evaluate("document.fonts.ready")
        page.screenshot(path=screenshot)
    game = {"kind": "game", "platform": "PS2", "title": "Sample Game", "packaging_language": "Polski"}
    item = db.add_item({}, product=game)
    db.add_item({"from_bundle": True}, product={**game, "title": "Bundle copy"})
    db.add_item({"barcode_not_applicable": True}, product={**game, "title": "No barcode"})
    db.add_item({"status": "wishlist"}, product={**game, "title": "Wish"})
    page.set_viewport_size({"width": 390, "height": 844})
    page.reload()
    expect(cards).to_have_count(10)
    page.locator('[data-view="review"]').click()
    page.select_option("#filter-review", "barcode")
    expect(cards).to_have_count(1)
    cards.first.click()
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
    assert len(db.list_items()) == 10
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
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--screenshot", type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as temp, local_server(temp) as base, sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome")
        page = browser.new_page(viewport={"width": 1390, "height": 680}, color_scheme="dark")
        page.set_default_timeout(6000)
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        exercise(page, base, Path(temp), args.screenshot)
        browser.close()
        assert not errors, errors
    print("Browser checks passed")


if __name__ == "__main__":
    main()
