"""Regression tests for confirmed arrivals without a GPX."""
import unittest
from datetime import date

from update_data import apply_known_territory_arrivals


class TerritoryArrivalsTest(unittest.TestCase):
    def test_india_counts_rest_days_after_flight(self):
        timeline = [
            {"name": "Pakistan", "date": "2026-10-01"},
            {"name": "Índia", "date": "2026-12-07"},
        ]
        countries = {
            "Pakistan": {"first": date(2026, 10, 1), "last": date(2026, 11, 13)},
            "Índia": {"first": date(2026, 12, 7), "last": date(2026, 12, 10),
                      "track_days": {date(2026, 12, d) for d in (7, 8, 10)}},
        }
        apply_known_territory_arrivals(timeline, countries)
        self.assertEqual(timeline[1]["date"], "2026-11-14")
        india = countries["Índia"]
        pakistan = countries["Pakistan"]
        self.assertEqual((india["last"] - india["first"]).days + 1, 27)
        self.assertEqual((pakistan["last"] - pakistan["first"]).days + 1, 44)
        self.assertEqual(len(india["track_days"]), 3)

    def test_no_india_tracks_leaves_statistics_unchanged(self):
        timeline = [{"name": "Pakistan", "date": "2026-10-01"}]
        countries = {"Pakistan": {"first": date(2026, 10, 1), "last": date(2026, 11, 13)}}
        apply_known_territory_arrivals(timeline, countries)
        self.assertEqual(len(timeline), 1)
        self.assertEqual(countries["Pakistan"]["last"], date(2026, 11, 13))


if __name__ == "__main__":
    unittest.main()
