import datetime
from typing import TypedDict

from modules.bot_events.data.dict_types import (EventEmojis, EventRewardCard,
                                                EventRewardCustom,
                                                EventRewardRole, EventType)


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
