import datetime
from copy import deepcopy
from typing import (TYPE_CHECKING, Any, Awaitable, Callable, Coroutine,
                    Generic, Protocol, TypeVar)

from discord import ButtonStyle, Colour, Guild, Interaction, ui

from core.enums import RankCardsFlag
from core.views import TextInputModal
from modules.bot_events.data.dict_types import (EventRewardCard,
                                                EventRewardCustom,
                                                EventRewardRole)

if TYPE_CHECKING:
    from core.bot_classes import Axobot

_Objective = EventRewardCard | EventRewardCustom | EventRewardRole
_ObjectiveDescriptions = dict[str, str | None]

DESCRIPTION_LANGUAGES = {
    "en": "🇬🇧 English",
    "fr": "🇫🇷 French",
}
DESCRIPTION_MAX_LENGTH = 100

T = TypeVar("T")


class SaveFunction(Protocol):
    def __call__(
        self,
        interaction: Interaction,
        objective: _Objective,
        descriptions: _ObjectiveDescriptions,
    ) -> Coroutine[None, None, None]: ...


class CancelFunction(Protocol):
    def __call__(self, interaction: Interaction) -> Coroutine[None, None, None]: ...


class ObjectiveEditView(ui.LayoutView):
    """View for editing a single objective of a bot event.
    Changes are only sent back to the parent view when the user clicks on Save."""

    def __init__(self, bot: "Axobot", user_id: int, guild: Guild | None, objective: _Objective,
                 descriptions: _ObjectiveDescriptions, required_points: set[int], theme_color: int | None,
                 save_callback: SaveFunction, cancel_callback: CancelFunction, is_new: bool = False):
        super().__init__(timeout=60*30)  # 30 minutes timeout
        self.bot = bot
        self.user_id = user_id
        self.guild = guild
        self.objective = deepcopy(objective)
        self.descriptions = {lang: descriptions.get(lang) for lang in DESCRIPTION_LANGUAGES}
        self.required_points = required_points
        self.theme_color = theme_color
        self.save_callback = save_callback
        self.cancel_callback = cancel_callback
        self.is_new = is_new
        self._refresh_view()

    async def interaction_check(self, interaction: Interaction, /):
        return interaction.user.id == self.user_id

    async def on_error(self, interaction: Interaction, error: Exception, _item: ui.Item[Any], /):
        self.bot.dispatch("interaction_error", interaction, error)

    def _refresh_view(self):
        "Rebuild the entire layout view with fresh data"
        self.clear_items()
        reward_type = self.objective["reward_type"]
        title = "New objective" if self.is_new else "Editing objective"
        points = self.objective["points"]
        main = ui.Container(
            ui.TextDisplay(f"## {title}: {reward_type} reward"),
            ui.Separator(visible=False),
            _TextField(
                label="Points threshold",
                display_value=str(points) if points > 0 else None,
                modal_label="Enter the number of points required",
                placeholder="100",
                min_length=1,
                max_length=6,
                parser=self._parse_points,
                edit_callback=self._update_points,
            ),
            accent_colour=Colour(self.theme_color or Colour.blurple().value)
        )
        for lang, lang_name in DESCRIPTION_LANGUAGES.items():
            main.add_item(self._create_description_field(lang, lang_name))
        if self.objective["reward_type"] == "role":
            main.add_item(self._create_role_field(self.objective))
        elif self.objective["reward_type"] == "rankcard":
            main.add_item(self._create_rankcard_field(self.objective))
        if self.objective["reward_type"] in {"role", "rankcard"}:
            main.add_item(self._create_min_date_field())
        main.add_item(ui.Separator(visible=False))
        main.add_item(
            ui.ActionRow(
                _CancelButton(self.cancel_callback),
                _SaveButton(self._save, disabled=not self._is_complete()),
            )
        )
        self.add_item(main)

    def _is_complete(self) -> bool:
        "Check that every required field has been filled, so the objective can be saved"
        if self.objective["points"] <= 0:
            return False
        if self.objective["reward_type"] == "role":
            return self.objective["role_id"] != 0
        if self.objective["reward_type"] == "rankcard":
            return bool(self.objective["rank_card"])
        return True

    def _create_description_field(self, lang: str, lang_name: str):
        async def edit_callback(interaction: Interaction, value: str | None):
            self.descriptions[lang] = value
            await self._refresh_and_edit(interaction)

        return _TextField(
            label=f"{lang_name} description",
            display_value=self.descriptions.get(lang),
            modal_label=f"Enter the {lang_name.lower()} description",
            placeholder="Leave empty to remove the description",
            min_length=0,
            max_length=DESCRIPTION_MAX_LENGTH,
            parser=lambda value: value.strip() or None,
            edit_callback=edit_callback,
        )

    def _create_role_field(self, objective: EventRewardRole):
        role_id = objective["role_id"]
        if role_id == 0:
            display_value = None
        elif self.guild and (role := self.guild.get_role(role_id)):
            display_value = f"{role.name} (`{role_id}`)"
        else:
            display_value = f"`{role_id}` (unknown role)"

        async def edit_callback(interaction: Interaction, value: int):
            objective["role_id"] = value
            await self._refresh_and_edit(interaction)

        return _TextField(
            label="Role",
            display_value=display_value,
            default=str(role_id) if role_id else "",
            modal_label="Enter the role ID",
            placeholder=None,
            min_length=15,
            max_length=21,
            parser=self._parse_role_id,
            edit_callback=edit_callback,
        )

    def _create_rankcard_field(self, objective: EventRewardCard):
        async def edit_callback(interaction: Interaction, value: str):
            objective["rank_card"] = value
            await self._refresh_and_edit(interaction)

        return _TextField(
            label="Rank card",
            display_value=f"`{objective['rank_card']}`" if objective["rank_card"] else None,
            default=objective["rank_card"],
            modal_label="Enter the rank card ID",
            placeholder=list(RankCardsFlag.FLAGS.values())[-1],
            min_length=1,
            max_length=50,
            parser=self._parse_rankcard,
            edit_callback=edit_callback,
        )

    def _create_min_date_field(self):
        async def edit_callback(interaction: Interaction, value: str | None):
            if self.objective["reward_type"] != "custom":
                self.objective["min_date"] = value
            await self._refresh_and_edit(interaction)

        return _TextField(
            label="Minimum unlock date",
            display_value=self.objective.get("min_date"),
            modal_label="Enter the date (YYYY-MM-DD), or leave empty",
            placeholder="YYYY-MM-DD",
            min_length=0,
            max_length=10,
            parser=self._parse_min_date,
            edit_callback=edit_callback,
        )

    def _parse_points(self, value: str) -> int:
        try:
            points = int(value)
        except ValueError:
            raise ValueError("The points threshold must be an integer.") from None
        if points <= 0:
            raise ValueError("The points threshold must be strictly positive.")
        if points in self.required_points:
            raise ValueError(f"Another objective already uses the {points} points threshold.")
        return points

    def _parse_role_id(self, value: str) -> int:
        try:
            role_id = int(value)
        except ValueError:
            raise ValueError("The role ID must be a number.") from None
        if self.guild is None:
            raise ValueError("Unable to find the support server to check the role.")
        if self.guild.get_role(role_id) is None:
            raise ValueError(f"No role with ID `{role_id}` exists in the support server.")
        return role_id

    def _parse_rankcard(self, value: str) -> str:
        rankcard = value.strip().lower()
        if rankcard not in RankCardsFlag.FLAGS.values():
            raise ValueError(f"Unknown rank card `{rankcard}`.")
        return rankcard

    def _parse_min_date(self, value: str) -> str | None:
        if not value.strip():
            return None
        try:
            parsed = datetime.datetime.strptime(value.strip(), "%Y-%m-%d")
        except ValueError:
            raise ValueError("Invalid date format. Please use YYYY-MM-DD.") from None
        return parsed.strftime("%Y-%m-%d")

    async def _update_points(self, interaction: Interaction, value: int):
        self.objective["points"] = value
        await self._refresh_and_edit(interaction)

    async def _save(self, interaction: Interaction):
        await self.save_callback(interaction, self.objective, self.descriptions)

    async def _refresh_and_edit(self, interaction: Interaction):
        self._refresh_view()
        await interaction.edit_original_response(view=self)


class _TextField(ui.Section["ObjectiveEditView"], Generic[T]):
    "Generic section displaying a value, with a button opening a modal to edit it"

    def __init__(self, label: str, display_value: str | None, modal_label: str, placeholder: str | None,
                 min_length: int, max_length: int, parser: Callable[[str], T],
                 edit_callback: Callable[[Interaction, T], Awaitable[None]],
                 default: str | None = None):
        self.label = label
        self.default = default if default is not None else (display_value or "")
        self.modal_label = modal_label
        self.placeholder = placeholder
        self.min_length = min_length
        self.max_length = max_length
        self.parser = parser
        self.edit_callback = edit_callback
        edit_btn = ui.Button(
            label="Edit", emoji="✏️", style=ButtonStyle.secondary
        )
        edit_btn.callback = self._open_edition_modal
        super().__init__(
            f"**{label}:** {display_value or '*None*'}",
            accessory=edit_btn
        )

    async def _open_edition_modal(self, interaction: Interaction):
        modal = TextInputModal(
            title=f"Edit {self.label.lower()}",
            label=self.modal_label,
            placeholder=self.placeholder,
            default=self.default,
            min_length=self.min_length,
            max_length=self.max_length,
            success_message=f"{self.label} updated successfully",
        )
        await interaction.response.send_modal(modal)
        await modal.wait()
        if modal.response_interaction:
            try:
                new_value = self.parser(modal.value)
            except ValueError as err:
                await interaction.followup.send(str(err), ephemeral=True)
                return
            await self.edit_callback(interaction, new_value)


class _CancelButton(ui.Button["ObjectiveEditView"]):
    def __init__(self, callback: CancelFunction):
        super().__init__(label="Cancel", style=ButtonStyle.gray)
        self._close_callback = callback

    async def callback(self, interaction: Interaction):
        await interaction.response.defer()
        await self._close_callback(interaction)
        if self.view:
            self.view.stop()


class _SaveButton(ui.Button["ObjectiveEditView"]):
    def __init__(self, callback: Callable[[Interaction], Awaitable[None]], disabled: bool = False):
        super().__init__(label="Save", style=ButtonStyle.green, disabled=disabled)
        self._save_callback = callback

    async def callback(self, interaction: Interaction):
        await interaction.response.defer()
        await self._save_callback(interaction)
        if self.view:
            self.view.stop()
