"""Extra iPhone browser checks with a synthetic in-memory Pocket box. All network requests are intercepted."""
import asyncio
import json
import os
from pathlib import Path
from urllib.parse import urlsplit, parse_qs
from playwright.async_api import async_playwright, expect

ASSETS = Path(__file__).resolve().parents[1] / "pocket"
OLD, NEW = "WBA12345678901234", "WBA12345678901235"


async def check(engine, browser):
    page = await browser.new_page(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True)
    page.set_default_timeout(5500)
    state = {
        "chip": ["Not checked", "neutral"], "arches": ["id7", "id8"], "sources": [],
        "snapshots": [], "busy": None, "last": None, "version": "test",
        "car": {"arch": "id7", "vin": OLD, "ip": "", "gateway": "auto", "key": ""},
        "box": {"host": "Demo", "enet": [], "node": False, "ssh": False}
    }
    messages = ["Old first item", "Old last item"]
    save_started = asyncio.Event()
    release_save = asyncio.Event()
    original_complete = asyncio.Event()
    second_complete = asyncio.Event()
    posted = []
    unexpected, cursors = [], []

    async def handler(route):
        request = route.request
        url = urlsplit(request.url)
        if url.hostname != "pocket.test":
            unexpected.append(url.hostname)
            await route.abort()
        elif url.path in ["/", "/manifest.webmanifest", "/apple-touch-icon.png", "/icon.svg"]:
            await route.fulfill(path=ASSETS / (url.path.lstrip("/") or "index.html"))
        elif url.path == "/api/state":
            await route.fulfill(json=state)
        elif url.path == "/api/log":
            cursor = int(parse_qs(url.query)["since"][0])
            cursors.append(cursor)
            await route.fulfill(json={"lines": messages[cursor:], "next": len(messages), "session": state.get("session")})
        elif url.path == "/api/car" and request.method == "POST":
            body = request.post_data_json
            posted.append(body)
            first = len(posted) == 1
            if first:
                save_started.set()
                await asyncio.wait_for(release_save.wait(), 6)
            else:
                await asyncio.wait_for(original_complete.wait(), 6)
            state["car"].update(body)
            await route.fulfill(json={"car": state["car"]})
            (original_complete if first else second_complete).set()
        else:
            unexpected.append(url.path)
            await route.abort()

    await page.route("**/*", handler)
    await page.goto("http://pocket.test/")
    await expect(page.locator("#log")).to_contain_text("Old last item")
    await expect(page.locator("#vin")).to_have_value(OLD)
    # After a reboot the box can be back online between two status polls.
    messages[:] = ["New first item"]
    await page.wait_for_timeout(2300)
    log = await page.locator("#log").inner_text()
    new_history = "New first item" in log and "Old last item" not in log
    cursor_sequence = cursors[:]
    # Delay processing the VIN edit past a refresh. A second settings edit
    # follows it. The simulated box commits both in their original order.
    vin = page.locator("#vin")
    await vin.fill(NEW)
    await vin.blur()
    await asyncio.wait_for(save_started.wait(), 3)
    await page.wait_for_timeout(1350)
    before = await vin.input_value()
    await page.locator("#arch").select_option("id8")
    await page.wait_for_timeout(100)
    assert len(posted) == 1, "overlapping writes can commit out of order"
    assert await page.locator("[data-run]:enabled").count() == 0
    release_save.set()
    await asyncio.wait_for(second_complete.wait(), 4)
    await page.wait_for_timeout(1150)
    assert len(posted) == 2 and posted[0]["vin"] == NEW and not unexpected
    assert posted[1]["arch"] == state["car"]["arch"] == "id8"
    assert posted[1]["vin"] == NEW
    await expect(page.locator("#save-status")).to_be_hidden()
    # Reboot again with an equal number of entries. A cursor decrease alone is insufficient.
    state["session"] = "box-session-1"
    await page.wait_for_timeout(1300)
    await page.locator("#backup").check()
    state["session"] = "box-session-2"
    messages[:] = ["Replacement"]
    await expect(page.locator("#log")).to_have_text("Replacement")
    await expect(page.locator("#backup")).not_to_be_checked()
    results = {
        "equal_cursor_restart": True,
        "serialized_saves": True,
        "engine": engine,
        "new_session_log_only": new_history,
        "cursor_requests": cursor_sequence,
        "visible_after_restart": log.splitlines(),
        "edit_survived_poll": before == NEW,
        "second_edit_kept_new_vin": posted[1]["vin"] == NEW,
        "final_value_correct": state["car"]["vin"] == NEW and (await vin.input_value()) == NEW,
        "unexpected_requests": unexpected,
    }
    print(json.dumps(results), flush=True)
    await page.close()
    return new_history and results["edit_survived_poll"] and results["final_value_correct"]


async def main():
    ok = True
    async with async_playwright() as p:
        for engine in ["webkit", "chromium"]:
            browser = await getattr(p, engine).launch(executable_path=os.environ.get(engine.upper() + "_BINARY"))
            try:
                ok &= await check(engine, browser)
            finally:
                await browser.close()
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
