"""GitHub Actions helper for the free GitHub Pages version.

  python ghpages.py restore   # decrypt the last published bundle -> state/ (history)
  python ghpages.py publish   # encrypt portfolio + history + keys -> site/

Everything published is AES-256-GCM encrypted with DASH_PASSWORD
(PBKDF2-SHA256, 600k iterations). Prints nothing about your data,
because Actions logs on a public repo are public.
"""
import base64
import json
import os
import shutil
import sys
from pathlib import Path

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC

ROOT = Path(__file__).resolve().parent
STATE = Path(os.environ.get("DATA_DIR", ROOT / "state"))
SITE = ROOT / "site"
PREV = ROOT / "prev" / "data.enc.json"   # checked out from the gh-pages branch
ITER = 600_000
b64 = lambda b: base64.b64encode(b).decode()


def key_for(password, salt, iterations=ITER):
    kdf = PBKDF2HMAC(algorithm=hashes.SHA256(), length=32, salt=salt, iterations=iterations)
    return kdf.derive(password.encode())


def password():
    pw = os.environ.get("DASH_PASSWORD", "")
    if len(pw) < 16:
        sys.exit("DASH_PASSWORD secret must be at least 16 characters (use 4-5 random words).")
    return pw


def restore():
    STATE.mkdir(parents=True, exist_ok=True)
    if not PREV.exists():
        print("no previous bundle (first run)")
        return
    env = json.loads(PREV.read_text())
    try:
        k = key_for(password(), base64.b64decode(env["salt"]), env.get("iter", ITER))
        bundle = json.loads(AESGCM(k).decrypt(base64.b64decode(env["iv"]), base64.b64decode(env["ct"]), None))
    except Exception:
        print("previous bundle not readable with this password; starting history fresh")
        return
    for name in ("snapshots", "backfill", "intraday", "activities"):
        if bundle.get(name):
            (STATE / f"{name}.json").write_text(json.dumps(bundle[name]))
    print("history restored")


def publish():
    pw = password()
    portfolio = json.loads((STATE / "portfolio.json").read_text())
    load = lambda n: json.loads((STATE / f"{n}.json").read_text()) if (STATE / f"{n}.json").exists() else {}
    repo = os.environ.get("GITHUB_REPOSITORY", "")
    bundle = {
        "portfolio": portfolio,
        "snapshots": load("snapshots"),
        "backfill": load("backfill"),
        "intraday": load("intraday") or [],
        "activities": load("activities"),
        "cfg": {
            "anthropic_key": os.environ.get("ANTHROPIC_API_KEY", ""),
            "finnhub_key": os.environ.get("FINNHUB_API_KEY", ""),
            "model": os.environ.get("CLAUDE_MODEL") or "claude-haiku-5-5",
            "market": [s.strip().upper() for s in (os.environ.get("MARKET_TICKERS") or
                       "SPY,QQQ,DIA,MAGS,XLV,XLE,XLF,FXI").split(",") if s.strip()],
            "repo": repo,
            "branch": os.environ.get("GITHUB_REF_NAME", "main"),
            "dispatch_token": os.environ.get("DISPATCH_TOKEN", ""),
        },
    }
    # keep the same salt so devices that chose "keep unlocked" stay unlocked
    salt = None
    if PREV.exists():
        try:
            prev = json.loads(PREV.read_text())
            s = base64.b64decode(prev["salt"])
            AESGCM(key_for(pw, s, prev.get("iter", ITER))).decrypt(
                base64.b64decode(prev["iv"]), base64.b64decode(prev["ct"]), None)
            salt = s
        except Exception:
            salt = None
    salt = salt or os.urandom(16)
    iv = os.urandom(12)
    ct = AESGCM(key_for(pw, salt)).encrypt(iv, json.dumps(bundle, default=str).encode(), None)

    if SITE.exists():
        shutil.rmtree(SITE)
    (SITE / "icons").mkdir(parents=True)
    (SITE / "data.enc.json").write_text(json.dumps({"v": 1, "iter": ITER, "salt": b64(salt), "iv": b64(iv), "ct": b64(ct)}))
    html = (ROOT / "dashboard.html").read_text().replace("<script>", "<script>window.PT_STATIC=true;</script>\n<script>", 1)
    (SITE / "index.html").write_text(html)
    shutil.copy(ROOT / "manifest.webmanifest", SITE / "manifest.webmanifest")
    for f in (ROOT / "icons").iterdir():
        shutil.copy(f, SITE / "icons" / f.name)
    (SITE / ".nojekyll").write_text("")
    (SITE / "robots.txt").write_text("User-agent: *\nDisallow: /\n")
    print("published encrypted bundle")


if __name__ == "__main__":
    {"restore": restore, "publish": publish}[sys.argv[1]]()
