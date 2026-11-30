"""Pull balances, positions and recent orders for every linked account and
write data/portfolio.json for the dashboard. Also appends one row per day to
data/snapshots.json, and backfills up to a year of estimated history from
SnapTrade's balance-history add-on (free; enable it in the SnapTrade dashboard).

Read-only: this script never places or changes an order.
Uses SnapTrade's newer endpoints (accounts/all, positions/all, orders/all).
"""
import json
from datetime import date, datetime, timezone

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

    # ---- history
    # 1) our own daily snapshots (exact, one per day, latest run wins)
    snap_path = DATA / "snapshots.json"
    snaps = json.loads(snap_path.read_text()) if snap_path.exists() else {}
    today = date.today().isoformat()
    snaps[today] = {a["id"]: round(a["value"], 2) for a in accounts}
    snap_path.write_text(json.dumps(snaps, indent=1))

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
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "accounts": accounts, "positions": positions,
        "orders": orders[:50], "history": history,
    }
    (DATA / "portfolio.json").write_text(json.dumps(out, indent=2, default=str))
    print(f"Wrote data/portfolio.json: {len(accounts)} accounts, {len(positions)} positions, "
          f"net ${sum(a['value'] for a in accounts):,.2f}")


if __name__ == "__main__":
    main()
