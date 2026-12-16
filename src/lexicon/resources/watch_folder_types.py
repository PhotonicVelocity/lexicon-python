"""Types for the watch folder resource."""

from __future__ import annotations

import sys
from typing import TypedDict

if sys.version_info >= (3, 13):
    from typing import ReadOnly
else:
    from typing_extensions import ReadOnly

__all__ = ["WatchFolderScanResponse"]


class WatchFolderScanResponse(TypedDict):
    """Readonly dict returned by ``watch_folder.scan()``."""

    # The watch folder as stored in Lexicon's settings, e.g. with a symlink resolved.
    folder: ReadOnly[str]
    # Every audio file under the folder, including ones already in the library.
    filesFound: ReadOnly[int]
    # Files queued for import by this scan. Files already in the library and files
    # still waiting from an earlier scan are not counted.
    newFiles: ReadOnly[int]
    # Listing the folder hit Lexicon's scan time limit and the rest was skipped.
    timeLimitReached: ReadOnly[bool]
