# NYC Housing Lottery Alerts

Checks [NYC Housing Connect](https://housingconnect.nyc.gov/PublicWeb/search-lotteries) once a day and sends an email and a phone push when a new lottery opens. It runs free on GitHub Actions and needs no installed packages.

## Setup

**1. Create a private GitHub repo** and push these files, including the hidden `.github` folder:

```bash
git init -b main
git add .
git commit -m "Housing lottery alerts"
git remote add origin https://github.com/YOUR_USERNAME/nyc-housing-alerts.git
git push -u origin main
```

Keep it private if you plan to add your income to the filters.

**2. Get a Gmail app password.** Turn on 2-Step Verification for your Google account, then create one at https://myaccount.google.com/apppasswords. Your normal password won't work.

**3. Set up phone push.** Install the [ntfy](https://ntfy.sh) app and subscribe to a topic with a long random name, such as `housing-` plus 16 random characters. Anyone who knows the name can read the alerts, so treat it like a password.

**4. Add the secrets** in the repo under Settings > Secrets and variables > Actions:

| Secret | Value |
|---|---|
| `EMAIL_ADDRESS` | The Gmail address that sends the alert |
| `EMAIL_APP_PASSWORD` | The app password from step 2 |
| `EMAIL_TO` | Optional. Where to send it, if different |
| `NTFY_TOPIC` | Your topic name from step 3 |

A channel is skipped if its secrets are missing, so you can start with just one.

**5. Test it.** In the Actions tab, open "Daily housing lottery check" and choose Run workflow with **Dry run** ticked. The log should list the open lotteries. Then run it again without Dry run. The first real run sends everything open now; after that you only hear about new ones.

## Filters

Edit `config.json`. Anything left as `[]` or `null` is off.

```json
{
  "filters": {
    "types": ["rental"],
    "boroughs": ["Queens", "Brooklyn"],
    "unit_sizes": ["studio", "1br"],
    "max_rent": 2500,
    "income": 85000,
    "household_size": 1
  }
}
```

Filters compare against each lottery's overall ranges, not individual apartments. A building can match on income and size but have no single unit that fits both, so always check the listing.

If you loosen a filter later, you'll be sent open lotteries that match now and were not sent before.

## When something breaks

- If the site is down, changes, or returns zero lotteries, you get a "check failed" alert and the run shows as failed.
- If one channel fails, only that channel retries the next day.
- To change the time, edit `cron` in `.github/workflows/daily-check.yml`. It uses UTC, and GitHub may start a few minutes late.

## Run it locally

```bash
python check_lotteries.py --dry-run
python -m unittest
```
