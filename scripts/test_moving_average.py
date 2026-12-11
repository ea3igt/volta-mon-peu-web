"""Regression tests for territorial moving speed, including GPX without cadence."""
import unittest
from datetime import datetime, timedelta, timezone

from update_data import moving_distance_and_seconds


def point(seconds, metres, **fields):
    return {
        "time": datetime(2026, 12, 8, tzinfo=timezone.utc) + timedelta(seconds=seconds),
        "lat": 0, "lon": metres / 111194.92664455874, **fields,
    }


class MovingAverageTest(unittest.TestCase):
    def test_no_cadence_uses_gps_and_skips_stops(self):
        metres, seconds = moving_distance_and_seconds([
            point(0, 0), point(10, 15), point(20, 30), point(30, 30),
        ])
        self.assertAlmostEqual(metres, 30)
        self.assertEqual(seconds, 20)
        self.assertAlmostEqual(metres / seconds * 3.6, 5.4)

    def test_distance_and_time_exclude_same_intervals(self):
        metres, seconds = moving_distance_and_seconds([
            point(0, 0, cad=50), point(10, 15, cad=50),
            point(20, 1015, cad=50), point(100, 1030, cad=50),
            point(110, 1045, cad=50, segment_start=True),
            point(120, 1060, cad=50),
        ])
        self.assertAlmostEqual(metres, 30)
        self.assertEqual(seconds, 20)

    def test_cadence_zero_is_respected_when_sensor_is_working(self):
        metres, seconds = moving_distance_and_seconds([
            point(0, 0, cad=50), point(10, 15, cad=0), point(20, 29, cad=0),
        ])
        self.assertAlmostEqual(metres, 15)
        self.assertEqual(seconds, 10)

    def test_all_zero_cadence_falls_back_to_gps(self):
        metres, seconds = moving_distance_and_seconds([point(0, 0, cad=0), point(10, 15, cad=0)])
        self.assertAlmostEqual(metres, 15)
        self.assertEqual(seconds, 10)

    def test_only_missing_cadence_uses_gps_when_some_cadence_available(self):
        metres, seconds = moving_distance_and_seconds([
            point(0, 0, cad=50), point(10, 15, cad=50), point(20, 30), point(30, 45),
        ])
        self.assertAlmostEqual(metres, 45)
        self.assertEqual(seconds, 30)


if __name__ == "__main__":
    unittest.main()
