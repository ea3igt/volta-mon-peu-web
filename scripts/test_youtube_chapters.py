"""Protect day matching, title parsing and safe fallback of public chapters."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from youtube_chapters import CHANNEL_ID, chapter_days, chapter_index, page_videos, update_catalog, feed_videos
import update_data


class YoutubeChaptersTest(unittest.TestCase):
    def test_youtube_only_preserves_gpx_and_skips_download(self):
        old = {"meta": {"updated_at": "old", "source_fingerprint": "1234567890abcdef"},
               "summary": {"total_km": 8690.7}, "youtube": {"videos": []}}
        new_catalog = {"videos": [{"id": "abcdefghijk", "days": [377]}]}
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "data").mkdir()
            (root / "scripts").mkdir()
            target = root / "data" / "stats.json"
            target.write_text(json.dumps(old), encoding="utf-8")
            with patch.object(update_data, "__file__", str(root / "scripts" / "update_data.py")), \
                 patch("sys.argv", ["update_data.py", "--youtube-only"]), \
                 patch.object(update_data, "download_source", side_effect=AssertionError("GPX must not download")), \
                 patch.object(update_data, "update_catalog", return_value=new_catalog):
                update_data.main()
                result = json.loads(target.read_text(encoding="utf-8"))
                self.assertEqual(result["summary"], old["summary"])
                self.assertEqual(result["meta"]["source_fingerprint"], old["meta"]["source_fingerprint"])
                self.assertEqual(result["youtube"], new_catalog)
                self.assertEqual((root / "data" / "youtube-video-ids.txt").read_text().strip(), "abcdefghijk")
                before = target.read_bytes()
                update_data.main()
                self.assertEqual(target.read_bytes(), before)

    def test_feed_validates_channel_and_resolves_new_day(self):
        xml = f'''<feed xmlns="http://www.w3.org/2005/Atom" xmlns:yt="http://www.youtube.com/xml/schemas/2015">
        <yt:channelId>{CHANNEL_ID[2:]}</yt:channelId><entry><yt:channelId>{CHANNEL_ID}</yt:channelId>
        <yt:videoId>abcdefghijk</yt:videoId><title>Dia 377 de La Volta al Món a Peu</title></entry></feed>'''
        self.assertEqual(feed_videos(xml)[0]["days"], [377])
        self.assertEqual(feed_videos(xml.replace(CHANNEL_ID[2:], CHANNEL_ID, 1))[0]["days"], [377])
        with self.assertRaises(ValueError):
            feed_videos(xml.replace(CHANNEL_ID[2:], "wrong", 1))
        self.assertEqual(feed_videos(xml.replace(CHANNEL_ID, "wrong")), [])

    def test_exact_day_not_substring(self):
        self.assertEqual(chapter_days("Curling Bisiac. Dia 63 de La Volta al Món a Peu"), [63])
        self.assertEqual(chapter_days("Dia 163 de La Volta al Món a Peu"), [163])

    def test_multiple_days_with_calendar_dates(self):
        self.assertEqual(chapter_days("12 i 13/4/26 dia 134 i 135 de La Volta al Món a Peu"), [134, 135])
        self.assertEqual(chapter_days("Dies 101–103 de La Volta al Món a Peu"), [101, 102, 103])

    def test_other_journeys_and_unnumbered_videos_do_not_match(self):
        self.assertEqual(chapter_days("Dia 63 de la Transpirinenca"), [])
        self.assertEqual(chapter_days("1 any de La Volta al Món a Peu!"), [])
        self.assertEqual(chapter_days("Dia 0 de La Volta al Món a Peu"), [])
        self.assertEqual(chapter_days("Dies 3-900 de La Volta al Món a Peu"), [])

    def test_ambiguous_day_has_no_direct_link(self):
        catalog = {"videos": [
            {"id": "abcdefghijk", "title": "Dia 63 de La Volta al Món a Peu"},
            {"id": "ABCDEFGHIJK", "title": "Dia 63 de La Volta al Món a Peu"},
            {"id": "0123456789_", "title": "Dia 163 de La Volta al Món a Peu"},
        ]}
        self.assertNotIn(63, chapter_index(catalog))
        self.assertEqual(chapter_index(catalog)[163]["id"], "0123456789_")

    def test_stored_days_and_invalid_ids_are_not_trusted(self):
        catalog = {"videos": [
            {"id": "abcdefghijk", "title": "Dia 63 de La Volta al Món a Peu", "days": [163]},
            {"id": "https://bad/", "title": "Dia 163 de La Volta al Món a Peu", "days": [163]},
        ]}
        self.assertEqual(list(chapter_index(catalog)), [63])

    def test_old_and_current_public_page_formats(self):
        videos = page_videos([
            {"videoRenderer": {"videoId": "abcdefghijk", "title": {"runs": [{"text": "Dia 63 de La Volta al Món a Peu"}]}}},
            {"lockupViewModel": {"contentId": "ABCDEFGHIJK", "metadata": {"lockupMetadataViewModel": {"title": {"content": "Dia 64 de La Volta al Món a Peu"}}}}},
        ])
        self.assertEqual([v["days"] for v in videos], [[63], [64]])

    @patch("youtube_chapters.read_public", side_effect=TimeoutError("timeout"))
    def test_timeout_preserves_historical_catalog(self, read):
        before = {"channel_id": CHANNEL_ID, "complete": True, "videos": [{"id": "abcdefghijk", "title": "Dia 63 de La Volta al Món a Peu", "days": [63]}]}
        self.assertEqual(update_catalog(before)["videos"], before["videos"])

    @patch("youtube_chapters.read_public")
    def test_wrong_channel_is_rejected(self, read):
        read.return_value = "var ytInitialData = " + json.dumps({"metadata": {"channelMetadataRenderer": {"externalId": "different"}}})
        self.assertEqual(update_catalog()["videos"], [])

    def initial_page(self, items):
        return '"INNERTUBE_CLIENT_VERSION":"2.test"; var ytInitialData = ' + json.dumps({
            "metadata": {"channelMetadataRenderer": {"externalId": CHANNEL_ID}},
            "contents": {"twoColumnBrowseResultsRenderer": {"tabs": [{"tabRenderer": {"selected": True, "content": items}}]}},
        })

    def video(self, video_id, day):
        return {"videoRenderer": {"videoId": video_id, "title": {"simpleText": f"Dia {day} de La Volta al Món a Peu"}}}

    @patch("youtube_chapters.read_public")
    def test_bootstrap_paginates_until_day_one(self, read):
        token = {"continuationItemRenderer": {"continuationEndpoint": {"continuationCommand": {"token": "page-two"}}}}
        read.side_effect = [self.initial_page([self.video("abcdefghijk", 63), token]), json.dumps({
            "onResponseReceivedActions": [{"appendContinuationItemsAction": {"continuationItems": [self.video("ABCDEFGHIJK", 1)]}}],
        })]
        catalog = update_catalog()
        self.assertTrue(catalog["complete"])
        self.assertEqual(set(chapter_index(catalog)), {1, 63})
        self.assertEqual(read.call_count, 2)
        self.assertNotIn("page-two", json.dumps(catalog))

    @patch("youtube_chapters.read_public")
    def test_refresh_adds_new_day_and_preserves_old_days(self, read):
        before = {"channel_id": CHANNEL_ID, "complete": True, "videos": [
            {"id": "abcdefghijk", "title": "Dia 63 de La Volta al Món a Peu", "days": [63]},
            {"id": "ABCDEFGHIJK", "title": "Dia 1 de La Volta al Món a Peu", "days": [1]},
        ]}
        token = {"continuationItemRenderer": {"continuationEndpoint": {"continuationCommand": {"token": "not-needed"}}}}
        read.return_value = self.initial_page([self.video("0123456789_", 64), self.video("abcdefghijk", 63), token])
        catalog = update_catalog(before)
        self.assertEqual(set(chapter_index(catalog)), {1, 63, 64})
        self.assertEqual(read.call_count, 1)


if __name__ == "__main__":
    unittest.main()
