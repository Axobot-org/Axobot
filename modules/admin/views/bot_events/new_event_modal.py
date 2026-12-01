import re
from typing import TYPE_CHECKING

from discord import Interaction, ui

from .common import InteractionCallback
from .event_edit import EventEditView, PartialEventData

if TYPE_CHECKING:
    from core.bot_classes import Axobot

# the `event_id` SQL column only accepts ASCII characters
EVENT_ID_PATTERN = re.compile(r"[a-zA-Z0-9_-]+")


class NewEventModal(ui.Modal):
    """Modal for creating a new bot event."""

    text_input = ui.TextInput(label="Event ID", placeholder="april-2027", required=True, min_length=5, max_length=50)

    def __init__(self, bot: "Axobot", user_id: int, close: InteractionCallback):
        super().__init__(title="New Event")
        self.bot = bot
        self.user_id = user_id
        self.close_callback = close

    async def interaction_check(self, interaction: Interaction, /):
        return interaction.user.id == self.user_id

    async def on_error(self, interaction: Interaction, error: Exception, /):
        self.bot.dispatch("interaction_error", interaction, error)

    async def on_submit(self, interaction: Interaction, /):
        event_id = self.text_input.value.strip()
        if not EVENT_ID_PATTERN.fullmatch(event_id):
            await interaction.response.send_message(
                "The event ID can only contain letters, digits, dashes and underscores.", ephemeral=True
            )
            return
        if await self._event_exists(event_id):
            await interaction.response.send_message(
                f"An event with the ID `{event_id}` already exists.", ephemeral=True
            )
            return
        new_event: PartialEventData = {
            "event_id": event_id,
            "begin": None,
            "end": None,
            "type": None,
            "banner_url": None,
            "theme_color": None,
            "objectives": [],
            "emojis": None,
            "title_translations": {},
            "description_translations": {},
            "objective_descriptions": {}
        }
        view = EventEditView(self.bot, self.user_id, new_event, self.close_callback, is_new=True)
        await interaction.response.edit_message(view=view)

    async def _event_exists(self, event_id: str) -> bool:
        "Check if an event with the given ID already exists in the database"
        query = "SELECT 1 FROM `events_list` WHERE `event_id` = %s"
        async with self.bot.db_main.read(query, (event_id,), fetchone=True) as row:
            return bool(row)
