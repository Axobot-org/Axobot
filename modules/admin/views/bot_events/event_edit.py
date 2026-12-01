import datetime
import json
import urllib.parse as u
from typing import TYPE_CHECKING, Any, Awaitable, Callable, cast

from discord import (ButtonStyle, Colour, Interaction, MediaGalleryItem,
                     SelectOption, ui)
from discord.utils import format_dt
from mysql.connector.errors import IntegrityError

from core.views import TextInputModal
from modules.bot_events.data.dict_types import (EventData, EventRewardCard,
                                                EventRewardCustom,
                                                EventRewardRole, EventType)

from . import event_translations_edit, objectives_view
from .common import TRANSLATION_LANGUAGES, CancelButton, InteractionCallback
from .partial_event_data import (PartialEventData, get_event_issues,
                                 to_complete_event)

if TYPE_CHECKING:
    from core.bot_classes import Axobot

class EventEditView(ui.LayoutView):
    """View for editing a specific bot event."""

    def __init__(self, bot: "Axobot", user_id: int, event: EventData | PartialEventData, close: InteractionCallback,
                 is_new: bool = False):
        super().__init__(timeout=60*30) # 30 minutes timeout
        self.bot = bot
        self.user_id = user_id
        self.event = event
        self.close_callback = close
        self.is_new = is_new
        self._refresh_view()

    async def interaction_check(self, interaction: Interaction, /):
        return interaction.user.id == self.user_id

    async def on_error(self, interaction: Interaction, error: Exception, _item: ui.Item[Any], /):
        self.bot.dispatch("interaction_error", interaction, error)

    def _refresh_view(self):
        "Rebuild the entire layout view with fresh data"
        self.clear_items()
        event_title = self.event['title_translations'].get('en', self.event['event_id'])
        event_colour = self.event.get('theme_color') or Colour.blurple().value
        main = ui.Container(
            ui.TextDisplay(f"## Editing event: {event_title}"),
            ui.Separator(visible=False),
            _EventTypeSelect(default=self.event["type"], edit_callback=self._update_event_type),
            _DateField("Start date", self.event['begin'], self._update_start_date),
            _DateField("End date", self.event['end'], self._update_end_date),
            _BannerUrlField(default=self.event["banner_url"], edit_callback=self._update_banner_url),
            _ThemeColorField(default=self.event["theme_color"], edit_callback=self._update_colour),
            _TranslationsField(self.bot, self.user_id, self.event, self._update_translations, self._refresh_and_edit),
            _ObjectivesField(self.bot, self.user_id, self.event, self._update_events, self._refresh_and_edit),
            ui.Separator(visible=False),
            accent_colour=Colour(event_colour)
        )
        if banner_url := self.event["banner_url"]:
            main.add_item(
                ui.MediaGallery(MediaGalleryItem(banner_url))
            )
            main.add_item(ui.Separator(visible=False))
        main.add_item(
            ui.ActionRow(
                CancelButton(self.close_callback),
                _SaveButton(self._save, disabled=bool(get_event_issues(self.event)))
            )
        )
        self.add_item(main)

    async def _save(self, interaction: Interaction):
        "Save the event into the database, then go back to the events list"
        try:
            await self._save_into_database()
        except IntegrityError:
            # the event ID has been taken since the creation modal was submitted
            await interaction.followup.send(
                f"An event with the ID `{self.event['event_id']}` already exists.", ephemeral=True
            )
            return
        await interaction.followup.send(f"Event `{self.event['event_id']}` saved successfully", ephemeral=True)
        await self.close_callback(interaction)
        self.stop()

    async def _save_into_database(self):
        "Insert the event into the database if it's new, or update the existing row"
        event = to_complete_event(self.event)
        args = {
            "event_id": event["event_id"],
            "starts_on": event["begin"].astimezone(datetime.UTC).date(),
            "ends_on": event["end"].astimezone(datetime.UTC).date(),
            "event_type": event["type"],
            "banner_url": event["banner_url"],
            "theme_color": event["theme_color"],
            "objectives": json.dumps(event["objectives"], ensure_ascii=False),
            "title_translations": json.dumps(event["title_translations"], ensure_ascii=False),
            "description_translations": json.dumps(event["description_translations"], ensure_ascii=False),
            "objective_descriptions": json.dumps(event["objective_descriptions"], ensure_ascii=False),
        }
        if self.is_new:
            query = """
                INSERT INTO `events_list` (
                    `event_id`, `starts_on`, `ends_on`, `event_type`, `banner_url`, `theme_color`, `objectives`,
                    `title_translations`, `description_translations`, `objective_descriptions`
                ) VALUES (
                    %(event_id)s, %(starts_on)s, %(ends_on)s, %(event_type)s, %(banner_url)s, %(theme_color)s,
                    %(objectives)s, %(title_translations)s, %(description_translations)s, %(objective_descriptions)s
                )
            """
        else:
            query = """
                UPDATE `events_list` SET
                    `starts_on` = %(starts_on)s,
                    `ends_on` = %(ends_on)s,
                    `event_type` = %(event_type)s,
                    `banner_url` = %(banner_url)s,
                    `theme_color` = %(theme_color)s,
                    `objectives` = %(objectives)s,
                    `title_translations` = %(title_translations)s,
                    `description_translations` = %(description_translations)s,
                    `objective_descriptions` = %(objective_descriptions)s
                WHERE `event_id` = %(event_id)s
            """
        async with self.bot.db_main.write(query, args):
            pass

    async def _update_start_date(self, interaction: Interaction, new_value: datetime.datetime | None):
        if new_value:
            self.event["begin"] = new_value
            await self._refresh_and_edit(interaction)

    async def _update_end_date(self, interaction: Interaction, new_value: datetime.datetime | None):
        if new_value:
            self.event["end"] = new_value
            await self._refresh_and_edit(interaction)

    async def _update_event_type(self, interaction: Interaction, new_value: EventType):
        if self.event["type"] == new_value:
            return
        self.event["type"] = new_value
        await self._refresh_and_edit(interaction)

    async def _update_banner_url(self, interaction: Interaction, new_value: str | None):
        self.event["banner_url"] = new_value
        await self._refresh_and_edit(interaction)

    async def _update_colour(self, interaction: Interaction, new_value: int | None):
        if new_value is not None:
            self.event["theme_color"] = new_value
        await self._refresh_and_edit(interaction)

    async def _update_events(self, interaction: Interaction,
            objectives: list[EventRewardCard | EventRewardCustom | EventRewardRole],
            objective_descriptions: dict[str, dict[str, str]]):
        self.event["objectives"] = objectives
        self.event["objective_descriptions"].update(objective_descriptions)
        await self._refresh_and_edit(interaction)

    async def _update_translations(self, interaction: Interaction, titles: event_translations_edit.Translations,
                                   descriptions: event_translations_edit.Translations):
        for event_translations, new_translations in (
            (self.event["title_translations"], titles),
            (self.event["description_translations"], descriptions),
        ):
            for lang, value in new_translations.items():
                if value:
                    event_translations[lang] = value
                else:
                    event_translations.pop(lang, None)
        await self._refresh_and_edit(interaction)

    async def _refresh_and_edit(self, interaction: Interaction):
        self._refresh_view()
        if interaction.response.is_done():
            await interaction.edit_original_response(view=self)
        else:
            await interaction.response.edit_message(view=self)


class _DateField(ui.Section["EventEditView"]):
    def __init__(
        self, text: str, default: datetime.datetime | None,
            edit_callback: Callable[[Interaction, datetime.datetime | None], Awaitable[None]]
    ):
        self.text = text
        self.default = default
        self.edit_callback = edit_callback
        edit_btn = ui.Button(
            label="Edit", emoji="✏️", style=ButtonStyle.secondary
        )
        edit_btn.callback = self._open_edition_modal
        super().__init__(
            f"**{text}:** {format_dt(default) if default else ''}",
            accessory=edit_btn
        )

    async def _open_edition_modal(self, interaction: Interaction):
        modal = TextInputModal(
            title=f"Edit {self.text.lower()}",
            label="Enter the new value (YYYY-MM-DD)",
            placeholder="YYYY-MM-DD",
            default=self.default.strftime("%Y-%m-%d") if self.default else "",
            min_length=10,
            max_length=10,
            success_message=f"{self.text} updated successfully",
        )
        await interaction.response.send_modal(modal)
        await modal.wait()
        if modal.response_interaction:
            try:
                new_date = datetime.datetime.strptime(modal.value, "%Y-%m-%d").replace(tzinfo=datetime.UTC)
            except ValueError:
                await interaction.followup.send(
                    f"Invalid date format for {self.text.lower()}. Please use YYYY-MM-DD.",
                    ephemeral=True
                )
                new_date = None
            await self.edit_callback(interaction, new_date)

class _EventTypeSelect(ui.ActionRow["EventEditView"]):
    def __init__(self, default: str | None,
            edit_callback: Callable[[Interaction, EventType], Awaitable[None]]):
        self.edit_callback = edit_callback
        options: dict[EventType, str] = {
            "blurple": "Collect items every hour only",
            "halloween": "Collect items every hour only",
            "fish": "Collect items through random reactions only",
            "christmas": "Collect new items every day of December and with random reactions"
        }
        self.selector = ui.Select(
            placeholder="Select an event type",
            options=[
                SelectOption(
                    label=value.title(),
                    value=value,
                    description=description,
                    default=(default == value)
                ) for value, description in options.items()
            ]
        )
        self.selector.callback = self._on_change
        super().__init__(self.selector)

    async def _on_change(self, interaction: Interaction):
        await interaction.response.defer()
        await self.edit_callback(interaction, cast(EventType, self.selector.values[0]))

class _BannerUrlField(ui.Section["EventEditView"]):
    def __init__(self, default: str | None, edit_callback: Callable[[Interaction, str | None], Awaitable[None]]):
        self.default = default
        self.edit_callback = edit_callback
        edit_btn = ui.Button(
            label="Edit", emoji="✏️", style=ButtonStyle.secondary
        )
        edit_btn.callback = self._open_edition_modal
        super().__init__(
            f"Banner URL: {default or ''}",
            accessory=edit_btn
        )

    async def _open_edition_modal(self, interaction: Interaction):
        modal = TextInputModal(
            title="Edit Banner",
            label="Enter the new URL",
            placeholder="https://...",
            default=self.default or "",
            min_length=0,
            max_length=200,
            success_message="Banner URL updated successfully",
        )
        await interaction.response.send_modal(modal)
        await modal.wait()
        if modal.response_interaction:
            if not modal.value:
                await self.edit_callback(interaction, None)
                return
            try:
                parsed_url = u.urlsplit(modal.value)
                if (
                    parsed_url.scheme != "https"
                    or parsed_url.hostname not in {"zrunner.me", "cdn.discordapp.com"}
                    or not parsed_url.path.endswith((".png", ".jpg", ".webp", ".webm", ".gif"))
                ):
                    raise ValueError
                new_url = modal.value
            except ValueError:
                await interaction.followup.send(
                    "Invalid URL provided",
                    ephemeral=True
                )
                new_url = None
            await self.edit_callback(interaction, new_url)

class _ThemeColorField(ui.Section["EventEditView"]):
    def __init__(self, default: int | None, edit_callback: Callable[[Interaction, int | None], Awaitable[None]]):
        self.default = default
        self.formated_color = f"#{self.default:06X}" if self.default is not None else ""
        self.edit_callback = edit_callback
        edit_btn = ui.Button(
            label="Edit", emoji="✏️", style=ButtonStyle.secondary
        )
        edit_btn.callback = self._open_edition_modal
        super().__init__(f"Theme Color: {self.formated_color}", accessory=edit_btn)

    async def _open_edition_modal(self, interaction: Interaction):
        modal = TextInputModal(
            title="Edit Theme Color",
            label="Enter the new color",
            placeholder="#RRGGBB",
            default=self.formated_color,
            min_length=4,
            max_length=7,
            success_message="Theme color updated successfully",
        )
        await interaction.response.send_modal(modal)
        await modal.wait()
        if modal.response_interaction:
            try:
                parsed_color = int(modal.value.lstrip("#"), 16)
                if parsed_color < 0 or parsed_color > 0xFFFFFF:
                    raise ValueError
            except ValueError:
                await interaction.followup.send(
                    "Invalid color",
                    ephemeral=True
                )
                parsed_color = None
            await self.edit_callback(interaction, parsed_color)

class _ObjectivesField(ui.Section["EventEditView"]):
    def __init__(self, bot: "Axobot", user_id: int, event: EventData | PartialEventData,
                 edit_callback: objectives_view.EditFunction, cancel_callback: InteractionCallback):
        self.bot = bot
        self.user_id = user_id
        self.event = event
        self.edit_callback = edit_callback
        self.cancel_callback = cancel_callback
        edit_btn = ui.Button(
            label="Edit", emoji="✏️", style=ButtonStyle.secondary
        )
        edit_btn.callback = self._open_edition_view
        super().__init__(*self._get_labels(), accessory=edit_btn)

    def _get_labels(self) -> list[str]:
        count = len(self.event['objectives'])
        if count == 0:
            return ["No objectives"]
        objectives_texts: list[str] = []
        for obj in self.event["objectives"]:
            obj_line = f"- {obj['points']}pts: "
            if description := self.event['objective_descriptions'].get('en', {}).get(str(obj['points'])):
                obj_line += (description[:70] + '…') if len(description) > 70 else description
            else:
                obj_line = obj["reward_type"]
            objectives_texts.append(obj_line)
        return [
            f"### {count} objective{'s' if count != 1 else ''}",
            "\n".join(objectives_texts)
        ]

    async def _open_edition_view(self, interaction: Interaction):
        view = objectives_view.ObjectivesEditView(
            self.bot,
            self.user_id,
            self.event,
            self.edit_callback,
            self.cancel_callback
        )
        await interaction.response.edit_message(view=view)
        await view.wait()

class _TranslationsField(ui.Section["EventEditView"]):
    def __init__(self, bot: "Axobot", user_id: int, event: EventData | PartialEventData,
                 save_callback: event_translations_edit.SaveFunction, cancel_callback: InteractionCallback):
        self.bot = bot
        self.user_id = user_id
        self.event = event
        self.save_callback = save_callback
        self.cancel_callback = cancel_callback
        edit_btn = ui.Button(
            label="Edit", emoji="✏️", style=ButtonStyle.secondary
        )
        edit_btn.callback = self._open_edition_view
        super().__init__(*self._get_labels(), accessory=edit_btn)

    def _get_labels(self) -> list[str]:
        lines: list[str] = []
        for lang, lang_name in TRANSLATION_LANGUAGES.items():
            title = self.event["title_translations"].get(lang) or "*No title*"
            description = self.event["description_translations"].get(lang)
            if description:
                description = description.replace("\n", " ")
                description = (description[:70] + "…") if len(description) > 70 else description
            else:
                description = "*No description*"
            lines.append(f"- {lang_name}: **{title}** - {description}")
        return [
            "### Translations",
            "\n".join(lines)
        ]

    async def _open_edition_view(self, interaction: Interaction):
        view = event_translations_edit.TranslationsEditView(
            self.bot,
            self.user_id,
            self.event,
            self.save_callback,
            self.cancel_callback
        )
        await interaction.response.edit_message(view=view)


class _SaveButton(ui.Button["EventEditView"]):
    def __init__(self, callback: InteractionCallback, *, disabled: bool):
        super().__init__(label="Save", style=ButtonStyle.green, disabled=disabled)
        self._save_callback = callback

    async def callback(self, interaction: Interaction):
        await interaction.response.defer()
        # the callback stops the view itself, only if the save succeeded
        await self._save_callback(interaction)
