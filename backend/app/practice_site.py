"""Practice website the team owns, used for the live demo (never test sites without permission).

Served at /practice. It has a login with lockout, a private account page with access
control, a search box that escapes input, a footer, and ONE deliberate bug: on small
screens the "Get started" buttons push the page wider than the phone (TC-10 fails).
Turn the bug off with /practice/__bugs?mobile=0 and re-run to demo regression testing.
"""
import hashlib
import hmac
import html
import time

from fastapi import APIRouter, Form, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse

from . import storage
from .config import SECRET_KEY

router = APIRouter(prefix="/practice", include_in_schema=False)

USERS = {
    1: {"email": "demo@practice.test", "password": "Demo@123", "name": "Demo User", "phone": "0300 1234567"},
    2: {"email": "sara@practice.test", "password": "Sara@456", "name": "Sara Khan", "phone": "0321 7654321"},
}
PRODUCTS = [
    ("Wireless Mouse", 2499), ("Mechanical Keyboard", 8999), ("USB-C Hub", 4599),
    ("Laptop Stand", 3299), ("Noise-cancelling Headphones", 15999), ("Webcam 1080p", 6499),
]
MAX_ATTEMPTS = 5
# Shared in the database (kv table) so it also works on serverless hosting with many instances.
_DEFAULT = {"attempts": {}, "locked": {}, "bugs": {"mobile": True}}
_cache = {"bugs": None, "at": 0.0}


def _state() -> dict:
    s = storage.get_value("practice") or {}
    return {**_DEFAULT, **s}


def _save(s: dict) -> None:
    storage.set_value("practice", s)
    _cache["bugs"], _cache["at"] = s["bugs"], time.monotonic()


def _bugs() -> dict:
    if _cache["bugs"] is None or time.monotonic() - _cache["at"] > 3:
        _cache["bugs"], _cache["at"] = _state()["bugs"], time.monotonic()
    return _cache["bugs"]


def _sign(uid: int) -> str:   # stateless session cookie: "<uid>.<hmac>"
    mac = hmac.new(SECRET_KEY.encode(), f"practice:{uid}".encode(), hashlib.sha256).hexdigest()[:32]
    return f"{uid}.{mac}"

CSS = """
*{box-sizing:border-box}body{margin:0;font-family:-apple-system,Segoe UI,Roboto,Arial,sans-serif;color:#1d1d1f;background:#fafafa}
header{display:flex;align-items:center;justify-content:space-between;padding:14px 24px;background:#fff;border-bottom:1px solid #e5e5ea;flex-wrap:wrap;gap:8px}
.logo{font-weight:700;font-size:18px;color:#1d1d1f;text-decoration:none}nav a{margin-left:16px;color:#0071e3;text-decoration:none;font-size:15px}
main{max-width:960px;margin:0 auto;padding:32px 20px}h1{font-size:32px;margin:0 0 8px}.muted{color:#6e6e73}
.card{background:#fff;border:1px solid #e5e5ea;border-radius:14px;padding:24px}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(200px,1fr));gap:16px;margin-top:20px}
.btn{display:inline-block;background:#0071e3;color:#fff;border:0;border-radius:10px;padding:12px 22px;font-size:15px;text-decoration:none;cursor:pointer}
.btn.secondary{background:#1d1d1f}label{display:block;font-weight:600;font-size:14px;margin:14px 0 6px}
input{width:100%;padding:11px 12px;border:1px solid #d2d2d7;border-radius:10px;font-size:15px}
.err{color:#d70015;font-size:13px;margin-top:6px}.alert{background:#fff2f2;color:#d70015;border-radius:10px;padding:10px 12px;margin-bottom:12px}
.ok{background:#eefaf0;color:#1f8a3b;border-radius:10px;padding:10px 12px}form.search{display:flex;gap:8px;margin:20px 0}
footer{border-top:1px solid #e5e5ea;padding:20px 24px;text-align:center;font-size:14px}footer a{margin:0 10px;color:#6e6e73}
.cta{display:flex;gap:12px;margin-top:20px}.price{font-weight:700}
"""
BUG_CSS = ".cta{min-width:620px}.cta .btn{white-space:nowrap;padding:14px 40px}"


def _page(title: str, body: str, user=None) -> HTMLResponse:
    nav = ('<a href="/practice/dashboard">Dashboard</a><a href="/practice/logout">Log out</a>' if user
           else '<a href="/practice/">Home</a><a href="/practice/search">Shop</a><a href="/practice/login">Login</a>')
    bug = BUG_CSS if _bugs().get("mobile") else ""
    return HTMLResponse(f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>{html.escape(title)} · Practice Store</title>
<style>{CSS}{bug}</style></head><body>
<header><a class="logo" href="/practice/">Practice Store</a><nav>{nav}</nav></header>
<main>{body}</main>
<footer><a href="/practice/about">About</a><a href="/practice/contact">Contact</a>
<a href="/practice/privacy">Privacy</a><a href="/practice/terms">Terms</a></footer></body></html>""")


def _user(request: Request):
    raw = request.cookies.get("practice_session") or ""
    try:
        uid = int(raw.split(".")[0])
    except ValueError:
        return None, None
    if uid in USERS and hmac.compare_digest(raw, _sign(uid)):
        return uid, USERS[uid]
    return None, None


@router.get("/", response_class=HTMLResponse)
@router.get("", response_class=HTMLResponse)
def home(request: Request):
    _, user = _user(request)
    cards = "".join(f'<div class="card"><b>{html.escape(n)}</b><p class="price">Rs {p:,}</p></div>'
                    for n, p in PRODUCTS[:3])
    return _page("Home", f"""<h1>Gear for your desk</h1><p class="muted">A small practice shop for automated testing.</p>
<div class="cta"><a class="btn" href="/practice/search">Get started</a><a class="btn secondary" href="/practice/login">Sign in to your account</a></div>
<form class="search" action="/practice/search" method="get"><input type="search" name="q" placeholder="Search products" aria-label="Search products">
<button class="btn" type="submit">Search</button></form><div class="grid">{cards}</div>""", user)


@router.get("/search", response_class=HTMLResponse)
def search(request: Request, q: str = ""):
    _, user = _user(request)
    items = [(n, p) for n, p in PRODUCTS if q.lower() in n.lower()] if q else PRODUCTS
    cards = "".join(f'<div class="card"><b>{html.escape(n)}</b><p class="price">Rs {p:,}</p></div>' for n, p in items)
    title = f"Results for “{html.escape(q)}”" if q else "All products"
    return _page("Shop", f"""<h1>{title}</h1>
<form class="search" action="/practice/search" method="get"><input type="search" name="q" value="{html.escape(q)}" placeholder="Search products" aria-label="Search products">
<button class="btn" type="submit">Search</button></form>
<div class="grid">{cards or '<p class="muted">No products found.</p>'}</div>""", user)


def _login_form(email="", errors=None, alert="") -> str:
    errors = errors or {}
    e = lambda k: f'<div class="err">{errors[k]}</div>' if k in errors else ""  # noqa: E731
    al = f'<div class="alert" role="alert">{html.escape(alert)}</div>' if alert else ""
    return f"""<div class="card" style="max-width:420px;margin:0 auto"><h1>Sign in</h1>{al}
<form method="post" action="/practice/login" novalidate>
<label for="email">Email</label><input id="email" name="email" type="email" value="{html.escape(email)}" placeholder="you@example.com">{e('email')}
<label for="password">Password</label><input id="password" name="password" type="password" placeholder="Your password">{e('password')}
<p><button class="btn" type="submit" style="width:100%">Login</button></p></form>
<p class="muted" style="font-size:13px">Test account: demo@practice.test / Demo@123</p></div>"""


@router.get("/login", response_class=HTMLResponse)
def login_page(request: Request):
    uid, user = _user(request)
    if uid:
        return RedirectResponse("/practice/dashboard", 303)
    return _page("Login", _login_form())


@router.post("/login", response_class=HTMLResponse)
def login(email: str = Form(""), password: str = Form("")):
    email = email.strip()
    errors = {}
    if not email:
        errors["email"] = "Email is required."
    if not password:
        errors["password"] = "Password is required."
    if errors:
        return _page("Login", _login_form(email, errors))
    key = email.lower()
    state = _state()
    until = state["locked"].get(key)
    if until and until > time.time():
        return _page("Login", _login_form(email, alert="Your account is locked after 5 failed attempts. "
                                                       "Try again in 15 minutes."))
    uid = next((i for i, u in USERS.items() if u["email"] == key and u["password"] == password), None)
    if not uid:   # plain dictionary lookup: no SQL, so injection text is just a wrong email
        state["attempts"][key] = state["attempts"].get(key, 0) + 1
        if state["attempts"][key] >= MAX_ATTEMPTS:
            state["locked"][key] = time.time() + 15 * 60
            _save(state)
            return _page("Login", _login_form(email, alert="Your account is locked after 5 failed attempts. "
                                                           "Try again in 15 minutes."))
        _save(state)
        return _page("Login", _login_form(email, alert="Invalid email or password."))
    if state["attempts"].pop(key, None) is not None:
        _save(state)
    resp = RedirectResponse("/practice/dashboard", 303)
    resp.set_cookie("practice_session", _sign(uid), httponly=True, samesite="lax", path="/practice")
    return resp


@router.get("/dashboard", response_class=HTMLResponse)
def dashboard(request: Request):
    uid, user = _user(request)
    if not uid:
        return RedirectResponse("/practice/login", 303)
    return _page("Dashboard", f"""<h1>Dashboard</h1><p class="muted">Welcome back, {html.escape(user['name'])}.</p>
<div class="grid"><div class="card"><b>Orders</b><p>2 orders on the way</p></div>
<div class="card"><b>Account</b><p><a href="/practice/account?id={uid}">My account</a></p></div></div>""", user)


@router.get("/account", response_class=HTMLResponse)
def account(request: Request, id: int = 0):
    uid, user = _user(request)
    if not uid:
        return RedirectResponse("/practice/login", 303)
    if id != uid:
        r = _page("Access denied", '<div class="card"><h1>Access denied</h1>'
                  '<p class="muted">You can only view your own account (403).</p></div>', user)
        r.status_code = 403
        return r
    return _page("My account", f"""<div class="card"><h1>My account</h1><p>Name: {html.escape(user['name'])}</p>
<p>Email: {html.escape(user['email'])}</p><p>Phone: {html.escape(user['phone'])}</p></div>""", user)


@router.get("/logout")
def logout(request: Request):
    resp = RedirectResponse("/practice/", 303)
    resp.delete_cookie("practice_session", path="/practice")
    return resp


@router.get("/{page}", response_class=HTMLResponse)
def info(request: Request, page: str):
    texts = {"about": "We sell desk gear. This shop exists so AI Test Runner has a safe site to test.",
             "contact": "Email us at hello@practice.test.", "privacy": "We keep no real data.",
             "terms": "Practice use only."}
    if page.startswith("__"):
        return _internal(request, page)
    if page not in texts:
        r = _page("Not found", '<h1>Page not found</h1>')
        r.status_code = 404
        return r
    _, user = _user(request)
    return _page(page.title(), f"<h1>{page.title()}</h1><p>{texts[page]}</p>", user)


def _internal(request: Request, page: str):
    if page == "__reset":   # called by the runner before every test case
        state = _state()
        state["attempts"], state["locked"] = {}, {}
        _save(state)
        return JSONResponse({"ok": True})
    if page == "__bugs":
        state = _state()
        mobile = request.query_params.get("mobile")
        if mobile is not None:
            state["bugs"] = {**state["bugs"], "mobile": mobile not in ("0", "false", "off")}
            _save(state)
        return JSONResponse({"bugs": state["bugs"]})
    return JSONResponse({"error": "unknown"}, status_code=404)
