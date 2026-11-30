"""Link a brokerage to SnapTrade. Run once per brokerage login:

    python connect.py ETRADE
    python connect.py ROBINHOOD
    python connect.py CHASE

One login links every account under it. With a Personal API key you can also
connect brokerages in the SnapTrade web dashboard instead - both work.
"""
import os
import sys
import uuid

from snaptrade_common import body, client, is_personal, load_env, results, save_env_value, user_kwargs


def main():
    st = client()
    load_env()

    if not is_personal() and not (os.environ.get("SNAPTRADE_USER_ID") and os.environ.get("SNAPTRADE_USER_SECRET")):
        user = body(st.authentication.register_snap_trade_user(body={"userId": f"justin-{uuid.uuid4().hex[:8]}"}))
        save_env_value("SNAPTRADE_USER_ID", user["userId"])
        save_env_value("SNAPTRADE_USER_SECRET", user["userSecret"])  # can't be retrieved later
        print(f"Registered SnapTrade user {user['userId']} (saved to .env)")

    kwargs = {"connection_type": "read", **user_kwargs()}
    if len(sys.argv) > 1:
        kwargs["broker"] = sys.argv[1].upper()
    portal = body(st.authentication.login_snap_trade_user(**kwargs))
    print("\nOpen this link (it expires in a few minutes) and log in to your brokerage:\n")
    print(portal["redirectURI"])
    input("\nPress Enter once you've finished connecting...")

    accounts = [a for a in results(st.account_information.list_all_user_accounts(**user_kwargs()))
                if a.get("kind", "investment") == "investment"]
    print(f"\n{len(accounts)} investment account(s) linked so far:")
    for a in accounts:
        print(f"  - {a.get('display_name') or 'Account'} ({a.get('masked_account_number', '')})")


if __name__ == "__main__":
    main()
