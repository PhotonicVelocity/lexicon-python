"""Integration tests for the watch folder scan.

They need the test library's watch folder set to an empty folder used for
nothing else (README: Integration tests); without one they are skipped.
"""

import time
from pathlib import Path

import pytest

from .conftest import _create_silent_wav

pytestmark = pytest.mark.integration

FILE_NAME = "IntTest Watch Folder Scan.wav"
IMPORT_TIMEOUT_S = 60
IMPORT_POLL_INTERVAL_S = 1.0
TRACK_FIELDS = ["id", "title", "location", "incoming"]


def _tracks_for_file(lexicon, source):
    tracks = lexicon.tracks.list(source=source, fields=TRACK_FIELDS) or []
    return [t for t in tracks if (t.get("location") or "").endswith(FILE_NAME)]


def test_scan_imports_a_new_file_as_an_incoming_track(lexicon):
    """A scan queues a new file, and Lexicon adds it as an incoming track afterwards."""
    result = lexicon.watch_folder.scan()
    if result is None:
        pytest.skip(
            "The test library has no watch folder set; README section "
            '"Integration tests" explains the optional setup.'
        )
    if result["filesFound"] != 0:
        pytest.skip(
            "The test library's watch folder must be an empty folder used for "
            f"nothing else, but the scan found {result['filesFound']} file(s)."
        )

    audio = Path(result["folder"]) / FILE_NAME
    imported = []
    try:
        _create_silent_wav(audio, duration_s=2.0)

        result = lexicon.watch_folder.scan()
        assert result is not None
        assert result["filesFound"] == 1
        assert result["newFiles"] == 1
        assert result["timeLimitReached"] is False

        # The file is still waiting to be imported, so it is not counted again.
        again = lexicon.watch_folder.scan()
        assert again is not None
        assert again["newFiles"] == 0

        deadline = time.monotonic() + IMPORT_TIMEOUT_S
        while time.monotonic() < deadline:
            imported = _tracks_for_file(lexicon, "incoming")
            if imported:
                break
            time.sleep(IMPORT_POLL_INTERVAL_S)
        else:
            pytest.fail(
                f"Timed out after {IMPORT_TIMEOUT_S}s waiting for the scanned file "
                "to show up as an incoming track"
            )

        assert len(imported) == 1
        assert imported[0]["title"] == "IntTest Watch Folder Scan"
        assert imported[0]["incoming"]
    finally:
        audio.unlink(missing_ok=True)
        if not imported:
            # The wait timed out or failed: look for a late import in either list.
            imported = _tracks_for_file(lexicon, "incoming") + _tracks_for_file(
                lexicon, "all"
            )
        if imported:
            lexicon.tracks.delete(sorted({t["id"] for t in imported}))
