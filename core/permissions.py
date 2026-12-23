import discord

from core.getch_methods import getch_member


def can_manage_role(member: discord.Member, role: discord.Role) -> bool:
    "Check if a role is below the highest role of a member (the server owner can manage any role)"
    return member.id == member.guild.owner_id or role < member.top_role


async def can_read_message(user: discord.User | discord.Member, message: discord.Message) -> bool:
    "Check if a user has access to a message, no matter the server or channel it comes from"
    channel = message.channel
    if message.guild is None:
        return isinstance(channel, discord.DMChannel) and user in (channel.recipient, message.author)
    if isinstance(channel, discord.PartialMessageable):
        channel = message.guild.get_channel_or_thread(channel.id)
        if channel is None:
            return False
    member = await getch_member(message.guild, user.id)
    if member is None:
        return False
    permissions = channel.permissions_for(member)
    if not (permissions.read_messages and permissions.read_message_history):
        return False
    if isinstance(channel, discord.Thread) and channel.is_private() and not permissions.manage_threads:
        # permissions are inherited from the parent channel, so we need to check if the member is in the thread
        try:
            await channel.fetch_member(member.id)
        except discord.HTTPException:
            return False
    return True
