# Portfolio Terminal

One dashboard for all 7 accounts (3 E*TRADE, 3 Robinhood, 1 Chase). Data comes from SnapTrade, and the connection is **read-only**: nothing in this project can place or change a trade.

```
connect.py   one-time: create your SnapTrade user and link each brokerage
fetch.py     pull balances, positions and orders and write data/portfolio.json (+ daily history)
dashboard.html   the terminal UI (uses sample data until data/portfolio.json exists)
server.py    local server for the dashboard + the Ask Claude panel
```

## Setup (about 20 min)

1. **Get API keys.** Sign up at https://dashboard.snaptrade.com, then copy your Client ID and Consumer Key.
   - Check the current pricing before you connect real accounts. The Build tier is free for development, and production has a platform fee.
   - Chase access needs an app profile filled out in the SnapTrade dashboard, and approval takes about 2 business days.
2. **Install:**
   ```bash
   cd portfolio-terminal
   python3 -m venv .venv && source .venv/bin/activate
   pip install -r requirements.txt
   cp .env.example .env      # paste the two keys
   ```
3. **Link brokerages.** Run this once per login. Each login links every account under it.
   ```bash
   python connect.py ETRADE
   python connect.py ROBINHOOD
   python connect.py CHASE
   ```
   If your 3 Robinhood accounts sit under one login, they all link in one go.
   If a broker slug is rejected, run `python connect.py` with no argument and pick the broker in the portal.
4. **Pull data and open the dashboard:**
   ```bash
   python fetch.py
   python server.py                # then open http://localhost:8000/dashboard.html
   ```
   The badge changes from SAMPLE DATA to LIVE · SNAPTRADE. The page re-reads the data every 5 minutes.

## Ask Claude panel

Add `ANTHROPIC_API_KEY` to `.env` (get one at https://console.anthropic.com). When you ask a question, `server.py` sends it to Claude along with your current portfolio snapshot and the last few turns of the chat. Then it shows the answer in the panel.
- Your key is only used server-side, and the server only listens on 127.0.0.1.
- The default model is `claude-haiku-5-5`. Set `CLAUDE_MODEL=claude-sonnet-5-5` or `claude-opus-5-5` for deeper analysis.
- Each question sends the full snapshot (about 10–20k tokens for 7 accounts), so cost scales with that. Check current API pricing at anthropic.com/pricing.
- API usage is billed separately from a Claude.ai subscription.

## Live ticker tape

The ribbon shows the current price and today's % change, green for up and red for down. Market tickers (SPY, QQQ, DIA as a stand-in for the Dow, MAGS, XLV, XLE, XLF, FXI) appear in a dashed box under **MARKET · NOT HELD**. Your own positions follow under **MY HOLDINGS**.
- Get a free key at https://finnhub.io/register and add `FINNHUB_API_KEY=` to `.env`, then restart server.py.
- The free tier allows 60 calls/minute. Quotes are cached for 60 seconds and refresh every 2 minutes. Crypto and options show their last SnapTrade price.
- To change the market list, set `MARKET_TICKERS=SPY,QQQ,...` in `.env`.

## History, filters, research

- **History:** fetch.py saves an exact snapshot each day. It also backfills up to 1 year of *estimated* daily values from SnapTrade's free balance-history add-on, which you turn on at dashboard.snaptrade.com/add-ons. The backfill runs once a day.
- **Filters:** pick a brokerage or a single account. Every panel, including history, follows your selection. Empty accounts are hidden by default.
- **Research:** pick a holding (or click it in Top holdings) and run Snapshot & news, Bull vs bear, Valuation & earnings, or Fit in my portfolio. Claude uses web search and lists its sources. Web searches are billed per search on top of tokens, and results are cached until you reload the page. If you get a web search error, check that web search is enabled for your org in the Anthropic Console.

## Free online version (GitHub)

See **GITHUB_SETUP.md**. GitHub Actions refreshes every 5 minutes, and GitHub Pages hosts an encrypted, passphrase-locked dashboard. It costs $0 and includes a Refresh button.

## Paid online version (Railway, $5/mo)

See **DEPLOY.md**. Railway runs the app 24/7 at a private HTTPS link with a password login page. Data refreshes on its own and history is stored on a volume. Your keys go in Railway's variables, never in uploaded files.

## Run it automatically on this Mac (alternative)

- `./install_autostart.sh` keeps the server running from login and runs fetch.py every 15 minutes, every run during market hours and every 6 hours otherwise. It replaces cron. To change `.env`, run `./restart.sh`; to stop it all, run `./uninstall_autostart.sh`.
- **Phone:** install Tailscale on the Mac and the phone, add `HOST=0.0.0.0` and `DASH_PASSWORD=...` to `.env`, run `./restart.sh`, then open `http://<mac-tailscale-name>:8000` on the phone and use Add to Home Screen.
- **Desktop app:** in Safari, open the dashboard and choose File → Add to Dock.

## Keep it fresh (manual alternative)

Schedule `fetch.py`. For example, with cron every 15 minutes during market hours (ET):
```
*/15 9-16 * * 1-5  cd ~/portfolio-terminal && .venv/bin/python fetch.py
```
The net-worth chart grows by one point per day from your first run.

## Security

- `.env` holds your SnapTrade user secret. It's git-ignored, so never commit it.
- Your portfolio snapshot goes to Anthropic's API only when you press Ask.
- Keep the dashboard on localhost. Don't host it publicly with your real data in `data/`.
- You can revoke a connection at any time from SnapTrade or from inside the brokerage.

## Ideas for v2
- Benchmark line (SPY) on the net-worth chart
- Sector exposure via a symbol → sector lookup
- Options greeks/expiry ladder for the E*TRADE options account
- Feed ORB bot trades into the activity panel
