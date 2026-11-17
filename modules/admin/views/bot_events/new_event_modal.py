from typing import TYPE_CHECKING

from discord import Interaction, ui

from .event_edit import CloseFunction, EventEditView, PartialEventData

if TYPE_CHECKING:
    from core.bot_classes import Axobot


class NewEventModal(ui.Modal):
    """Modal for creating a new bot event."""

    text_input = ui.TextInput(label="Event ID", placeholder="april-2027", required=True, min_length=5, max_length=50)

    def __init__(self, bot: "Axobot", user_id: int, close: CloseFunction):
        super().__init__(title="New Event")
        self.bot = bot
        self.user_id = user_id
        self.close_callback = close

    async def interaction_check(self, interaction: Interaction, /):
        return interaction.user.id == self.user_id

    async def on_error(self, interaction: Interaction, error: Exception, /):
        self.bot.dispatch("interaction_error", interaction, error)

    async def on_submit(self, interaction: Interaction, /):
        event_id = self.text_input.value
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
        view = EventEditView(self.bot, self.user_id, new_event, self.close_callback)
        await interaction.response.edit_message(view=view)
