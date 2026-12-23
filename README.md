# NYC Housing Lottery Alerts

Get an email when a new affordable housing lottery opens on [NYC Housing Connect](https://housingconnect.nyc.gov/PublicWeb/search-lotteries).

The script checks the site four times a day on GitHub Actions and emails only the lotteries you haven't been sent before. It's free to run, needs no server, and uses only the Python standard library.

Each alert includes the building name, neighborhood, unit sizes, rents, income range, household size, deadline and a link to the listing.

## Set up your own

You need a GitHub account and a Gmail account.

### 1. Copy the repo

Click **Fork** at the top of this page.

### 2. Delete `seen.json` from your copy

This file lists the lotteries that have already been emailed to me. If you keep it, you won't be told about them. Open the file in your fork, choose **Delete file** from the **...** menu, and commit. The script creates a new one for you.

### 3. Create a Gmail app password

1. Turn on [2-Step Verification](https://myaccount.google.com/security) for your Google account.
2. Create an [app password](https://myaccount.google.com/apppasswords) and copy it. Your normal Gmail password won't work.

### 4. Add your secrets

In your fork, go to **Settings > Secrets and variables > Actions > New repository secret** and add:

| Name | Value |
|---|---|
| `EMAIL_ADDRESS` | The Gmail address that sends the alerts |
| `EMAIL_APP_PASSWORD` | The app password from step 3 |
| `EMAIL_TO` | Optional. The address that receives the alerts, if different |

Never put these values in the code. If you send alerts to the same Gmail address they come from, Gmail may not notify you, so a different `EMAIL_TO` can help.

### 5. Turn it on

1. Open the **Actions** tab and enable workflows. GitHub turns them off in new forks.
2. Select **Daily housing lottery check**. If it says the workflow is disabled, click **Enable workflow**.
3. Click **Run workflow**, tick **Dry run**, and run it. The log should list the open lotteries without sending anything.
4. Run it again with **Dry run** unticked.

Your first email lists everything open now. After that, you only get an email when something new opens or the check fails.

## Filter the listings

By default you get every new lottery. To narrow it down, edit `config.json`. Anything left as `[]` or `null` is off.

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

| Filter | Options |
|---|---|
| `types` | `rental`, `sale` |
| `boroughs` | `Bronx`, `Brooklyn`, `Manhattan`, `Queens`, `Staten Island` |
| `unit_sizes` | `studio`, `1br`, `2br`, `3br`, `4br`, `5br`, `6br` |
| `max_rent` | Highest monthly rent, compared with the building's cheapest unit |
| `income` | Your yearly household income |
| `household_size` | Number of people |

**Privacy:** a fork of a public repo is public, so anyone can read your `config.json`. If you want to filter by income, clone this repo and push it to a private repo of your own instead of forking.

Filters use each building's overall ranges. A match doesn't guarantee that one specific unit fits you, so always check the listing.

## Change the schedule

Edit these lines in `.github/workflows/daily-check.yml`:

```yaml
  - cron: "7 7,12,15,21 * * *" # 7:07 AM, 12:07 PM, 3:07 PM, 9:07 PM
    timezone: "America/New_York"
```

GitHub can start scheduled runs hours late or skip some. The next run picks up anything that was missed, as long as the lottery is still open.

## How it works

1. **Fetch:** request all open lotteries from the JSON endpoint that the Housing Connect page uses.
2. **Clean:** turn the raw data into consistent fields.
3. **Filter:** apply the settings in `config.json`.
4. **Compare:** skip any lottery ID already saved in `seen.json`.
5. **Alert:** send one email covering everything new.
6. **Save:** commit the updated `seen.json` to the repo.

Design choices:

- **JSON instead of HTML.** The page loads its listings with JavaScript, so calling the endpoint directly avoids running a headless browser and doesn't break when the page layout changes.
- **The repo is the database.** GitHub's machines are wiped after each run, so the list of sent lotteries is saved as a commit.
- **Save only after sending.** If an email fails, those lotteries stay unsaved and are sent on the next run.
- **Failures are reported.** If the site is down, changes its format or returns zero lotteries, the script tries to email a warning and marks the run as failed.

## Run it locally

Requires Python 3.9 or newer. On Windows, run `pip install tzdata` first if you get a time zone error.

```bash
git clone https://github.com/RaviMusalin/NYC-Housing-Scraper.git
cd NYC-Housing-Scraper
python check_lotteries.py --dry-run
python -m unittest
```

## Optional: phone notifications

The script can also send push notifications through [ntfy](https://ntfy.sh). Install the app, subscribe to a topic with a long random name, and add that name as a secret called `NTFY_TOPIC`. Anyone who knows the name can read your alerts, so treat it like a password.

## Disclaimer

This is a personal project and is not affiliated with NYC Housing Connect or the City of New York. Always confirm details and deadlines on the official site. Please keep the schedule light so it doesn't burden the city's servers.

## Run it locally

```bash
python check_lotteries.py --dry-run
python -m unittest
```
