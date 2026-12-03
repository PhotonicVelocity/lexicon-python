"""Unit tests for the integration harness: tests/integration/library_guard.py and
the session fixture in tests/integration/conftest.py.

They run in the default suite without Lexicon: a fake client stands in for it.
"""

import textwrap

import pytest

from lexicon import LexiconAuthError, LexiconConnectionError
from tests.integration import conftest as integration_conftest
from tests.integration import library_guard

pytest_plugins = ["pytester"]


class FakeTracks:
    def __init__(self, ids):
        self.ids = list(ids)
        self.list_calls = []
        self.deleted = []
        self.list_result = None  # overrides the answer when set
        self.delete_result = True

    def list(self, **kwargs):
        self.list_calls.append(kwargs)
        if self.list_result is not None:
            return self.list_result
        ids = self.ids[: kwargs["limit"]] if kwargs.get("limit") else self.ids
        return [{"id": track_id} for track_id in ids]

    def delete(self, ids):
        self.deleted.append(list(ids))
        if self.delete_result is True:
            self.ids = [track_id for track_id in self.ids if track_id not in ids]
        return self.delete_result


class FakeLabelled:
    """Tags or tag categories: a list of dicts with an id and a label."""

    def __init__(self, labels):
        self.items = [
            {"id": index, "label": label} for index, label in enumerate(labels, 1)
        ]
        self.deleted = []

    def list(self):
        return self.items

    def delete(self, ids):
        self.deleted.append(list(ids))
        self.items = [item for item in self.items if item["id"] not in ids]
        return True


class FakePlaylists:
    def __init__(self, root):
        self.root = root
        self.deleted = []

    def list(self):
        return self.root

    def delete(self, ids):
        self.deleted.append(list(ids))
        return True


def _node(playlist_id, name, *children):
    return {"id": playlist_id, "name": name, "playlists": list(children)}


class FakeClient:
    def __init__(self, track_ids=(), root=None, tags=(), categories=()):
        self.tracks = FakeTracks(track_ids)
        self.playlists = FakePlaylists(root or _node(1, "ROOT"))
        self.tags = FakeLabelled(tags)
        self.tags.categories = FakeLabelled(categories)


# --- Start check ---


def test_check_passes_on_an_empty_library():
    client = FakeClient()

    library_guard.check_library_empty(client)

    (call,) = client.tracks.list_calls
    assert call["source"] == "all"
    assert call["fields"] == ["id"]
    assert call["limit"] == library_guard.TRACK_CHECK_LIMIT


def test_check_refuses_a_library_with_tracks():
    client = FakeClient(track_ids=[11, 12, 13])

    with pytest.raises(library_guard.LibraryRefused) as excinfo:
        library_guard.check_library_empty(client)

    message = str(excinfo.value)
    assert "has 3 tracks" in message
    assert "switch Lexicon to the empty test library" in message
    assert "interrupted run, delete them in Lexicon" in message
    assert "Manage libraries > Add library" in message
    assert client.tracks.deleted == []


def test_check_refuses_one_track():
    with pytest.raises(library_guard.LibraryRefused, match="has 1 track;"):
        library_guard.check_library_empty(FakeClient(track_ids=[5]))


def test_check_reads_one_page_of_a_large_library_and_says_at_least():
    client = FakeClient(track_ids=range(1, 9001))

    with pytest.raises(library_guard.LibraryRefused) as excinfo:
        library_guard.check_library_empty(client)

    assert f"has at least {library_guard.TRACK_CHECK_LIMIT} tracks" in str(
        excinfo.value
    )
    assert len(client.tracks.list_calls) == 1


@pytest.mark.parametrize("answer", [None, {}, "", 0, {"tracks": []}])
def test_check_refuses_an_answer_that_is_not_a_list(answer):
    client = FakeClient()
    client.tracks.list = lambda **kwargs: answer

    with pytest.raises(library_guard.LibraryRefused, match="Could not check"):
        library_guard.check_library_empty(client)


def test_check_refuses_when_listing_raises():
    client = FakeClient()

    def boom(**kwargs):
        raise RuntimeError("socket closed")

    client.tracks.list = boom

    with pytest.raises(library_guard.LibraryRefused, match="socket closed"):
        library_guard.check_library_empty(client)


@pytest.mark.parametrize(
    ("error", "expected"),
    [
        (LexiconConnectionError("Is Lexicon running?"), "Could not reach Lexicon"),
        (LexiconAuthError("blocked", error_code=6), "did not let the integration"),
        (ValueError("bad port"), "Connecting to Lexicon raised ValueError"),
    ],
)
def test_open_refuses_when_lexicon_cannot_be_used(error, expected):
    def connect():
        raise error

    with pytest.raises(library_guard.LibraryRefused, match=expected):
        library_guard.open_test_library(connect)


def test_open_refuses_a_full_library_without_deleting_anything():
    client = FakeClient(
        track_ids=[1, 2],
        root=_node(1, "ROOT", _node(2, "IntTest Folder")),
        tags=["IntTest Tag A"],
        categories=["Integration Category"],
    )

    with pytest.raises(library_guard.LibraryRefused):
        library_guard.open_test_library(lambda: client)

    assert client.tracks.deleted == []
    assert client.playlists.deleted == []
    assert client.tags.deleted == []
    assert client.tags.categories.deleted == []


def test_open_removes_leftovers_from_an_empty_library():
    client = FakeClient(
        root=_node(1, "ROOT", _node(2, "IntTest Folder"), _node(3, "My Set")),
        tags=["IntTest Tag A", "Techno"],
        categories=["Integration Cat Updated", "Genre"],
    )

    assert library_guard.open_test_library(lambda: client) is client

    assert client.playlists.deleted == [[2]]
    assert [t["label"] for t in client.tags.items] == ["Techno"]
    assert [c["label"] for c in client.tags.categories.items] == ["Genre"]


def test_open_refuses_when_leftovers_cannot_be_removed():
    client = FakeClient()
    client.tags.list = lambda: None

    with pytest.raises(library_guard.LibraryRefused, match="listing tags returned"):
        library_guard.open_test_library(lambda: client)


# --- Cleanup ---


def test_cleanup_deletes_only_the_suites_named_items():
    root = _node(
        1,
        "ROOT",
        _node(2, "IntTest Folder", _node(3, "IntTest Nested")),
        _node(4, "IntTest Smartlist"),
        _node(5, "Default Folder", _node(6, "IntTest Order Folder"), _node(7, "Keep")),
        _node(8, "Keep Me"),
        _node(9, "Not IntTest"),
    )
    client = FakeClient(
        track_ids=[21, 22],
        root=root,
        tags=["IntTest Tag A", "IntTest Tag B Updated", "House", "Tag IntTest"],
        categories=["Integration Cat Updated", "Genre", "My Integration"],
    )

    assert library_guard.clean_up(client) == []

    # The nested playlist goes with its folder, so it is not sent separately.
    assert sorted(client.playlists.deleted[0]) == [2, 4, 6]
    assert [t["label"] for t in client.tags.items] == ["House", "Tag IntTest"]
    assert [c["label"] for c in client.tags.categories.items] == [
        "Genre",
        "My Integration",
    ]
    assert client.tracks.deleted == [[21, 22]]
    assert client.tracks.ids == []
    # Every track listing covers archived tracks too.
    assert all(call["source"] == "all" for call in client.tracks.list_calls)


def test_cleanup_with_nothing_to_delete_sends_no_deletes():
    client = FakeClient(tags=["Techno"], categories=["Genre"])

    assert library_guard.clean_up(client) == []

    assert client.tracks.deleted == []
    assert client.playlists.deleted == []
    assert client.tags.deleted == []
    assert client.tags.categories.deleted == []


def test_cleanup_reports_every_problem_and_carries_on():
    client = FakeClient(
        track_ids=[1],
        tags=["IntTest Tag A"],
        categories=["Integration Category"],
    )
    client.tracks.delete_result = False
    client.playlists.list = lambda: None

    problems = library_guard.clean_up(client)

    assert problems == [
        "tracks: deleting 1 track failed",
        "playlists: CleanupError: listing playlists returned None",
    ]
    # The steps after the failures still ran.
    assert client.tags.items == []
    assert client.tags.categories.items == []


def test_cleanup_reports_tracks_left_after_the_delete():
    client = FakeClient(track_ids=[1])
    client.tracks.delete = lambda ids: True  # claims success, deletes nothing

    (problem,) = library_guard.clean_up(client)

    assert problem == "tracks: after the delete, listing tracks returned [{'id': 1}]"


def test_cleanup_reports_a_track_list_that_raises():
    client = FakeClient()

    def boom(**kwargs):
        raise RuntimeError("timed out")

    client.tracks.list = boom

    assert library_guard.clean_up(client) == ["tracks: RuntimeError: timed out"]


def test_cleanup_refuses_to_delete_more_tracks_than_the_suite_adds():
    client = FakeClient(track_ids=range(1, library_guard.MAX_SUITE_TRACKS + 2))

    (problem,) = library_guard.clean_up(client)

    assert "Nothing was deleted" in problem
    assert client.tracks.deleted == []


# --- The session fixture, run by pytest ---


@pytest.fixture
def session_with(pytester, monkeypatch):
    """Run a test session that uses the real integration fixture with a fake client."""
    pytester.makeconftest(
        "from tests.integration.conftest import lexicon  # noqa: F401\n"
    )

    def run(client, tests):
        monkeypatch.setattr(integration_conftest, "_connect", lambda: client)
        pytester.makepyfile(test_session=textwrap.dedent(tests))
        return pytester.runpytest_inprocess(
            "-p", "no:cacheprovider", no_reraise_ctrlc=True
        )

    return run


def test_fixture_refusal_stops_the_session_once(session_with):
    client = FakeClient(track_ids=[1, 2, 3, 4])

    result = session_with(
        client,
        """
        def test_one(lexicon):
            raise AssertionError("must not run")

        def test_two(lexicon):
            raise AssertionError("must not run")

        def test_without_the_client():
            raise AssertionError("must not run")
        """,
    )

    assert result.ret == pytest.ExitCode.INTERRUPTED
    result.assert_outcomes()
    output = result.stdout.str()
    assert output.count("Integration tests refused to run.") == 1
    assert "has 4 tracks" in output
    assert "must not run" not in output
    assert client.tracks.deleted == []


def test_fixture_cleans_up_after_a_failing_session(session_with):
    client = FakeClient(categories=["Genre"])

    result = session_with(
        client,
        """
        def test_adds_things(lexicon):
            lexicon.tracks.ids.extend([7, 8])
            lexicon.tags.items.append({"id": 50, "label": "IntTest Tag A"})

        def test_fails(lexicon):
            assert False
        """,
    )

    result.assert_outcomes(passed=1, failed=1)
    assert client.tracks.deleted == [[7, 8]]
    assert client.tags.items == []
    assert [c["label"] for c in client.tags.categories.items] == ["Genre"]


def test_fixture_cleans_up_after_an_interrupted_session(session_with):
    client = FakeClient()

    result = session_with(
        client,
        """
        def test_adds_then_interrupted(lexicon):
            lexicon.tracks.ids.append(9)
            raise KeyboardInterrupt

        def test_never_runs(lexicon):
            pass
        """,
    )

    assert result.ret == pytest.ExitCode.INTERRUPTED
    assert client.tracks.deleted == [[9]]


def test_fixture_reports_a_failed_cleanup_without_hiding_results(session_with):
    client = FakeClient()
    client.tracks.delete_result = False

    result = session_with(
        client,
        """
        def test_adds_a_track(lexicon):
            lexicon.tracks.ids.append(3)
        """,
    )

    result.assert_outcomes(passed=1, errors=1)
    result.stdout.fnmatch_lines(
        [
            "*Cleaning up the test library failed*",
            "*tracks: deleting 1 track failed*",
        ]
    )
