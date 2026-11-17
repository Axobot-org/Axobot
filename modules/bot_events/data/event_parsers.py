import datetime
import json
from typing import cast

from core.type_utils import AnyDict

from .dict_types import (EventData, EventRewardCard, EventRewardCustom,
                         EventRewardRole, EventType)
from .event_emojis import EVENT_EMOJIS


def parse_event(row: AnyDict) -> EventData:
    event_type = cast(EventType, row["event_type"])
    return {
        "event_id": row["event_id"],
        "begin": _ensure_utc_datetime(row["starts_on"]),
        "end": _ensure_utc_datetime(row["ends_on"]),
        "type": event_type,
        "banner_url": row["banner_url"],
        "theme_color": row["theme_color"],
        "objectives": cast(
            list[EventRewardCard | EventRewardCustom | EventRewardRole],
            _parse_json_column(row["objectives"], "objectives", list),
        ),
        "title_translations": cast(
            dict[str, str],
            _parse_json_column(row["title_translations"], "title_translations", dict),
        ),
        "description_translations": cast(
            dict[str, str],
            _parse_json_column(
                row["description_translations"], "description_translations", dict
            ),
        ),
        "objective_descriptions": cast(
            dict[str, dict[str, str]],
            _parse_json_column(
                row["objective_descriptions"], "objective_descriptions", dict
            ),
        ),
        "emojis": EVENT_EMOJIS[event_type],
    }


def _parse_json_column(value: object, column_name: str, expected_type: type) -> object:
    "Decode a JSON column and ensure it has the expected top-level type"
    if isinstance(value, (str, bytes, bytearray)):
        value = json.loads(value)
    if not isinstance(value, expected_type):
        raise TypeError(
            f"Expected {column_name} to contain {expected_type.__name__}, "
            f"got {type(value).__name__}"
        )
    return value


def _ensure_utc_datetime(value: datetime.date | datetime.datetime) -> datetime.datetime:
    "Convert a SQL DATE or DATETIME value to a timezone-aware UTC datetime"
    if isinstance(value, datetime.datetime):
        return value.astimezone(datetime.UTC) # TODO: check if we should use this or replace(tzinfo=UTC)
    return datetime.datetime.combine(value, datetime.time.min, tzinfo=datetime.UTC)
