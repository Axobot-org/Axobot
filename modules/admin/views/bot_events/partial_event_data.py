import datetime
from typing import TypedDict

from modules.bot_events.data.dict_types import (EventData, EventEmojis,
                                                EventRewardCard,
                                                EventRewardCustom,
                                                EventRewardRole, EventType)
from modules.bot_events.data.event_emojis import EVENT_EMOJIS

from .common import TRANSLATION_LANGUAGES


class PartialEventData(TypedDict):
    "Represents data about a specific bot event"
    event_id: str
    begin: datetime.datetime | None
    end: datetime.datetime | None
    type: EventType | None
    banner_url: str | None
    theme_color: int | None
    objectives: list[EventRewardCard | EventRewardCustom | EventRewardRole]
    emojis: EventEmojis | None
    title_translations: dict[str, str]
    description_translations: dict[str, str]
    objective_descriptions: dict[str, dict[str, str]]


def get_event_issues(event: EventData | PartialEventData) -> list[str]:
    "List the missing or invalid fields preventing the event from being saved"
    issues: list[str] = []
    if event["type"] is None:
        issues.append("event type")
    if event["begin"] is None:
        issues.append("start date")
    if event["end"] is None:
        issues.append("end date")
    if event["begin"] is not None and event["end"] is not None and event["begin"] >= event["end"]:
        issues.append("start date must be before end date")
    if event["theme_color"] is None:
        issues.append("theme color")
    for lang, lang_name in TRANSLATION_LANGUAGES.items():
        if not event["title_translations"].get(lang):
            issues.append(f"{lang_name} title")
        if not event["description_translations"].get(lang):
            issues.append(f"{lang_name} description")
    if not event["objectives"]:
        issues.append("at least one objective")
    return issues


def to_complete_event(event: EventData | PartialEventData) -> EventData:
    "Convert the event into a complete EventData, or raise a ValueError if some fields are missing or invalid"
    if issues := get_event_issues(event):
        raise ValueError("Incomplete event: " + ", ".join(issues))
    begin, end, event_type, theme_color = event["begin"], event["end"], event["type"], event["theme_color"]
    # already checked by get_event_issues, but required for type narrowing
    assert begin is not None and end is not None and event_type is not None and theme_color is not None
    return {
        "event_id": event["event_id"],
        "begin": begin,
        "end": end,
        "type": event_type,
        "banner_url": event["banner_url"],
        "theme_color": theme_color,
        "objectives": event["objectives"],
        "emojis": EVENT_EMOJIS[event_type],
        "title_translations": event["title_translations"],
        "description_translations": event["description_translations"],
        "objective_descriptions": event["objective_descriptions"],
    }
