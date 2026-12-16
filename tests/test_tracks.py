import logging
import sys
from datetime import date, datetime
from typing import Mapping
import unittest
from pathlib import Path
from unittest.mock import patch

# Ensure src/ is on sys.path so we can import the package without installation
PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = PROJECT_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from lexicon.resources.tracks import ANALYZE_ACTION, Tracks  # noqa: E402
from lexicon.resources.tracks_types import (  # noqa: E402
    FilterField,
    TrackEditField,
    _normalize_edits,
    _normalize_fields,
    _normalize_filters,
    _normalize_sorts,
    _normalize_bool,
    _normalize_text,
    _normalize_number,
    _normalize_date,
    _normalize_tag_filter,
    _normalize_tags,
    _normalize_cuepoint_type,
    _normalize_cuepoints,
    _normalize_tempomarkers,
    _normalize_tempo_range,
    TEMPO_RANGES,
)


logging.basicConfig(
    level=logging.WARNING,
    format="%(levelname)s:%(name)s:%(message)s",
    stream=sys.stdout,
    force=True,
)


class DummyClient:
    def __init__(self) -> None:
        self._logger = logging.getLogger("lexicon.tests")
        self.raw_enums = True
        self.request_calls: list[tuple[str, str, object, object, object]] = []

    def request(self, method, path, params=None, json=None, timeout=None):
        self.request_calls.append((method, path, params, json, timeout))
        return {}


class TracksTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tracks = Tracks(DummyClient())  # type: ignore[arg-type]

    def test_get_invalid_strict_raises(self):
        with self.assertRaises(ValueError):
            self.tracks.get("nope", validation="strict")  # type: ignore[arg-type]

    def test_get_success(self):
        response = {"data": {"track": {"id": 1}}}
        with patch.object(self.tracks, "_get", return_value=response):
            result = self.tracks.get(1)
        self.assertEqual(result, {"id": 1})

    def test_get_response_not_dict(self):
        with patch.object(self.tracks, "_get", return_value=[]):
            self.assertIsNone(self.tracks.get(1))

    def test_get_missing_track(self):
        with patch.object(self.tracks, "_get", return_value={"data": {}}):
            self.assertIsNone(self.tracks.get(1))

    def test_get_invalid_warn_returns_none(self):
        with patch.object(self.tracks, "_get") as mocked_get:
            result = self.tracks.get("nope", validation="warn")  # type: ignore[arg-type]
        self.assertIsNone(result)
        mocked_get.assert_not_called()

    def test_get_invalid_off_calls_get(self):
        response = {"data": {"track": {"id": 1}}}
        with patch.object(self.tracks, "_get", return_value=response) as mocked_get:
            result = self.tracks.get(0, validation="off")
        self.assertEqual(result, {"id": 1})
        mocked_get.assert_called_once()

    def test_get_many_empty(self):
        self.assertIsNone(self.tracks.get_many([]))

    def test_get_many_invalid_ids_warn(self):
        result = self.tracks.get_many([0, -1])
        self.assertIsNone(result)

    def test_get_many_invalid_ids_strict(self):
        with self.assertRaises(ValueError):
            self.tracks.get_many([0], validation="strict")

    def test_get_many_invalid_ids_off(self):
        result = self.tracks.get_many([0], validation="off")
        self.assertEqual(result, [None])

    def test_get_many_no_all_ids_fallback(self):
        with (
            patch.object(self.tracks, "list", return_value=None) as mocked_list,
            patch.object(self.tracks, "get", return_value={"id": 1}) as mocked_get,
        ):
            result = self.tracks.get_many([1, 0, 2])
        self.assertEqual(result, [{"id": 1}, {"id": 1}])
        mocked_list.assert_called()
        self.assertEqual(mocked_get.call_count, 2)

    def test_get_many_large_request_trims(self):
        def list_side_effect(*args, **kwargs):
            if kwargs.get("fields") == ["id"]:
                return [{"id": i} for i in range(1, 21)]
            return [{"id": 1}, {"id": 2}, {"id": 3}]

        with patch.object(self.tracks, "list", side_effect=list_side_effect):
            result = self.tracks.get_many([1, 2, 3])
        self.assertEqual(result, [{"id": 1}, {"id": 2}, {"id": 3}])

    def test_get_many_small_request_uses_get(self):
        with (
            patch.object(
                self.tracks, "list", return_value=[{"id": i} for i in range(100)]
            ),
            patch.object(self.tracks, "get", return_value={"id": 1}) as mocked_get,
        ):
            result = self.tracks.get_many([1, 2])
        self.assertEqual(result, [{"id": 1}, {"id": 1}])
        self.assertEqual(mocked_get.call_count, 2)


class TracksValidationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tracks = Tracks(DummyClient())  # type: ignore[arg-type]

    def test_search_skips_request_when_no_filter_survives(self):
        with patch.object(self.tracks, "_request") as request:
            with self.assertLogs("lexicon.tests", level="WARNING") as ctx:
                result = self.tracks.search({"dateAdded": ">=2024-01-01"})

        self.assertIsNone(result)
        request.assert_not_called()
        self.assertTrue(any("no valid filters" in line for line in ctx.output))

    def test_search_keeps_valid_filters_when_one_is_dropped(self):
        with patch.object(
            self.tracks, "_request", return_value={"data": {"tracks": []}}
        ) as request:
            self.tracks.search({"artist": "a", "dateAdded": ">=2024-01-01"})

        self.assertEqual(request.call_args.kwargs["json"]["filter"], {"artist": "a"})

    def test_search_with_empty_filter_still_runs(self):
        with patch.object(
            self.tracks, "_request", return_value={"data": {"tracks": []}}
        ) as request:
            self.assertEqual(self.tracks.search({}), [])

        request.assert_called_once()

    def test_list_invalid_source_strict_raises(self):
        with patch.object(self.tracks, "_paged_tracks_json") as mocked_paged:
            with self.assertRaises(ValueError):
                self.tracks.list(source="bad", validation="strict")  # type: ignore[arg-type]
        mocked_paged.assert_not_called()

    def test_list_invalid_source_warn(self):
        with patch.object(
            self.tracks, "_paged_tracks_json", return_value=[]
        ) as mocked_paged:
            self.tracks.list(source="bad", validation="warn")  # type: ignore[arg-type]
        payload = mocked_paged.call_args[0][1]
        self.assertNotIn("source", payload)

    def test_list_invalid_source_off(self):
        with patch.object(
            self.tracks, "_paged_tracks_json", return_value=[]
        ) as mocked_paged:
            self.tracks.list(source="bad", validation="off")  # type: ignore[arg-type]
        payload = mocked_paged.call_args[0][1]
        self.assertEqual(payload.get("source"), "bad")

    def test_list_source_none_skips_source(self):
        with patch.object(
            self.tracks, "_paged_tracks_json", return_value=[]
        ) as mocked_paged:
            self.tracks.list(source=None, validation="warn")
        payload = mocked_paged.call_args[0][1]
        self.assertNotIn("source", payload)

    def test_list_validation_off_passes_sort(self):
        sort_input = [{"field": "title", "dir": "asc"}]
        with patch.object(
            self.tracks, "_paged_tracks_json", return_value=[]
        ) as mocked_paged:
            self.tracks.list(sort=sort_input, validation="off")
        payload = mocked_paged.call_args[0][1]
        self.assertEqual(payload.get("sort"), sort_input)

    def test_list_sort_invalid_fields_warn(self):
        with (
            patch(
                "lexicon.resources.tracks._normalize_sorts",
                return_value=([], ["bad"], None),
            ),
            patch.object(
                self.tracks, "_paged_tracks_json", return_value=[]
            ) as mocked_paged,
        ):
            self.tracks.list(sort=[("title", "asc")], validation="warn")
        payload = mocked_paged.call_args[0][1]
        self.assertNotIn("sort", payload)

    def test_list_sort_invalid_fields_strict(self):
        with patch(
            "lexicon.resources.tracks._normalize_sorts",
            return_value=([], ["bad"], None),
        ):
            with self.assertRaises(ValueError):
                self.tracks.list(sort=[("title", "asc")], validation="strict")

    def test_list_sort_value_errors_warn(self):
        with (
            patch(
                "lexicon.resources.tracks._normalize_sorts",
                return_value=([], None, ["oops"]),
            ),
            patch.object(
                self.tracks, "_paged_tracks_json", return_value=[]
            ) as mocked_paged,
        ):
            self.tracks.list(sort=[("title", "asc")], validation="warn")
        payload = mocked_paged.call_args[0][1]
        self.assertNotIn("sort", payload)

    def test_list_sort_value_errors_strict(self):
        with patch(
            "lexicon.resources.tracks._normalize_sorts",
            return_value=([], None, ["oops"]),
        ):
            with self.assertRaises(ValueError):
                self.tracks.list(sort=[("title", "asc")], validation="strict")

    def test_list_sort_exception_warn(self):
        with (
            patch(
                "lexicon.resources.tracks._normalize_sorts",
                side_effect=ValueError("bad"),
            ),
            patch.object(
                self.tracks, "_paged_tracks_json", return_value=[]
            ) as mocked_paged,
        ):
            self.tracks.list(sort=[("title", "asc")], validation="warn")
        payload = mocked_paged.call_args[0][1]
        self.assertNotIn("sort", payload)

    def test_list_sort_exception_strict(self):
        with patch(
            "lexicon.resources.tracks._normalize_sorts", side_effect=ValueError("bad")
        ):
            with self.assertRaises(ValueError):
                self.tracks.list(sort=[("title", "asc")], validation="strict")

    def test_list_sort_payload_set(self):
        with (
            patch(
                "lexicon.resources.tracks._normalize_sorts",
                return_value=([{"field": "title"}], None, None),
            ),
            patch.object(
                self.tracks, "_paged_tracks_json", return_value=[]
            ) as mocked_paged,
        ):
            self.tracks.list(sort=[("title", "asc")], validation="warn")
        payload = mocked_paged.call_args[0][1]
        self.assertEqual(payload.get("sort"), [{"field": "title"}])

    def test_list_fields_invalid_string_warn(self):
        with (
            patch(
                "lexicon.resources.tracks._normalize_fields",
                return_value=(["id"], "bad", None),
            ),
            patch.object(
                self.tracks, "_paged_tracks_json", return_value=[]
            ) as mocked_paged,
        ):
            self.tracks.list(fields=["id"], validation="warn")
        payload = mocked_paged.call_args[0][1]
        self.assertEqual(payload.get("fields"), ["id"])

    def test_list_fields_invalid_string_strict(self):
        with patch(
            "lexicon.resources.tracks._normalize_fields",
            return_value=(["id"], "bad", None),
        ):
            with self.assertRaises(ValueError):
                self.tracks.list(fields=["id"], validation="strict")

    def test_list_fields_invalid_names_warn(self):
        with (
            patch(
                "lexicon.resources.tracks._normalize_fields",
                return_value=(["id"], None, ["bad"]),
            ),
            patch.object(
                self.tracks, "_paged_tracks_json", return_value=[]
            ) as mocked_paged,
        ):
            self.tracks.list(fields=["id"], validation="warn")
        payload = mocked_paged.call_args[0][1]
        self.assertEqual(payload.get("fields"), ["id"])

    def test_list_fields_invalid_names_strict(self):
        with patch(
            "lexicon.resources.tracks._normalize_fields",
            return_value=(["id"], None, ["bad"]),
        ):
            with self.assertRaises(ValueError):
                self.tracks.list(fields=["id"], validation="strict")

    def test_list_fields_validation_off_sets_fields(self):
        with patch.object(
            self.tracks, "_paged_tracks_json", return_value=[]
        ) as mocked_paged:
            self.tracks.list(fields=["id"], validation="off")
        payload = mocked_paged.call_args[0][1]
        self.assertEqual(payload.get("fields"), ["id"])

    def test_list_fields_all_omits_fields(self):
        with patch.object(
            self.tracks, "_paged_tracks_json", return_value=[]
        ) as mocked_paged:
            self.tracks.list(fields="all", validation="warn")
        payload = mocked_paged.call_args[0][1]
        self.assertNotIn("fields", payload)

    def test_search_invalid_filter_strict_raises(self):
        with patch.object(self.tracks, "_request") as mocked_request:
            with self.assertRaises(ValueError):
                self.tracks.search(
                    {"bad": "x"}, sort=[("title", "asc")], validation="strict"
                )  # type: ignore[arg-type]
        mocked_request.assert_not_called()

    def test_search_filter_exception_strict(self):
        with patch(
            "lexicon.resources.tracks._normalize_filters", side_effect=ValueError("bad")
        ):
            with self.assertRaises(ValueError):
                self.tracks.search(
                    {"title": "a"}, sort=[("title", "asc")], validation="strict"
                )

    def test_search_filter_invalid_fields_strict(self):
        with patch(
            "lexicon.resources.tracks._normalize_filters",
            return_value=({}, ["bad"], None),
        ):
            with self.assertRaises(ValueError):
                self.tracks.search(
                    {"title": "a"}, sort=[("title", "asc")], validation="strict"
                )

    def test_search_filter_value_errors_strict(self):
        with patch(
            "lexicon.resources.tracks._normalize_filters",
            return_value=({}, None, ["oops"]),
        ):
            with self.assertRaises(ValueError):
                self.tracks.search(
                    {"title": "a"}, sort=[("title", "asc")], validation="strict"
                )

    def test_search_invalid_source_strict(self):
        with self.assertRaises(ValueError):
            self.tracks.search(
                {"title": "a"},
                sort=[("title", "asc")],
                source="bad",
                validation="strict",
            )  # type: ignore[arg-type]

    def test_search_sort_invalid_fields_strict(self):
        with patch(
            "lexicon.resources.tracks._normalize_sorts",
            return_value=([], ["bad"], None),
        ):
            with self.assertRaises(ValueError):
                self.tracks.search(
                    {"title": "a"}, sort=[("title", "asc")], validation="strict"
                )

    def test_search_sort_value_errors_strict(self):
        with patch(
            "lexicon.resources.tracks._normalize_sorts",
            return_value=([], None, ["oops"]),
        ):
            with self.assertRaises(ValueError):
                self.tracks.search(
                    {"title": "a"}, sort=[("title", "asc")], validation="strict"
                )

    def test_search_sort_exception_strict(self):
        with patch(
            "lexicon.resources.tracks._normalize_sorts", side_effect=ValueError("bad")
        ):
            with self.assertRaises(ValueError):
                self.tracks.search(
                    {"title": "a"}, sort=[("title", "asc")], validation="strict"
                )

    def test_search_fields_validation_off_sets_fields(self):
        with patch.object(
            self.tracks, "_request", return_value={"data": {"tracks": [], "total": 0}}
        ) as mocked_request:
            self.tracks.search(
                {"title": "a"}, sort=[("title", "asc")], fields=["id"], validation="off"
            )
        payload = mocked_request.call_args.kwargs["json"]
        self.assertEqual(payload.get("fields"), ["id"])

    def test_search_fields_all_omits_fields(self):
        with patch.object(
            self.tracks, "_request", return_value={"data": {"tracks": [], "total": 0}}
        ) as mocked_request:
            self.tracks.search(
                {"title": "a"}, sort=[("title", "asc")], fields="all", validation="warn"
            )
        payload = mocked_request.call_args.kwargs["json"]
        self.assertNotIn("fields", payload)

    def test_search_fields_invalid_string_strict(self):
        with patch(
            "lexicon.resources.tracks._normalize_fields",
            return_value=(["id"], "bad", None),
        ):
            with self.assertRaises(ValueError):
                self.tracks.search(
                    {"title": "a"}, sort=[("title", "asc")], validation="strict"
                )

    def test_search_fields_invalid_names_strict(self):
        with patch(
            "lexicon.resources.tracks._normalize_fields",
            return_value=(["id"], None, ["bad"]),
        ):
            with self.assertRaises(ValueError):
                self.tracks.search(
                    {"title": "a"}, sort=[("title", "asc")], validation="strict"
                )

    def test_search_filter_exception_warn(self):
        with (
            patch(
                "lexicon.resources.tracks._normalize_filters",
                side_effect=ValueError("bad"),
            ),
            patch.object(self.tracks, "_request") as mocked_request,
        ):
            result = self.tracks.search(
                {"title": "a"}, sort=[("title", "asc")], validation="warn"
            )
        self.assertIsNone(result)
        mocked_request.assert_not_called()

    def test_search_filter_invalid_fields_warn(self):
        with (
            patch(
                "lexicon.resources.tracks._normalize_filters",
                return_value=({"title": "a"}, ["bad"], None),
            ),
            patch.object(
                self.tracks,
                "_request",
                return_value={"data": {"tracks": [], "total": 0}},
            ) as mocked_request,
        ):
            self.tracks.search(
                {"title": "a"}, sort=[("title", "asc")], validation="warn"
            )
        payload = mocked_request.call_args.kwargs["json"]
        self.assertEqual(payload.get("filter"), {"title": "a"})

    def test_search_filter_value_errors_warn(self):
        with (
            patch(
                "lexicon.resources.tracks._normalize_filters",
                return_value=({"title": "a"}, None, ["oops"]),
            ),
            patch.object(
                self.tracks,
                "_request",
                return_value={"data": {"tracks": [], "total": 0}},
            ) as mocked_request,
        ):
            self.tracks.search(
                {"title": "a"}, sort=[("title", "asc")], validation="warn"
            )
        payload = mocked_request.call_args.kwargs["json"]
        self.assertEqual(payload.get("filter"), {"title": "a"})

    def test_search_invalid_source_warn(self):
        with patch.object(
            self.tracks, "_request", return_value={"data": {"tracks": [], "total": 0}}
        ) as mocked_request:
            self.tracks.search(
                {"title": "a"}, sort=[("title", "asc")], source="bad", validation="warn"
            )  # type: ignore[arg-type]
        payload = mocked_request.call_args.kwargs["json"]
        self.assertNotIn("source", payload)

    def test_search_invalid_source_off(self):
        with patch.object(
            self.tracks, "_request", return_value={"data": {"tracks": [], "total": 0}}
        ) as mocked_request:
            self.tracks.search(
                {"title": "a"}, sort=[("title", "asc")], source="bad", validation="off"
            )  # type: ignore[arg-type]
        payload = mocked_request.call_args.kwargs["json"]
        self.assertEqual(payload.get("source"), "bad")

    def test_search_source_none_skips_source(self):
        with patch.object(
            self.tracks, "_request", return_value={"data": {"tracks": [], "total": 0}}
        ) as mocked_request:
            self.tracks.search(
                {"title": "a"}, sort=[("title", "asc")], source=None, validation="warn"
            )
        payload = mocked_request.call_args.kwargs["json"]
        self.assertNotIn("source", payload)

    def test_search_empty_sort_skips_sort(self):
        with patch.object(
            self.tracks, "_request", return_value={"data": {"tracks": [], "total": 0}}
        ) as mocked_request:
            self.tracks.search({"title": "a"}, sort=[], validation="warn")
        payload = mocked_request.call_args.kwargs["json"]
        self.assertNotIn("sort", payload)

    def test_search_sort_invalid_fields_warn(self):
        with (
            patch(
                "lexicon.resources.tracks._normalize_sorts",
                return_value=([], ["bad"], None),
            ),
            patch.object(
                self.tracks,
                "_request",
                return_value={"data": {"tracks": [], "total": 0}},
            ),
        ):
            self.tracks.search(
                {"title": "a"}, sort=[("title", "asc")], validation="warn"
            )

    def test_search_sort_value_errors_warn(self):
        with (
            patch(
                "lexicon.resources.tracks._normalize_sorts",
                return_value=([], None, ["oops"]),
            ),
            patch.object(
                self.tracks,
                "_request",
                return_value={"data": {"tracks": [], "total": 0}},
            ),
        ):
            self.tracks.search(
                {"title": "a"}, sort=[("title", "asc")], validation="warn"
            )

    def test_search_fields_invalid_names_warn(self):
        with (
            patch(
                "lexicon.resources.tracks._normalize_fields",
                return_value=(["id"], None, ["bad"]),
            ),
            patch.object(
                self.tracks,
                "_request",
                return_value={"data": {"tracks": [], "total": 0}},
            ) as mocked_request,
        ):
            self.tracks.search(
                {"title": "a"},
                sort=[("title", "asc")],
                fields=["id"],
                validation="warn",
            )
        payload = mocked_request.call_args.kwargs["json"]
        self.assertEqual(payload.get("fields"), ["id"])

    def test_search_sort_exception_warn(self):
        with (
            patch(
                "lexicon.resources.tracks._normalize_sorts",
                side_effect=ValueError("bad"),
            ),
            patch.object(
                self.tracks,
                "_request",
                return_value={"data": {"tracks": [], "total": 0}},
            ) as mocked_request,
        ):
            self.tracks.search(
                {"title": "a"}, sort=[("title", "asc")], validation="warn"
            )
        payload = mocked_request.call_args.kwargs["json"]
        self.assertNotIn("sort", payload)

    def test_search_fields_invalid_string_warn(self):
        with (
            patch(
                "lexicon.resources.tracks._normalize_fields",
                return_value=(["id"], "bad", None),
            ),
            patch.object(
                self.tracks,
                "_request",
                return_value={"data": {"tracks": [], "total": 0}},
            ) as mocked_request,
        ):
            self.tracks.search(
                {"title": "a"},
                sort=[("title", "asc")],
                fields=["id"],
                validation="warn",
            )
        payload = mocked_request.call_args.kwargs["json"]
        self.assertEqual(payload.get("fields"), ["id"])

    def test_search_response_not_dict(self):
        with patch.object(self.tracks, "_request", return_value=[]):
            self.assertIsNone(
                self.tracks.search({"title": "a"}, sort=[("title", "asc")])
            )

    def test_search_response_total_warns(self):
        # Lexicon v1.11 answers the first page and rejects "offset" on the next one.
        response = {"data": {"tracks": [{"id": 1}], "total": 10}}
        with (
            patch.object(self.tracks, "_request", side_effect=[response, None]),
            self.assertLogs("lexicon.tests", level="WARNING") as logs,
        ):
            result = self.tracks.search({"title": "a"}, sort=[("title", "asc")])
        self.assertEqual(result, [{"id": 1}])
        self.assertTrue(any("older than v1.12" in line for line in logs.output))

    def test_search_response_missing_tracks(self):
        with patch.object(self.tracks, "_request", return_value={"data": {}}):
            self.assertIsNone(
                self.tracks.search({"title": "a"}, sort=[("title", "asc")])
            )

    def test_search_validation_off_passes_raw_filter(self):
        with patch.object(
            self.tracks, "_request", return_value={"data": {"tracks": [], "total": 0}}
        ) as mocked_request:
            raw_filter: Mapping[FilterField, object] = {"title": "a"}
            raw_sort = [{"field": "title"}]
            self.tracks.search(raw_filter, sort=raw_sort, validation="off")
        payload = mocked_request.call_args.kwargs["json"]
        self.assertEqual(payload.get("filter"), raw_filter)
        self.assertEqual(payload.get("sort"), raw_sort)

    def test_update_invalid_edits_strict_raises(self):
        with patch.object(self.tracks, "_patch") as mocked_patch:
            with self.assertRaises(ValueError):
                self.tracks.update(1, {"bad": 1}, validation="strict")  # type: ignore[arg-type]
        mocked_patch.assert_not_called()

    def test_update_invalid_track_id_strict(self):
        with self.assertRaises(ValueError):
            self.tracks.update(0, {"title": "x"}, validation="strict")

    def test_update_invalid_edits_payload_strict(self):
        with self.assertRaises(ValueError):
            self.tracks.update(1, [], validation="strict")  # type: ignore[arg-type]

    def test_update_normalize_edits_raises_strict(self):
        with patch(
            "lexicon.resources.tracks._normalize_edits", side_effect=ValueError("bad")
        ):
            with self.assertRaises(ValueError):
                self.tracks.update(1, {"title": "x"}, validation="strict")

    def test_update_value_errors_strict(self):
        with patch(
            "lexicon.resources.tracks._normalize_edits",
            return_value=({"title": "x"}, None, ["oops"]),
        ):
            with self.assertRaises(ValueError):
                self.tracks.update(1, {"title": "x"}, validation="strict")

    def test_update_no_valid_edits_strict(self):
        with patch(
            "lexicon.resources.tracks._normalize_edits", return_value=({}, None, None)
        ):
            with self.assertRaises(ValueError):
                self.tracks.update(1, {"title": "x"}, validation="strict")

    def test_update_invalid_track_id_warn(self):
        with patch.object(self.tracks, "_patch") as mocked_patch:
            result = self.tracks.update(0, {"title": "x"}, validation="warn")
        self.assertFalse(result)
        mocked_patch.assert_not_called()

    def test_update_invalid_edits_payload_warn(self):
        with patch.object(self.tracks, "_patch") as mocked_patch:
            result = self.tracks.update(1, [], validation="warn")  # type: ignore[arg-type]
        self.assertFalse(result)
        mocked_patch.assert_not_called()

    def test_update_invalid_edits_warn_returns_false(self):
        with patch.object(self.tracks, "_patch") as mocked_patch:
            result = self.tracks.update(1, {"bad": 1}, validation="warn")  # type: ignore[arg-type]
        self.assertFalse(result)
        mocked_patch.assert_not_called()

    def test_update_validation_off(self):
        patch_response = {"data": {"id": 1}}
        get_response = {"id": 1, "title": "x"}
        with (
            patch.object(
                self.tracks, "_patch", return_value=patch_response
            ) as mocked_patch,
            patch.object(self.tracks, "get", return_value=get_response),
        ):
            result = self.tracks.update(1, {"title": "x"}, validation="off")
        self.assertEqual(result, {"id": 1, "title": "x"})
        mocked_patch.assert_called()

    def test_update_normalize_edits_raises_warn(self):
        with (
            patch(
                "lexicon.resources.tracks._normalize_edits",
                side_effect=ValueError("bad"),
            ),
            patch.object(self.tracks, "_patch") as mocked_patch,
        ):
            result = self.tracks.update(1, {"title": "x"}, validation="warn")
        self.assertFalse(result)
        mocked_patch.assert_not_called()

    def test_update_value_errors_warn(self):
        patch_response = {"data": {"id": 1}}
        get_response = {"id": 1, "title": "x"}
        with (
            patch(
                "lexicon.resources.tracks._normalize_edits",
                return_value=({"title": "x"}, None, ["oops"]),
            ),
            patch.object(
                self.tracks, "_patch", return_value=patch_response
            ) as mocked_patch,
            patch.object(self.tracks, "get", return_value=get_response),
        ):
            result = self.tracks.update(1, {"title": "x"}, validation="warn")
        self.assertEqual(result, {"id": 1, "title": "x"})
        mocked_patch.assert_called()

    def test_update_response_not_dict(self):
        with patch.object(self.tracks, "_patch", return_value=[]):
            result = self.tracks.update(1, {"title": "x"}, validation="off")
        self.assertIsNone(result)

    def test_update_response_missing_track(self):
        with patch.object(self.tracks, "_patch", return_value={"data": {}}):
            result = self.tracks.update(1, {"title": "x"}, validation="off")
        self.assertIsNone(result)

    def test_update_returns_track_from_response(self):
        # Lexicon v1.12 answers PATCH /track with the stored track, so no re-fetch.
        patch_response = {"data": {"track": {"id": 7, "title": "x"}}}
        with (
            patch.object(self.tracks, "_patch", return_value=patch_response),
            patch.object(self.tracks, "get") as mocked_get,
        ):
            result = self.tracks.update(7, {"title": "x"})
        self.assertEqual(result, {"id": 7, "title": "x"})
        mocked_get.assert_not_called()

    def test_update_refetches_input_id_when_response_has_no_id(self):
        # A data dict without "id" or "track" used to send GET /track?id=None.
        with (
            patch.object(self.tracks, "_patch", return_value={"data": {}}),
            patch.object(self.tracks, "get", return_value={"id": 7}) as mocked_get,
        ):
            result = self.tracks.update(7, {"title": "x"})
        self.assertEqual(result, {"id": 7})
        self.assertEqual(mocked_get.call_args.args[0], 7)

    def test_update_refetches_echoed_id(self):
        # Lexicon v1.11 answers {"id": ..., "edits": {...}}.
        with (
            patch.object(
                self.tracks, "_patch", return_value={"id": 7, "edits": {"title": "x"}}
            ),
            patch.object(self.tracks, "get", return_value={"id": 7}) as mocked_get,
        ):
            self.tracks.update(7, {"title": "x"})
        self.assertEqual(mocked_get.call_args.args[0], 7)

    def test_update_sends_active_loop_as_json_boolean(self):
        cues = [
            {"position": 0, "startTime": 1.0, "type": "1", "activeLoop": False},
            {"position": 1, "startTime": 2.0, "type": "5", "activeLoop": 1},
            {"position": 2, "startTime": 3.0, "type": "5", "activeLoop": "true"},
            {"position": 3, "startTime": 4.0, "type": "1"},
        ]
        with patch.object(
            self.tracks, "_patch", return_value={"data": {"track": {"id": 7}}}
        ) as mocked_patch:
            self.tracks.update(7, {"cuepoints": cues}, validation="strict")
        sent = mocked_patch.call_args.kwargs["json"]["edits"]["cuepoints"]
        self.assertEqual(
            [cue.get("activeLoop", "absent") for cue in sent],
            [False, True, True, "absent"],
        )
        for cue in sent[:3]:
            self.assertIsInstance(cue["activeLoop"], bool)

    def test_update_no_valid_edits_warn(self):
        with patch(
            "lexicon.resources.tracks._normalize_edits", return_value=({}, None, None)
        ):
            result = self.tracks.update(1, {"title": "x"}, validation="warn")
        self.assertFalse(result)

    def test_update_tempogrid_preserves_cuepoint_beats(self):
        # Old grid: 60 BPM throughout. Cuepoint at 4s is at beat 4.
        # New grid: 120 BPM throughout. Beat 4 → 2s.
        old = {
            "tempomarkers": [{"startTime": 0.0, "bpm": 60.0}],
            "cuepoints": [
                {
                    "position": 0,
                    "startTime": 4.0,
                    "type": "manual",
                    "name": "Drop",
                }
            ],
        }
        captured_edits: dict[str, object] = {}

        def fake_update(track_id, edits, **kwargs):
            captured_edits.update(edits)
            return {"id": track_id}

        with (
            patch.object(self.tracks, "get", return_value=old),
            patch.object(self.tracks, "update", side_effect=fake_update),
        ):
            result = self.tracks.update_tempogrid(1, [{"startTime": 0.0, "bpm": 120.0}])
        self.assertEqual(result, {"id": 1})
        self.assertIn("cuepoints", captured_edits)
        cps = captured_edits["cuepoints"]
        self.assertAlmostEqual(cps[0]["startTime"], 2.0)

    def test_update_tempogrid_preserves_endTime_beats(self):
        # Loop cuepoint from 4s (beat 4) to 8s (beat 8) under 60 BPM.
        # Under 120 BPM new grid: beats 4..8 → seconds 2..4.
        old = {
            "tempomarkers": [{"startTime": 0.0, "bpm": 60.0}],
            "cuepoints": [
                {
                    "position": 0,
                    "startTime": 4.0,
                    "endTime": 8.0,
                    "activeLoop": True,
                    "type": "manual",
                }
            ],
        }
        captured_edits: dict[str, object] = {}

        def fake_update(track_id, edits, **kwargs):
            captured_edits.update(edits)
            return {"id": track_id}

        with (
            patch.object(self.tracks, "get", return_value=old),
            patch.object(self.tracks, "update", side_effect=fake_update),
        ):
            self.tracks.update_tempogrid(1, [{"startTime": 0.0, "bpm": 120.0}])
        cps = captured_edits["cuepoints"]
        self.assertAlmostEqual(cps[0]["startTime"], 2.0)
        self.assertAlmostEqual(cps[0]["endTime"], 4.0)

    def test_update_tempogrid_no_cuepoints(self):
        old = {
            "tempomarkers": [{"startTime": 0.0, "bpm": 60.0}],
            "cuepoints": [],
        }
        captured_edits: dict[str, object] = {}

        def fake_update(track_id, edits, **kwargs):
            captured_edits.update(edits)
            return {"id": track_id}

        with (
            patch.object(self.tracks, "get", return_value=old),
            patch.object(self.tracks, "update", side_effect=fake_update),
        ):
            self.tracks.update_tempogrid(1, [{"startTime": 0.0, "bpm": 120.0}])
        self.assertNotIn("cuepoints", captured_edits)
        self.assertEqual(
            captured_edits["tempomarkers"], [{"startTime": 0.0, "bpm": 120.0}]
        )

    def test_update_tempogrid_returns_none_when_get_fails(self):
        with patch.object(self.tracks, "get", return_value=None):
            result = self.tracks.update_tempogrid(1, [{"startTime": 0.0, "bpm": 120.0}])
        self.assertIsNone(result)

    def test_add_invalid_locations_strict_raises(self):
        with patch.object(self.tracks, "_post") as mocked_post:
            with self.assertRaises(ValueError):
                self.tracks.add("file.mp3", validation="strict")
        mocked_post.assert_not_called()

    def test_add_invalid_locations_warn(self):
        with patch.object(self.tracks, "_post") as mocked_post:
            result = self.tracks.add("file.mp3", validation="warn")
        self.assertIsNone(result)
        mocked_post.assert_not_called()

    def test_add_invalid_locations_off_passes_through(self):
        response = {"data": {"tracks": []}}
        with patch.object(self.tracks, "_post", return_value=response) as mocked_post:
            result = self.tracks.add("ab", validation="off")  # type: ignore[arg-type]
        self.assertEqual(result, [])
        payload = mocked_post.call_args.kwargs.get("json")
        self.assertEqual(payload.get("locations"), ["a", "b"])

    def test_add_invalid_location_list_warn(self):
        with patch.object(self.tracks, "_post") as mocked_post:
            result = self.tracks.add(["", 123], validation="warn")  # type: ignore[list-item]
        self.assertIsNone(result)
        mocked_post.assert_not_called()

    def test_add_invalid_location_list_strict(self):
        with patch.object(self.tracks, "_post") as mocked_post:
            with self.assertRaises(ValueError):
                self.tracks.add(["", 123], validation="strict")  # type: ignore[list-item]
        mocked_post.assert_not_called()

    def test_add_response_not_dict(self):
        with patch.object(self.tracks, "_post", return_value=[]):
            result = self.tracks.add(["/tmp/a.mp3"], validation="warn")
        self.assertIsNone(result)

    def test_add_response_tracks_list(self):
        response = {"data": {"tracks": [{"id": 1}, {"id": 2}]}}
        with patch.object(self.tracks, "_post", return_value=response):
            result = self.tracks.add(["/tmp/a.mp3"], validation="warn")
        self.assertEqual(result, [{"id": 1}, {"id": 2}])

    def test_add_response_tracks_dict(self):
        response = {"data": {"tracks": {"id": 1}}}
        with patch.object(self.tracks, "_post", return_value=response):
            result = self.tracks.add(["/tmp/a.mp3"], validation="warn")
        self.assertEqual(result, [{"id": 1}])

    def test_add_response_missing_tracks(self):
        response = {"data": {}}
        with patch.object(self.tracks, "_post", return_value=response):
            result = self.tracks.add(["/tmp/a.mp3"], validation="warn")
        self.assertIsNone(result)

    def test_add_tags_appends(self):
        track = {"id": 1, "tags": [10, 20]}
        updated = {"id": 1, "tags": [10, 20, 30]}
        with (
            patch.object(self.tracks, "get", return_value=track),
            patch.object(self.tracks, "update", return_value=updated) as mocked_update,
        ):
            result = self.tracks.add_tags(1, 30)
        self.assertEqual(result, updated)
        edits = mocked_update.call_args.kwargs.get("edits") or mocked_update.call_args[
            1
        ].get("edits")
        self.assertEqual(edits["tags"], [10, 20, 30])

    def test_add_tags_deduplicates(self):
        track = {"id": 1, "tags": [10, 20]}
        updated = {"id": 1, "tags": [10, 20]}
        with (
            patch.object(self.tracks, "get", return_value=track),
            patch.object(self.tracks, "update", return_value=updated) as mocked_update,
        ):
            self.tracks.add_tags(1, [20, 10])
        edits = mocked_update.call_args.kwargs.get("edits") or mocked_update.call_args[
            1
        ].get("edits")
        self.assertEqual(edits["tags"], [10, 20])

    def test_add_tags_to_untagged_track(self):
        track = {"id": 1}
        updated = {"id": 1, "tags": [10]}
        with (
            patch.object(self.tracks, "get", return_value=track),
            patch.object(self.tracks, "update", return_value=updated) as mocked_update,
        ):
            self.tracks.add_tags(1, 10)
        edits = mocked_update.call_args.kwargs.get("edits") or mocked_update.call_args[
            1
        ].get("edits")
        self.assertEqual(edits["tags"], [10])

    def test_add_tags_get_fails(self):
        with patch.object(self.tracks, "get", return_value=None):
            result = self.tracks.add_tags(1, 10)
        self.assertIsNone(result)

    def test_add_tags_multiple(self):
        track = {"id": 1, "tags": [10]}
        updated = {"id": 1, "tags": [10, 20, 30]}
        with (
            patch.object(self.tracks, "get", return_value=track),
            patch.object(self.tracks, "update", return_value=updated) as mocked_update,
        ):
            self.tracks.add_tags(1, [20, 30])
        edits = mocked_update.call_args.kwargs.get("edits") or mocked_update.call_args[
            1
        ].get("edits")
        self.assertEqual(edits["tags"], [10, 20, 30])

    def test_remove_tags_single(self):
        track = {"id": 1, "tags": [10, 20, 30]}
        updated = {"id": 1, "tags": [10, 30]}
        with (
            patch.object(self.tracks, "get", return_value=track),
            patch.object(self.tracks, "update", return_value=updated) as mocked_update,
        ):
            self.tracks.remove_tags(1, 20)
        edits = mocked_update.call_args.kwargs.get("edits") or mocked_update.call_args[
            1
        ].get("edits")
        self.assertEqual(edits["tags"], [10, 30])

    def test_remove_tags_multiple(self):
        track = {"id": 1, "tags": [10, 20, 30]}
        updated = {"id": 1, "tags": [10]}
        with (
            patch.object(self.tracks, "get", return_value=track),
            patch.object(self.tracks, "update", return_value=updated) as mocked_update,
        ):
            self.tracks.remove_tags(1, [20, 30])
        edits = mocked_update.call_args.kwargs.get("edits") or mocked_update.call_args[
            1
        ].get("edits")
        self.assertEqual(edits["tags"], [10])

    def test_remove_tags_get_fails(self):
        with patch.object(self.tracks, "get", return_value=None):
            result = self.tracks.remove_tags(1, 10)
        self.assertIsNone(result)

    def test_remove_tags_all(self):
        track = {"id": 1, "tags": [10]}
        updated = {"id": 1, "tags": []}
        with (
            patch.object(self.tracks, "get", return_value=track),
            patch.object(self.tracks, "update", return_value=updated) as mocked_update,
        ):
            self.tracks.remove_tags(1, 10)
        edits = mocked_update.call_args.kwargs.get("edits") or mocked_update.call_args[
            1
        ].get("edits")
        self.assertEqual(edits["tags"], [])

    def test_delete_invalid_track_ids_strict_raises(self):
        with patch.object(self.tracks, "_delete") as mocked_delete:
            with self.assertRaises(ValueError):
                self.tracks.delete("nope", validation="strict")  # type: ignore[arg-type]
        mocked_delete.assert_not_called()

    def test_delete_invalid_track_ids_warn_returns_false(self):
        with patch.object(self.tracks, "_delete") as mocked_delete:
            result = self.tracks.delete("nope", validation="warn")  # type: ignore[arg-type]
        self.assertFalse(result)
        mocked_delete.assert_not_called()

    def test_delete_all_invalid_ids_warn(self):
        with patch.object(self.tracks, "_delete") as mocked_delete:
            result = self.tracks.delete([0, -1], validation="warn")
        self.assertFalse(result)
        mocked_delete.assert_not_called()

    def test_delete_int_ids(self):
        with patch.object(self.tracks, "_delete", return_value={}) as mocked_delete:
            result = self.tracks.delete(1, validation="warn")
        self.assertTrue(result)
        mocked_delete.assert_called()

    def test_delete_sequence_ids(self):
        with patch.object(self.tracks, "_delete", return_value={}) as mocked_delete:
            result = self.tracks.delete([1, 2], validation="warn")
        self.assertTrue(result)
        mocked_delete.assert_called()

    def test_delete_invalid_ids_off(self):
        with patch.object(self.tracks, "_delete", return_value={}) as mocked_delete:
            result = self.tracks.delete("nope", validation="off")  # type: ignore[arg-type]
        self.assertTrue(result)
        mocked_delete.assert_called()

    def test_delete_all_invalid_ids_strict(self):
        with self.assertRaises(ValueError):
            self.tracks.delete([0, -1], validation="strict")

    def test_analyze_invalid_track_ids_strict_raises(self):
        with patch.object(self.tracks, "_post") as mocked_post:
            with self.assertRaises(ValueError):
                self.tracks.analyze("nope", validation="strict")  # type: ignore[arg-type]
        mocked_post.assert_not_called()

    def test_analyze_invalid_track_ids_warn_returns_false(self):
        with patch.object(self.tracks, "_post") as mocked_post:
            result = self.tracks.analyze("nope", validation="warn")  # type: ignore[arg-type]
        self.assertFalse(result)
        mocked_post.assert_not_called()

    def test_analyze_all_invalid_ids_warn(self):
        with patch.object(self.tracks, "_post") as mocked_post:
            result = self.tracks.analyze([0, -1], validation="warn")
        self.assertFalse(result)
        mocked_post.assert_not_called()

    def test_analyze_all_invalid_ids_strict(self):
        with self.assertRaises(ValueError):
            self.tracks.analyze([0, -1], validation="strict")

    def test_analyze_sends_action_and_ids(self):
        with patch.object(self.tracks, "_post", return_value={}) as mocked_post:
            result = self.tracks.analyze([1, 2])
        self.assertTrue(result)
        args, kwargs = mocked_post.call_args
        self.assertEqual(args[0], "/control")
        self.assertEqual(kwargs["json"]["action"], "AudioAnalyzer_Analyze")
        self.assertEqual(kwargs["json"]["action"], ANALYZE_ACTION)
        self.assertEqual(kwargs["json"]["parameters"]["trackIds"], [1, 2])

    def test_analyze_single_int_id(self):
        with patch.object(self.tracks, "_post", return_value={}) as mocked_post:
            result = self.tracks.analyze(1)
        self.assertTrue(result)
        parameters = mocked_post.call_args.kwargs["json"]["parameters"]
        self.assertEqual(parameters["trackIds"], [1])

    def test_analyze_response_none_returns_false(self):
        with patch.object(self.tracks, "_post", return_value=None):
            result = self.tracks.analyze([1])
        self.assertFalse(result)

    def test_analyze_omits_unset_options(self):
        with patch.object(self.tracks, "_post", return_value={}) as mocked_post:
            self.tracks.analyze([1])
        parameters = mocked_post.call_args.kwargs["json"]["parameters"]
        self.assertEqual(list(parameters.keys()), ["trackIds"])

    def test_analyze_sends_given_options(self):
        with patch.object(self.tracks, "_post", return_value={}) as mocked_post:
            self.tracks.analyze(
                [1],
                analyze_key=True,
                analyze_beatgrid=False,
                analyze_waveform=True,
                analyze_energy=False,
                do_not_overwrite=True,
            )
        parameters = mocked_post.call_args.kwargs["json"]["parameters"]
        self.assertEqual(parameters["analyzeKey"], True)
        self.assertEqual(parameters["analyzeBeatgrid"], False)
        self.assertEqual(parameters["analyzeWaveform"], True)
        self.assertEqual(parameters["analyzeEnergy"], False)
        self.assertEqual(parameters["doNotOverwrite"], True)

    def test_analyze_invalid_bool_strict_raises(self):
        with patch.object(self.tracks, "_post") as mocked_post:
            with self.assertRaises(ValueError):
                self.tracks.analyze([1], analyze_key=1, validation="strict")  # type: ignore[arg-type]
        mocked_post.assert_not_called()

    def test_analyze_invalid_bool_warn_omits_key(self):
        with patch.object(self.tracks, "_post", return_value={}) as mocked_post:
            result = self.tracks.analyze(
                [1],
                analyze_key="yes",  # type: ignore[arg-type]
                analyze_energy=True,
                validation="warn",
            )
        self.assertTrue(result)
        parameters = mocked_post.call_args.kwargs["json"]["parameters"]
        self.assertNotIn("analyzeKey", parameters)
        self.assertEqual(parameters["analyzeEnergy"], True)

    def test_analyze_tempo_range_tuple(self):
        with patch.object(self.tracks, "_post", return_value={}) as mocked_post:
            self.tracks.analyze([1], tempo_range=(98, 195))
        parameters = mocked_post.call_args.kwargs["json"]["parameters"]
        self.assertEqual(parameters["tempoRange"], "98_195")

    def test_analyze_tempo_range_string(self):
        with patch.object(self.tracks, "_post", return_value={}) as mocked_post:
            self.tracks.analyze([1], tempo_range="98_195")
        parameters = mocked_post.call_args.kwargs["json"]["parameters"]
        self.assertEqual(parameters["tempoRange"], "98_195")

    def test_analyze_tempo_range_non_preset_strict_raises(self):
        with patch.object(self.tracks, "_post") as mocked_post:
            with self.assertRaises(ValueError):
                self.tracks.analyze([1], tempo_range="100_200", validation="strict")  # type: ignore[arg-type]
        mocked_post.assert_not_called()

    def test_analyze_tempo_range_non_preset_warn_omits_key(self):
        with patch.object(self.tracks, "_post", return_value={}) as mocked_post:
            result = self.tracks.analyze([1], tempo_range="100_200", validation="warn")  # type: ignore[arg-type]
        self.assertTrue(result)
        parameters = mocked_post.call_args.kwargs["json"]["parameters"]
        self.assertNotIn("tempoRange", parameters)
        self.assertEqual(parameters["trackIds"], [1])

    def test_analyze_tempo_range_non_preset_off_passes_through(self):
        with patch.object(self.tracks, "_post", return_value={}) as mocked_post:
            result = self.tracks.analyze([1], tempo_range="100_200", validation="off")  # type: ignore[arg-type]
        self.assertTrue(result)
        parameters = mocked_post.call_args.kwargs["json"]["parameters"]
        self.assertEqual(parameters["tempoRange"], "100_200")

    def test_analyze_validation_off_passes_raw_values(self):
        with patch.object(self.tracks, "_post", return_value={}) as mocked_post:
            result = self.tracks.analyze(
                "nope",  # type: ignore[arg-type]
                analyze_key=1,  # type: ignore[arg-type]
                tempo_range=(195, 98),
                validation="off",
            )
        self.assertTrue(result)
        parameters = mocked_post.call_args.kwargs["json"]["parameters"]
        self.assertEqual(parameters["trackIds"], "nope")
        self.assertEqual(parameters["analyzeKey"], 1)
        self.assertEqual(parameters["tempoRange"], (195, 98))

    def test_analyze_validation_off_omits_none_options(self):
        with patch.object(self.tracks, "_post", return_value={}) as mocked_post:
            self.tracks.analyze([1], validation="off")
        parameters = mocked_post.call_args.kwargs["json"]["parameters"]
        self.assertEqual(list(parameters.keys()), ["trackIds"])

    def test_paged_tracks_limit_zero(self):
        with patch.object(self.tracks, "_request") as mocked_request:
            result = self.tracks._paged_tracks_json(
                "/tracks", {}, limit=0, offset=0, timeout=None
            )
        self.assertEqual(result, [])
        mocked_request.assert_not_called()

    def test_paged_tracks_response_not_dict(self):
        with patch.object(self.tracks, "_request", return_value=[]):
            result = self.tracks._paged_tracks_json(
                "/tracks", {}, limit=10, offset=0, timeout=None
            )
        self.assertIsNone(result)

    def test_paged_tracks_missing_tracks_list(self):
        response = {"data": {"tracks": "nope"}}
        with patch.object(self.tracks, "_request", return_value=response):
            result = self.tracks._paged_tracks_json(
                "/tracks", {}, limit=10, offset=0, timeout=None
            )
        self.assertIsNone(result)

    def test_paged_tracks_remaining_breaks(self):
        response = {"data": {"tracks": [{"id": 1}], "total": 1, "limit": 1000}}
        with patch.object(self.tracks, "_request", return_value=response):
            result = self.tracks._paged_tracks_json(
                "/tracks", {}, limit=1, offset=0, timeout=None
            )
        self.assertEqual(result, [{"id": 1}])

    def test_paged_tracks_remaining_continues(self):
        responses = [
            {"data": {"tracks": [{"id": 1}, {"id": 2}], "total": 3, "limit": 2}},
            {"data": {"tracks": [{"id": 3}], "total": 3, "limit": 2}},
        ]
        with patch.object(self.tracks, "_request", side_effect=responses):
            result = self.tracks._paged_tracks_json(
                "/tracks", {}, limit=3, offset=0, timeout=None
            )
        self.assertEqual(result, [{"id": 1}, {"id": 2}, {"id": 3}])

    def test_paged_tracks_total_limit_paging(self):
        responses = [
            {"data": {"tracks": [{"id": 1}, {"id": 2}], "total": 3, "limit": 2}},
            {"data": {"tracks": [{"id": 3}], "total": 3, "limit": 2}},
        ]
        with patch.object(self.tracks, "_request", side_effect=responses):
            result = self.tracks._paged_tracks_json(
                "/tracks", {}, limit=None, offset=0, timeout=None
            )
        self.assertEqual(result, [{"id": 1}, {"id": 2}, {"id": 3}])

    def test_paged_tracks_short_page_breaks(self):
        response = {"data": {"tracks": [{"id": 1}], "total": 10, "limit": 1000}}
        with patch.object(self.tracks, "_request", return_value=response):
            result = self.tracks._paged_tracks_json(
                "/tracks", {}, limit=None, offset=0, timeout=None
            )
        self.assertEqual(result, [{"id": 1}])

    def test_paged_tracks_short_page_no_total(self):
        response = {"data": {"tracks": [{"id": 1}]}}
        with patch.object(self.tracks, "_request", return_value=response):
            result = self.tracks._paged_tracks_json(
                "/tracks", {}, limit=None, offset=0, timeout=None
            )
        self.assertEqual(result, [{"id": 1}])

    def test_paged_tracks_full_page_no_total(self):
        full_page = [{"id": i} for i in range(1000)]
        responses = [
            {"data": {"tracks": full_page}},
            [],
        ]
        with patch.object(self.tracks, "_request", side_effect=responses):
            result = self.tracks._paged_tracks_json(
                "/tracks", {}, limit=None, offset=0, timeout=None
            )
        self.assertIsNone(result)


class TracksTypesValidationTests(unittest.TestCase):
    def test_normalize_fields_all(self):
        fields, input_error, invalid_fields = _normalize_fields("all")
        self.assertIsNone(fields)
        self.assertIsNone(input_error)
        self.assertIsNone(invalid_fields)

    def test_normalize_fields_invalid_string(self):
        fields, input_error, invalid_fields = _normalize_fields("nope")  # type: ignore[arg-type]
        self.assertIsNotNone(fields)
        self.assertIsNotNone(input_error)
        self.assertIsNone(invalid_fields)

    def test_normalize_fields_invalid_names(self):
        fields, input_error, invalid_fields = _normalize_fields(["id", "nope"])  # type: ignore[arg-type]
        self.assertIn("nope", invalid_fields or [])
        self.assertIsNone(input_error)
        self.assertIn("id", fields or [])

    def test_normalize_fields_none_uses_defaults(self):
        fields, input_error, invalid_fields = _normalize_fields(None)
        self.assertIsNone(input_error)
        self.assertIsNone(invalid_fields)
        self.assertTrue(fields)

    def test_normalize_fields_extra_fields(self):
        fields, input_error, invalid_fields = _normalize_fields(
            ["id"], extra_fields=["title"]
        )
        self.assertIsNone(input_error)
        self.assertIsNone(invalid_fields)
        self.assertIn("id", fields or [])
        self.assertIn("title", fields or [])

    def test_normalize_filters_invalid_type(self):
        with self.assertRaises(ValueError):
            _normalize_filters(["title"])  # type: ignore[arg-type]

    def test_normalize_filters_invalid_field(self):
        payload, invalid_fields, value_errors = _normalize_filters({"bad": "x"})  # type: ignore[arg-type]
        self.assertEqual(payload, {})
        self.assertIn("bad", invalid_fields or [])
        self.assertIsNone(value_errors)

    def test_normalize_filters_value_error(self):
        payload, invalid_fields, value_errors = _normalize_filters({"bpm": "abc"})
        self.assertEqual(payload, {})
        self.assertIsNone(invalid_fields)
        self.assertTrue(any(err.startswith("bpm:") for err in value_errors or []))

    def test_normalize_filters_date_operators(self):
        payload, invalid_fields, value_errors = _normalize_filters(
            {"dateAdded": ">2024-01-01", "lastPlayed": "<2024-02-01"}
        )
        self.assertEqual(
            payload, {"dateAdded": ">2024-01-01", "lastPlayed": "<2024-02-01"}
        )
        self.assertIsNone(invalid_fields)
        self.assertIsNone(value_errors)

    def test_normalize_filters_refuses_date_operators_with_equals(self):
        # Lexicon accepts "<=" and still leaves that day out.
        for value in (">=2024-01-01", "<=2024-01-01"):
            payload, _, value_errors = _normalize_filters({"dateAdded": value})
            self.assertEqual(payload, {})
            self.assertTrue(
                any(err.startswith("dateAdded:") for err in value_errors or [])
            )

    def test_normalize_filters_size_bytes(self):
        payload, invalid_fields, value_errors = _normalize_filters(
            {"sizeBytes": ">100"}
        )
        self.assertEqual(payload, {"sizeBytes": ">100"})
        self.assertIsNone(invalid_fields)
        self.assertIsNone(value_errors)

    def test_normalize_filters_rejects_import_source(self):
        # Lexicon 1.11.15 ignores this filter and returns every track.
        payload, invalid_fields, _ = _normalize_filters({"importSource": "1"})  # type: ignore[arg-type]
        self.assertEqual(payload, {})
        self.assertIn("importSource", invalid_fields or [])

    def test_normalize_filters_tags_none_finds_untagged(self):
        payload, invalid_fields, value_errors = _normalize_filters({"tags": None})
        self.assertEqual(payload, {"tags": "none"})
        self.assertIsNone(invalid_fields)
        self.assertIsNone(value_errors)

    def test_normalize_filters_tags_error(self):
        payload, _, value_errors = _normalize_filters({"tags": 5})
        self.assertEqual(payload, {})
        self.assertTrue(any(err.startswith("tags:") for err in value_errors or []))

    def test_normalize_filters_success(self):
        filters: dict[FilterField, object] = {
            "title": "Daft",
            "bpm": "120",
            "dateAdded": "2024-01-01T00:00:00Z",
            "tags": "House",
        }
        payload, invalid_fields, value_errors = _normalize_filters(filters)
        self.assertEqual(payload["title"], "Daft")
        self.assertEqual(payload["bpm"], "120")
        self.assertEqual(payload["dateAdded"], "2024-01-01")
        self.assertEqual(payload["tags"], "House")
        self.assertIsNone(invalid_fields)
        self.assertIsNone(value_errors)

    def test_normalize_filters_tag_invalid(self):
        payload, invalid_fields, value_errors = _normalize_filters({"tags": "bad,,"})
        self.assertEqual(payload, {})
        self.assertIsNone(invalid_fields)
        self.assertTrue(value_errors)

    def test_normalize_edits_invalid_type(self):
        with self.assertRaises(ValueError):
            _normalize_edits(["title"])  # type: ignore[arg-type]

    @unittest.skip("Not needed for current missing-coverage targets")
    def test_normalize_edits_invalid_field(self):
        payload, invalid_fields, value_errors = _normalize_edits({"bad": "x"})  # type: ignore[arg-type]
        self.assertEqual(payload, {})
        self.assertIn("bad", invalid_fields or [])
        self.assertIsNone(value_errors)

    def test_normalize_edits_success(self):
        edits: dict[TrackEditField, object] = {
            "archived": "1",
            "title": "New",
            "rating": 5,
            "comment": "Updated",
            "tags": [1, 2, 2, 0],
        }
        payload, invalid_fields, value_errors = _normalize_edits(edits)
        self.assertEqual(payload["archived"], 1)
        self.assertEqual(payload["title"], "New")
        self.assertEqual(payload["rating"], 5)
        self.assertEqual(payload["comment"], "Updated")
        self.assertEqual(payload["tags"], [1, 2])
        self.assertIsNone(invalid_fields)
        self.assertIsNone(value_errors)

    def test_normalize_edits_cuepoints_partial_errors(self):
        edits: dict[TrackEditField, object] = {
            "cuepoints": [
                {
                    "position": 0,
                    "startTime": 0.5,
                    "type": "1",
                    "name": 123,
                    "endTime": "bad",
                }
            ]
        }
        payload, invalid_fields, value_errors = _normalize_edits(edits)
        self.assertIn("cuepoints", payload)
        self.assertIsNone(invalid_fields)
        self.assertTrue(any(err.startswith("cuepoints:") for err in value_errors or []))

    def test_normalize_edits_cuepoints_fatal(self):
        edits: dict[TrackEditField, object] = {"cuepoints": "bad"}  # type: ignore[assignment]
        payload, invalid_fields, value_errors = _normalize_edits(edits)
        self.assertIn("cuepoints", payload)
        self.assertIsNone(invalid_fields)
        self.assertTrue(any(err.startswith("cuepoints:") for err in value_errors or []))

    def test_normalize_edits_cuepoints_dropped(self):
        edits: dict[TrackEditField, object] = {"cuepoints": [{}]}
        payload, invalid_fields, value_errors = _normalize_edits(edits)
        self.assertIn("cuepoints", payload)
        self.assertIsNone(invalid_fields)
        self.assertTrue(any(err.startswith("cuepoints:") for err in value_errors or []))

    def test_normalize_edits_tempomarkers_duplicate(self):
        edits: dict[TrackEditField, object] = {
            "tempomarkers": [
                {"startTime": 0.5, "bpm": 120},
                {"startTime": 0.5, "bpm": 121},
            ]
        }
        payload, invalid_fields, value_errors = _normalize_edits(edits)
        self.assertIn("tempomarkers", payload)
        self.assertIsNone(invalid_fields)
        self.assertTrue(any("Duplicate startTime" in err for err in value_errors or []))

    def test_normalize_edits_tempomarkers_fatal(self):
        edits: dict[TrackEditField, object] = {"tempomarkers": "bad"}  # type: ignore[assignment]
        payload, invalid_fields, value_errors = _normalize_edits(edits)
        self.assertIn("tempomarkers", payload)
        self.assertIsNone(invalid_fields)
        self.assertTrue(
            any(err.startswith("tempomarkers:") for err in value_errors or [])
        )

    def test_normalize_edits_value_error(self):
        edits: dict[TrackEditField, object] = {"rating": -1}
        payload, invalid_fields, value_errors = _normalize_edits(edits)
        self.assertEqual(payload, {})
        self.assertIsNone(invalid_fields)
        self.assertTrue(any(err.startswith("rating:") for err in value_errors or []))

    def test_normalize_sorts_invalid_type(self):
        with self.assertRaises(ValueError):
            _normalize_sorts("title")  # type: ignore[arg-type]

    def test_normalize_sorts_non_sequence(self):
        with self.assertRaises(ValueError):
            _normalize_sorts(123)  # type: ignore[arg-type]

    def test_normalize_sorts_dict(self):
        sort_input: list[dict[str, str]] = [{"field": "title", "dir": "asc"}]
        payload, invalid_fields, value_errors = _normalize_sorts(sort_input)
        self.assertEqual(payload, [{"field": "title", "dir": "asc"}])
        self.assertIsNone(invalid_fields)
        self.assertIsNone(value_errors)

    def test_normalize_sorts_missing_field_key(self):
        payload, invalid_fields, value_errors = _normalize_sorts([{"dir": "asc"}])
        self.assertEqual(payload, [])
        self.assertIsNone(invalid_fields)
        self.assertTrue(value_errors)

    def test_normalize_sorts_non_tuple_item(self):
        payload, invalid_fields, value_errors = _normalize_sorts([123])  # type: ignore[list-item]
        self.assertEqual(payload, [])
        self.assertIsNone(invalid_fields)
        self.assertIsNone(value_errors)

    def test_normalize_sorts_invalid_field(self):
        payload, invalid_fields, value_errors = _normalize_sorts([("nope", "asc")])  # type: ignore[arg-type]
        self.assertEqual(payload, [])
        self.assertIn("nope", invalid_fields or [])
        self.assertIsNone(value_errors)

    def test_normalize_sorts_invalid_direction(self):
        payload, invalid_fields, value_errors = _normalize_sorts(
            [("title", "sideways")]
        )  # type: ignore[arg-type]
        self.assertEqual(payload, [{"field": "title", "dir": "asc"}])
        self.assertIsNone(invalid_fields)
        self.assertTrue(value_errors)

    def test_normalize_sorts_direction_none(self):
        payload, invalid_fields, value_errors = _normalize_sorts([("title", None)])
        self.assertEqual(payload, [{"field": "title", "dir": "asc"}])
        self.assertIsNone(invalid_fields)
        self.assertIsNone(value_errors)

    def test_normalize_bool_variants(self):
        self.assertEqual(_normalize_bool(True, context="edit"), 1)
        self.assertEqual(_normalize_bool(0.0, context="edit"), 0)
        self.assertEqual(_normalize_bool("yes", context="edit"), 1)
        self.assertEqual(_normalize_bool("no", context="edit"), 0)
        with self.assertRaises(ValueError):
            _normalize_bool("maybe", context="edit")
        with self.assertRaises(ValueError):
            _normalize_bool(2, context="edit")

    def test_normalize_text_variants(self):
        self.assertEqual(_normalize_text(None, context="filter"), "NONE")
        self.assertIsNone(_normalize_text(None, context="edit"))
        self.assertEqual(_normalize_text("hi", context="edit"), "hi")
        with self.assertRaises(ValueError):
            _normalize_text(1, context="edit")

    def test_normalize_number_variants(self):
        self.assertEqual(_normalize_number(None, context="filter"), "0")
        self.assertEqual(_normalize_number("none", context="filter"), "0")
        self.assertEqual(_normalize_number("1 - 2", context="filter"), "1-2")
        self.assertEqual(_normalize_number("1 ~ 2", context="filter"), "1~2")
        self.assertEqual(_normalize_number("<=2", context="filter"), "<=2")
        self.assertEqual(_normalize_number("+1.5", context="edit"), "+1.5")
        with self.assertRaises(ValueError):
            _normalize_number(-1, context="filter")
        with self.assertRaises(ValueError):
            _normalize_number("bad", context="filter")
        with self.assertRaises(ValueError):
            _normalize_number("bad", context="edit")
        with self.assertRaises(ValueError):
            _normalize_number("1", context="other")  # type: ignore[arg-type]
        with self.assertRaises(ValueError):
            _normalize_number({}, context="filter")  # type: ignore[arg-type]

    def test_normalize_date_variants(self):
        self.assertEqual(_normalize_date(None, context="filter"), "NONE")
        self.assertIsNone(_normalize_date("none", context="edit"))
        self.assertEqual(
            _normalize_date("2024-01-01T12:00:00Z", context="filter"), "2024-01-01"
        )
        self.assertEqual(_normalize_date("2024-01-01", context="edit"), "2024-01-01")
        self.assertEqual(
            _normalize_date(datetime(2024, 1, 2, 3, 4), context="edit"), "2024-01-02"
        )
        self.assertEqual(
            _normalize_date(date(2024, 1, 3), context="edit"), "2024-01-03"
        )
        with self.assertRaises(ValueError):
            _normalize_date("01-01-2024", context="filter")
        self.assertEqual(
            _normalize_date(">2024-01-01", context="filter"), ">2024-01-01"
        )
        self.assertEqual(
            _normalize_date("<2024-01-01", context="filter"), "<2024-01-01"
        )
        with self.assertRaises(ValueError):
            _normalize_date(">=2024-01-01", context="filter")
        with self.assertRaises(ValueError):
            _normalize_date("01-01-2024", context="edit")
        with self.assertRaises(ValueError):
            _normalize_date("2024-01-01", context="other")  # type: ignore[arg-type]
        with self.assertRaises(ValueError):
            _normalize_date(123, context="edit")  # type: ignore[arg-type]

    def test_normalize_tag_helpers(self):
        self.assertEqual(_normalize_tag_filter("tag1, !tag2"), "tag1, !tag2")
        self.assertEqual(_normalize_tag_filter(None), "none")
        with self.assertRaises(ValueError):
            _normalize_tag_filter(1)
        with self.assertRaises(ValueError):
            _normalize_tag_filter("bad,,")
        self.assertEqual(_normalize_tags([1, 2, 0, -1]), [1, 2])
        self.assertEqual(_normalize_tags([]), [])
        with self.assertRaises(ValueError):
            _normalize_tags("nope")  # type: ignore[arg-type]

    def test_normalize_cuepoint_type(self):
        self.assertEqual(_normalize_cuepoint_type(1), "1")
        self.assertEqual(_normalize_cuepoint_type("loop"), "5")
        self.assertEqual(_normalize_cuepoint_type("2"), "2")
        with self.assertRaises(ValueError):
            _normalize_cuepoint_type(9)  # type: ignore[arg-type]

    def test_normalize_cuepoints_paths(self):
        payload, errors = _normalize_cuepoints("nope")
        self.assertEqual(payload, [])
        self.assertTrue(errors.fatal)

        payload, errors = _normalize_cuepoints([123])
        self.assertEqual(payload, [])
        self.assertTrue(errors.dropped)

        payload, errors = _normalize_cuepoints([{"position": 1, "startTime": 0.5}])
        self.assertEqual(payload, [])
        self.assertTrue(errors.dropped)

        payload, errors = _normalize_cuepoints(
            [{"position": "1", "startTime": 0.5, "type": "1"}]
        )
        self.assertEqual(payload, [])
        self.assertTrue(errors.dropped)

        payload, errors = _normalize_cuepoints(
            [{"position": 1, "startTime": "0.5", "type": "1"}]
        )
        self.assertEqual(payload, [])
        self.assertTrue(errors.dropped)

        payload, errors = _normalize_cuepoints(
            [{"position": 1, "startTime": 0.5, "type": "9"}]
        )
        self.assertEqual(payload, [])
        self.assertTrue(errors.dropped)

        payload, errors = _normalize_cuepoints(
            [
                {
                    "position": 1,
                    "startTime": 0.5,
                    "type": "1",
                    "name": 123,
                    "activeLoop": "bad",
                    "endTime": "bad",
                    "color": "not-a-color",
                }
            ]
        )
        self.assertEqual(len(payload), 1)
        self.assertTrue(errors.partial)

        payload, errors = _normalize_cuepoints(
            [
                {
                    "position": 2,
                    "startTime": 1.5,
                    "type": "1",
                    "name": "Cue",
                    "endTime": 2.5,
                }
            ]
        )
        self.assertEqual(payload[0].get("name"), "Cue")
        self.assertEqual(payload[0].get("endTime"), 2.5)
        self.assertFalse(errors.fatal or errors.dropped or errors.partial)

        payload, errors = _normalize_cuepoints(
            [
                {
                    "position": 3,
                    "startTime": 2.0,
                    "type": "1",
                    "name": "Loop",
                    "activeLoop": True,
                    "color": "red",
                }
            ]
        )
        self.assertIs(payload[0].get("activeLoop"), True)
        self.assertEqual(payload[0].get("color"), "red")
        self.assertFalse(errors.fatal or errors.dropped)

        payload, errors = _normalize_cuepoints(
            [
                {
                    "position": 4,
                    "startTime": 3.0,
                    "type": "1",
                    "name": "Name",
                }
            ]
        )
        self.assertEqual(payload[0].get("name"), "Name")
        self.assertFalse(errors.fatal or errors.dropped or errors.partial)

    def test_normalize_cuepoints_name_only(self):
        payload, errors = _normalize_cuepoints(
            [
                {
                    "position": 5,
                    "startTime": 4.0,
                    "type": "1",
                    "name": "OnlyName",
                }
            ]
        )
        self.assertEqual(payload[0].get("name"), "OnlyName")
        self.assertFalse(errors.fatal or errors.dropped or errors.partial)

    def test_normalize_tempomarkers_paths(self):
        payload, errors = _normalize_tempomarkers("nope")
        self.assertEqual(payload, [])
        self.assertTrue(errors.fatal)

        payload, errors = _normalize_tempomarkers([123])
        self.assertEqual(payload, [])
        self.assertTrue(errors.dropped)

        payload, errors = _normalize_tempomarkers([{"startTime": 0.5}])
        self.assertEqual(payload, [])
        self.assertTrue(errors.dropped)

        payload, errors = _normalize_tempomarkers([{"startTime": "0.5", "bpm": 120}])
        self.assertEqual(payload, [])
        self.assertTrue(errors.dropped)

        payload, errors = _normalize_tempomarkers(
            [{"startTime": 0.5, "bpm": 120}, {"startTime": 0.5, "bpm": 121}]
        )
        self.assertEqual(len(payload), 1)
        self.assertTrue(errors.dropped)

        payload, errors = _normalize_tempomarkers([{"startTime": 0.5, "bpm": "bad"}])
        self.assertEqual(payload, [])
        self.assertTrue(errors.dropped)

    def test_normalize_tempo_range_presets(self):
        self.assertEqual(len(TEMPO_RANGES), 8)
        for preset in TEMPO_RANGES:
            self.assertEqual(_normalize_tempo_range(preset), preset)

    def test_normalize_tempo_range_tuple_maps_to_preset(self):
        self.assertEqual(_normalize_tempo_range((98, 195)), "98_195")
        self.assertEqual(_normalize_tempo_range((0, 300)), "0_300")
        self.assertEqual(_normalize_tempo_range((180, 300)), "180_300")

    def test_normalize_tempo_range_list_maps_to_preset(self):
        self.assertEqual(_normalize_tempo_range([98, 195]), "98_195")

    def test_normalize_tempo_range_non_preset(self):
        self.assertIsNone(_normalize_tempo_range("100_200"))
        self.assertIsNone(_normalize_tempo_range((100, 200)))
        self.assertIsNone(_normalize_tempo_range((195, 98)))

    def test_normalize_tempo_range_bad_string(self):
        self.assertIsNone(_normalize_tempo_range("98 - 195"))
        self.assertIsNone(_normalize_tempo_range("98_195 "))
        self.assertIsNone(_normalize_tempo_range(""))

    def test_normalize_tempo_range_non_int_members(self):
        self.assertIsNone(_normalize_tempo_range((98.5, 195)))
        self.assertIsNone(_normalize_tempo_range((98, "195")))
        self.assertIsNone(_normalize_tempo_range((True, 195)))
        self.assertIsNone(_normalize_tempo_range((98, True)))

    def test_normalize_tempo_range_wrong_shape(self):
        self.assertIsNone(_normalize_tempo_range((98, 195, 300)))
        self.assertIsNone(_normalize_tempo_range((98,)))
        self.assertIsNone(_normalize_tempo_range(98))
        self.assertIsNone(_normalize_tempo_range(None))


class Lexicon112TrackTests(unittest.TestCase):
    """Behavior added for Lexicon v1.12, with the v1.11 fallbacks."""

    def setUp(self) -> None:
        self.tracks = Tracks(DummyClient())  # type: ignore[arg-type]

    # --- selected ---

    def test_get_selected_sends_selected_as_id(self):
        response = {"data": {"track": {"id": 4}}}
        with patch.object(self.tracks, "_get", return_value=response) as mocked_get:
            result = self.tracks.get("selected")
        self.assertEqual(result, {"id": 4})
        self.assertEqual(mocked_get.call_args.kwargs["params"], {"id": "selected"})

    def test_get_rejects_other_strings_and_bools(self):
        with self.assertRaises(ValueError):
            self.tracks.get("current", validation="strict")  # type: ignore[arg-type]
        with self.assertRaises(ValueError):
            self.tracks.get(True, validation="strict")

    def test_update_selected(self):
        response = {"data": {"track": {"id": 4}, "tracks": [{"id": 4}, {"id": 9}]}}
        with patch.object(self.tracks, "_patch", return_value=response) as mocked:
            result = self.tracks.update("selected", {"rating": 5})
        self.assertEqual(result, {"id": 4})
        self.assertEqual(mocked.call_args.kwargs["json"]["id"], "selected")

    def test_selected_returns_ids(self):
        with patch.object(
            self.tracks, "_get", return_value={"data": {"ids": [12, 7, 33]}}
        ) as mocked_get:
            self.assertEqual(self.tracks.selected(), [12, 7, 33])
        self.assertEqual(mocked_get.call_args.args[0], "/tracks/selected")

    def test_selected_empty(self):
        with patch.object(self.tracks, "_get", return_value={"data": {"ids": []}}):
            self.assertEqual(self.tracks.selected(), [])

    def test_selected_error_returns_none(self):
        # Lexicon v1.11 answers error code 4, which request() turns into None.
        with patch.object(self.tracks, "_get", return_value=None):
            self.assertIsNone(self.tracks.selected())

    def test_selected_unexpected_shape_warns(self):
        with (
            patch.object(self.tracks, "_get", return_value={"data": {}}),
            self.assertLogs("lexicon.tests", level="WARNING"),
        ):
            self.assertIsNone(self.tracks.selected())

    # --- update_location ---

    def test_update_location_sends_payload_and_returns_track(self):
        track = {"id": 3, "location": "/Volumes/Macintosh HD/Music/a.mp3"}
        with patch.object(
            self.tracks, "_patch", return_value={"data": {"track": track}}
        ) as mocked:
            result = self.tracks.update_location(3, "/Music/a.mp3")
        self.assertEqual(result, track)
        self.assertEqual(mocked.call_args.args[0], "/track/location")
        self.assertEqual(
            mocked.call_args.kwargs["json"], {"id": 3, "location": "/Music/a.mp3"}
        )

    def test_update_location_without_file_check(self):
        with patch.object(
            self.tracks, "_patch", return_value={"data": {"track": {"id": 3}}}
        ) as mocked:
            self.tracks.update_location(3, "/x.mp3", check_file_exists=False)
        self.assertIs(mocked.call_args.kwargs["json"]["checkFileExists"], False)

    def test_update_location_error_returns_none(self):
        with patch.object(self.tracks, "_patch", return_value=None):
            self.assertIsNone(self.tracks.update_location(3, "/x.mp3"))

    def test_update_location_unexpected_shape_warns(self):
        with (
            patch.object(self.tracks, "_patch", return_value={}),
            self.assertLogs("lexicon.tests", level="WARNING"),
        ):
            self.assertIsNone(self.tracks.update_location(3, "/x.mp3"))

    def test_update_location_validation(self):
        for args in ((0, "/x"), (True, "/x"), ("3", "/x"), (3, ""), (3, None)):
            with self.subTest(args=args):
                with patch.object(self.tracks, "_patch") as mocked:
                    with self.assertLogs("lexicon.tests", level="WARNING"):
                        self.assertIsNone(self.tracks.update_location(*args))  # type: ignore[arg-type]
                mocked.assert_not_called()
                with self.assertRaises(ValueError):
                    self.tracks.update_location(*args, validation="strict")  # type: ignore[arg-type]
        with self.assertRaises(ValueError):
            self.tracks.update_location(
                3, "/x", check_file_exists="no", validation="strict"
            )  # type: ignore[arg-type]

    def test_update_location_validation_off_passes_through(self):
        with patch.object(
            self.tracks, "_patch", return_value={"data": {"track": {"id": 3}}}
        ) as mocked:
            self.tracks.update_location("3", "x", validation="off")  # type: ignore[arg-type]
        self.assertEqual(mocked.call_args.kwargs["json"], {"id": "3", "location": "x"})

    # --- search paging and new filters ---

    @staticmethod
    def _page(ids, total):
        return {"data": {"tracks": [{"id": i} for i in ids], "total": total}}

    def test_search_follows_pages(self):
        pages = [
            self._page(range(1, 1001), 2300),
            self._page(range(1001, 2001), 2300),
            self._page(range(2001, 2301), 2300),
        ]
        with patch.object(self.tracks, "_request", side_effect=pages) as mocked:
            result = self.tracks.search({"artist": "a"})
        self.assertEqual(len(result or []), 2300)
        first, second, third = (c.kwargs["json"] for c in mocked.call_args_list)
        self.assertNotIn("offset", first)
        self.assertNotIn("limit", first)
        self.assertEqual((second["offset"], second["limit"]), (1000, 1000))
        self.assertEqual((third["offset"], third["limit"]), (2000, 300))

    def test_search_limit_stops_paging(self):
        pages = [self._page(range(1, 1001), 5000), self._page(range(1001, 1201), 5000)]
        with patch.object(self.tracks, "_request", side_effect=pages) as mocked:
            result = self.tracks.search({"artist": "a"}, limit=1200)
        self.assertEqual(len(result or []), 1200)
        self.assertEqual(mocked.call_args_list[1].kwargs["json"]["limit"], 200)

    def test_search_limit_within_first_page(self):
        with patch.object(
            self.tracks, "_request", return_value=self._page(range(1, 1001), 5000)
        ) as mocked:
            result = self.tracks.search({"artist": "a"}, limit=5)
        self.assertEqual([t["id"] for t in result or []], [1, 2, 3, 4, 5])
        mocked.assert_called_once()

    def test_search_limit_zero_sends_nothing(self):
        with patch.object(self.tracks, "_request") as mocked:
            self.assertEqual(self.tracks.search({"artist": "a"}, limit=0), [])
        mocked.assert_not_called()

    def test_search_invalid_limit(self):
        with self.assertRaises(ValueError):
            self.tracks.search({"artist": "a"}, limit=-1, validation="strict")
        with (
            patch.object(
                self.tracks, "_request", return_value=self._page([1], 1)
            ) as mocked,
            self.assertLogs("lexicon.tests", level="WARNING"),
        ):
            self.tracks.search({"artist": "a"}, limit="5")  # type: ignore[arg-type]
        self.assertNotIn("limit", mocked.call_args.kwargs["json"])

    def test_search_stops_on_empty_page(self):
        pages = [self._page([1], 3), self._page([], 3)]
        with (
            patch.object(self.tracks, "_request", side_effect=pages),
            self.assertLogs("lexicon.tests", level="WARNING"),
        ):
            self.assertEqual(self.tracks.search({"artist": "a"}), [{"id": 1}])

    def test_search_id_filter_forms(self):
        for value, expected in [
            (5, "5"),
            ("12,48, 153", "12,48,153"),
            ((12, 48, 12), "12,48"),
            (["7", 8], "7,8"),
        ]:
            with self.subTest(value=value):
                payload, _, errors = _normalize_filters({"id": value})
                self.assertEqual(payload, {"id": expected})
                self.assertIsNone(errors)
        for bad in (True, 0, "a,b", [], [1.5], None, {"id": 1}):
            with self.subTest(bad=bad):
                payload, _, errors = _normalize_filters({"id": bad})
                self.assertEqual(payload, {})
                self.assertTrue(errors)

    def test_search_id_filter_sends_string(self):
        with patch.object(
            self.tracks, "_request", return_value=self._page([12, 48], 2)
        ) as mocked:
            result = self.tracks.search({"id": [12, 48]}, fields=["id"])
        self.assertEqual(result, [{"id": 12}, {"id": 48}])
        self.assertEqual(mocked.call_args.kwargs["json"]["filter"], {"id": "12,48"})

    def test_search_id_filter_ignored_by_old_lexicon_returns_none(self):
        # Lexicon v1.11 ignores filter.id and matches the whole library.
        with (
            patch.object(
                self.tracks, "_request", return_value=self._page(range(1, 1001), 8257)
            ) as mocked,
            self.assertLogs("lexicon.tests", level="WARNING") as logs,
        ):
            self.assertIsNone(self.tracks.search({"id": "12,48"}))
        mocked.assert_called_once()
        self.assertTrue(any("v1.12" in line for line in logs.output))

    def test_search_file_type_filter(self):
        payload, _, errors = _normalize_filters({"fileType": "flac"})
        self.assertEqual(payload, {"fileType": "flac"})
        self.assertIsNone(errors)

    def test_search_file_type_filter_is_not_returned(self):
        # fileType is filter-only: Lexicon rejects it in `fields`, so search() must
        # not add it to the returned fields the way it adds other filter fields.
        with patch.object(
            self.tracks, "_request", return_value=self._page([3], 1)
        ) as mocked:
            result = self.tracks.search(
                {"fileType": "flac", "artist": "a"},
                fields=["id"],
                validation="strict",
            )
        self.assertEqual(result, [{"id": 3}])
        self.assertEqual(mocked.call_args.kwargs["json"]["fields"], ["id", "artist"])

    def test_search_file_name_filter(self):
        payload, _, errors = _normalize_filters({"fileName": "Intro_Edit"})
        self.assertEqual(payload, {"fileName": "Intro_Edit"})
        self.assertIsNone(errors)

    def test_search_file_name_filter_is_not_returned(self):
        # fileName is filter-only like fileType: Lexicon rejects it in `fields`.
        with patch.object(
            self.tracks, "_request", return_value=self._page([3], 1)
        ) as mocked:
            result = self.tracks.search(
                {"fileName": "intro", "artist": "a"},
                fields=["id"],
                validation="strict",
            )
        self.assertEqual(result, [{"id": 3}])
        json = mocked.call_args.kwargs["json"]
        self.assertEqual(json["fields"], ["id", "artist"])
        self.assertEqual(json["filter"]["fileName"], "intro")

    # --- cue point and tempo marker payloads ---

    def test_cuepoint_data_is_kept(self):
        data = {"traktor": {"displayOrder": 0, "originalType": "1", "repeats": -1}}
        payload, errors = _normalize_cuepoints(
            [
                {"position": 0, "startTime": 1.0, "type": "1", "data": data},
                {"position": 1, "startTime": 2.0, "type": "1", "data": None},
                {"position": 2, "startTime": 3.0, "type": "1"},
            ]
        )
        self.assertEqual(payload[0]["data"], data)
        self.assertIsNone(payload[1]["data"])
        self.assertNotIn("data", payload[2])
        self.assertFalse(errors.fatal or errors.dropped or errors.partial)

    def test_cuepoint_bad_data_is_left_out(self):
        payload, errors = _normalize_cuepoints(
            [{"position": 0, "startTime": 1.0, "type": "1", "data": "x"}]
        )
        self.assertNotIn("data", payload[0])
        self.assertTrue(errors.partial)

    def test_cuepoint_response_round_trips(self):
        # A cue as GET /track returns it can be sent straight back.
        cue = {
            "id": 169875,
            "trackId": 1073,
            "name": "1 Intro",
            "type": "1",
            "startTime": 0.07,
            "endTime": None,
            "position": 0,
            "color": "yellow",
            "activeLoop": False,
            "data": {"traktor": {"repeats": -1}},
        }
        payload, errors = _normalize_cuepoints([cue])
        self.assertEqual(
            payload,
            [
                {
                    "position": 0,
                    "startTime": 0.07,
                    "type": "1",
                    "name": "1 Intro",
                    "activeLoop": False,
                    "color": "yellow",
                    "data": {"traktor": {"repeats": -1}},
                }
            ],
        )
        self.assertFalse(errors.fatal or errors.dropped or errors.partial)

    def test_cuepoint_int_times_become_floats(self):
        payload, errors = _normalize_cuepoints(
            [{"position": 0, "startTime": 2, "endTime": 4, "type": "5"}]
        )
        self.assertEqual((payload[0]["startTime"], payload[0]["endTime"]), (2.0, 4.0))
        self.assertIsInstance(payload[0]["startTime"], float)
        self.assertFalse(errors.dropped or errors.partial)

    def test_cuepoint_bool_times_and_positions_are_refused(self):
        payload, errors = _normalize_cuepoints(
            [
                {"position": 0, "startTime": True, "type": "1"},
                {"position": True, "startTime": 1.0, "type": "1"},
            ]
        )
        self.assertEqual(payload, [])
        self.assertEqual(len(errors.dropped), 2)

    def test_cuepoint_duplicate_position_is_dropped(self):
        # Lexicon v1.12 stores one cue per position and silently drops the others.
        payload, errors = _normalize_cuepoints(
            [
                {"position": 0, "startTime": 1.0, "type": "1"},
                {"position": 0, "startTime": 2.0, "type": "1"},
            ]
        )
        self.assertEqual([cue["startTime"] for cue in payload], [1.0])
        self.assertTrue(any("Duplicate position" in e for e in errors.dropped))

    def test_tempomarker_data_kept_and_int_start(self):
        data = {"traktor": {"name": "Beat Marker"}}
        payload, errors = _normalize_tempomarkers(
            [
                {"startTime": 0, "bpm": 120, "data": data},
                {"startTime": 4.5, "bpm": 121.5},
            ]
        )
        self.assertEqual(
            payload,
            [
                {"startTime": 0.0, "bpm": 120, "data": data},
                {"startTime": 4.5, "bpm": 121.5},
            ],
        )
        self.assertFalse(errors.dropped)

    def test_tempomarker_bad_data_or_bool_bpm_dropped(self):
        payload, errors = _normalize_tempomarkers(
            [
                {"startTime": 0.0, "bpm": 120, "data": "x"},
                {"startTime": 1.0, "bpm": True},
            ]
        )
        self.assertEqual(payload, [])
        self.assertEqual(len(errors.dropped), 2)

    def test_update_tempogrid_keeps_cue_data(self):
        old = {
            "tempomarkers": [{"startTime": 0.0, "bpm": 60.0, "data": None}],
            "cuepoints": [
                {
                    "id": 1,
                    "trackId": 9,
                    "position": 0,
                    "startTime": 4.0,
                    "type": "1",
                    "data": {"traktor": {"repeats": -1}},
                }
            ],
        }
        with (
            patch.object(self.tracks, "get", return_value=old),
            patch.object(
                self.tracks, "_patch", return_value={"data": {"track": {"id": 9}}}
            ) as mocked,
        ):
            self.tracks.update_tempogrid(9, [{"startTime": 0.0, "bpm": 120.0}])
        sent = mocked.call_args.kwargs["json"]["edits"]["cuepoints"]
        self.assertEqual(sent[0]["data"], {"traktor": {"repeats": -1}})
        self.assertAlmostEqual(sent[0]["startTime"], 2.0)
        self.assertNotIn("id", sent[0])
