from typing import TYPE_CHECKING, Any

from discord import ButtonStyle, Colour, Interaction, SeparatorSpacing, ui

from modules.bot_events.data import EventData, parse_event

from .event_edit import EventEditView
from .new_event_modal import NewEventModal

if TYPE_CHECKING:
    from core.bot_classes import Axobot


class EventsListView(ui.LayoutView):
    """Main view for displaying the list of bot events and creation/edition buttons."""

    def __init__(self, bot: "Axobot", user_id: int):
        super().__init__(timeout=60*30) # 30 minutes timeout
        self.bot = bot
        self.user_id = user_id
        self._events: list[EventData] = []

    async def interaction_check(self, interaction: Interaction, /):
        return interaction.user.id == self.user_id

    async def on_error(self, interaction: Interaction, error: Exception, _item: ui.Item[Any], /):
        self.bot.dispatch("interaction_error", interaction, error)

    async def init(self):
        """Populate the list by fetching existing events from the database"""
        await self._fetch_events()
        await self._refresh_view()

    async def _refresh_view(self):
        "Rebuild the entire layout view with fresh data"
        self.clear_items()
        events_count = len(self._events)
        main = ui.Container(
            ui.TextDisplay(f"# Events list [{events_count}]"),
            ui.Separator(visible=False),
            accent_colour=Colour.blurple()
        )
        if self._events:
            for event in self._events:
                btn = ui.Button(
                    label="Edit", emoji="✏️", style=ButtonStyle.secondary, custom_id=f"edit:{event['event_id']}"
                )
                btn.callback = self._edit_event
                main.add_item(
                    ui.Section(
                        ui.TextDisplay(event["title_translations"]["en"]),
                        accessory=btn
                    )
                )
        else:
            main.add_item(
                ui.TextDisplay("No events found."),
            )
        main.add_item(
            ui.Separator(spacing=SeparatorSpacing.large, visible=False),
        )
        new_event_btn = ui.Button(label="Add new event", emoji="➕", style=ButtonStyle.primary)
        new_event_btn.callback = self._add_new_event
        main.add_item(
            ui.ActionRow(new_event_btn),
        )
        self.add_item(main)

    async def _fetch_events(self):
        """Fetch and parse the list of existing events from the databse"""
        self._events.clear()
        async with self.bot.db_main.read("""
            SELECT * FROM `events_list`
            WHERE `ends_on` > UTC_TIMESTAMP()
            ORDER BY `starts_on`
            LIMIT 5
        """) as rows:
            for row in rows:
                self._events.append(parse_event(row))

    async def _add_new_event(self, interaction: Interaction):
        """Handle the button click for adding a new event"""
        modal = NewEventModal(self.bot, interaction.user.id, self._on_subview_close)
        await interaction.response.send_modal(modal)

    async def _edit_event(self, interaction: Interaction):
        """Handle the button click for editing an existing event"""
        if not interaction.data or not (custom_id := interaction.data.get("custom_id")) or not custom_id.startswith("edit:"):
            await interaction.response.send_message("Invalid button.", ephemeral=True)
            return
        event_id = custom_id.split(":")[-1]
        event = next((known_event for known_event in self._events if known_event["event_id"] == event_id), None)
        if event is None:
            await interaction.response.send_message("Event not found.", ephemeral=True)
            return

        edit_view = EventEditView(self.bot, interaction.user.id, event, self._on_subview_close)
        await interaction.response.edit_message(view=edit_view)

    async def _on_subview_close(self, interaction: Interaction):
        """Go back to the events list, using the latest interaction of the subview (as the one that opened it may
        have expired), and a fresh list view (as this one may have timed out while the subview was open)"""
        list_view = EventsListView(self.bot, self.user_id)
        await list_view.init()
        await interaction.edit_original_response(view=list_view)
        self.stop()
