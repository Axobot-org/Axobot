from typing import TYPE_CHECKING, Any, Awaitable, Protocol

from discord import Colour, Interaction, ui

from modules.bot_events.data.dict_types import EventData

from .common import (TRANSLATION_LANGUAGES, CancelButton, InteractionCallback,
                     SaveButton, TextField)
from .partial_event_data import PartialEventData

if TYPE_CHECKING:
    from core.bot_classes import Axobot

Translations = dict[str, str | None]

TITLE_MAX_LENGTH = 50
DESCRIPTION_MAX_LENGTH = 800


class SaveFunction(Protocol):
    """Callback for saving translations."""
    def __call__(
        self,
        interaction: Interaction,
        titles: Translations,
        descriptions: Translations,
    ) -> Awaitable[None]: ...


class TranslationsEditView(ui.LayoutView):
    """View for editing the title and description translations of a bot event.
    Changes are only sent back to the parent view when the user clicks on Save."""

    def __init__(self, bot: "Axobot", user_id: int, event: EventData | PartialEventData,
                 save_callback: SaveFunction, cancel_callback: InteractionCallback):
        super().__init__(timeout=60*30)  # 30 minutes timeout
        self.bot = bot
        self.user_id = user_id
        self.event_id = event["event_id"]
        self.theme_color = event["theme_color"]
        self.titles: Translations = {
            lang: event["title_translations"].get(lang) for lang in TRANSLATION_LANGUAGES
        }
        self.descriptions: Translations = {
            lang: event["description_translations"].get(lang) for lang in TRANSLATION_LANGUAGES
        }
        self.save_callback = save_callback
        self.cancel_callback = cancel_callback
        self._refresh_view()

    async def interaction_check(self, interaction: Interaction, /):
        return interaction.user.id == self.user_id

    async def on_error(self, interaction: Interaction, error: Exception, _item: ui.Item[Any], /):
        self.bot.dispatch("interaction_error", interaction, error)

    def _refresh_view(self):
        "Rebuild the entire layout view with fresh data"
        self.clear_items()
        event_title = self.titles.get("en") or self.event_id
        main = ui.Container(
            ui.TextDisplay(f"## Editing event translations: {event_title}"),
            accent_colour=Colour(self.theme_color or Colour.blurple().value)
        )
        for lang, lang_name in TRANSLATION_LANGUAGES.items():
            main.add_item(ui.Separator(visible=False))
            main.add_item(self._create_field(self.titles, lang, f"{lang_name} title", TITLE_MAX_LENGTH))
            main.add_item(
                self._create_field(self.descriptions, lang, f"{lang_name} description", DESCRIPTION_MAX_LENGTH)
            )
        main.add_item(ui.Separator(visible=False))
        main.add_item(
            ui.ActionRow(
                CancelButton(self.cancel_callback),
                SaveButton(self._save),
            )
        )
        self.add_item(main)

    def _create_field(self, translations: Translations, lang: str, label: str, max_length: int):
        async def edit_callback(interaction: Interaction, value: str | None):
            translations[lang] = value
            await self._refresh_and_edit(interaction)

        return TextField(
            label=label,
            display_value=translations.get(lang),
            modal_label=f"Enter the {label.lower()}",
            placeholder="Leave empty to remove the translation",
            min_length=0,
            max_length=max_length,
            parser=lambda value: value.strip() or None,
            edit_callback=edit_callback,
        )

    async def _save(self, interaction: Interaction):
        await self.save_callback(interaction, self.titles, self.descriptions)

    async def _refresh_and_edit(self, interaction: Interaction):
        self._refresh_view()
        await interaction.edit_original_response(view=self)
