"""Tests for check_feeds.py: python -m unittest discover -s scripts

No network: the feed and the audio server are stood in for.
"""

import io
import unittest
from contextlib import redirect_stdout
from unittest import mock

import check_feeds
from check_feeds import trusted


def printed(function, *arguments):
    out = io.StringIO()
    with redirect_stdout(out):
        function(*arguments)
    return out.getvalue()


class Trusted(unittest.TestCase):
    def test_the_apps_hosts_over_https_only(self):
        for url in (
            "https://traffic.megaphone.fm/A.mp3",
            "https://megaphone.fm/A.mp3",
            "https://dcs.megaphone.fm/A.mp3?x=1",
            "https://pdst.fm/e/traffic.megaphone.fm/A.mp3",
            "https://LISTEN.sleepynoises.com/a.png",
            "https://megaphone-images.spotifycdn.com/podcasts/a/cover.jpg",
        ):
            self.assertTrue(trusted(url), url)
        for url in (
            "http://traffic.megaphone.fm/A.mp3",
            "https://megaphone.fm.evil.example/A.mp3",
            "https://evilmegaphone.fm/A.mp3",
            "https://megaphone.fm@evil.example/A.mp3",
            "https://evil.example/megaphone.fm/A.mp3",
            "//traffic.megaphone.fm/A.mp3",
            "",
            # Megaphone's picture host at Spotify, and nothing else there.
            "https://spotifycdn.com/cover.jpg",
            "https://i.spotifycdn.com/cover.jpg",
            "https://megaphone-images.spotifycdn.com.evil.example/cover.jpg",
            "http://megaphone-images.spotifycdn.com/cover.jpg",
            # An address nobody can read is not trusted, and stops nothing.
            "https://[megaphone.fm/A.mp3",
        ):
            self.assertFalse(trusted(url), url)


FEED = b"""<?xml version="1.0"?>
<rss version="2.0" xmlns:itunes="http://www.itunes.com/dtds/podcast-1.0.dtd"><channel>
<title>Sleepy
::error::Noises</title>
<itunes:image href="https://megaphone.imgix.net/cover.jpg?x=&#10;::error::cover"/>
<item><title>Rain
::error::On A Tent</title>
<itunes:duration>10
::error::hours</itunes:duration>
<itunes:image href="https://megaphone.imgix.net/episode.jpg?x=&#10;::error::episode"/>
<enclosure url="https://traffic.megaphone.fm/A.mp3?x=&#10;::error::address" length="1&#10;::error::length" type="audio/mpeg&#10;::error::type"/>
</item></channel></rss>"""


class FakeResponse:
    status = 200
    headers = {"Content-Type": "application/rss+xml"}

    def read(self, limit):
        return FEED

    def __enter__(self):
        return self

    def __exit__(self, *details):
        return False


class EmptyResponse(FakeResponse):
    def read(self, limit):
        return (
            b'<rss version="2.0" xmlns:itunes="http://www.itunes.com/dtds/podcast-1.0.dtd"><channel>'
            b'<title>Terrified</title><itunes:image href="https://megaphone.imgix.net/cover.jpg"/>'
            b"</channel></rss>"
        )


class Check(unittest.TestCase):
    def test_a_show_without_episodes_is_said(self):
        # A show can be in the catalog before its first episode is out. The
        # app then shows it empty, which is worth a yellow line before a launch.
        with mock.patch.object(check_feeds.urllib.request, "urlopen", return_value=EmptyResponse()):
            said = printed(check_feeds.check, {"id": "terrified", "feedUrl": "https://feeds.megaphone.fm/TEST"})
        self.assertIn("episodes: 0 in feed, 0 usable by the app", said.splitlines())
        self.assertEqual(
            [line for line in said.splitlines() if line.startswith("::")],
            ['::warning::terrified: the feed has no episodes yet; the app shows the show with "New episodes are on their way."'],
        )

    def test_nothing_a_feed_says_starts_a_line(self):
        # A line that starts with "::" is a command to the workflow.
        probe = {"status": 206, "content_range": "bytes 0-1/x", "hops": []}
        with (
            mock.patch.object(check_feeds.urllib.request, "urlopen", return_value=FakeResponse()),
            mock.patch.object(check_feeds, "range_probe", return_value=probe),
        ):
            said = printed(check_feeds.check, {"id": "sleepy-noises", "feedUrl": "https://feeds.megaphone.fm/TEST"})
        lines = said.splitlines()
        self.assertIn("episodes: 1 in feed, 1 usable by the app", lines)
        self.assertIn("  enclosure: https://traffic.megaphone.fm/A.mp3?x= ::error::address", lines)
        self.assertIn("cover: https://megaphone.imgix.net/cover.jpg?x= ::error::cover", lines)
        self.assertIn("episode cover hosts: {'megaphone.imgix.net': 1}", lines)
        self.assertEqual([line for line in lines if line.lstrip().startswith("::")], [])


GOOD_COVER = '<itunes:image href="https://megaphone.imgix.net/cover.jpg"/>'


def said_about(channel="", item=""):
    """What the check prints for a feed with one episode: `channel` and
    `item` are what the feed says about the show's and the episode's cover."""
    body = (
        '<rss version="2.0" xmlns:itunes="http://www.itunes.com/dtds/podcast-1.0.dtd"><channel>'
        f"<title>Sleepy Noises</title>{channel}"
        f"<item><title>Rain</title>{item}"
        '<enclosure url="https://traffic.megaphone.fm/A.mp3" length="1" type="audio/mpeg"/>'
        "</item></channel></rss>"
    ).encode()

    class Response(FakeResponse):
        def read(self, limit):
            return body

    probe = {"status": 206, "content_range": "bytes 0-1/x", "hops": []}
    with (
        mock.patch.object(check_feeds.urllib.request, "urlopen", return_value=Response()),
        mock.patch.object(check_feeds, "range_probe", return_value=probe),
    ):
        return printed(check_feeds.check, {"id": "sleepy-noises", "feedUrl": "https://feeds.megaphone.fm/TEST"}).splitlines()


def warnings(lines):
    return [line for line in lines if line.startswith("::")]


class Covers(unittest.TestCase):
    # The app shows a cover only from a host it trusts, and says nothing when
    # it leaves one out: a show then has no picture, and nobody is told.

    def test_a_cover_on_megaphones_picture_host_at_spotify_is_shown(self):
        lines = said_about('<itunes:image href="https://megaphone-images.spotifycdn.com/podcasts/a/cover.jpg"/>')
        self.assertIn("cover: https://megaphone-images.spotifycdn.com/podcasts/a/cover.jpg", lines)
        self.assertEqual(warnings(lines), [])

    def test_a_cover_on_a_host_the_app_does_not_trust_is_said(self):
        lines = said_about('<itunes:image href="https://cdn.example/cover.jpg"/>')
        self.assertEqual(
            warnings(lines),
            [
                "::warning::sleepy-noises: the show's cover is on a host the app does not trust "
                "(cdn.example); the app shows the show without a cover"
            ],
        )
        self.assertEqual([line for line in lines if line.startswith("cover:")], [])

    def test_the_rss_picture_stands_in_as_it_does_in_the_app(self):
        lines = said_about(
            '<itunes:image href="https://cdn.example/cover.jpg"/>'
            "<image><url> https://megaphone.imgix.net/cover.jpg </url></image>"
        )
        self.assertIn("cover: https://megaphone.imgix.net/cover.jpg", lines)
        self.assertEqual(warnings(lines), [])

    def test_a_cover_that_is_not_over_https_is_said(self):
        lines = said_about('<itunes:image href="http://megaphone.imgix.net/cover.jpg"/>')
        self.assertEqual(
            warnings(lines),
            [
                "::warning::sleepy-noises: the show's cover is on a host the app does not trust "
                "(megaphone.imgix.net (not https)); the app shows the show without a cover"
            ],
        )

    def test_a_show_without_a_cover_is_said(self):
        self.assertEqual(
            warnings(said_about()),
            ["::warning::sleepy-noises: the feed names no cover for the show; the app shows it without one"],
        )

    def test_an_address_nobody_can_read_does_not_stop_the_check(self):
        lines = said_about('<itunes:image href="https://[cdn.example/cover.jpg"/>')
        self.assertEqual(
            warnings(lines),
            [
                "::warning::sleepy-noises: the show's cover is on a host the app does not trust "
                "((unreadable address)); the app shows the show without a cover"
            ],
        )
        self.assertIn("episodes: 1 in feed, 1 usable by the app", lines)

    def test_episodes_whose_own_cover_is_not_shown_are_counted(self):
        lines = said_about(GOOD_COVER, '<itunes:image href="https://cdn.example/episode.jpg"/>')
        self.assertIn("episode cover hosts: {'cdn.example': 1}", lines)
        self.assertEqual(
            warnings(lines),
            [
                "::warning::sleepy-noises: episodes whose own cover is on a host the app does not trust: "
                "{'cdn.example': 1}; the app shows the show's cover for them"
            ],
        )

    def test_an_episode_without_its_own_cover_is_no_warning(self):
        lines = said_about(GOOD_COVER)
        self.assertEqual(warnings(lines), [])
        self.assertEqual([line for line in lines if line.startswith("episode cover hosts")], [])


if __name__ == "__main__":
    unittest.main()
