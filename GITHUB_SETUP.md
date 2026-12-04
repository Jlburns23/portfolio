# Free version: GitHub Pages + GitHub Actions

What you get: `https://YOURNAME.github.io/portfolio/`. Your account data refreshes every 5 minutes on weekdays from about 9am to 5pm ET, and every 4 hours otherwise. A **↻ REFRESH** button runs an update on demand, and live prices on the ribbon update from your phone every 2 minutes. Everything is locked behind your passphrase.

**How it stays private:** the repo has to be public on GitHub's free plan. What gets published is a single file, `data.enc.json`, encrypted with AES-256 using your passphrase. Your keys are stored in GitHub Secrets and inside that encrypted file. Nothing is readable without the passphrase, so **use 4–5 random words** (16+ characters), for example `copper violin harbor seventeen`.

## 1. Install the GitHub CLI and sign in (Mac)
```
brew install gh
gh auth login          # GitHub.com → HTTPS → log in with a web browser
```

## 2. Copy the new files in, then create the repo and push
```
rsync -a --exclude .env --exclude data --exclude .venv ~/Downloads/portfolio-terminal/ ~/portfolio-terminal/
cd ~/portfolio-terminal
git init -q && git add . && git commit -qm "portfolio terminal"
git ls-files | grep -E '(^|/)\.env$|^data/' && echo "STOP: secrets staged" || echo "OK: no secrets in repo"
gh repo create portfolio --public --source=. --push
```
`.env` and your `data/` folder are excluded by `.gitignore`. The check line confirms it before anything is pushed.

## 3. Add your secrets
Each command asks for the value, and nothing shows on screen as you paste.
```
gh secret set SNAPTRADE_CLIENT_ID
gh secret set SNAPTRADE_CONSUMER_KEY
gh secret set ANTHROPIC_API_KEY
gh secret set FINNHUB_API_KEY
gh secret set DASH_PASSWORD          # your 4–5 word passphrase
```
Optional: `gh variable set CLAUDE_MODEL --body claude-haiku-5-5` and `gh variable set MARKET_TICKERS --body SPY,QQQ,DIA,MAGS,XLV,XLE,XLF,FXI`

## 4. Token for the Refresh button
1. Go to https://github.com/settings/personal-access-tokens/new (a fine-grained token).
2. Name it `portfolio refresh`, set the longest expiration offered, and under **Repository access** choose **Only select repositories → portfolio**.
3. Under **Permissions → Repository permissions**, set **Actions: Read and write**. Set nothing else.
4. Generate the token, then run `gh secret set DISPATCH_TOKEN` and paste it.

This token can only start the update workflow on this one repo.

## 5. First run, then turn on Pages
```
gh workflow run update.yml
gh run watch                       # wait for the green check (about 1–2 min)
```
Then turn on Pages in the browser: on the repo, open **Settings → Pages → Build and deployment**, set **Source** to *Deploy from a branch*, and set **Branch** to `gh-pages` and `/ (root)`. Save.

## 6. Open it on your phone
Open `https://YOURNAME.github.io/portfolio/` in Safari and enter your passphrase. Keep "Keep unlocked on this device" checked. Then tap Share → **Add to Home Screen**. The **LOCK** button forgets the device.

## Good to know
- **Set a spend limit** in the Anthropic Console. Your Claude key travels inside the encrypted file, so a strong passphrase plus a limit keeps you safe.
- **Timing:** GitHub can run scheduled updates late, or skip them when it's busy. The Refresh button fills the gap.
- **60-day rule:** GitHub turns off schedules in a public repo after 60 days without activity. The data pushes should count as activity. If updates ever stop, open the repo's **Actions** tab and click **Enable workflow**.
- **Updating the dashboard later:** copy in the new files, then run `git add . && git commit -m update && git push`.
- **Changing your passphrase:** run `gh secret set DASH_PASSWORD`, then click Refresh. Every device will ask for the new passphrase. History carries over only if the old one still opens the last file, so it starts fresh after a change.
- **If the Mac auto-start is installed:** run `./uninstall_autostart.sh`, since GitHub does the fetching now.

## Make the 5-minute updates reliable (free, recommended)
GitHub's built-in schedule often runs late or skips runs, especially every-5-minute ones. A free outside scheduler can start the update on time instead, using your Refresh token.

1. Sign up at https://cron-job.org (free).
2. Click **Create cronjob** and fill it in:
   - **URL:** `https://api.github.com/repos/YOURNAME/portfolio/actions/workflows/update.yml/dispatches`
   - **Schedule:** every 5 minutes, Monday–Friday, 9:00–16:59, time zone **America/New_York**
   - **Advanced → Request method:** `POST`
   - **Advanced → Headers:**
     - `Authorization`: `Bearer YOUR_DISPATCH_TOKEN`
     - `Accept`: `application/vnd.github+json`
   - **Advanced → Request body:** `{"ref":"main"}`
3. Save, then click **Test run**. It should return **204**.

The token can only start this one workflow, so it can't read your data. GitHub's own schedule stays on as a backup.

## Why prices move every 5 minutes but holdings don't
SnapTrade refreshes your holdings and cash from your brokers **once a day**. Each run re-prices your positions with live Finnhub prices, so your value, the Today figures and the 1D chart move all day. New trades or deposits show up after SnapTrade's next daily sync.
