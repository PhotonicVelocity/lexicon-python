"""Decide whether the integration tests may run, and clean the test library.

The integration tests write to whatever library Lexicon has open, and several of
them delete every track in it. They run only against an empty library the
developer created for them and switched Lexicon to by hand (see conftest.py).

This module holds that logic apart from pytest so its unit tests in
tests/test_integration_library_guard.py run in CI, where Lexicon does not exist:

- open_test_library connects, refuses anything but a library confirmed empty,
  and removes the suite's leftover playlists, tags and tag categories.
- clean_up removes everything a run created, and returns the problems it met.
"""

from collections.abc import Callable
from typing import Any

from lexicon import LexiconAuthError, LexiconConnectionError

# The test modules name everything they create with these prefixes: playlists
# and folders "IntTest ...", tags "IntTest Tag ...", tag categories
# "Integration ...". Only items with these names are deleted, so the playlists,
# tags and categories a new library comes with stay.
SUITE_PLAYLIST_PREFIX = "IntTest"
SUITE_TAG_PREFIX = "IntTest"
SUITE_CATEGORY_PREFIX = "Integration"

# The start check reads at most one page of track IDs. Below this the count it
# reports is exact; at the limit it reports "at least" this many.
TRACK_CHECK_LIMIT = 1000

# The suite adds about ten tracks. The end-of-run cleanup refuses to delete more
# than this many, in case Lexicon is no longer on the library the start check saw.
MAX_SUITE_TRACKS = 100

SETUP_HELP = """\
The integration tests need Lexicon (v1.12 or newer) to have an empty library open.
They add, edit and delete tracks, and several tests delete every track in the library.

One-time setup:
  1. Lexicon settings, Advanced: turn on Multi Library and restart Lexicon.
  2. File > Library > Manage libraries > Add library. Name it, for example
     "lexicon-python tests", and click Create library.

Before each run, switch to it with File > Library > <test library>.
Afterwards, switch back to your own library the same way."""


class LibraryRefused(Exception):
    """The open library is not one the integration tests may write to."""


class CleanupError(Exception):
    """Removing the suite's playlists, tags or tag categories failed."""


def _tracks(count: int) -> str:
    return "1 track" if count == 1 else f"{count} tracks"


def _count_text(count: int) -> str:
    if count >= TRACK_CHECK_LIMIT:
        return f"at least {_tracks(TRACK_CHECK_LIMIT)}"
    return _tracks(count)


def check_library_empty(client: Any) -> None:
    """Raise LibraryRefused unless the open library positively has no tracks.

    Archived tracks count: the list covers every source. An error, an exception,
    or an answer that is not a list all refuse, as does any track at all.
    """
    try:
        tracks = client.tracks.list(
            source="all",
            fields=["id"],
            limit=TRACK_CHECK_LIMIT,
            validation="strict",
        )
    except Exception as exc:  # noqa: BLE001 - any failure refuses the run
        raise LibraryRefused(
            "Could not check that the open Lexicon library is empty: listing its "
            f"tracks raised {exc.__class__.__name__}: {exc}\n\n{SETUP_HELP}"
        ) from exc
    if not isinstance(tracks, list):
        raise LibraryRefused(
            "Could not check that the open Lexicon library is empty: listing its "
            f"tracks returned {tracks!r} instead of a list. See the log above for "
            f"the failed request.\n\n{SETUP_HELP}"
        )
    if tracks:
        raise LibraryRefused(
            f"The library open in Lexicon has {_count_text(len(tracks))}; the "
            "integration tests run only on an empty library.\n\n"
            "If this is your own library, switch Lexicon to the empty test library.\n"
            "If this is the test library and the tracks are left over from an "
            "interrupted run, delete them in Lexicon and run again.\n\n"
            f"{SETUP_HELP}"
        )


def _suite_playlist_ids(root: dict) -> list[int]:
    """Return the IDs of the suite's playlists and folders in a playlist tree.

    A matching folder is deleted with everything in it, so the walk does not
    descend into it.
    """
    ids: list[int] = []
    pending = list(root.get("playlists") or [])
    while pending:
        node = pending.pop()
        if not isinstance(node, dict):
            continue
        name = node.get("name")
        if isinstance(name, str) and name.startswith(SUITE_PLAYLIST_PREFIX):
            ids.append(node["id"])
        else:
            pending.extend(node.get("playlists") or [])
    return ids


def _suite_label_ids(items: list, prefix: str) -> list[int]:
    """Return the IDs of the tags or tag categories whose label has the prefix."""
    return [
        item["id"]
        for item in items
        if isinstance(item, dict)
        and isinstance(item.get("label"), str)
        and item["label"].startswith(prefix)
    ]


def remove_suite_items(client: Any) -> list[str]:
    """Delete the suite's playlists, tags and tag categories by name.

    Every step runs even when an earlier one fails. Returns a description of
    each problem; an empty list means everything was removed.
    """
    problems: list[str] = []

    def step(what: str, action: Callable[[], None]) -> None:
        try:
            action()
        except Exception as exc:  # noqa: BLE001 - report and carry on
            problems.append(f"{what}: {exc.__class__.__name__}: {exc}")

    def playlists() -> None:
        root = client.playlists.list()
        if not isinstance(root, dict):
            raise CleanupError(f"listing playlists returned {root!r}")
        ids = _suite_playlist_ids(root)
        if ids and client.playlists.delete(ids) is not True:
            raise CleanupError(f"deleting playlists {ids} failed")

    def tags() -> None:
        listed = client.tags.list()
        if not isinstance(listed, list):
            raise CleanupError(f"listing tags returned {listed!r}")
        ids = _suite_label_ids(listed, SUITE_TAG_PREFIX)
        if ids and client.tags.delete(ids) is not True:
            raise CleanupError(f"deleting tags {ids} failed")

    def categories() -> None:
        listed = client.tags.categories.list()
        if not isinstance(listed, list):
            raise CleanupError(f"listing tag categories returned {listed!r}")
        ids = _suite_label_ids(listed, SUITE_CATEGORY_PREFIX)
        if ids and client.tags.categories.delete(ids) is not True:
            raise CleanupError(f"deleting tag categories {ids} failed")

    step("playlists", playlists)
    # Tags first: a suite tag can sit in a default category such as Genre.
    step("tags", tags)
    step("tag categories", categories)
    return problems


def remove_all_tracks(client: Any) -> list[str]:
    """Delete every track, which are all the suite's once the start check passed.

    Returns a description of each problem; an empty list means the library has
    no tracks left.
    """
    try:
        tracks = client.tracks.list(source="all", fields=["id"])
        if not isinstance(tracks, list):
            return [f"tracks: listing tracks returned {tracks!r}"]
        if len(tracks) > MAX_SUITE_TRACKS:
            return [
                f"tracks: the library has {_tracks(len(tracks))}, more than the "
                f"{MAX_SUITE_TRACKS} the suite could have added. Nothing was "
                "deleted. Check which library Lexicon has open."
            ]
        if tracks and client.tracks.delete([t["id"] for t in tracks]) is not True:
            return [f"tracks: deleting {_tracks(len(tracks))} failed"]
        remaining = client.tracks.list(source="all", fields=["id"])
        if remaining != []:
            return [f"tracks: after the delete, listing tracks returned {remaining!r}"]
    except Exception as exc:  # noqa: BLE001 - report, do not hide test results
        return [f"tracks: {exc.__class__.__name__}: {exc}"]
    return []


def open_test_library(connect: Callable[[], Any]) -> Any:
    """Connect, confirm the library is empty, and remove the suite's leftovers.

    ``connect`` builds the client. Raises LibraryRefused when Lexicon cannot be
    reached, refuses the app, the library is not confirmed empty, or the
    leftovers of an earlier run cannot be removed.
    """
    try:
        client = connect()
    except LexiconAuthError as exc:
        raise LibraryRefused(
            f"Lexicon did not let the integration tests in: {exc}\n\n{SETUP_HELP}"
        ) from exc
    except LexiconConnectionError as exc:
        raise LibraryRefused(f"Could not reach Lexicon: {exc}\n\n{SETUP_HELP}") from exc
    except Exception as exc:  # noqa: BLE001 - any failure refuses the run
        raise LibraryRefused(
            f"Connecting to Lexicon raised {exc.__class__.__name__}: {exc}\n\n"
            f"{SETUP_HELP}"
        ) from exc

    check_library_empty(client)

    problems = remove_suite_items(client)
    if problems:
        raise LibraryRefused(
            "The library is empty of tracks, but removing playlists, tags or tag "
            "categories left by an earlier run failed:\n  - " + "\n  - ".join(problems)
        )
    return client


def clean_up(client: Any) -> list[str]:
    """Remove everything the run created: all tracks, and the suite's items.

    Returns a description of each problem; an empty list means the library is
    back to empty for the next run.
    """
    return remove_all_tracks(client) + remove_suite_items(client)
