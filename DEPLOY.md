# Put Portfolio Terminal online (Railway)

The result is a private HTTPS link, such as https://portfolio-xxxx.up.railway.app, that works on any device. A password is required, and data refreshes on its own every 15 minutes during market hours.

Your keys live in Railway's encrypted variables. They are never in the code you upload, because `.env` is excluded by `.dockerignore`.

## 1. Install the Railway CLI (Mac)
```
brew install railway        # or: npm i -g @railway/cli
railway login
```

## 2. Create the project and upload
```
cd ~/portfolio-terminal
railway init                # name it portfolio-terminal
railway up                  # builds from the Dockerfile and deploys
```
The first deploy will fail health-wise until you add variables (step 3). That's expected.

## 3. Add a volume (keeps history across deploys)
In the Railway dashboard, open the service and choose **Settings → Volumes → Add volume**. Set the mount path to `/data`.

## 4. Add variables
In the service, open **Variables → Raw Editor** and paste the following with your values filled in:
```
SNAPTRADE_CLIENT_ID=...
SNAPTRADE_CONSUMER_KEY=...
ANTHROPIC_API_KEY=...
FINNHUB_API_KEY=...
CLAUDE_MODEL=claude-haiku-5-5
DASH_PASSWORD=a-long-password-you-dont-use-elsewhere
SESSION_SECRET=any-long-random-string
```
Saving variables redeploys the app.

## 5. Get your link
Open **Settings → Networking → Generate Domain**. Open the link, sign in, and on your iPhone tap Share → **Add to Home Screen**.

## Updating later
After copying new files into ~/portfolio-terminal, run `railway up` again.

## Turn off the Mac version
If you ran ./install_autostart.sh, run ./uninstall_autostart.sh so two copies aren't both pulling from SnapTrade.
