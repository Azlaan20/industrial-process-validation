"""Operator screen in Chromium: live operation, replay, layout, keyboard."""

import re
import socket
import threading
import time
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from importlib import resources

import pytest

pytest.importorskip("playwright")
import uvicorn
from playwright.sync_api import expect, sync_playwright

from procval.api import create_app
from procval.commands import Role
from procval.live import LiveSession

pytestmark = pytest.mark.browser
WEB = str(resources.files("procval") / "web")


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


@pytest.fixture(scope="module")
def browser():
    with sync_playwright() as p:
        b = p.chromium.launch()
        yield b
        b.close()


@pytest.fixture
def page(browser):
    context = browser.new_context(viewport={"width": 1280, "height": 900}, reduced_motion="reduce")
    p = context.new_page()
    p.problems = []
    p.on("console", lambda m: p.problems.append(m.text) if m.type in ("error", "warning") else None)
    p.on("pageerror", lambda e: p.problems.append(str(e)))
    yield p
    context.close()


@pytest.fixture(scope="module")
def live():
    port = free_port()
    app = create_app(LiveSession(free_port()), {Role.OPERATOR: "op-test", Role.SIMULATION: "sim-test"})
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error"))
    t = threading.Thread(target=server.run, daemon=True)
    t.start()
    while not server.started:
        time.sleep(0.05)
    yield f"http://127.0.0.1:{port}/"
    server.should_exit = True
    t.join(10)


@pytest.fixture(scope="module")
def static():
    """The files without the Python server, as on GitHub Pages."""

    class Quiet(SimpleHTTPRequestHandler):
        def log_message(self, *a):
            pass

    s = ThreadingHTTPServer(("127.0.0.1", 0), partial(Quiet, directory=WEB))
    threading.Thread(target=s.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{s.server_address[1]}/"
    s.shutdown()


def test_operate_the_live_process(page, live):
    page.goto(f"{live}#operator=op-test&simulation=sim-test")
    expect(page.locator("#mode")).to_have_text("Live: local simulator over Modbus TCP")
    assert "op-test" not in page.url
    page.locator("#livespeed").select_option("10")
    page.get_by_role("button", name="Power on").click()
    expect(page.locator("#state")).to_have_text("READY", timeout=15000)
    page.get_by_role("button", name="Start", exact=True).click()
    expect(page.locator("#state")).to_have_text("RUNNING", timeout=10000)
    page.get_by_label("Level in m", exact=True).fill("0.55")
    page.get_by_role("button", name="Set", exact=True).click()
    expect(page.locator("#facts")).to_contain_text("0.55 m")
    page.locator("#faultkind").select_option("loss")
    page.locator("#faulttarget").select_option("LT101")
    page.locator("#faulttime").fill("5")
    page.get_by_role("button", name="Inject").click()
    expect(page.locator("#state")).to_have_text("FAULT", timeout=10000)
    expect(page.locator("#interlocks .on")).to_contain_text("I6")
    expect(page.locator("#alarms")).to_contain_text("Level signal lost")
    page.get_by_role("button", name="Start", exact=True).click()
    time.sleep(1)
    expect(page.locator("#state")).to_have_text("FAULT")
    page.get_by_role("button", name="Acknowledge").click()
    expect(page.locator("#alarms")).not_to_contain_text("not acknowledged", timeout=5000)
    page.get_by_role("button", name="Reset").click()
    expect(page.locator("#state")).to_have_text("READY", timeout=10000)
    assert page.problems == []


def test_without_tokens_the_screen_is_view_only(page, live):
    page.goto(live)
    expect(page.locator("#notice")).to_contain_text("View only")
    expect(page.locator("#operate")).to_be_hidden()
    expect(page.locator("#simcard")).to_be_hidden()


def test_replay(page, static):
    page.goto(f"{static}?scenario=S01")
    expect(page.locator("#mode")).to_have_text("Replay of recorded simulation runs")
    expect(page.locator("#state")).to_have_text("FAULT")
    expect(page.locator("#operate")).to_be_hidden()
    page.locator("#seek").fill("200")
    expect(page.locator("#state")).to_have_text("RUNNING")
    before = page.locator("#clock").text_content()
    page.get_by_role("button", name="Play").click()
    expect(page.locator("#clock")).not_to_have_text(before)
    for value in page.locator("#scenario option").evaluate_all("o => o.map(x => x.value)"):
        page.locator("#scenario").select_option(value)
        expect(page.locator("#clock")).to_have_text(re.compile(r"\d+ s"))
    assert page.problems == []


def test_evaluation_page(page, static):
    page.goto(f"{static}?scenario=D04")
    page.get_by_role("button", name="Evaluation").click()
    expect(page.locator("#resultbody table").first).to_be_visible()
    assert page.locator("#resultbody table").count() >= 6
    assert page.problems == []


@pytest.mark.parametrize("width", [360, 768, 1440])
@pytest.mark.parametrize("scheme", ["light", "dark"])
def test_layout_has_no_sideways_scrolling(page, static, width, scheme):
    page.set_viewport_size({"width": width, "height": 800})
    page.emulate_media(color_scheme=scheme)
    page.goto(f"{static}?scenario=C01")
    expect(page.locator("#clock")).to_have_text(re.compile(r"\d+ s"))
    for view in ("Process", "Evaluation"):
        page.get_by_role("button", name=view).click()
        page.wait_for_timeout(200)
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), view


def test_keyboard_and_names(page, static):
    page.goto(f"{static}?scenario=D04")
    expect(page.locator("#state")).to_have_text("RUNNING")
    page.keyboard.press("Tab")
    assert page.evaluate("document.activeElement.className") == "skip"
    nameless = page.evaluate(
        """() => [...document.querySelectorAll('button,select,input')].filter(e => e.offsetParent &&
        !(e.textContent.trim() && e.tagName === 'BUTTON') && !e.labels?.length).map(e => e.id)"""
    )
    assert nameless == []
    assert page.locator("svg[role=img]:not([aria-label]):not([aria-labelledby])").count() == 0


def test_text_contrast(page, static):
    """Body text, secondary text and status colours reach 4.5 : 1 on their background."""
    script = """() => {
      const lum = c => { const v = c.match(/[0-9.]+/g).slice(0,3).map(Number).map(x => x/255).map(x => x <= .04045 ? x/12.92 : ((x+.055)/1.055)**2.4); return .2126*v[0]+.7152*v[1]+.0722*v[2]; };
      const back = e => { for (; e; e = e.parentElement) { const b = getComputedStyle(e).backgroundColor; if (b !== 'rgba(0, 0, 0, 0)') return b; } return 'rgb(255,255,255)'; };
      const out = [];
      for (const e of document.querySelectorAll('h1,h2,h3,h4,p,dt,dd,li,small,button,label,span,summary,a,td,th')) {
        if (!e.offsetParent || !e.textContent.trim() || e.disabled) continue;
        const a = lum(getComputedStyle(e).color), b = lum(back(e));
        const r = (Math.max(a,b)+.05)/(Math.min(a,b)+.05);
        if (r < 4.5) out.push([e.tagName, e.textContent.trim().slice(0,40), +r.toFixed(2)]);
      }
      return out; }"""
    for scheme in ("light", "dark"):
        page.emulate_media(color_scheme=scheme)
        page.goto(f"{static}?scenario=S01")
        expect(page.locator("#state")).to_have_text("FAULT")
        assert page.evaluate(script) == [], scheme
