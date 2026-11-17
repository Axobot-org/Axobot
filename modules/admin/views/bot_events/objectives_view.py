from copy import deepcopy
from typing import TYPE_CHECKING, Any, Coroutine, Literal, Protocol, cast

from discord import ButtonStyle, Colour, Guild, Interaction, SelectOption, ui

from core.bot_classes.consts import SUPPORT_GUILD_ID
from modules.bot_events.data.dict_types import (EventData, EventRewardCard,
                                                EventRewardCustom,
                                                EventRewardRole)

from .objective_edit import ObjectiveEditView
from .partial_event_data import PartialEventData

if TYPE_CHECKING:
    from core.bot_classes import Axobot

_Objective = EventRewardCard | EventRewardCustom | EventRewardRole
_Translations = dict[str, dict[str, str]]
_RewardType = Literal["custom", "rankcard", "role"]

class EditFunction(Protocol):
    def __call__(
        self,
        interaction: Interaction,
        objectives: list[_Objective],
        objective_descriptions: _Translations,
    ) -> Coroutine[None, None, None]: ...

class CloseFunction(Protocol):
    def __call__(self, interaction: Interaction) -> Coroutine[None, None, None]: ...

class _ObjectiveSaveFunction(Protocol):
    def __call__(
        self,
        interaction: Interaction,
        index: int | None,
        objective: _Objective,
        descriptions: dict[str, str | None],
    ) -> Coroutine[None, None, None]: ...


class ObjectivesEditView(ui.LayoutView):
    """View for editing a specific bot event."""

    def __init__(self, bot: "Axobot", user_id: int, event: EventData | PartialEventData, edit_callback: EditFunction,
                 cancel_callback: CloseFunction):
        super().__init__(timeout=60*30)  # 30 minutes timeout
        self.bot = bot
        self.user_id = user_id
        self.event = deepcopy(event)
        self.edit_callback = edit_callback
        self.cancel_callback = cancel_callback
        self.guild = self.bot.get_guild(SUPPORT_GUILD_ID.id)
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
            ui.TextDisplay(f"## Editing event objectives: {event_title}"),
            ui.Separator(visible=False),
            accent_colour=Colour(event_colour)
        )
        for index, objective in enumerate(self.event['objectives']):
            main.add_item(_ObjectiveSection(
                self.bot,
                self.user_id,
                self.guild,
                self.event,
                index,
                objective,
                self._save_objective,
                self._refresh_and_edit,
            ))
        main.add_item(ui.Separator(visible=False))
        if len(self.event['objectives']) < 5:
            main.add_item(
                _NewObjectiveSelect(
                    self.bot,
                    self.user_id,
                    self.guild,
                    self.event,
                    self._save_objective,
                    self._refresh_and_edit,
                )
            )
            main.add_item(ui.Separator(visible=False))
        main.add_item(
            ui.ActionRow(
                _CancelButton(self.cancel_callback),
                _SaveButton(self.event, self.edit_callback)
            )
        )
        self.add_item(main)

    async def _save_objective(self, interaction: Interaction, index: int | None, objective: _Objective,
                              descriptions: dict[str, str | None]):
        """Add (if index is None) or replace an objective in memory, move its descriptions to its new points
        threshold, and refresh the view"""
        new_key = str(objective["points"])
        if index is None:
            old_key = None
            self.event["objectives"].append(objective)
        else:
            old_key = str(self.event["objectives"][index]["points"])
            self.event["objectives"][index] = objective
        all_descriptions = self.event["objective_descriptions"]
        for lang in all_descriptions.keys() | descriptions.keys():
            lang_translations = all_descriptions.setdefault(lang, {})
            old_value = lang_translations.pop(old_key, None) if old_key else None
            new_value = descriptions[lang] if lang in descriptions else old_value
            if new_value:
                lang_translations[new_key] = new_value
        self.event["objectives"].sort(key=lambda obj: obj["points"])
        await self._refresh_and_edit(interaction)

    async def _refresh_and_edit(self, interaction: Interaction):
        self._refresh_view()
        await interaction.edit_original_response(view=self)


def _build_objective_view(bot: "Axobot", user_id: int, guild: Guild | None, event: EventData | PartialEventData,
                          index: int | None, objective: _Objective, save_callback: _ObjectiveSaveFunction,
                          cancel_callback: CloseFunction) -> ObjectiveEditView:
    "Build the edition view for an existing objective (at the given index), or a new one (if index is None)"
    points_key = str(objective["points"])
    descriptions: dict[str, str | None] = {
        lang: translations.get(points_key)
        for lang, translations in event["objective_descriptions"].items()
    } if index is not None else {}
    required_points = {
        obj["points"]
        for i, obj in enumerate(event["objectives"])
        if i != index
    }

    async def on_save(interaction: Interaction, objective: _Objective, descriptions: dict[str, str | None]):
        await save_callback(interaction, index, objective, descriptions)

    return ObjectiveEditView(
        bot,
        user_id,
        guild,
        objective,
        descriptions,
        required_points,
        event.get("theme_color"),
        on_save,
        cancel_callback,
        is_new=index is None,
    )


class _ObjectiveSection(ui.Section["ObjectivesEditView"]):
    def __init__(self, bot: "Axobot", user_id: int, guild: Guild | None, event: EventData | PartialEventData,
                 index: int, objective: _Objective, save_callback: _ObjectiveSaveFunction,
                 cancel_callback: CloseFunction):
        self.bot = bot
        self.user_id = user_id
        self.guild = guild
        self.event = event
        self.index = index
        self.objective = objective
        self.save_callback = save_callback
        self.cancel_callback = cancel_callback
        edit_btn = ui.Button(
            label="Edit", emoji="✏️", style=ButtonStyle.secondary
        )
        edit_btn.callback = self._open_edition_view
        super().__init__(*self._get_labels(), accessory=edit_btn)

    def _get_labels(self) -> list[str]:
        labels = [
            f"## At {self.objective['points']}pts"
        ]
        if self.objective["reward_type"] == "custom":
            labels.append("Custom reward")
        elif self.objective["reward_type"] == "rankcard":
            labels.append(f"Grant card {self.objective['rank_card']}")
        elif self.objective["reward_type"] == "role":
            role_id = self.objective['role_id']
            if self.guild and (role := self.guild.get_role(role_id)):
                role_name = role.name
            else:
                role_name = role_id
            labels.append(f"Grant role {role_name}")
        if min_date := self.objective.get("min_date"):
            labels.append(f"Only available from {min_date}")
        return labels

    async def _open_edition_view(self, interaction: Interaction):
        view = _build_objective_view(
            self.bot,
            self.user_id,
            self.guild,
            self.event,
            self.index,
            self.objective,
            self.save_callback,
            self.cancel_callback,
        )
        await interaction.response.edit_message(view=view)


class _NewObjectiveSelect(ui.ActionRow["ObjectivesEditView"]):
    def __init__(self, bot: "Axobot", user_id: int, guild: Guild | None, event: EventData | PartialEventData,
                 save_callback: _ObjectiveSaveFunction, cancel_callback: CloseFunction):
        self.bot = bot
        self.user_id = user_id
        self.guild = guild
        self.event = event
        self.save_callback = save_callback
        self.cancel_callback = cancel_callback
        options: dict[_RewardType, str] = {
            "custom": "A reward handled manually",
            "rankcard": "Unlock a rank card",
            "role": "Grant a role in the support server",
        }
        self.selector = ui.Select(
            placeholder="➕ Add a new objective",
            options=[
                SelectOption(label=value.title(), value=value, description=description)
                for value, description in options.items()
            ]
        )
        self.selector.callback = self._on_select
        super().__init__(self.selector)

    async def _on_select(self, interaction: Interaction):
        reward_type = cast(_RewardType, self.selector.values[0])
        objective: _Objective
        if reward_type == "rankcard":
            objective = {"points": 0, "reward_type": "rankcard", "rank_card": "", "min_date": None}
        elif reward_type == "role":
            objective = {"points": 0, "reward_type": "role", "role_id": 0, "min_date": None}
        else:
            objective = {"points": 0, "reward_type": "custom"}
        view = _build_objective_view(
            self.bot,
            self.user_id,
            self.guild,
            self.event,
            None,
            objective,
            self.save_callback,
            self.cancel_callback,
        )
        await interaction.response.edit_message(view=view)


class _CancelButton(ui.Button["ObjectivesEditView"]):
    def __init__(self, callback: CloseFunction):
        super().__init__(label="Cancel", style=ButtonStyle.gray)
        self._close_callback = callback

    async def callback(self, interaction: Interaction):
        await interaction.response.defer()
        await self._close_callback(interaction)
        if self.view:
            self.view.stop()

class _SaveButton(ui.Button["ObjectivesEditView"]):
    def __init__(self, event: EventData | PartialEventData, callback: EditFunction):
        super().__init__(label="Save", style=ButtonStyle.green)
        self.event = event
        self._save_callback = callback

    async def callback(self, interaction: Interaction):
        await self._save_callback(interaction, self.event["objectives"], self.event["objective_descriptions"])
        if self.view:
            self.view.stop()
