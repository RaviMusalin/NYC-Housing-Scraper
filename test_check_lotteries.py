"""Run with: python -m unittest"""

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import check_lotteries as app

# Shape copied from a real response on Dec 22, 2026.
SAMPLE = {
    "lotteryId": 7748, "lotteryName": "88-29 138 Street", "prices": None, "rents": "2117",
    "minIncome": 81223, "maxIncome": 122160, "minHouseholdSize": 1, "maxHouseholdSize": 3,
    "lotteryEndDate": "2026-12-22T00:00:00", "borough": "Queens\r\n", "neighborhood": "Jamaica",
    "studios": 0, "oneBR": 2, "twoBR": 0, "threeBR": 0, "fourBR": 0, "fiveBR": 0, "sixBR": 0,
    "units": 2,
}
ENV = {"EMAIL_ADDRESS": "me@example.com", "EMAIL_APP_PASSWORD": "x", "EMAIL_TO": "", "NTFY_TOPIC": "t"}


def raw(**changes):
    return {**SAMPLE, **changes}


class RunTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.site = {"rentals": [raw(), raw(lotteryId=2, lotteryName="A & B")], "sales": []}
        self.emails, self.pushes = [], []
        self.email_down = self.site_down = False
        self.config = Path(folder.name, "config.json")
        self.config.write_text('{"filters": {}}')
        for patcher in (
            patch.object(app, "STATE_FILE", Path(folder.name, "seen.json")),
            patch.object(app, "CONFIG_FILE", self.config),
            patch.object(app, "post_json", self.fake_post),
            patch.object(app, "deliver_email", self.fake_email),
            patch.object(app.time, "sleep", lambda s: None),
            patch.dict(os.environ, ENV),
            patch("builtins.print"),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)

    def fake_post(self, url, payload):
        if url == app.API_URL:
            if self.site_down:
                raise OSError("site down")
            return self.site
        self.pushes.append(payload)

    def fake_email(self, subject, text, rich=None):
        if self.email_down:
            raise OSError("mail down")
        self.emails.append((subject, text, rich))

    def test_first_run_then_quiet_then_new(self):
        self.assertEqual(app.run(), 0)
        self.assertIn("alerts are on: 2 open", self.emails[0][0])
        self.assertIn("A &amp; B", self.emails[0][2])
        app.run()
        self.assertEqual((len(self.emails), len(self.pushes)), (1, 1))
        self.site["rentals"].append(raw(lotteryId=3, lotteryName="New One"))
        app.run()
        self.assertEqual(self.emails[1][0], "1 new NYC housing lottery")
        self.assertIn("New One", self.emails[1][1])
        self.assertNotIn("138 Street", self.emails[1][1])
        self.assertTrue(self.pushes[1]["click"].endswith("/details/3"))

    def test_failed_channel_retries_without_duplicates(self):
        app.run()
        self.site["rentals"].append(raw(lotteryId=3))
        self.email_down = True
        self.assertEqual(app.run(), 1)
        self.email_down = False
        self.assertEqual(app.run(), 0)
        self.assertEqual((len(self.emails), len(self.pushes)), (2, 2))

    def test_site_problems_are_reported(self):
        app.run()
        before = app.load_state()
        self.site_down = True
        self.assertEqual(app.run(), 1)
        self.site_down, self.site = False, {"rentals": [], "sales": []}
        self.assertEqual(app.run(), 1)
        self.site = {"unexpected": True}
        self.assertEqual(app.run(), 1)
        self.assertEqual([e[0] for e in self.emails[1:]], ["Housing lottery check failed"] * 3)
        self.assertEqual(app.load_state(), before)

    def test_dry_run_changes_nothing(self):
        self.assertEqual(app.run(dry_run=True), 0)
        self.assertEqual((self.emails, self.pushes, app.load_state()), ([], [], {}))

    def test_loosening_a_filter_sends_newly_matching(self):
        self.site["rentals"].append(raw(lotteryId=3, lotteryName="Bx", borough="Bronx\r\n"))
        self.config.write_text('{"filters": {"boroughs": ["Queens"]}}')
        app.run()
        self.config.write_text('{"filters": {}}')
        app.run()
        self.assertIn("Bx", self.emails[1][1])

    def test_filter_typo_is_reported(self):
        self.config.write_text('{"filters": {"boroughs": ["Quens"]}}')
        self.assertEqual(app.run(), 1)
        self.assertIn("Quens", self.emails[0][1])


class FilterTests(unittest.TestCase):
    def test_filters(self):
        lottery = app.clean(SAMPLE, "Rental")
        cases = [
            ({}, True), ({"boroughs": []}, True), ({"boroughs": ["queens"]}, True),
            ({"boroughs": ["Bronx"]}, False), ({"unit_sizes": ["1BR", "2br"]}, True),
            ({"unit_sizes": ["studio"]}, False), ({"max_rent": 2117}, True),
            ({"max_rent": 2000}, False), ({"income": 90000}, True), ({"income": 50000}, False),
            ({"income": 200000}, False), ({"household_size": 3}, True),
            ({"household_size": 4}, False), ({"types": ["sale"]}, False),
        ]
        for filters, expected in cases:
            with self.subTest(filters):
                self.assertEqual(app.matches(lottery, filters), expected)

    def test_sale_and_missing_values(self):
        lottery = app.clean(raw(prices="250000,300000", rents=None, borough=None,
                                lotteryEndDate=None, maxIncome=None), "Sale")
        self.assertEqual(lottery["costs"], [250000, 300000])
        self.assertTrue(app.matches(lottery, {"boroughs": ["Bronx"], "income": 90000}))
        self.assertIn(("Deadline", "Not listed"), app.describe(lottery))


if __name__ == "__main__":
    unittest.main()
