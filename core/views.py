from typing import Callable, cast

import discord
from discord import ui

from core.bot_classes import Axobot


class ConfirmView(discord.ui.View):
    "A simple view used to confirm an action"

    def __init__(
            self, bot: Axobot, ctx, validation: Callable[[discord.Interaction], bool], ephemeral: bool=True,
            timeout: int=60, send_confirmation: bool=True):
        super().__init__(timeout=timeout)
        self.value: bool | None = None
        self.response_interaction: discord.Interaction | None = None

        self.bot = bot
        self.ctx = ctx
        self.validation = validation
        self.ephemeral = ephemeral
        self.send_confirmation = send_confirmation

    async def init(self):
        "Initialize buttons with translations"
        self._confirm_btn.label = await self.bot._(self.ctx, "misc.btn.confirm.label")
        self._cancel_btn.label = await self.bot._(self.ctx, "misc.btn.cancel.label")

    @ui.button(label="...", style=discord.ButtonStyle.green)
    async def _confirm_btn(self, interaction: discord.Interaction, _):
        "Confirm the action when clicking"
        if not self.validation(interaction):
            return
        if self.send_confirmation:
            await interaction.response.send_message(
                await self.bot._(self.ctx, "misc.btn.confirm.answer"), ephemeral=self.ephemeral)
        self.value = True
        self.response_interaction = interaction
        self.stop()

    @ui.button(label="...", style=discord.ButtonStyle.grey)
    async def _cancel_btn(self, interaction: discord.Interaction, _):
        "Cancel the action when clicking"
        if not self.validation(interaction):
            return
        await interaction.response.send_message(await self.bot._(self.ctx, "misc.btn.cancel.answer"), ephemeral=self.ephemeral)
        self.value = False
        self.response_interaction = interaction
        self.stop()

    async def disable(self, interaction: discord.Message | discord.Interaction):
        "Called when the timeout has expired"
        if isinstance(interaction, discord.Interaction) and not interaction.response.is_done():
            await interaction.response.defer()
        self._confirm_btn.disabled = True
        self._cancel_btn.disabled = True
        if isinstance(interaction, discord.Interaction):
            await interaction.edit_original_response(
                view=self
            )
        else:
            await interaction.edit(content=interaction.content, view=self)
        self.stop()


class DeleteView(discord.ui.View):
    "A simple view used to delete a bot message after reading it"

    def __init__(self, delete_text: str, validation: Callable[[discord.Interaction], bool], \
            timeout: int=60):
        super().__init__(timeout=timeout)
        self.validation = validation
        delete_btn = discord.ui.Button(label=delete_text, style=discord.ButtonStyle.red, emoji='🗑')
        delete_btn.callback = self.delete
        self.add_item(delete_btn)

    async def delete(self, interaction: discord.Interaction):
        "Delete the message when clicking"
        if not self.validation(interaction):
            return
        self.stop()
        await interaction.delete_original_response()


class TextInputModal(discord.ui.Modal):
    "A modular Modal to ask user for text input (as slash commands don't support text with multiple lines)"

    label = discord.ui.Label(
        text="",
        component=discord.ui.TextInput(placeholder=None, style=discord.TextStyle.paragraph)
    )

    def __init__(self, title: str, label: str, success_message: str, *, placeholder: str | None=None, \
                 default: str | None=None,  min_length: int=1, max_length: int=100, timeout: int=600):
        super().__init__(title=title, timeout=timeout)
        self.label.text = label

        self.text_input = cast(discord.ui.TextInput["TextInputModal"], self.label.component)
        self.text_input.placeholder = placeholder
        self.text_input.min_length = min_length
        self.text_input.max_length = max_length
        self.text_input.default = default
        self.text_input.required = min_length > 0
        self.text_input.style = discord.TextStyle.paragraph if max_length > 100 else discord.TextStyle.short
        self.success_message = success_message
        self.response_interaction: discord.Interaction | None = None

    @property
    def value(self):
        return self.text_input.value

    async def on_submit(self, interaction: discord.Interaction, /):
        "Called when user submits the form"
        await interaction.response.send_message(self.success_message, ephemeral=True)
        self.response_interaction = interaction
        self.stop()
