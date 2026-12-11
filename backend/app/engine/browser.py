"""Browser robot: runs interpreted actions with Playwright and collects observations."""
import asyncio
import re
import time
from urllib.parse import urljoin

try:   # the API server on Vercel has no browser; only the worker needs Playwright
    from playwright.async_api import Error as PWError
    from playwright.async_api import async_playwright
except ImportError:   # pragma: no cover
    PWError = RuntimeError
    async_playwright = None

from ..config import ACTION_TIMEOUT_MS, BROWSER_WS_ENDPOINT, CHROME_EXECUTABLE, HEADLESS, RUN_MODE

# UI key -> (Playwright engine, channel)
BROWSERS = {
    "chrome": ("chromium", None),
    "edge": ("chromium", "msedge"),
    "firefox": ("firefox", None),
    "safari": ("webkit", None),
}
BROWSER_LABELS = {"chrome": "Chrome", "edge": "Edge", "firefox": "Firefox", "safari": "Safari"}
SIZES = {"desktop": (1440, 900), "tablet": (820, 1180), "mobile": (390, 844)}
SIZE_LABELS = {"desktop": "Desktop", "tablet": "Tablet", "mobile": "Mobile"}

ERROR_LEAK_RE = re.compile(
    r"(SQL syntax|sqlite3?\.|OperationalError|ProgrammingError|Traceback \(most recent call last\)|ORA-\d{5}|"
    r"SQLSTATE\[|PG::|mysql_fetch|Unclosed quotation mark|syntax error at or near|Warning: mysqli?|"
    r"Stack trace:|Exception in thread|at [\w$.]+\([\w]+\.java:\d+\))", re.I)

SNAPSHOT_JS = r"""() => {
  const out = [];
  const els = document.querySelectorAll('a[href],button,input,textarea,select,[role=button],[role=link]');
  const sel = (e) => {
    if (e.id) return '#' + CSS.escape(e.id);
    const tag = e.tagName.toLowerCase();
    if (e.name && document.querySelectorAll(tag + '[name="' + e.name + '"]').length === 1)
      return tag + '[name="' + e.name + '"]';
    const path = []; let n = e;
    while (n && n.nodeType === 1 && path.length < 6) {
      let s = n.tagName.toLowerCase();
      if (n.id) { path.unshift('#' + CSS.escape(n.id)); break; }
      const p = n.parentElement;
      if (p) { const sib = [...p.children].filter(c => c.tagName === n.tagName);
               if (sib.length > 1) s += ':nth-of-type(' + (sib.indexOf(n) + 1) + ')'; }
      path.unshift(s); n = p;
    }
    return path.join(' > ');
  };
  for (const e of els) {
    if (e.type === 'hidden') continue;
    const r = e.getBoundingClientRect(); const cs = getComputedStyle(e);
    if (r.width === 0 || r.height === 0 || cs.visibility === 'hidden' || cs.display === 'none') continue;
    let label = '';
    if (e.labels && e.labels.length) label = e.labels[0].innerText.trim();
    const isField = ['INPUT','TEXTAREA','SELECT'].includes(e.tagName);
    out.push({tag: e.tagName.toLowerCase(), type: e.type || '', selector: sel(e),
      text: isField ? '' : (e.innerText || e.value || '').trim().slice(0, 60),
      label: label.slice(0, 60), placeholder: e.placeholder || '', name: e.name || '',
      href: e.getAttribute('href') || '', aria: e.getAttribute('aria-label') || ''});
    if (out.length >= 80) break;
  }
  return {url: location.href, title: document.title, elements: out,
          text: document.body ? document.body.innerText.slice(0, 2500) : ''};
}"""

LAYOUT_JS = r"""(vwSet) => {
  // mobile emulation zooms out to fit wide pages, so compare against the set viewport width
  const vw = vwSet || window.innerWidth;
  const overflow = document.documentElement.scrollWidth > vw + 1;
  const cut = [];
  for (const e of document.querySelectorAll('nav, nav a, header a, button, [role=button], a.btn, .btn, input[type=submit]')) {
    const r = e.getBoundingClientRect(); const cs = getComputedStyle(e);
    if (r.width === 0 || r.height === 0 || cs.visibility === 'hidden' || cs.display === 'none') continue;
    if (r.right > vw + 1 || r.left < -1) cut.push((e.innerText || e.getAttribute('aria-label') || e.tagName).trim().slice(0, 40));
  }
  return {viewport_width: vw, page_width: document.documentElement.scrollWidth,
          horizontal_overflow: overflow, offscreen_elements: cut.slice(0, 10)};
}"""

SEMANTIC = {
    "@email": ["input[type=email]", "input[name*=email i]", "input[id*=email i]", "input[name*=user i]",
               "input[id*=user i]", "input[autocomplete=username]", "input[name*=login i]"],
    "@password": ["input[type=password]"],
    "@search": ["input[type=search]", "input[name=q]", "input[name*=search i]", "input[placeholder*=search i]"],
    "@text": ["input[type=search]", "input[type=text]", "input:not([type])", "textarea", "input[type=email]"],
}


class ActionError(Exception):
    pass


class BrowserUnavailable(Exception):
    pass


CLOUD = RUN_MODE == "cloud" or bool(BROWSER_WS_ENDPOINT and RUN_MODE != "local")
CLOUD_BROWSERS = {"chrome", "edge"}   # the cloud browser is Chromium


def _vendor_libs():
    """Vercel's Python runtime lacks libatomic.so.1, which Playwright's Node driver needs."""
    import os
    from pathlib import Path
    from ..config import IS_VERCEL
    vendor = Path(__file__).resolve().parents[2] / "vendor" / "lib"
    if IS_VERCEL and vendor.is_dir() and str(vendor) not in os.environ.get("LD_LIBRARY_PATH", ""):
        os.environ["LD_LIBRARY_PATH"] = f"{vendor}:{os.environ.get('LD_LIBRARY_PATH', '')}".rstrip(":")


class BrowserPool:
    """Starts each browser engine once per run and hands out fresh contexts.

    In cloud mode every test case gets its own short session on the hosted Chrome
    (free cloud plans limit a session to about 2 minutes)."""

    def __init__(self):
        self.pw = None
        self.browsers: dict[str, object] = {}
        self.notes: dict[str, str] = {}
        self._cloud = []

    async def __aenter__(self):
        _vendor_libs()
        self.pw = await async_playwright().start()
        return self

    async def __aexit__(self, *exc):
        for b in list(self.browsers.values()) + self._cloud:
            try:
                await b.close()
            except Exception:
                pass
        await self.pw.stop()

    async def _launch(self, key: str):
        engine, channel = BROWSERS[key]
        launcher = getattr(self.pw, engine)
        kwargs = {"headless": HEADLESS}
        if channel:
            kwargs["channel"] = channel
        elif engine == "chromium" and CHROME_EXECUTABLE:
            kwargs["executable_path"] = CHROME_EXECUTABLE
        try:
            return await launcher.launch(**kwargs)
        except PWError as e:
            if channel == "msedge":  # Edge not installed: Edge is Chromium, use the Chromium engine
                self.notes[key] = "Edge is not installed here, so the Chromium engine (same as Edge) was used."
                k2 = {"headless": HEADLESS}
                if CHROME_EXECUTABLE:
                    k2["executable_path"] = CHROME_EXECUTABLE
                return await launcher.launch(**k2)
            raise BrowserUnavailable(
                f"{BROWSER_LABELS.get(key, key)} is not installed for the robot. "
                f"Run: playwright install {engine}") from e

    async def new_page(self, key: str, width: int, height: int, mobile: bool = False):
        opts = {"viewport": {"width": width, "height": height}, "ignore_https_errors": True}
        if mobile and BROWSERS[key][0] != "firefox":
            opts.update(is_mobile=True, has_touch=True)
        if CLOUD:
            if key not in CLOUD_BROWSERS:
                raise BrowserUnavailable(f"The cloud browser is Chrome only, so {BROWSER_LABELS.get(key, key)} "
                                         "was skipped. Run the worker on a computer to test other browsers.")
            if not BROWSER_WS_ENDPOINT:
                raise BrowserUnavailable("No cloud browser configured (BROWSERLESS_TOKEN).")
            try:
                browser = await self.pw.chromium.connect_over_cdp(BROWSER_WS_ENDPOINT, timeout=30000)
            except PWError as e:
                msg = str(e).split("\n")[0][:200]
                if "401" in msg or "403" in msg or "429" in msg:
                    msg += " (check the Browserless token and the free plan's monthly units)"
                raise BrowserUnavailable(f"Could not connect to the cloud browser: {msg}") from e
            self._cloud.append(browser)
            if key == "edge":
                self.notes[key] = "Ran on the cloud Chromium engine (same engine as Edge)."
            ctx = await browser.new_context(**opts)
        else:
            if key not in self.browsers:
                self.browsers[key] = await self._launch(key)
            ctx = await self.browsers[key].new_context(**opts)
        ctx.set_default_timeout(ACTION_TIMEOUT_MS)
        return ctx, await ctx.new_page()


async def snapshot(page) -> dict:
    try:
        return await page.evaluate(SNAPSHOT_JS)
    except PWError:
        return {"url": page.url, "title": "", "elements": [], "text": ""}


def describe(action: dict) -> str:
    if action.get("description"):
        return action["description"]
    a = action.get("action")
    target = action.get("target") or action.get("selector") or ""
    if isinstance(target, str) and target.startswith("@link:"):
        target = "link"
    return {
        "goto": f"opening {action.get('url') or 'the page'}",
        "click": f"clicking {target}",
        "fill": f"typing into {target}",
        "press": f"pressing {action.get('key', 'Enter')}",
        "wait": "waiting",
        "set_viewport": f"resizing to {action.get('width')} px",
        "measure_load": "measuring page load time",
        "check_links": "checking links",
        "tamper_url": "changing the ID in the URL",
        "repeat": f"repeating {action.get('times')} times",
    }.get(a, a or "working")


class Executor:
    def __init__(self, page, base_url: str, secrets: dict, on_step=None, stop_event=None):
        self.page = page
        self.base_url = base_url.rstrip("/") + "/"
        self.secrets = secrets
        self.on_step = on_step          # async callback(description)
        self.stop_event = stop_event
        self.done: list[dict] = []
        self.last_field = None
        self.obs: dict = {"dialogs": [], "console_errors": [], "failed_actions": [], "notes": [],
                          "last_status": None, "load_time_ms": None, "broken_links": [], "links_checked": 0}
        page.on("dialog", self._on_dialog)
        page.on("console", lambda m: m.type == "error" and len(self.obs["console_errors"]) < 10
                and self.obs["console_errors"].append(m.text[:200]))
        page.on("response", self._on_response)

    # ---- event hooks
    def _on_dialog(self, dialog):
        self.obs["dialogs"].append(f"{dialog.type}: {dialog.message[:120]}")
        asyncio.ensure_future(dialog.dismiss())

    def _on_response(self, resp):
        try:
            if resp.request.is_navigation_request() and resp.frame == self.page.main_frame:
                self.obs["last_status"] = resp.status
        except Exception:
            pass

    # ---- helpers
    def _sub(self, value) -> str:
        value = "" if value is None else str(value)
        return (value.replace("{{valid_email}}", self.secrets.get("email") or "")
                     .replace("{{valid_password}}", self.secrets.get("password") or ""))

    def _url(self, url: str) -> str:
        url = (url or "").strip()
        if url.startswith(("http://", "https://")):
            return url
        return urljoin(self.base_url, url.lstrip("/")) if url else self.base_url.rstrip("/")

    async def _first_visible(self, locator):
        try:
            n = await locator.count()
        except PWError:
            return None
        for i in range(min(n, 8)):
            el = locator.nth(i)
            try:
                if await el.is_visible():
                    return el
            except PWError:
                continue
        return None

    async def resolve(self, action: dict):
        page = self.page
        sel = action.get("selector")
        if sel:
            try:
                el = await self._first_visible(page.locator(sel))
                if el:
                    return el
            except PWError:
                pass
        target = str(action.get("target") or "").strip()
        cands = []
        if target in SEMANTIC:
            cands = [page.locator(s) for s in SEMANTIC[target]]
        elif target == "@submit":
            scope = None
            if self.last_field is not None:
                scope = self.last_field.locator("xpath=ancestor::form[1]")
                if not await scope.count():
                    scope = None
            base = scope or page
            cands = [base.locator("button[type=submit]"), base.locator("input[type=submit]"),
                     base.locator("form button:not([type=button])"),
                     page.get_by_role("button", name=re.compile(r"log ?in|sign ?in|submit|send|search|save|pay|continue", re.I)),
                     page.locator("form button")]
        elif target.startswith("@link:"):
            rx = re.compile(target[6:], re.I)
            cands = [page.get_by_role("link", name=rx), page.get_by_role("button", name=rx)]
        elif target:
            cands = [page.get_by_label(target), page.get_by_placeholder(target),
                     page.get_by_role("button", name=target), page.get_by_role("link", name=target),
                     page.get_by_text(target)]
        for c in cands:
            el = await self._first_visible(c)
            if el:
                return el
        raise ActionError(f"could not find {target or sel or 'the element'} on {page.url}")

    async def _highlight(self, el):
        try:
            await el.evaluate("e => { e.style.outline = '3px solid #2f8cff'; e.style.outlineOffset = '3px'; }")
        except PWError:
            pass

    async def _settle(self):
        try:
            await self.page.wait_for_load_state("domcontentloaded", timeout=5000)
        except PWError:
            pass
        await self.page.wait_for_timeout(250)

    # ---- action runner
    async def run(self, actions: list[dict], repair=None, depth: int = 0) -> None:
        i = 0
        repairs = 0
        while i < len(actions):
            if self.stop_event is not None and self.stop_event.is_set():
                raise asyncio.CancelledError("stopped")
            action = actions[i]
            if self.on_step and depth == 0:
                await self.on_step(describe(action), i + 1, len(actions))
            try:
                await self.do(action, depth)
                self.done.append({k: v for k, v in action.items() if k != "actions"})
            except (ActionError, PWError) as e:
                err = str(e).split("\n")[0][:200]
                new = None
                if repair and depth == 0 and repairs < 2:
                    repairs += 1
                    new = await repair(self.done, action, err, await snapshot(self.page))
                if new is not None:
                    actions = actions[:i] + new
                    self.obs["notes"].append(f"AI repaired step '{describe(action)}'")
                    continue
                self.obs["failed_actions"].append({"action": describe(action), "error": err})
                if action.get("action") in ("goto", "fill", "click", "press", "select", "check"):
                    return  # later steps depend on this one
            i += 1

    async def do(self, a: dict, depth: int = 0):
        page = self.page
        kind = a.get("action")
        if kind == "goto":
            resp = await page.goto(self._url(a.get("url", "")), wait_until="domcontentloaded")
            if resp:
                self.obs["last_status"] = resp.status
        elif kind == "click":
            el = await self.resolve(a)
            await self._highlight(el)
            if self.on_step and depth == 0:
                await self.on_step(None, None, None)  # refresh live frame with highlight
            await el.click()
            await self._settle()
        elif kind == "fill":
            el = await self.resolve(a)
            self.last_field = el
            await self._highlight(el)
            await el.fill(self._sub(a.get("value")))
        elif kind == "press":
            key = a.get("key") or "Enter"
            if a.get("selector") or a.get("target"):
                el = await self.resolve(a)
                await el.press(key)
            else:
                await page.keyboard.press(key)
            await self._settle()
        elif kind == "select":
            el = await self.resolve(a)
            try:
                await el.select_option(label=self._sub(a.get("value")))
            except PWError:
                await el.select_option(self._sub(a.get("value")))
        elif kind == "check":
            el = await self.resolve(a)
            await el.check()
        elif kind == "wait":
            await page.wait_for_timeout(min(int(a.get("ms") or 1000), 10000))
        elif kind == "set_viewport":
            w = max(240, min(int(a.get("width") or 1440), 3840))
            h = max(400, min(int(a.get("height") or 800), 2400))
            await page.set_viewport_size({"width": w, "height": h})
        elif kind == "measure_load":
            if page.url in ("about:blank", ""):
                await page.goto(self.base_url, wait_until="domcontentloaded")
            t0 = time.perf_counter()
            resp = await page.reload(wait_until="load")
            wall = (time.perf_counter() - t0) * 1000
            if resp:
                self.obs["last_status"] = resp.status
            nav = await page.evaluate(
                "() => { const n = performance.getEntriesByType('navigation')[0];"
                " return n && n.loadEventEnd > 0 ? n.loadEventEnd - n.startTime : null; }")
            self.obs["load_time_ms"] = round(nav if nav else wall)
        elif kind == "check_links":
            await self._check_links(a.get("scope") or "body")
        elif kind == "tamper_url":
            await self._tamper()
        elif kind == "repeat":
            times = max(1, min(int(a.get("times") or 1), 20))
            for n in range(times):
                if self.on_step and depth == 0:
                    await self.on_step(f"{describe(a)} (try {n + 1} of {times})", None, None)
                await self.run(a.get("actions") or [], depth=depth + 1)
        elif kind == "screenshot":
            pass
        else:
            raise ActionError(f"unknown action '{kind}'")

    async def _check_links(self, scope: str):
        page = self.page
        if page.url in ("about:blank", ""):
            await page.goto(self.base_url, wait_until="domcontentloaded")
        try:
            hrefs = await page.eval_on_selector_all(f"{scope} a[href]", "els => els.map(e => e.href)")
        except PWError:
            hrefs = []
        if not hrefs and scope != "body":
            self.obs["notes"].append(f"No links found inside '{scope}', checked the whole page instead")
            hrefs = await page.eval_on_selector_all("a[href]", "els => els.map(e => e.href)")
        seen = []
        for h in hrefs:
            if h.startswith(("http://", "https://")) and h.split("#")[0] not in seen:
                seen.append(h.split("#")[0])
        for href in seen[:40]:
            try:
                r = await page.request.get(href, timeout=10000)
                if r.status >= 400:
                    self.obs["broken_links"].append(f"{href} ({r.status})")
            except PWError as e:
                self.obs["broken_links"].append(f"{href} ({str(e).splitlines()[0][:60]})")
        self.obs["links_checked"] = len(seen[:40])

    async def _tamper(self):
        page = self.page
        rx = re.compile(r"([?&/](?:id|user|userid|user_id|uid|account|order|profile)[=/])(\d+)", re.I)
        url = page.url
        m = rx.search(url)
        if not m:
            hrefs = await page.eval_on_selector_all("a[href]", "els => els.map(e => e.href)")
            for h in hrefs:
                if rx.search(h):
                    url, m = h, rx.search(h)
                    break
        if not m:
            raise ActionError("no URL with an ID was found to change")
        new_id = int(m.group(2)) + 1
        new_url = url[:m.start(2)] + str(new_id) + url[m.end(2):]
        self.obs["tampered_url"] = new_url
        resp = await page.goto(new_url, wait_until="domcontentloaded")
        if resp:
            self.obs["last_status"] = resp.status

    async def finish(self) -> dict:
        page = self.page
        o = self.obs
        o["final_url"] = page.url
        o["https"] = page.url.startswith("https://")
        try:
            o["title"] = await page.title()
            text = await page.evaluate("() => document.body ? document.body.innerText : ''")
        except PWError:
            text = ""
        o["page_text"] = text[:1500]
        o["page_text_full"] = text[:20000]
        leaks = ERROR_LEAK_RE.findall(text or "")
        o["error_leaks"] = sorted(set(leaks))[:5]
        try:
            vp = page.viewport_size or {}
            o.update(await page.evaluate(LAYOUT_JS, vp.get("width")))
        except PWError:
            pass
        o["steps_done"] = len(self.done)
        return o


# ---------------------------------------------------------------- checks
def _num(text: str):
    m = re.search(r"-?\d[\d,]*(?:\.\d+)?", text or "")
    return float(m.group(0).replace(",", "")) if m else None


async def evaluate_checks(page, checks: list[dict], obs: dict) -> list[dict]:
    """Run the plan's checks on the final page. Returns [{description, ok, detail}]."""
    out = []
    text = (obs.get("page_text_full") or obs.get("page_text") or "").lower()
    url = (obs.get("final_url") or page.url or "").lower()
    for c in checks[:15]:
        kind = c.get("check")
        desc = c.get("description") or kind
        ok, detail = False, ""
        try:
            if kind == "url_contains":
                v = str(c.get("value", "")).lower()
                ok, detail = v in url, f"URL is {obs.get('final_url')}"
            elif kind == "url_not_contains":
                v = str(c.get("value", "")).lower()
                ok, detail = v not in url, f"URL is {obs.get('final_url')}"
            elif kind == "text_visible":
                t = str(c.get("text", ""))
                ok, detail = t.lower() in text, f'"{t}" is not on the page'
            elif kind == "text_absent":
                t = str(c.get("text", ""))
                ok, detail = t.lower() not in text, f'"{t}" is on the page'
            elif kind in ("element_visible", "element_absent", "element_text", "element_count", "sorted"):
                loc = page.locator(c.get("selector") or "body")
                n = await loc.count()
                if kind == "element_visible":
                    ok = n > 0 and await loc.first.is_visible()
                    detail = f"{c.get('selector')} is not visible"
                elif kind == "element_absent":
                    ok = n == 0 or not await loc.first.is_visible()
                    detail = f"{c.get('selector')} is still visible"
                elif kind == "element_text":
                    got = (await loc.first.inner_text()) if n else ""
                    ok = str(c.get("text", "")).lower() in got.lower()
                    detail = f"{c.get('selector')} shows \"{got.strip()[:60]}\"" if n else f"{c.get('selector')} not found"
                elif kind == "element_count":
                    lo, hi = c.get("min"), c.get("max")
                    ok = (lo is None or n >= int(lo)) and (hi is None or n <= int(hi))
                    detail = f"found {n} of {c.get('selector')}"
                else:   # sorted
                    vals = [v.strip() for v in await loc.all_inner_texts()]
                    if c.get("numeric", True):
                        vals = [x for x in (_num(v) for v in vals) if x is not None]
                    else:
                        vals = [v.lower() for v in vals]
                    want = sorted(vals, reverse=c.get("order") == "desc")
                    ok = len(vals) > 1 and vals == want
                    detail = f"order on the page: {', '.join(str(v) for v in vals[:8])}"
            elif kind == "status_in":
                vals = [int(v) for v in c.get("values") or []]
                st = obs.get("last_status")
                ok, detail = st in vals, f"status was {st}"
            elif kind == "load_time_under":
                lt = obs.get("load_time_ms")
                ok = lt is not None and lt < float(c.get("ms") or 3000)
                detail = f"load time {lt} ms" if lt is not None else "load time was not measured"
            elif kind == "fits_screen":
                cut = obs.get("offscreen_elements") or []
                ok = not obs.get("horizontal_overflow") and not cut
                detail = (f"at {obs.get('viewport_width')} px the page is {obs.get('page_width')} px wide"
                          + (f"; cut off: {', '.join(cut[:3])}" if cut else ""))
            elif kind == "no_script_ran":
                d = obs.get("dialogs") or []
                ok, detail = not d, f"a script ran ({d[0] if d else ''})"
            elif kind == "no_error_details":
                leaks = obs.get("error_leaks") or []
                ok, detail = not leaks, f"error details shown: {', '.join(leaks)}"
            elif kind == "no_broken_links":
                b = obs.get("broken_links") or []
                ok, detail = not b, f"{len(b)} broken link(s): {', '.join(b[:3])}"
            else:
                ok, detail = True, f"unknown check '{kind}' skipped"
        except Exception as e:   # bad selector etc.
            ok, detail = False, f"check could not run: {str(e).splitlines()[0][:120]}"
        out.append({"description": desc, "ok": bool(ok), "detail": detail if not ok else ""})
    return out
