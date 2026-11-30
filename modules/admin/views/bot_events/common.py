"Components and constants shared by the bot events edition views"

from typing import Awaitable, Callable, Generic, Protocol, TypeVar

from discord import ButtonStyle, Interaction, ui

from core.views import TextInputModal

TRANSLATION_LANGUAGES = {
    "en": "🇬🇧 English",
    "fr": "🇫🇷 French",
}

T = TypeVar("T")


class InteractionCallback(Protocol):
    def __call__(self, interaction: Interaction) -> Awaitable[None]: ...


class TextField(ui.Section[ui.LayoutView], Generic[T]):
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


class CancelButton(ui.Button[ui.LayoutView]):
    "Cancel button deferring the interaction, calling the given callback and stopping its view"

    def __init__(self, callback: InteractionCallback):
        super().__init__(label="Cancel", style=ButtonStyle.gray)
        self._close_callback = callback

    async def callback(self, interaction: Interaction):
        await interaction.response.defer()
        await self._close_callback(interaction)
        if self.view:
            self.view.stop()


class SaveButton(ui.Button[ui.LayoutView]):
    "Save button deferring the interaction, calling the given callback and stopping its view"

    def __init__(self, callback: InteractionCallback, disabled: bool = False):
        super().__init__(label="Save", style=ButtonStyle.green, disabled=disabled)
        self._save_callback = callback

    async def callback(self, interaction: Interaction):
        await interaction.response.defer()
        await self._save_callback(interaction)
        if self.view:
            self.view.stop()
