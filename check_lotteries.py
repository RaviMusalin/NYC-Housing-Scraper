"""Check NYC Housing Connect for new lotteries and send alerts.

Usage:
    python check_lotteries.py             check, alert, and save what was sent
    python check_lotteries.py --dry-run   print what would be sent; change nothing

Standard library only, so there is nothing to install.
"""

import argparse
import html
import json
import os
import smtplib
import sys
import time
import urllib.request
from datetime import date, datetime
from email.message import EmailMessage
from pathlib import Path
from zoneinfo import ZoneInfo

API_URL = "https://a806-housingconnectapi.nyc.gov/HPDPublicAPI/api/Lottery/SearchLotteries"
SITE_URL = "https://housingconnect.nyc.gov/PublicWeb"
HERE = Path(__file__).resolve().parent
CONFIG_FILE = HERE / "config.json"
STATE_FILE = HERE / "seen.json"

# The same empty search the website sends when you open the page.
SEARCH_BODY = {
    "UnitTypes": [], "NearbyPlaces": [], "NearbySubways": [], "Amenities": [],
    "Applied": None, "HPDUserId": None, "Boroughs": [], "Neighborhoods": [],
    "HouseholdSize": None, "Income": "", "HouseholdType": 1, "OwnerTypes": [],
    "PreferanceTypes": [],  # the site's own spelling
    "LotteryTypes": [], "Min": None, "Max": None, "RentalSubsidy": None,
}

SIZE_FIELDS = {
    "studio": "studios", "1br": "oneBR", "2br": "twoBR", "3br": "threeBR",
    "4br": "fourBR", "5br": "fiveBR", "6br": "sixBR",
}


# ---------- 1. Fetch ----------

def post_json(url, payload):
    request = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Accept": "application/json",
            "User-Agent": "nyc-housing-alerts/1.0 (personal daily check)",
        },
    )
    with urllib.request.urlopen(request, timeout=60) as response:
        return json.load(response)


def fetch_lotteries(attempts=3, wait=15):
    """Return every open lottery, or raise if the site looks broken."""
    for attempt in range(1, attempts + 1):
        try:
            data = post_json(API_URL, SEARCH_BODY)
            break
        except (OSError, ValueError) as error:
            print(f"Fetch attempt {attempt} failed: {error}")
            if attempt == attempts:
                raise
            time.sleep(wait * attempt)

    lotteries = [clean(raw, "Rental") for raw in data["rentals"]]
    lotteries += [clean(raw, "Sale") for raw in data["sales"]]
    if not lotteries:
        # There are normally dozens open, so zero probably means a site change.
        raise RuntimeError("The site returned zero open lotteries")
    return lotteries


# ---------- 2. Clean ----------

def parse_amounts(text):
    """'2225,2579' -> [2225, 2579]"""
    parts = str(text or "").split(",")
    return sorted({int(float(part)) for part in parts if part.strip()})


def clean(raw, kind):
    """Keep only the fields we use, in a tidy shape."""
    end = raw.get("lotteryEndDate")
    return {
        "id": raw["lotteryId"],
        "name": raw["lotteryName"].strip(),
        "kind": kind,
        "borough": (raw.get("borough") or "").strip(),  # arrives as "Queens\r\n"
        "neighborhood": (raw.get("neighborhood") or "").strip(),
        "units": raw.get("units") or 0,
        "sizes": {s: raw[f] for s, f in SIZE_FIELDS.items() if raw.get(f)},
        "costs": parse_amounts(raw.get("rents") if kind == "Rental" else raw.get("prices")),
        "min_income": raw.get("minIncome") or 0,
        "max_income": raw.get("maxIncome") or 0,
        "min_household": raw.get("minHouseholdSize") or 0,
        "max_household": raw.get("maxHouseholdSize") or 0,
        "deadline": date.fromisoformat(end[:10]) if end else None,
        "url": f"{SITE_URL}/details/{raw['lotteryId']}",
    }


# ---------- 3. Filter ----------

def matches(lottery, filters):
    """True if the lottery passes every filter that is set.

    A filter left as null or [] is off. If the site gives no value for
    something, the lottery is kept: better an extra alert than a missed one.
    """
    kinds = filters.get("types")
    if kinds and lottery["kind"].lower() not in [k.lower() for k in kinds]:
        return False

    boroughs = filters.get("boroughs")
    if boroughs and lottery["borough"]:
        if lottery["borough"].lower() not in [b.lower() for b in boroughs]:
            return False

    sizes = filters.get("unit_sizes")
    if sizes and lottery["sizes"]:
        if not any(size.lower() in lottery["sizes"] for size in sizes):
            return False

    max_rent = filters.get("max_rent")
    if max_rent and lottery["kind"] == "Rental" and lottery["costs"]:
        if min(lottery["costs"]) > max_rent:
            return False

    income = filters.get("income")
    if income is not None:
        if income < lottery["min_income"]:
            return False
        if lottery["max_income"] and income > lottery["max_income"]:
            return False

    household = filters.get("household_size")
    if household:
        if household < lottery["min_household"]:
            return False
        if lottery["max_household"] and household > lottery["max_household"]:
            return False

    return True


def check_filters(filters):
    """Catch typos, which would otherwise silently hide listings."""
    allowed = {
        "types": {"rental", "sale"},
        "boroughs": {"bronx", "brooklyn", "manhattan", "queens", "staten island"},
        "unit_sizes": set(SIZE_FIELDS),
    }
    known = set(allowed) | {"max_rent", "income", "household_size"}
    unknown = set(filters) - known
    if unknown:
        raise ValueError(f"Unknown filter in config.json: {sorted(unknown)}")
    for name, choices in allowed.items():
        bad = [v for v in filters.get(name) or [] if v.lower() not in choices]
        if bad:
            raise ValueError(f"Bad value for {name}: {bad}. Use: {sorted(choices)}")


# ---------- 4. Format ----------

def money(amount):
    return f"${amount:,}"


def deadline_text(lottery):
    end = lottery["deadline"]
    if not end:
        return "Not listed"
    days = (end - datetime.now(ZoneInfo("America/New_York")).date()).days
    left = "today" if days == 0 else "1 day left" if days == 1 else f"{days} days left"
    return f"{end:%b} {end.day}, {end.year} ({left})"


def describe(lottery):
    """(label, value) rows shown for a lottery in the email."""
    area = ", ".join(p for p in (lottery["neighborhood"], lottery["borough"]) if p)
    sizes = ", ".join(f"{n} {size}" for size, n in lottery["sizes"].items())
    costs = ", ".join(money(c) for c in lottery["costs"]) or "Not listed"
    top = money(lottery["max_income"]) if lottery["max_income"] else "no listed maximum"
    return [
        ("Type", lottery["kind"]),
        ("Area", area or "Not listed"),
        ("Units", f"{lottery['units']} ({sizes})" if sizes else str(lottery["units"])),
        ("Rent" if lottery["kind"] == "Rental" else "Price", costs),
        ("Income", f"{money(lottery['min_income'])} to {top}"),
        ("Household", f"{lottery['min_household']} to {lottery['max_household']} people"),
        ("Deadline", deadline_text(lottery)),
    ]


def make_title(lotteries, first_run):
    count = len(lotteries)
    noun = "lottery" if count == 1 else "lotteries"
    if first_run:
        return f"Housing alerts are on: {count} open {noun} now"
    return f"{count} new NYC housing {noun}"


# ---------- 5. Alert ----------

def send_email(title, lotteries):
    text, rich = [], []
    for lottery in lotteries:
        rows = describe(lottery)
        text.append("\n".join([lottery["name"], *(f"{k}: {v}" for k, v in rows), lottery["url"]]))
        rich.append(
            f'<h3 style="margin:24px 0 4px"><a href="{lottery["url"]}">'
            f'{html.escape(lottery["name"])}</a></h3>'
            + "<br>".join(f"<b>{k}:</b> {html.escape(v)}" for k, v in rows)
        )
    deliver_email(title, "\n\n".join(text), "".join(rich))


def deliver_email(subject, text, rich=None):
    sender = os.environ["EMAIL_ADDRESS"]
    message = EmailMessage()
    message["Subject"] = subject
    message["From"] = sender
    message["To"] = os.environ.get("EMAIL_TO") or sender
    message.set_content(text)
    if rich:
        message.add_alternative(rich, subtype="html")
    with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=60) as server:
        server.login(sender, os.environ["EMAIL_APP_PASSWORD"])
        server.send_message(message)


def send_ntfy(title, lotteries, limit=8):
    lines = [
        f"{x['name']} ({x['borough']}): {x['units']} units, from {money(x['costs'][0])}"
        if x["costs"] else f"{x['name']} ({x['borough']}): {x['units']} units"
        for x in lotteries[:limit]
    ]
    if len(lotteries) > limit:
        lines.append(f"...and {len(lotteries) - limit} more")
    link = lotteries[0]["url"] if len(lotteries) == 1 else f"{SITE_URL}/search-lotteries"
    deliver_ntfy(title, "\n".join(lines), link)


def deliver_ntfy(title, text, link):
    post_json("https://ntfy.sh", {
        "topic": os.environ["NTFY_TOPIC"], "title": title, "message": text, "click": link,
    })


def active_channels():
    """Use whichever channels have their secrets set."""
    channels = {}
    if os.environ.get("EMAIL_ADDRESS") and os.environ.get("EMAIL_APP_PASSWORD"):
        channels["email"] = send_email
    if os.environ.get("NTFY_TOPIC"):
        channels["ntfy"] = send_ntfy
    return channels


def report_problem(channels, problem):
    """Tell you the check broke, so silence always means 'nothing new'."""
    title, text = "Housing lottery check failed", f"{problem}\n\nSee the Actions tab on GitHub."
    for name in channels:
        try:
            if name == "email":
                deliver_email(title, text)
            else:
                deliver_ntfy(title, text, f"{SITE_URL}/search-lotteries")
        except Exception as error:
            print(f"Could not report the problem by {name}: {error}")


# ---------- 6. Remember ----------

def load_state():
    """{"email": [ids already sent], "ntfy": [ids already sent]}"""
    return json.loads(STATE_FILE.read_text()) if STATE_FILE.exists() else {}


def save_state(state):
    STATE_FILE.write_text(json.dumps(state, indent=1) + "\n")


# ---------- Main ----------

def run(dry_run=False):
    channels = active_channels()
    if not channels and not dry_run:
        print("No alert channel is set up. Add the secrets described in README.md.")
        return 1

    try:
        filters = json.loads(CONFIG_FILE.read_text())["filters"]
        check_filters(filters)
        state = load_state()
        lotteries = fetch_lotteries()
    except Exception as error:
        problem = f"{type(error).__name__}: {error}"
        print(problem)
        if not dry_run:
            report_problem(channels, problem)
        return 1

    wanted = [x for x in lotteries if matches(x, filters)]
    print(f"{len(lotteries)} open, {len(wanted)} match your filters")

    if dry_run:
        for lottery in wanted:
            print(f"\n{lottery['name']}")
            for label, value in describe(lottery):
                print(f"  {label}: {value}")
            print(f"  {lottery['url']}")
        return 0

    failed = False
    for name, send in channels.items():
        # Each channel has its own list, so if one fails it retries tomorrow
        # without the other sending you duplicates.
        first_run = name not in state
        sent = set(state.get(name, []))
        new = [x for x in wanted if x["id"] not in sent]
        if new:
            try:
                send(make_title(new, first_run), new)
            except Exception as error:
                print(f"{name}: FAILED, will retry next run ({type(error).__name__}: {error})")
                failed = True
                continue
        state[name] = sorted(sent | {x["id"] for x in new})
        save_state(state)
        print(f"{name}: sent {len(new)}")
    return 1 if failed else 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="NYC housing lottery alerts")
    parser.add_argument("--dry-run", action="store_true", help="print only; send and save nothing")
    sys.exit(run(parser.parse_args().dry_run))
