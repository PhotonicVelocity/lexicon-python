"""Types, structures, and validation for tracks"""

from __future__ import annotations

from typing import (
    Literal,
    Mapping,
    TypedDict,
    Optional,
    Sequence,
    get_args,
    cast,
)
from datetime import date, datetime
from dataclasses import dataclass, field
import re
import sys

if sys.version_info >= (3, 13):
    from typing import NotRequired, ReadOnly, Required
else:
    from typing_extensions import NotRequired, ReadOnly, Required

from ._common_types import Color, _normalize_color

__all__ = [
    "TrackResponse",
    "TrackField",
    "TrackUpdate",
    "DEFAULT_TRACK_FIELDS",
    "TrackEditField",
    "CuePointResponse",
    "CuePointType",
    "CuePointUpdate",
    "TempoMarkerResponse",
    "TempoMarkerUpdate",
    "TempoRange",
    "TEMPO_RANGES",
    "FilterField",
    "SortField",
]

# region --- FIELD TYPES AND VALIDATION ---

# Track source filters for list and search endpoints
TrackSource = Literal["non-archived", "all", "archived", "incoming"]
TRACK_SOURCES: tuple[TrackSource, ...] = get_args(TrackSource)

# The tempo-range ids the analyze dialog's dropdown stores.
# "0_300" is labelled "Any" and "180_300" is labelled "180+".
TempoRange = Literal[
    "0_300",
    "58_115",
    "68_135",
    "78_155",
    "88_175",
    "98_195",
    "128_255",
    "180_300",
]
TEMPO_RANGES: tuple[TempoRange, ...] = get_args(TempoRange)


# region --- AVAILABLE FIELDS ---

# All fields
TrackField = Literal[
    "id",
    "type",
    "title",
    "artist",
    "albumTitle",
    "label",
    "remixer",
    "mix",
    "composer",
    "producer",
    "grouping",
    "lyricist",
    "comment",
    "key",
    "genre",
    "bpm",
    "rating",
    "color",
    "year",
    "duration",
    "bitrate",
    "playCount",
    "location",
    "lastPlayed",
    "dateAdded",
    "dateModified",
    "sizeBytes",
    "sampleRate",
    "trackNumber",
    "energy",
    "danceability",
    "popularity",
    "happiness",
    "extra1",
    "extra2",
    "tags",
    "importSource",
    "locationUnique",
    "tempomarkers",
    "cuepoints",
    "incoming",
    "archived",
    "archivedSince",
    "beatshiftCase",
    "fingerprint",
    "streamingService",
    "streamingId",
]
TRACK_FIELDS: tuple[TrackField, ...] = get_args(TrackField)

# Default return fields for track list and search endpoints
DEFAULT_TRACK_FIELDS: tuple[TrackField, ...] = (
    "id",
    "artist",
    "title",
    "albumTitle",
    "bpm",
    "key",
    "duration",
    "year",
)


def _normalize_fields(
    fields: Optional[Sequence[TrackField] | Literal["all", "*"]],
    *,
    extra_fields: Optional[Sequence[TrackField]] = None,
) -> tuple[list[TrackField] | None, Optional[str], Optional[list[str]]]:
    """Normalize field selection and return errors."""
    input_str_error: str | None = None
    if isinstance(fields, str):
        if fields.lower() in {"all", "*"}:
            return (None, None, None)
        input_str_error = (
            f"String input must be 'all' or '*'; for a subset, pass a list "
            f"(e.g. ['id', 'location']). Got: {fields!r}"
        )
        field_list = list(DEFAULT_TRACK_FIELDS)
    elif fields is None:
        field_list = list(DEFAULT_TRACK_FIELDS)
    else:
        field_list = list(fields)

    if extra_fields:
        for field in extra_fields:
            if field not in field_list:
                field_list.append(field)

    valid_fields: list[TrackField] = []
    invalid_fields: list[str] | None = []
    for field in field_list:
        if field in TRACK_FIELDS:
            valid_fields.append(field)
        else:
            invalid_fields.append(field)

    invalid_fields = invalid_fields if invalid_fields else None

    return valid_fields, input_str_error, invalid_fields


# Fields that can be filtered on by the search API endpoint. Lexicon v1.12 rejects any other
# field with a 400. "id" and "fileType" are new in v1.12; v1.11 ignores "id" and returns every
# track, and rejects "fileType". "fileName" is new in v1.12.9; older versions reject it.
FilterField = Literal[
    "id",
    "fileType",
    "fileName",
    "title",
    "artist",
    "albumTitle",
    "label",
    "remixer",
    "mix",
    "composer",
    "producer",
    "grouping",
    "lyricist",
    "comment",
    "key",
    "genre",
    "color",
    "location",
    "extra1",
    "extra2",
    "bpm",
    "rating",
    "year",
    "duration",
    "bitrate",
    "playCount",
    "sizeBytes",
    "sampleRate",
    "trackNumber",
    "energy",
    "danceability",
    "popularity",
    "happiness",
    "lastPlayed",
    "dateAdded",
    "dateModified",
    "tags",
]
FILTER_FIELDS: tuple[FilterField, ...] = get_args(FilterField)


def _normalize_filters(
    filters: Mapping[FilterField, object],
) -> tuple[dict[FilterField, object], list[str] | None, list[str] | None]:
    """Normalize filter values and return errors."""
    if not isinstance(filters, Mapping):
        raise ValueError(f"Filter input must be a dict: {type(filters)}")

    filter_payload: dict[FilterField, object] = {}
    invalid_fields: list[str] | None = []
    value_errors: list[str] | None = []
    for fname, value in filters.items():
        if fname not in FILTER_FIELDS:
            invalid_fields.append(str(fname))
            continue
        try:
            if fname == "id":
                filter_payload[fname] = _normalize_id_filter(value)
                continue
            if fname in BOOL_FIELDS:
                value = _normalize_bool(value, context="filter")  # pragma: no cover
            if fname in TEXT_FIELDS:
                value = _normalize_text(value, context="filter")
            if fname in NUMBER_FIELDS:
                value = _normalize_number(value, context="filter")
            if fname in DATE_FIELDS:
                value = _normalize_date(value, context="filter")
            if fname == "tags":
                value = _normalize_tag_filter(value)
            filter_payload[fname] = value
        except ValueError as exc:
            value_errors.append(f"{fname}: {exc}")

    invalid_fields = invalid_fields if invalid_fields else None
    value_errors = value_errors if value_errors else None
    return filter_payload, invalid_fields, value_errors


def _normalize_id_filter(value: object) -> str:
    """Normalize an ``id`` search filter to Lexicon's comma separated form.

    Accepts a track ID, a sequence of track IDs, or a string of IDs separated by
    commas, such as ``"12,48,153"``.
    """
    if isinstance(value, bool):
        raise ValueError(f"Input must be a track ID or IDs. Given [{value!r}]")
    if isinstance(value, int):
        ids: list[object] = [value]
    elif isinstance(value, str):
        ids = [part.strip() for part in value.split(",")]
    elif isinstance(value, Sequence):
        ids = list(value)
    else:
        raise ValueError(f"Input must be a track ID or IDs. Given [{type(value)}]")
    normalized: list[str] = []
    for track_id in ids:
        if isinstance(track_id, str) and track_id.isdecimal():
            track_id = int(track_id)
        if isinstance(track_id, bool) or not isinstance(track_id, int) or track_id < 1:
            raise ValueError(f"Track IDs must be positive ints. Given [{value!r}]")
        if str(track_id) not in normalized:
            normalized.append(str(track_id))
    if not normalized:
        raise ValueError("No track IDs given")
    return ",".join(normalized)


# Fields that can be edited
TrackEditField = Literal[
    "title",
    "artist",
    "albumTitle",
    "label",
    "remixer",
    "mix",
    "composer",
    "producer",
    "grouping",
    "lyricist",
    "comment",
    "key",
    "genre",
    "rating",
    "color",
    "year",
    "playCount",
    "trackNumber",
    "energy",
    "danceability",
    "popularity",
    "happiness",
    "extra1",
    "extra2",
    "tags",
    "tempomarkers",
    "cuepoints",
    "incoming",
    "archived",
]
TRACK_EDIT_FIELDS: tuple[TrackEditField, ...] = get_args(TrackEditField)


def _normalize_edits(
    edits: Mapping[TrackEditField, object],
) -> tuple[dict[TrackEditField, object], list[str] | None, list[str] | None]:
    """Normalize edit values and return errors."""
    if not isinstance(edits, Mapping):
        raise ValueError(f"Edits input must be a dict: {type(edits)}")

    edits_payload: dict[TrackEditField, object] = {}
    invalid_fields: list[str] | None = []
    value_errors: list[str] | None = []
    for fname, value in edits.items():
        if fname not in TRACK_EDIT_FIELDS:
            invalid_fields.append(str(fname))
            continue
        try:
            if fname in BOOL_FIELDS:
                value = _normalize_bool(value, context="edit")
            if fname in TEXT_FIELDS:
                value = _normalize_text(value, context="edit")
            if fname in NUMBER_FIELDS:
                value = _normalize_number(value, context="edit")
            if fname in DATE_FIELDS:
                value = _normalize_date(value, context="edit")  # pragma: no cover
            if fname == "tags":
                value = _normalize_tags(value)
            if fname == "cuepoints":
                value, cue_errors = _normalize_cuepoints(value)
                if cue_errors.fatal:
                    value_errors.extend(
                        [f"cuepoints: {err}" for err in cue_errors.fatal]
                    )
                if cue_errors.dropped:
                    value_errors.extend(
                        [f"cuepoints: {err}" for err in cue_errors.dropped]
                    )
                if cue_errors.partial:
                    value_errors.extend(
                        [f"cuepoints: {err}" for err in cue_errors.partial]
                    )
            if fname == "tempomarkers":
                value, tempo_errors = _normalize_tempomarkers(value)
                if tempo_errors.fatal:
                    value_errors.extend(
                        [f"tempomarkers: {err}" for err in tempo_errors.fatal]
                    )
                if tempo_errors.dropped:
                    value_errors.extend(
                        [f"tempomarkers: {err}" for err in tempo_errors.dropped]
                    )
            edits_payload[fname] = value
        except ValueError as exc:
            value_errors.append(f"{fname}: {exc}")

    invalid_fields = invalid_fields if invalid_fields else None
    value_errors = value_errors if value_errors else None
    return edits_payload, invalid_fields, value_errors


# Fields that can be sorted in list/search API endpoints
SortFieldDisallowed: tuple[TrackField, ...] = ("cuepoints", "tempomarkers", "tags")
SortField = Literal[
    "id",
    "type",
    "title",
    "artist",
    "albumTitle",
    "label",
    "remixer",
    "mix",
    "composer",
    "producer",
    "grouping",
    "lyricist",
    "comment",
    "key",
    "genre",
    "bpm",
    "rating",
    "color",
    "year",
    "duration",
    "bitrate",
    "playCount",
    "location",
    "lastPlayed",
    "dateAdded",
    "dateModified",
    "sizeBytes",
    "sampleRate",
    "trackNumber",
    "energy",
    "danceability",
    "popularity",
    "happiness",
    "extra1",
    "extra2",
    "importSource",
    "locationUnique",
    "incoming",
    "archived",
    "archivedSince",
    "beatshiftCase",
    "fingerprint",
    "streamingService",
    "streamingId",
]
SORT_FIELDS: tuple[SortField, ...] = get_args(SortField)
SortDirection = Literal["asc", "desc"]
SORT_DIRECTIONS: tuple[SortDirection, ...] = get_args(SortDirection)
SortDirectionInput = SortDirection | None
SortInput = Sequence[tuple[SortField, SortDirectionInput]] | Sequence[dict[str, str]]


def _normalize_sorts(
    sort: SortInput,
) -> tuple[list[dict[str, str]], list[str] | None, list[str] | None]:
    """Normalize sort values and return errors."""
    if not isinstance(sort, Sequence):
        raise ValueError(f"Sort input must be a list: {type(sort)}")
    if isinstance(sort, (str, bytes)):
        raise ValueError("Sort must be a list/tuple, not a string")

    sort_payload: list[dict[str, str]] = []
    invalid_fields: list[str] | None = []
    value_errors: list[str] | None = []
    for item in sort:
        if isinstance(item, dict):
            keys = item.keys()
            if "field" not in keys:
                value_errors.append(f"Invalid keys: {keys}")
                continue
            item = (item["field"], item.get("dir"))

        if isinstance(item, tuple):
            field, direction = item
            if field not in SORT_FIELDS:
                invalid_fields.append(str(field))
                continue
            if direction:
                if direction not in SORT_DIRECTIONS:
                    value_errors.append(
                        f"Invalid sort direction for {field}: {direction}"
                    )
                    direction = None
            entry: dict[str, str] = {"field": field}
            entry["dir"] = direction or "asc"
            sort_payload.append(entry)

    invalid_fields = invalid_fields if invalid_fields else None
    value_errors = value_errors if value_errors else None
    return sort_payload, invalid_fields, value_errors


# Field Types
BoolField = Literal["archived", "incoming"]
BOOL_FIELDS: tuple[BoolField, ...] = get_args(BoolField)


def _normalize_bool(
    value: object,
    *,
    context: Literal["filter", "edit"],
) -> int:
    """Normalize bool-like values to int."""
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, (int, float)):
        if value in (0, 1):
            return int(value)
    if isinstance(value, str):
        normalized = value.strip().lower()
        if normalized in {"1", "true", "yes"}:
            return 1
        if normalized in {"0", "false", "no"}:
            return 0
    raise ValueError(f"Input must be bool-like. Given [{value!r}]")


TextField = Literal[
    "title",
    "artist",
    "albumTitle",
    "label",
    "remixer",
    "mix",
    "composer",
    "producer",
    "grouping",
    "lyricist",
    "comment",
    "key",
    "genre",
    "color",
    "location",
    "fileType",
    "fileName",
    "importSource",
    "extra1",
    "extra2",
    "fingerprint",
    "locationUnique",
    "streamingId",
    "beatshiftCase",
]
TEXT_FIELDS: tuple[TextField, ...] = get_args(TextField)


def _normalize_text(
    value: object,
    *,
    context: Literal["filter", "edit"],
) -> str | None:
    """Normalize text values."""
    if value is None and context == "filter":
        return "NONE"
    if value is None or isinstance(value, str):
        return value
    raise ValueError(f"Input must be [str | None]. Given [{type(value)}]")


NumberField = Literal[
    "bpm",
    "rating",
    "year",
    "duration",
    "bitrate",
    "playCount",
    "sampleRate",
    "id",
    "trackNumber",
    "energy",
    "danceability",
    "popularity",
    "happiness",
    "sizeBytes",
    "streamingService",
    "type",
]
NUMBER_FIELDS: tuple[NumberField, ...] = get_args(NumberField)


def _normalize_number(
    value: object,
    *,
    context: Literal["filter", "edit"],
) -> str | int | float | None:
    """Normalize numeric values."""
    if value is None:
        return "0" if context == "filter" else None
    if isinstance(value, (int, float)):
        if value > 0:
            return value
        raise ValueError(f"Numbers must be positive. Given: {value!r}")
    if isinstance(value, str):
        if context == "filter":
            none_match = re.match(r"^\s*none\s*$", value, flags=re.IGNORECASE)
            # "1-2" includes 2; "1~2" stops before 2.
            range_match = re.match(
                r"^\s*(\d+(?:\.\d+)?)\s*([-~])\s*(\d+(?:\.\d+)?)\s*$", value
            )
            compare_match = re.match(r"^\s*(?:[<>!]|<=|>=)?\s*\d+(?:\.\d+)?\s*$", value)
            if not any([none_match, range_match, compare_match]):
                raise ValueError(
                    "String input does not match range, inequality, or exclusion patterns. "
                    f"Given [{value!r}]"
                )
            if none_match:
                value = "0"
            if range_match:
                value = "".join(range_match.groups())
            return value
        elif context == "edit":
            if re.match(r"^\s*[+-]?\d+(?:\.\d+)?\s*$", value):
                return value.strip()
            raise ValueError(
                f"Input must be numeric or +/- delta string. Given [{value!r}]"
            )
        raise ValueError(f"Invalid context [{context}]")
    raise ValueError(
        f"Input must be numerical [str | int | float]. Given [{type(value)}]"
    )


DateField = Literal["lastPlayed", "dateAdded", "dateModified", "archivedSince"]
DATE_FIELDS: tuple[DateField, ...] = get_args(DateField)


def _normalize_date(
    value: object,
    *,
    context: Literal["filter", "edit"],
) -> str | None:
    """Normalize date values."""
    if isinstance(value, datetime):
        value = value.date()
    if isinstance(value, date):
        return value.isoformat()
    if value is None:
        return "NONE" if context == "filter" else None
    if isinstance(value, str):
        if value.lower().strip() == "none":
            return "NONE" if context == "filter" else None
        if context == "filter":
            # Lexicon reads ">" as that day and later and "<" as before that day. It accepts
            # ">=" and "<=" too, but "<=" still leaves that day out, so both are refused.
            if re.match(r"^\s*[<>]=", value):
                raise ValueError(
                    "Date filters take '>' (that day and later) or '<' (before that day). "
                    f"Given [{value!r}]"
                )
            date_match = re.match(r"^(?P<op>[<>])?\s*(\d{4}-\d{2}-\d{2})", value)
            if not date_match:
                raise ValueError(
                    f"Input must be in YYYY-MM-DD format. Given [{value!r}]"
                )
            date_iso = cast(str, date_match.group(2))
            return f"{date_match.group('op') or ''}{date_iso}"
        elif context == "edit":
            date_match = re.match(r"^(\d{4}-\d{2}-\d{2})", value)
            if not date_match:
                raise ValueError(f"Input must be YYYY-MM-DD. Given [{value!r}]")
            date_iso = cast(str, date_match.group(1))
            return date_iso
        raise ValueError(f"Invalid context [{context}]")
    raise ValueError(f"Input must be a date. Given [{type(value)}]")


TagField = Literal["tags"]
TAG_FIELDS: tuple[TagField, ...] = get_args(TagField)


def _normalize_tag_filter(
    value: object,
) -> str:
    """Normalize tag filter string. ``None`` finds tracks without any tag.

    Lexicon v1.12 reads ``"none"`` as "no tags", unless a tag is labeled None.
    v1.11 returned no tracks for it.
    """
    if value is None:
        return "none"
    if not isinstance(value, str):
        raise ValueError(f"Input must be [str]. Given [{type(value)}]")
    tag_match = re.match(r"^\s*~?\s*!?[^,]+(?:\s*,\s*!?[^,]+)*\s*$", value)
    if not tag_match:
        raise ValueError(f"Tag filter string is invalid. Given [{value!r}]")
    return value


def _normalize_tags(
    value: object,
) -> list[int]:
    """Normalize tag ID list. An empty list clears all tags."""
    if isinstance(value, list):
        if len(value) == 0:
            return []
        tag_ids = {
            tag_id for tag_id in value if isinstance(tag_id, int) and tag_id >= 1
        }
        if tag_ids:
            return list(tag_ids)
        raise ValueError("Tag list must contain positive ints")
    raise ValueError(f"Input must be list[int]. Given [{type(value)}]")


# Cuepoint type literals (used by CuePointResponse and helpers below)
CuePointTypeInt = Literal[1, 2, 3, 4, 5]
CuePointTypeCode = Literal["1", "2", "3", "4", "5"]
CuePointTypeName = Literal["normal", "fade-in", "fade-out", "load", "loop"]
CuePointType = CuePointTypeCode | CuePointTypeInt | CuePointTypeName
CUEPOINT_TYPE_CODES: tuple[CuePointTypeCode, ...] = get_args(CuePointTypeCode)
CUEPOINT_TYPE_NAMES: tuple[CuePointTypeName, ...] = get_args(CuePointTypeName)


# Response shape for track resource responses
class CuePointResponse(TypedDict):
    """Readonly cuepoint dict returned in track responses.

    ``data`` holds what the DJ app the cue was imported from stored, such as
    ``{"traktor": {...}}``, or ``None``. Lexicon replaces every cue on a cuepoint
    edit and clears ``data`` on any cue sent without it, so send it back unchanged
    to keep it. ``id`` changes on every edit.
    """

    id: ReadOnly[int]
    trackId: ReadOnly[int]
    name: ReadOnly[str]
    type: ReadOnly[CuePointTypeCode]
    startTime: ReadOnly[float]
    endTime: ReadOnly[float | None]
    activeLoop: ReadOnly[bool]
    position: ReadOnly[int]
    color: ReadOnly[Color | None]
    data: ReadOnly[dict | None]


class TempoMarkerResponse(TypedDict):
    """Readonly tempo marker dict returned in track responses.

    ``data`` works as on :class:`CuePointResponse`: send it back to keep it.
    """

    id: ReadOnly[int]
    trackId: ReadOnly[int]
    startTime: ReadOnly[float]
    bpm: ReadOnly[float]
    data: ReadOnly[dict | None]


class TrackResponse(TypedDict, total=False):
    """Readonly track dict returned by track endpoints."""

    id: Required[ReadOnly[int]]
    type: ReadOnly[int | str]
    title: ReadOnly[str]
    artist: ReadOnly[str]
    albumTitle: ReadOnly[str]
    label: ReadOnly[str]
    remixer: ReadOnly[str]
    mix: ReadOnly[str]
    composer: ReadOnly[str]
    producer: ReadOnly[str]
    grouping: ReadOnly[str]
    lyricist: ReadOnly[str]
    comment: ReadOnly[str]
    key: ReadOnly[str]
    genre: ReadOnly[str]
    bpm: ReadOnly[float]
    rating: ReadOnly[int]
    color: ReadOnly[Color]
    year: ReadOnly[int]
    duration: ReadOnly[float]
    bitrate: ReadOnly[int]
    playCount: ReadOnly[int]
    location: ReadOnly[str]
    lastPlayed: ReadOnly[str]
    dateAdded: ReadOnly[str]
    dateModified: ReadOnly[str]
    sizeBytes: ReadOnly[int]
    sampleRate: ReadOnly[int]
    # fileType and fileName are search filters only: Lexicon v1.12 does not return
    # them and rejects them in `fields`.
    trackNumber: ReadOnly[int]
    energy: ReadOnly[int]
    danceability: ReadOnly[int]
    popularity: ReadOnly[int]
    happiness: ReadOnly[int]
    extra1: ReadOnly[str]
    extra2: ReadOnly[str]
    tags: ReadOnly[list[int]]
    importSource: ReadOnly[str]
    locationUnique: ReadOnly[str]
    tempomarkers: ReadOnly[list[TempoMarkerResponse]]
    cuepoints: ReadOnly[list[CuePointResponse]]
    # 0 or 1 from most endpoints; POST /tracks returns booleans.
    incoming: ReadOnly[bool | int]
    archived: ReadOnly[bool | int]
    archivedSince: ReadOnly[str]
    beatshiftCase: ReadOnly[str]
    fingerprint: ReadOnly[str]
    streamingService: ReadOnly[str]
    streamingId: ReadOnly[str]
    # Ids the DJ apps the track was imported from gave it, such as
    # {"rekordbox": {"trackId": ...}}.
    data: ReadOnly[dict | None]


# Payload shape for updating track resources
class CuePointUpdate(TypedDict, total=False):
    """Editable cuepoint dict used when updating tracks.

    A cuepoint edit replaces every cue on the track. Pass ``data`` back from
    :class:`CuePointResponse` to keep what the DJ app it came from stored;
    Lexicon clears it on a cue sent without it.
    """

    position: Required[int]
    startTime: Required[float]
    type: Required["CuePointType"]
    name: str
    activeLoop: bool
    endTime: float
    color: Color | None
    data: dict | None


def _normalize_cuepoint_type(cuepoint_type: CuePointType) -> CuePointTypeCode:
    """Normalize cuepoint type to numeric code."""
    if isinstance(cuepoint_type, int):
        if cuepoint_type in (1, 2, 3, 4, 5):
            return CUEPOINT_TYPE_CODES[cuepoint_type - 1]
        raise ValueError(f"Invalid cuepoint type: {cuepoint_type}")
    if cuepoint_type in CUEPOINT_TYPE_CODES:
        return cuepoint_type
    if cuepoint_type in CUEPOINT_TYPE_NAMES:
        return CUEPOINT_TYPE_CODES[CUEPOINT_TYPE_NAMES.index(cuepoint_type)]
    raise ValueError(f"Invalid cuepoint type: {cuepoint_type}")


def _cuepoint_type_name(code: str) -> CuePointTypeName | str:
    """Convert cuepoint type code to human-readable name."""
    if code in CUEPOINT_TYPE_CODES:
        return CUEPOINT_TYPE_NAMES[CUEPOINT_TYPE_CODES.index(code)]
    return code


@dataclass
class CuepointErrors:
    """Structured cuepoint validation errors."""

    fatal: list[str] = field(default_factory=list)
    dropped: list[str] = field(default_factory=list)
    partial: list[str] = field(default_factory=list)


def _normalize_cuepoints(
    cuepoints: object,
) -> tuple[list[CuePointUpdate], CuepointErrors]:
    """Normalize cuepoints and return errors."""
    normalized_cuepoints: list[CuePointUpdate] = []
    errors = CuepointErrors()
    if not isinstance(cuepoints, list):
        errors.fatal.append(f"Cuepoints must be a list. Given: [{type(cuepoints)}]")
        return normalized_cuepoints, errors

    seen_positions: set[int] = set()
    for cuepoint in cuepoints:
        if not isinstance(cuepoint, dict):
            errors.dropped.append(f"Invalid cuepoint entry: {cuepoint}")
            continue
        cuepoint_payload = cast(CuePointUpdate, {})
        missing_required = set(("position", "startTime", "type")) - cuepoint.keys()
        if missing_required:
            errors.dropped.append(f"Missing required keys: {missing_required}")
            continue

        position = cuepoint["position"]
        if isinstance(position, bool) or not isinstance(position, int):
            errors.dropped.append(f"Positions must be int: {type(position)}")
            continue
        # Lexicon v1.12 keeps one cue per position and silently drops the rest.
        if position in seen_positions:
            errors.dropped.append(f"Duplicate position: {position}")
            continue
        seen_positions.add(position)
        cuepoint_payload["position"] = position

        startTime = _seconds(cuepoint["startTime"])
        if startTime is None:
            errors.dropped.append(
                f"startTime must be a number: {type(cuepoint['startTime'])}"
            )
            continue
        cuepoint_payload["startTime"] = startTime

        ctype = cuepoint["type"]
        try:
            cuepoint_payload["type"] = _normalize_cuepoint_type(ctype)
        except ValueError as exc:
            errors.dropped.append(str(exc))
            continue

        name = cuepoint.get("name")
        if name is not None and not isinstance(name, str):
            errors.partial.append(f"Name must be a string: {name}")
        elif name is not None:  # pragma: no branch - covered by valid cuepoints
            cuepoint_payload["name"] = name

        activeLoop = cuepoint.get("activeLoop")
        if activeLoop is not None:
            try:
                # Lexicon v1.12 rejects 0 and 1 here with "activeLoop must be true or
                # false"; it takes only a JSON boolean.
                cuepoint_payload["activeLoop"] = bool(
                    _normalize_bool(activeLoop, context="edit")
                )
            except ValueError as exc:
                errors.partial.append(str(exc))

        endTime = cuepoint.get("endTime")
        if endTime is not None and _seconds(endTime) is None:
            errors.partial.append(f"endTime must be a number: {endTime}")
        elif endTime is not None:
            cuepoint_payload["endTime"] = cast(float, _seconds(endTime))

        color = cuepoint.get("color")
        if color is not None:
            try:
                cuepoint_payload["color"] = _normalize_color(color)
            except ValueError as exc:
                errors.partial.append(str(exc))

        if "data" in cuepoint:
            data = cuepoint["data"]
            if data is None or isinstance(data, dict):
                cuepoint_payload["data"] = data
            else:
                errors.partial.append(f"data must be a dict or None: {type(data)}")

        normalized_cuepoints.append(cuepoint_payload)
    return normalized_cuepoints, errors


def _seconds(value: object) -> float | None:
    """Return a time in seconds as a float, or None when it is not a number."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value)


class TempoMarkerUpdate(TypedDict):
    """Editable tempo marker dict used when updating tracks.

    A tempomarker edit replaces every marker on the track. Pass ``data`` back from
    :class:`TempoMarkerResponse` to keep it; Lexicon clears it on a marker sent
    without it.
    """

    startTime: float
    bpm: float | int
    data: NotRequired[dict | None]


@dataclass
class TempomarkerErrors:
    """Structured tempomarker validation errors."""

    fatal: list[str] = field(default_factory=list)
    dropped: list[str] = field(default_factory=list)


def _normalize_tempomarkers(
    tempomarkers: object,
) -> tuple[list[TempoMarkerUpdate], TempomarkerErrors]:
    """Normalize tempomarkers and return errors."""
    normalized_tempomarkers: list[TempoMarkerUpdate] = []
    errors = TempomarkerErrors()
    if not isinstance(tempomarkers, list):
        errors.fatal.append(
            f"Tempomarkers must be a list. Given [{type(tempomarkers)}]"
        )
        return normalized_tempomarkers, errors
    seen_start_times: set[float] = set()
    for marker in tempomarkers:
        if not isinstance(marker, dict):
            errors.dropped.append(f"Invalid entry: {marker}")
            continue
        missing_required = set(("startTime", "bpm")) - marker.keys()
        if missing_required:
            errors.dropped.append(f"Missing required keys: {missing_required}")
            continue

        start_time = _seconds(marker["startTime"])
        if start_time is None:
            errors.dropped.append(
                f"startTime must be a number: {type(marker['startTime'])}"
            )
            continue
        if start_time in seen_start_times:
            errors.dropped.append(f"Duplicate startTime: {start_time}")
            continue
        seen_start_times.add(start_time)

        bpm = marker["bpm"]
        if isinstance(bpm, bool) or not isinstance(bpm, (float, int)):
            errors.dropped.append(f"bpm must be float or int: {type(bpm)}")
            continue

        normalized: TempoMarkerUpdate = {"startTime": start_time, "bpm": bpm}
        if "data" in marker:
            data = marker["data"]
            if data is None or isinstance(data, dict):
                normalized["data"] = data
            else:
                errors.dropped.append(f"data must be a dict or None: {type(data)}")
                continue
        normalized_tempomarkers.append(normalized)
    return normalized_tempomarkers, errors


def _normalize_tempo_range(value: object) -> TempoRange | None:
    """Normalize an analysis tempo range to one of Lexicon's dropdown presets.

    Parameters
    ----------
    value
        A preset id string, or a ``(min, max)`` tuple or list of ints whose
        ``"<min>_<max>"`` form is a preset id.

    Returns
    -------
    TempoRange | None
        One of ``"0_300"`` (Any), ``"58_115"``, ``"68_135"``, ``"78_155"``,
        ``"88_175"``, ``"98_195"``, ``"128_255"``, ``"180_300"`` (180+), or
        ``None`` when the input is not a preset.

    Notes
    -----
    Non-preset ranges such as ``"100_200"`` are rejected even though Lexicon's
    control handler accepts any ``"<min>_<max>"`` string: the value persists as
    a Lexicon setting, and the dropdown has no label to show for it. ``bool``
    members are rejected even though ``bool`` is a subclass of ``int``.
    """
    if isinstance(value, str):
        candidate = value
    elif isinstance(value, (tuple, list)) and len(value) == 2:
        low, high = value
        if isinstance(low, bool) or isinstance(high, bool):
            return None
        if not isinstance(low, int) or not isinstance(high, int):
            return None
        candidate = f"{low}_{high}"
    else:
        return None

    if candidate in TEMPO_RANGES:
        return cast(TempoRange, candidate)
    return None


class TrackUpdate(TypedDict, total=False):
    """Editable track dict used when updating track fields."""

    title: str
    artist: str
    albumTitle: str
    label: str
    remixer: str
    mix: str
    composer: str
    producer: str
    grouping: str
    lyricist: str
    comment: str
    key: str
    genre: str
    rating: int
    color: Color
    year: int
    playCount: int | str
    trackNumber: int
    energy: int | str
    danceability: int | str
    popularity: int | str
    happiness: int | str
    extra1: str
    extra2: str
    tags: list[int]
    tempomarkers: list[TempoMarkerUpdate]
    cuepoints: list[CuePointUpdate]
    incoming: bool
    archived: bool
