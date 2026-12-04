"""Pull balances, positions and recent orders for every linked account and
write data/portfolio.json for the dashboard. Also appends one row per day to
data/snapshots.json, and backfills up to a year of estimated history from
SnapTrade's balance-history add-on (free; enable it in the SnapTrade dashboard).

Read-only: this script never places or changes an order.
Uses SnapTrade's newer endpoints (accounts/all, positions/all, orders/all).
"""
import json
from datetime import date, datetime, timedelta, timezone

from pathlib import Path

from snaptrade_common import ROOT, body, client, results, user_kwargs

import os
DATA = Path(os.environ.get("DATA_DIR") or ROOT / "data")
DATA.mkdir(parents=True, exist_ok=True)


def num(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return 0.0


def broker_key(name):
    n = (name or "").lower()
    if "e*trade" in n or "etrade" in n or "e-trade" in n or "morgan stanley" in n:
        return "ETRADE"
    if "robinhood" in n:
        return "ROBINHOOD"
    if "chase" in n or "j.p. morgan" in n or "jpmorgan" in n:
        return "CHASE"
    return (name or "OTHER").upper()


FLOW_TYPES = {"CONTRIBUTION", "WITHDRAWAL", "TRANSFER", "EXTERNAL_ASSET_TRANSFER_IN", "EXTERNAL_ASSET_TRANSFER_OUT"}
INCOME_TYPES = {"DIVIDEND", "SUBSTITUTE_DIVIDEND", "CAPITAL_GAINS_LONG", "CAPITAL_GAINS_SHORT", "INTEREST"}

KIND_LABEL = {"stock": "Equity", "adr": "Equity", "preferred_stock": "Equity", "etf": "ETF",
              "mutualfund": "Fund", "cef": "Fund", "option": "Option", "crypto": "Crypto",
              "bond": "Bond", "future": "Future", "future_option": "Option"}


def should_skip_auto(force_auto=False):
    """With --auto (scheduled runs): fetch every run during market hours
    (Mon-Fri 9:00-17:00 ET); otherwise at most once every 6 hours."""
    import sys
    import time
    from zoneinfo import ZoneInfo
    if not force_auto and "--auto" not in sys.argv:
        return False
    now = datetime.now(ZoneInfo("America/New_York"))
    if now.weekday() < 5 and 9 <= now.hour < 17:
        return False
    out = DATA / "portfolio.json"
    return out.exists() and time.time() - out.stat().st_mtime < 6 * 3600


def live_prices(symbols):
    """Current prices from Finnhub (free key). SnapTrade holdings on the Daily plan are a
    once-a-day snapshot, so each run re-prices positions at live prices instead."""
    key = os.environ.get("FINNHUB_API_KEY")
    if not key or not symbols:
        return {}
    import re
    import ssl
    import urllib.parse
    import urllib.request
    from concurrent.futures import ThreadPoolExecutor
    try:
        import certifi
        ctx = ssl.create_default_context(cafile=certifi.where())
    except ImportError:
        ctx = ssl.create_default_context()
    out = {}

    def one(sym):
        try:
            url = "https://finnhub.io/api/v1/quote?" + urllib.parse.urlencode({"symbol": sym, "token": key})
            with urllib.request.urlopen(url, timeout=8, context=ctx) as r:
                q = json.loads(r.read())
            if q and q.get("c"):
                out[sym] = {"price": float(q["c"]), "prev_close": float(q.get("pc") or 0)}
        except Exception:
            pass
    syms = [s for s in symbols if re.fullmatch(r"[A-Z.]{1,6}", s or "")][:45]
    with ThreadPoolExecutor(max_workers=5) as ex:
        list(ex.map(one, syms))
    return out


def main():
    if should_skip_auto():
        print("outside market hours and data is fresh; skipping")
        return
    st = client()
    U = user_kwargs()

    # connection id -> brokerage name (E*TRADE, Robinhood, Chase)
    brokers = {}
    try:
        for c in body(st.connections.list_brokerage_authorizations(**U)) or []:
            b = c.get("brokerage") or {}
            brokers[c.get("id")] = b.get("display_name") or b.get("name") or c.get("name")
    except Exception as e:
        print(f"couldn't list connections: {e}")

    accts_raw = [a for a in results(st.account_information.list_all_user_accounts(**U))
                 if a.get("kind", "investment") == "investment" and not a.get("is_paper")]

    accounts, positions, orders = [], [], []
    for a in accts_raw:
        aid = a["id"]
        broker = broker_key(brokers.get(a.get("connection_id")) or a.get("institution_id"))

        acct_positions = []
        for p in results(st.account_information.get_all_account_positions(account_id=aid, **U)):
            inst = p.get("instrument") or {}
            kind = inst.get("kind", "stock")
            if kind == "cash":
                continue  # counted via balances
            units, price, avg = num(p.get("units")), num(p.get("price")), num(p.get("cost_basis"))
            mult = num(inst.get("multiplier")) or (100 if kind in ("option", "future_option") else 1)
            mv, cost = units * price * mult, units * avg * mult
            sym = inst.get("symbol") or inst.get("raw_symbol") or "?"
            if kind == "option":
                u = (inst.get("underlying") or {}).get("symbol", "")
                sym = f"{u} {inst.get('expiration_date', '')} {inst.get('strike_price', '')}{(inst.get('option_type') or ' ')[0]}".strip()
            acct_positions.append({
                "account_id": aid, "symbol": sym,
                "description": inst.get("description") or "",
                "asset_type": KIND_LABEL.get(kind, kind.title()),
                "units": units, "price": price, "avg_cost": avg,
                "market_value": mv, "unrealized_pnl": mv - cost if avg else 0.0,
            })
        positions += acct_positions

        cash = 0.0
        try:
            for b in body(st.account_information.get_user_account_balance(account_id=aid, **U)) or []:
                cash += num(b.get("cash"))
        except Exception as e:
            print(f"balances skipped for {a.get('display_name')}: {e}")

        nv = num((a.get("net_value") or {}).get("amount"))
        total = nv or cash + sum(p["market_value"] for p in acct_positions)
        accounts.append({
            "id": aid, "broker": broker,
            "name": a.get("display_name") or a.get("raw_type") or "Account",
            "number_mask": a.get("masked_account_number") or "",
            "type": a.get("raw_type") or "",
            "value": total, "cash": cash,
            "cost_basis": sum(p["market_value"] - p["unrealized_pnl"] for p in acct_positions),
            "unrealized_pnl": sum(p["unrealized_pnl"] for p in acct_positions),
        })

        try:
            for o in results(st.account_information.get_all_account_orders(
                    account_id=aid, state="all", days=30, **U)):
                leg = (o.get("legs") or [{}])[0]
                inst = leg.get("instrument") or {}
                orders.append({
                    "account_id": aid,
                    "time": o.get("time_executed") or o.get("time_placed"),
                    "symbol": inst.get("symbol") or "?",
                    "action": leg.get("action"),
                    "units": num(o.get("filled_quantity") or o.get("total_quantity")),
                    "price": num(o.get("execution_price")),
                    "status": o.get("status") if isinstance(o.get("status"), str) else str(o.get("status")),
                })
        except Exception as e:  # some brokers don't expose orders
            print(f"orders skipped for {a.get('display_name')}: {e}")

    # ---- live repricing: SnapTrade's cached prices -> current market prices
    quotable = {p["symbol"] for p in positions if p["asset_type"] in ("Equity", "ETF", "Fund")}
    live = live_prices(quotable)
    by_id = {a["id"]: a for a in accounts}
    for p in positions:
        q = live.get(p["symbol"])
        if not q or p["symbol"] not in quotable or not p["units"]:
            continue
        old_mv = p["market_value"]
        p["snaptrade_price"] = p["price"]
        p["price"] = q["price"]
        p["prev_close"] = q["prev_close"]
        p["market_value"] = p["units"] * q["price"]
        if p["avg_cost"]:
            p["unrealized_pnl"] = p["market_value"] - p["units"] * p["avg_cost"]
        a = by_id.get(p["account_id"])
        if a:
            a["value"] += p["market_value"] - old_mv
    for a in accounts:
        mine = [p for p in positions if p["account_id"] == a["id"]]
        a["unrealized_pnl"] = sum(p["unrealized_pnl"] for p in mine)
    prices_live = bool(live)

    # ---- history
    # 1) our own daily snapshots (exact, one per day, latest run wins)
    snap_path = DATA / "snapshots.json"
    snaps = json.loads(snap_path.read_text()) if snap_path.exists() else {}
    today = date.today().isoformat()
    snaps[today] = {a["id"]: round(a["value"], 2) for a in accounts}
    snap_path.write_text(json.dumps(snaps, indent=1))

    # intraday points (one per run) for the 1D / 1W views; keep 8 days
    intra_path = DATA / "intraday.json"
    intra = json.loads(intra_path.read_text()) if intra_path.exists() else []
    now = datetime.now(timezone.utc)
    intra = [p for p in intra if (now - datetime.fromisoformat(p["t"])).total_seconds() < 8 * 86400]
    intra.append({"t": now.isoformat(timespec="seconds"), "v": {a["id"]: round(a["value"], 2) for a in accounts}})
    intra_path.write_text(json.dumps(intra))

    # 2) SnapTrade's estimated balance history (free add-on; fetched once a day)
    bf_path = DATA / "backfill.json"
    backfill = json.loads(bf_path.read_text()) if bf_path.exists() else {}
    if backfill.get("_fetched") != today:
        got = {}
        for a in accounts:
            try:
                for h in body(st.account_information.get_account_balance_history(account_id=a["id"], **U)).get("history", []):
                    got.setdefault(str(h.get("date"))[:10], {})[a["id"]] = num(h.get("total_value"))
            except Exception as e:
                print(f"balance history unavailable for {a['name']} ({type(e).__name__}). "
                      "Turn it on free at dashboard.snaptrade.com/add-ons")
                break
        if got:
            backfill = {"_fetched": today, **got}
            bf_path.write_text(json.dumps(backfill, indent=1))

    # 3) transactions (deposits/withdrawals + dividends/interest), refreshed once a day
    tx_path = DATA / "activities.json"
    acts = json.loads(tx_path.read_text()) if tx_path.exists() else {}
    if acts.get("_fetched") != today:
        got, ok = {}, True
        start = date.today() - timedelta(days=365)
        for a in accounts:
            rows, offset = [], 0
            try:
                while True:
                    page = body(st.account_information.get_account_transactions(
                        account_id=a["id"], start_date=start, end_date=date.today(), offset=offset, limit=1000, **U))
                    data = page.get("data", []) if isinstance(page, dict) else (page or [])
                    for t in data:
                        typ = str(t.get("type") or "").upper()
                        if typ in FLOW_TYPES or typ in INCOME_TYPES:
                            inst = t.get("instrument") or {}
                            amt = num(t.get("amount"))
                            if typ in ("EXTERNAL_ASSET_TRANSFER_IN", "EXTERNAL_ASSET_TRANSFER_OUT") and not amt:
                                amt = num(t.get("units")) * num(t.get("price")) * (1 if typ.endswith("IN") else -1)
                            rows.append({"date": str(t.get("date"))[:10], "type": typ, "amount": round(amt, 2),
                                         "symbol": inst.get("symbol") if isinstance(inst, dict) else None})
                    total = ((page.get("pagination") or {}).get("total") if isinstance(page, dict) else 0) or 0
                    offset += len(data)
                    if not data or offset >= total:
                        break
            except Exception as e:
                print(f"transactions unavailable for {a['name']}: {type(e).__name__}")
                ok = False
                continue
            got[a["id"]] = rows
        if got:
            acts = {"_fetched": today if ok else acts.get("_fetched", ""), **{k: v for k, v in acts.items() if not k.startswith("_")}, **got}
            tx_path.write_text(json.dumps(acts))
    flows, income = [], []
    for aid, rows in acts.items():
        if aid.startswith("_"):
            continue
        for r in rows:
            item = {**r, "account_id": aid}
            (flows if r["type"] in FLOW_TYPES else income).append(item)

    merged = {d: v for d, v in backfill.items() if not d.startswith("_")}
    for d, v in snaps.items():          # our exact snapshots override estimates
        merged[d] = {**merged.get(d, {}), **v}
    broker_of = {a["id"]: a["broker"] for a in accounts}
    history, last = [], {}
    for d in sorted(merged):
        last.update({k: v for k, v in merged[d].items() if k in broker_of})  # forward-fill gaps
        ba = dict(last)
        bb = {}
        for k, v in ba.items():
            bb[broker_of[k]] = bb.get(broker_of[k], 0) + v
        history.append({"date": d, "total": round(sum(ba.values()), 2),
                        "by_broker": {k: round(v, 2) for k, v in bb.items()},
                        "by_account": ba})
    orders.sort(key=lambda o: str(o["time"] or ""), reverse=True)

    out = {
        "source": "snaptrade",
        "prices": "live" if prices_live else "snaptrade",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "accounts": accounts, "positions": positions,
        "orders": orders[:50], "history": history,
        "flows": sorted(flows, key=lambda r: r["date"]),
        "income": sorted(income, key=lambda r: r["date"]),
        "intraday": [{"t": p["t"], "total": round(sum(p["v"].values()), 2), "by_account": p["v"]} for p in intra],
    }
    (DATA / "portfolio.json").write_text(json.dumps(out, indent=2, default=str))
    print(f"Wrote data/portfolio.json: {len(accounts)} accounts, {len(positions)} positions, "
          f"net ${sum(a['value'] for a in accounts):,.2f}")


if __name__ == "__main__":
    main()
