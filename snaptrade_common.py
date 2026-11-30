"""Shared helpers: load credentials from .env and build a SnapTrade client.

Works with SnapTrade Python SDK v12+ (auth=SnapTradeAuth...).
- Personal API key (client ID starts with PERS-): the key itself is the user,
  so there is no user registration and no user_id/user_secret on calls.
- Commercial key: connect.py registers a user and saves its id/secret.
"""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent
ENV_PATH = ROOT / ".env"


def load_env():
    """Tiny .env reader so you don't need python-dotenv."""
    if ENV_PATH.exists():
        for line in ENV_PATH.read_text().splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def save_env_value(key, value):
    lines = ENV_PATH.read_text().splitlines() if ENV_PATH.exists() else []
    lines = [l for l in lines if not l.startswith(f"{key}=")]
    lines.append(f"{key}={value}")
    ENV_PATH.write_text("\n".join(lines) + "\n")
    os.environ[key] = value


def is_personal():
    load_env()
    mode = os.environ.get("SNAPTRADE_KEY_TYPE", "").lower()
    if mode in ("personal", "commercial"):
        return mode == "personal"
    return os.environ.get("SNAPTRADE_CLIENT_ID", "").upper().startswith("PERS-")


def client():
    from snaptrade_client import SnapTrade, SnapTradeAuth

    load_env()
    for k in ("SNAPTRADE_CLIENT_ID", "SNAPTRADE_CONSUMER_KEY"):
        if not os.environ.get(k):
            raise SystemExit(f"Missing {k} in .env (see the setup guide, Part 4).")
    make = SnapTradeAuth.personal_api_key if is_personal() else SnapTradeAuth.commercial_api_key
    return SnapTrade(auth=make(
        client_id=os.environ["SNAPTRADE_CLIENT_ID"],
        consumer_key=os.environ["SNAPTRADE_CONSUMER_KEY"],
    ))


def user_kwargs():
    """{} for a Personal key; user_id/user_secret for a Commercial key."""
    if is_personal():
        return {}
    uid, secret = os.environ.get("SNAPTRADE_USER_ID"), os.environ.get("SNAPTRADE_USER_SECRET")
    if not (uid and secret):
        raise SystemExit("No SnapTrade user yet. Run: python connect.py")
    return {"user_id": uid, "user_secret": secret}


def body(resp):
    """SDK responses expose .body; fall back to the object itself."""
    return getattr(resp, "body", resp)


def results(resp):
    """New endpoints wrap lists in {"results": [...]}; older ones return a list."""
    b = body(resp)
    if isinstance(b, dict) and "results" in b:
        return b["results"]
    return b or []
