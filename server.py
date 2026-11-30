"""Portfolio Terminal server: serves the dashboard, Ask Claude, Research and quotes.

Local:  python server.py   -> http://localhost:8000
Cloud:  set HOST=0.0.0.0, DASH_PASSWORD, AUTO_FETCH=1, DATA_DIR=/data (see DEPLOY.md).
When DASH_PASSWORD is set, every request except from this machine must log in.
With AUTO_FETCH=1 the server runs fetch.py itself on a schedule (no cron needed).
"""
import json
import os
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

from pathlib import Path

from snaptrade_common import ROOT, load_env

load_env()
DATA_DIR = Path(os.environ.get("DATA_DIR") or ROOT / "data")
AUTO_FETCH = os.environ.get("AUTO_FETCH", "") in ("1", "true", "yes")
HOST = os.environ.get("HOST", "127.0.0.1")          # 0.0.0.0 = reachable over Tailscale/LAN
PASSWORD = os.environ.get("DASH_PASSWORD", "")      # required for any non-local request
MODEL = os.environ.get("CLAUDE_MODEL", "claude-haiku-5-5")
PORT = int(os.environ.get("PORT", "8000"))

SYSTEM = """You are the analyst inside Justin's personal portfolio dashboard.
You get a JSON snapshot of his accounts (E*TRADE, Robinhood, Chase): balances,
positions, unrealized P&L, recent orders, and daily net-worth history.

- Answer from the data. Quote exact figures and name the accounts involved.
- Do the math precisely (weights, returns, overlap across accounts, cash drag).
- Be concise: a short answer first, then up to 5 bullets of supporting detail.
- If the data can't answer something (e.g. sector, tax lots, live prices), say so
  and say what data would be needed.
- You are read-only: never claim to place trades. Frame ideas as things to
  consider, not instructions; you are not his financial advisor."""


MARKET = [s.strip().upper() for s in os.environ.get(
    "MARKET_TICKERS", "SPY,QQQ,DIA,MAGS,XLV,XLE,XLF,FXI").split(",") if s.strip()]
_QCACHE = {}  # symbol -> (fetched_at, quote)


def _finnhub_get(path, params):
    import ssl
    import urllib.parse
    import urllib.request
    try:
        import certifi
        ctx = ssl.create_default_context(cafile=certifi.where())
    except ImportError:
        ctx = ssl.create_default_context()
    url = f"https://finnhub.io/api/v1/{path}?" + urllib.parse.urlencode({**params, "token": os.environ["FINNHUB_API_KEY"]})
    with urllib.request.urlopen(url, timeout=8, context=ctx) as r:
        return json.loads(r.read())


_SECTORS = {}


def sectors(symbols):
    out = {}
    for s in [x.upper() for x in symbols if x and len(x) <= 12][:40]:
        if s not in _SECTORS:
            try:
                _SECTORS[s] = (_finnhub_get("stock/profile2", {"symbol": s}) or {}).get("finnhubIndustry") or "Other"
            except Exception:
                continue
        out[s] = _SECTORS[s]
    return out


def finnhub_quote(sym):
    """One Finnhub /quote call, cached 60s. Free tier: 60 calls/minute."""
    import time
    import urllib.parse
    import urllib.request
    hit = _QCACHE.get(sym)
    if hit and time.time() - hit[0] < 60:
        return hit[1]
    url = "https://finnhub.io/api/v1/quote?" + urllib.parse.urlencode(
        {"symbol": sym, "token": os.environ["FINNHUB_API_KEY"]})
    import ssl
    try:  # python.org builds on macOS often lack root certs; certifi ships with the SDKs
        import certifi
        ctx = ssl.create_default_context(cafile=certifi.where())
    except ImportError:
        ctx = ssl.create_default_context()
    with urllib.request.urlopen(url, timeout=8, context=ctx) as r:
        q = json.loads(r.read())
    if not q or not q.get("c"):
        return None  # unknown symbol (e.g. crypto) or no data
    out = {"price": q["c"], "change": q.get("d"), "change_pct": q.get("dp"),
           "prev_close": q.get("pc"), "time": q.get("t")}
    _QCACHE[sym] = (time.time(), out)
    return out


def quotes(symbols):
    from concurrent.futures import ThreadPoolExecutor
    syms = list(dict.fromkeys(s.upper() for s in symbols if s and len(s) <= 12))[:45]
    res, errs = {}, []
    def one(s):
        try:
            res[s] = finnhub_quote(s)
        except Exception as e:
            res[s] = None
            errs.append(f"{type(e).__name__}: {e}")
    with ThreadPoolExecutor(max_workers=5) as ex:
        list(ex.map(one, syms))
    if errs:
        print(f"{len(errs)} quote(s) failed, e.g. {errs[0]}")
    return res, (errs[0] if errs else None)


def portfolio():
    p = DATA_DIR / "portfolio.json"
    return json.loads(p.read_text()) if p.exists() else None


# ---------- sessions & lockout ----------
import hashlib
import hmac as _hmac
import secrets
import time as _time

SESSION_DAYS = 30
_SECRET = hashlib.sha256(("pt-session|" + (os.environ.get("SESSION_SECRET") or PASSWORD)).encode()).digest()
_FAILS = {}  # ip -> [timestamps]


def new_session():
    exp = str(int(_time.time()) + SESSION_DAYS * 86400)
    nonce = secrets.token_hex(8)
    sig = _hmac.new(_SECRET, f"{exp}.{nonce}".encode(), hashlib.sha256).hexdigest()
    return f"{exp}.{nonce}.{sig}"


def session_valid(tok):
    try:
        exp, nonce, sig = tok.split(".")
        good = _hmac.new(_SECRET, f"{exp}.{nonce}".encode(), hashlib.sha256).hexdigest()
        return _hmac.compare_digest(sig, good) and int(exp) > _time.time()
    except Exception:
        return False


def record_failure(ip):
    now = _time.time()
    _FAILS[ip] = [t for t in _FAILS.get(ip, []) if now - t < 900] + [now]


def locked_out(ip):
    now = _time.time()
    return len([t for t in _FAILS.get(ip, []) if now - t < 900]) >= 5


LOGIN_HTML = """<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<meta name="robots" content="noindex"><title>Portfolio Terminal</title>
<link rel="manifest" href="/manifest.webmanifest"><link rel="apple-touch-icon" href="/icons/apple-touch-icon.png">
<meta name="apple-mobile-web-app-capable" content="yes"><meta name="theme-color" content="#070a12">
<style>body{margin:0;min-height:100vh;display:grid;place-items:center;background:#070a12;color:#e6ebf5;
font:16px/1.5 ui-monospace,Menlo,monospace}form{width:min(340px,88vw);padding:24px;border:1px solid #1c2640;
border-radius:8px;background:#0d1220}h1{font-size:15px;letter-spacing:.08em;margin:0 0 16px}
.logo{background:#5fb3ff;color:#04111f;border-radius:4px;padding:2px 6px;margin-right:8px;font-size:12px}
input{width:100%;box-sizing:border-box;font:inherit;font-size:16px;padding:12px;border-radius:5px;border:1px solid #2a3966;
background:#0a1020;color:#e6ebf5;margin-bottom:12px}button{width:100%;font:inherit;font-weight:700;padding:12px;
border-radius:5px;border:1px solid #33508f;background:#16244a;color:#e6ebf5;cursor:pointer}
p{color:#eb6263;font-size:13px;min-height:1em;margin:10px 0 0}</style></head><body>
<form method="post" action="/login"><h1><span class="logo">JB</span>PORTFOLIO TERMINAL</h1>
<input type="password" name="password" placeholder="Password" autocomplete="current-password" autofocus required>
<button>Sign in</button><p>{{msg}}</p></form></body></html>"""


# ---------- scheduled fetch (cloud) ----------
def fetch_loop():
    import traceback
    import fetch
    while True:
        try:
            if not fetch.should_skip_auto(force_auto=True):
                fetch.main()
        except Exception:
            traceback.print_exc()
        _time.sleep(900)


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *a, **k):
        super().__init__(*a, directory=str(ROOT), **k)

    ALLOWED = ("/dashboard.html", "/manifest.webmanifest", "/icons/", "/data/portfolio.json", "/api/", "/favicon.ico")

    # ---------- auth: login page + signed session cookie ----------
    def _client_ip(self):
        xff = self.headers.get("X-Forwarded-For", "")
        return xff.split(",")[0].strip() if xff else self.client_address[0]

    def _is_local(self):
        return not self.headers.get("X-Forwarded-For") and self.client_address[0] in ("127.0.0.1", "::1")

    def _authorized(self):
        if self._is_local():
            return True
        if not PASSWORD:
            return False
        from http.cookies import SimpleCookie
        c = SimpleCookie(self.headers.get("Cookie", ""))
        return "pt_session" in c and session_valid(c["pt_session"].value)

    def _gate(self):
        if self._authorized():
            return True
        if self.path.startswith("/api/") or self.path.startswith("/data/"):
            self._json({"error": "login required"}, 401)
        else:
            self.send_response(302)
            self.send_header("Location", "/login")
            self.end_headers()
        return False

    def _login_page(self, msg=""):
        b = LOGIN_HTML.replace("{{msg}}", msg).encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(b)))
        self.send_header("X-Robots-Tag", "noindex")
        self.end_headers()
        self.wfile.write(b)

    def _do_login(self):
        from urllib.parse import parse_qs
        ip = self._client_ip()
        if locked_out(ip):
            return self._login_page("Too many attempts. Try again in 15 minutes.")
        form = parse_qs(self.rfile.read(min(int(self.headers.get("Content-Length", 0)), 4096)).decode())
        import hmac
        if PASSWORD and hmac.compare_digest(form.get("password", [""])[0], PASSWORD):
            self.send_response(302)
            secure = "; Secure" if self.headers.get("X-Forwarded-Proto") == "https" else ""
            self.send_header("Set-Cookie", f"pt_session={new_session()}; Path=/; Max-Age={SESSION_DAYS*86400}; HttpOnly; SameSite=Lax{secure}")
            self.send_header("Location", "/dashboard.html")
            self.end_headers()
            return
        record_failure(ip)
        self._login_page("Wrong password.")

    def do_GET(self):
        if self.path.startswith("/login"):
            return self._login_page()
        if self.path.startswith("/logout"):
            self.send_response(302)
            self.send_header("Set-Cookie", "pt_session=; Path=/; Max-Age=0")
            self.send_header("Location", "/login")
            self.end_headers()
            return
        if self.path.startswith(("/manifest.webmanifest", "/icons/")):
            return super().do_GET()  # icons load before login (home-screen app)
        if not self._gate():
            return
        if self.path in ("/", ""):
            self.send_response(302)
            self.send_header("Location", "/dashboard.html")
            self.end_headers()
            return
        if not self.path.startswith(self.ALLOWED):  # never serve .env, scripts, snapshots
            return self.send_error(404)
        if self.path == "/api/health":
            return self._json({"ok": True, "model": MODEL,
                               "key": bool(os.environ.get("ANTHROPIC_API_KEY")),
                               "quotes": bool(os.environ.get("FINNHUB_API_KEY")), "market": MARKET})
        if self.path.startswith("/data/portfolio.json"):
            f = DATA_DIR / "portfolio.json"
            if not f.exists():
                return self.send_error(404)
            b = f.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(b)))
            self.end_headers()
            self.wfile.write(b)
            return
        if self.path.startswith("/api/sectors"):
            if not os.environ.get("FINNHUB_API_KEY"):
                return self._json({"sectors": {}})
            from urllib.parse import parse_qs, urlparse
            syms = parse_qs(urlparse(self.path).query).get("symbols", [""])[0].split(",")
            return self._json({"sectors": sectors(syms)})
        if self.path.startswith("/api/quotes"):
            if not os.environ.get("FINNHUB_API_KEY"):
                return self._json({"error": "Add FINNHUB_API_KEY to .env (free at finnhub.io)"}, 400)
            from urllib.parse import parse_qs, urlparse
            held = parse_qs(urlparse(self.path).query).get("symbols", [""])[0].split(",")
            q, err = quotes(MARKET + held)
            return self._json({"market": MARKET, "quotes": q,
                               "ok": sum(1 for v in q.values() if v), "error": err})
        return super().do_GET()

    def do_POST(self):
        if self.path == "/login":
            return self._do_login()
        if not self._gate():
            return
        if self.path == "/api/research":
            try:
                req = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))))
                return self._json(self.research(req))
            except Exception as e:
                return self._json({"error": str(e)}, 500)
        if self.path != "/api/ask":
            return self.send_error(404)
        try:
            req = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))))
            data = req.get("portfolio") or portfolio()
            if not data:
                return self._json({"error": "No portfolio data yet. Run fetch.py."}, 400)
            history = req.get("history", [])[-10:]  # last few turns for follow-ups

            import anthropic
            client = anthropic.Anthropic()  # reads ANTHROPIC_API_KEY
            msgs = [{"role": "user", "content":
                     "Portfolio snapshot (JSON):\n" + json.dumps(data, default=str)},
                    {"role": "assistant", "content": "Got it. What would you like to know?"}]
            msgs += [{"role": m["role"], "content": m["content"]} for m in history]
            msgs.append({"role": "user", "content": req["question"][:4000]})

            resp = client.messages.create(model=MODEL, max_tokens=1200,
                                          system=SYSTEM, messages=msgs)
            text = "".join(b.text for b in resp.content if b.type == "text")
            self._json({"answer": text, "model": MODEL})
        except Exception as e:
            self._json({"error": str(e)}, 500)

    def research(self, req):
        sym = str(req.get("symbol", ""))[:24]
        mode = req.get("mode", "brief")
        pos = req.get("position") or {}
        asks = {
            "brief": f"Give a current snapshot of {sym}: what the company/fund does, the latest price action, "
                     "and the 3-5 most important news items from the last 30 days, each with its date.",
            "case": f"Lay out the bull case and the bear case for {sym} as of today, 3-4 points each, "
                    "grounded in recent results, guidance and news. End with the 2-3 things to watch next.",
            "valuation": f"Summarize {sym}'s valuation and fundamentals today: P/E or relevant multiple vs its "
                         "5-year average and peers, revenue/earnings growth, margins, balance sheet, and the next "
                         "earnings date. For an ETF: expense ratio, top holdings, and what it tracks.",
            "fit": f"How does {sym} fit in my portfolio? Use my position and the portfolio data. Cover concentration, "
                   "overlap with my other holdings (same sector/ETF overlap), and what risk it adds.",
        }
        prompt = asks.get(mode, asks["brief"])
        prompt += ("\n\nMy position (JSON): " + json.dumps(pos, default=str)[:3000])
        if mode == "fit":
            data = portfolio()
            if data:
                slim = [{"symbol": p["symbol"], "type": p["asset_type"], "value": round(p["market_value"], 2)}
                        for p in data.get("positions", [])]
                prompt += "\n\nAll my holdings: " + json.dumps(slim)

        import anthropic
        client = anthropic.Anthropic()
        resp = client.messages.create(
            model=MODEL, max_tokens=1500,
            system=("You are an equity research assistant inside Justin's personal dashboard. Use web search for "
                    "anything current (prices, news, earnings, valuation) and give dates. Be concise: short sections "
                    "with bullets. Present facts and trade-offs, not buy/sell instructions; you are not his advisor."),
            tools=[{"type": "web_search_20250305", "name": "web_search", "max_uses": 4}],
            messages=[{"role": "user", "content": prompt}],
        )
        text, sources, seen = [], [], set()
        for b in resp.content:
            if b.type == "text":
                text.append(b.text)
                for c in (getattr(b, "citations", None) or []):
                    url = getattr(c, "url", None)
                    if url and url not in seen:
                        seen.add(url)
                        sources.append({"url": url, "title": getattr(c, "title", None) or url})
        return {"answer": "".join(text).strip() or "No answer returned.", "sources": sources[:8], "model": MODEL}

    def _json(self, obj, code=200):
        b = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)


if __name__ == "__main__":
    if HOST not in ("127.0.0.1", "localhost") and len(PASSWORD) < 12:
        raise SystemExit("Remote access needs DASH_PASSWORD of 12+ characters.")
    if AUTO_FETCH:
        import threading
        threading.Thread(target=fetch_loop, daemon=True).start()
        print("Auto-fetch on: every 15 min in market hours, every 6 h otherwise")
    where = "this Mac only" if HOST in ("127.0.0.1", "localhost") else "this Mac + your private network (password required)"
    print(f"Portfolio Terminal on http://localhost:{PORT}/dashboard.html  [{where}]  (Claude model: {MODEL})")
    ThreadingHTTPServer((HOST, PORT), Handler).serve_forever()
