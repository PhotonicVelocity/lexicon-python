import logging
import sys
import unittest
from pathlib import Path

# Ensure src/ is on sys.path so we can import the package without installation
PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = PROJECT_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from lexicon.client import Lexicon  # noqa: E402
from lexicon.resources.watch_folder import SCAN_TIMEOUT, WatchFolder  # noqa: E402


logging.basicConfig(
    level=logging.WARNING,
    format="%(levelname)s:%(name)s:%(message)s",
    stream=sys.stdout,
    force=True,
)

SCAN_DATA = {
    "folder": "/music/watch",
    "filesFound": 1,
    "newFiles": 1,
    "timeLimitReached": False,
}


class DummyClient:
    def __init__(self, response=None, default_timeout: int = 20) -> None:
        self._logger = logging.getLogger("lexicon.tests")
        self.raw_enums = True
        self.default_timeout = default_timeout
        self.response = response
        self.request_calls: list[tuple[str, str, object, object, object]] = []

    def request(self, method, path, params=None, json=None, timeout=None):
        self.request_calls.append((method, path, params, json, timeout))
        return self.response


class WatchFolderScanTests(unittest.TestCase):
    def test_returns_the_data_dict(self):
        client = DummyClient({"data": dict(SCAN_DATA)})

        self.assertEqual(WatchFolder(client).scan(), SCAN_DATA)  # type: ignore[arg-type]

    def test_posts_to_the_scan_endpoint_without_a_body(self):
        client = DummyClient({"data": dict(SCAN_DATA)})

        WatchFolder(client).scan()  # type: ignore[arg-type]

        method, path, params, payload, _ = client.request_calls[0]
        self.assertEqual(method, "POST")
        self.assertEqual(path, "/watch-folder/scan")
        self.assertIsNone(params)
        self.assertIsNone(payload)

    def test_default_timeout_outlasts_the_scan_time_limit(self):
        client = DummyClient({"data": dict(SCAN_DATA)})

        WatchFolder(client).scan()  # type: ignore[arg-type]

        self.assertEqual(client.request_calls[0][4], SCAN_TIMEOUT)
        self.assertGreaterEqual(SCAN_TIMEOUT, 60)

    def test_larger_client_default_timeout_wins(self):
        client = DummyClient({"data": dict(SCAN_DATA)}, default_timeout=120)

        WatchFolder(client).scan()  # type: ignore[arg-type]

        self.assertEqual(client.request_calls[0][4], 120)

    def test_explicit_timeout_is_passed_through(self):
        client = DummyClient({"data": dict(SCAN_DATA)})

        WatchFolder(client).scan(timeout=5)  # type: ignore[arg-type]

        self.assertEqual(client.request_calls[0][4], 5)

    def test_failed_request_returns_none(self):
        # request() returns None after logging the HTTP error, e.g. errorCode 115
        # when no watch folder is set.
        client = DummyClient(None)

        self.assertIsNone(WatchFolder(client).scan())  # type: ignore[arg-type]

    def test_response_without_data_returns_none_with_a_warning(self):
        client = DummyClient({"data": None})

        with self.assertLogs("lexicon.tests", level="WARNING"):
            self.assertIsNone(WatchFolder(client).scan())  # type: ignore[arg-type]

    def test_client_has_a_watch_folder_resource(self):
        client = Lexicon(verify_connection=False)

        self.assertIsInstance(client.watch_folder, WatchFolder)
