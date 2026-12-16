"""Watch folder resource wrapper."""

from __future__ import annotations

from typing import Optional, cast

from .base import Resource
from .watch_folder_types import WatchFolderScanResponse

# Listing a big watch folder can take up to Lexicon's scan time limit (60 s by
# default), and Lexicon's HTTP server gives a request 60 s, so the scan has to
# outlast both rather than use the client's usual default timeout.
SCAN_TIMEOUT = 70


class WatchFolder(Resource):
    """Watch folder operations."""

    def scan(self, *, timeout: Optional[int] = None) -> WatchFolderScanResponse | None:
        """Scan the watch folder and queue its new audio files for import.

        Needs Lexicon v1.12.11 or newer. The scan never moves, renames or deletes
        files.

        Lexicon answers as soon as it has listed the folder; the import happens
        afterwards in the background. Lexicon waits until each file has stopped
        changing, then adds it as an incoming track, some seconds after the scan
        returns. The response does not say which tracks were imported or when;
        read them with ``lex.tracks.list(source="incoming")``.

        Parameters
        ----------
        timeout
            Timeout in seconds for this request. Defaults to the larger of the
            client's ``default_timeout`` and ``SCAN_TIMEOUT`` (70 s), since listing
            a big folder can take up to Lexicon's scan time limit (60 s by default).

        Returns
        -------
        WatchFolderScanResponse or None
            A dict with:

            - ``folder``: the watch folder as stored in Lexicon's settings, which
              can differ from the path the user picked (e.g. a resolved symlink).
            - ``filesFound``: every audio file under the folder, including ones
              already in the library.
            - ``newFiles``: files queued for import by this scan. Files already in
              the library and files still waiting from an earlier scan are not
              counted, so a second scan right after the first reports 0.
            - ``timeLimitReached``: listing the folder hit Lexicon's scan time
              limit and the rest of the folder was skipped.

            ``None`` on error, including when no watch folder is set or it cannot
            be read (the watch folder is a per-library setting), when the user's
            plan does not include the watch folder, and on Lexicon v1.12.10 and
            older.
        """
        if timeout is None:
            timeout = max(self._client.default_timeout, SCAN_TIMEOUT)
        response = self._post("/watch-folder/scan", timeout=timeout)
        if not isinstance(response, dict):
            return None

        data = response.get("data")
        if isinstance(data, dict):
            return cast(WatchFolderScanResponse, data)
        self._logger.warning("Watch folder scan response missing expected data.")
        return None
