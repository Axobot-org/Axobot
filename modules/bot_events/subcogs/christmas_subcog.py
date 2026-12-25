import datetime as dt
import time
from collections import defaultdict
from random import choices, random

import discord
import emoji
from asyncache import cached
from cachetools import TTLCache

from core.bot_classes import Axobot
from core.formatutils import FormatUtils
from core.type_utils import UserOrMember

from ..data.dict_types import EventData, EventItem, EventType
from .abstract_subcog import AbstractSubcog

# list of the advent calendar items IDs per day between 1 and 24
#  on december 25th the card will be unlocked
ADVENT_CALENDAR: dict[int, list[int]] = {
    1:  [41, 61],
    2:  [46, 49],
    3:  [42, 61],
    4:  [46, 52],
    5:  [36, 47, 49],
    6:  [32, 47, 57, 39],
    7:  [42, 53, 61, 61],
    8:  [32, 32, 49, 59, 61],
    9:  [45, 47, 48, 51, 55],
    10: [39, 39, 44, 51],
    11: [36, 41, 43, 49],
    12: [32, 33, 35, 46, 53, 55],
    13: [36, 40, 42, 58],
    14: [42, 50],
    15: [38],
    16: [34],
    17: [39, 60, 62],
    18: [33, 48, 56, 58],
    19: [36, 45, 45, 50],
    20: [35, 39, 42, 43, 57],
    21: [37, 43, 55, 57],
    22: [40, 48, 49],
    23: [33, 46, 58],
    24: [54],
}


class ChristmasSubcog(AbstractSubcog):
    "Utility class for the BotEvents cog when the event is Christmas"

    def __init__(self, bot: Axobot,
                 current_event: EventType, current_event_data: EventData, current_event_id: str):
        super().__init__(bot, current_event, current_event_data, current_event_id)
        # map of MessageID => EventItem, with a 1h expiration
        self.pending_reactions = TTLCache[int, EventItem](maxsize=2000, ttl=60 * 60)
        self.max_missed_days = 4
        self.collect_cooldown = 60 * 15 # (15min) time in seconds between 2 collects
        self.reaction_channel_cooldown = 45 # minimum seconds between bot reactions per channel
        self.last_channel_reaction: dict[int, float] = {} # map of ChannelID => timestamp

    async def on_message(self, msg: discord.Message):
        "Add random reaction to some messages"
        if data := self.current_event_data.get("emojis"):
            if msg.guild is not None and not msg.channel.permissions_for(msg.guild.me).add_reactions:
                # don't react if we can't add reactions
                return
            if not await self.are_events_enabled(msg):
                # don't react if events are disabled for this guild
                return
            now = time.time()
            if now - self.last_channel_reaction.get(msg.channel.id, 0.0) < self.reaction_channel_cooldown:
                return
            if random() < data["probability"] and await self.check_trigger_words(msg.content):
                if item := await self.get_random_item_for_reaction():
                    try:
                        await msg.add_reaction(item["emoji"])
                    except discord.HTTPException as err:
                        self.bot.dispatch("error", err, f"When trying to add event reaction {item['emoji']}")
                        return
                    self.pending_reactions[msg.id] = item
                    self.last_channel_reaction[msg.channel.id] = now

    async def on_raw_reaction_add(self, payload: discord.RawReactionActionEvent):
        item = self.pending_reactions.get(payload.message_id)
        if item is None:
            return
        if payload.user_id == self.bot.user.id or (payload.member and payload.member.bot):
            return
        if payload.emoji.name != item["emoji"]:
            return
        # find which channel and language to use
        channel = await self.get_reaction_destination_channel(payload)
        if channel is None:
            return
        translation_source = payload.guild_id or payload.user_id
        lang = await self.get_event_language(translation_source)
        user_mention = f"<@{payload.user_id}>"
        # check last collect from this user
        seconds_since_last_collect = await self.get_seconds_since_last_collect(payload.user_id)
        if seconds_since_last_collect is not None and seconds_since_last_collect < self.collect_cooldown:
            # user is trying to collect too quickly
            time_remaining = self.collect_cooldown - seconds_since_last_collect
            remaining = await FormatUtils.time_delta(time_remaining, lang=lang, seconds=time_remaining < 60)
            message = await self.bot._(
                translation_source, "bot_events.christmas-cooldown", user=user_mention, time=remaining
            )
            await channel.send(message)
            return
        # the item may have been collected by someone else while we were awaiting
        if self.pending_reactions.pop(payload.message_id, None) is None:
            return
        # add item to user collection
        await self.db_add_user_items(payload.user_id, [item["item_id"]])
        # prepare the notification embed
        title = self.get_event_translation(lang, "events_title") or self.current_event
        desc_key = "bot_events.reaction.positive" if item["points"] >= 0 else "bot_events.reaction.negative"
        name_key = "french_name" if lang.startswith("fr") else "english_name"
        item_name = item["emoji"] + " " + item[name_key]
        desc = await self.bot._(translation_source, desc_key, user=user_mention, item=item_name, points=abs(item["points"]))
        embed = discord.Embed(title=title, description=desc, color=self.current_event_data["theme_color"])
        if self.current_event_data["banner_url"]:
            embed.set_image(url=self.current_event_data["banner_url"])
        # send the notification in the guild/DM channel
        await channel.send(embed=embed)
        # add points (and potentially grant reward rank card)
        await self.add_collect(payload.user_id, item["points"], send_notif_to_interaction=channel)

    async def profile_cmd(self, interaction: discord.Interaction, user: UserOrMember):
        "Displays the profile of the user"
        lang = await self.get_event_language(interaction)

        # if no event
        if self.get_event_translation(lang, "events_desc") is None:
            await interaction.followup.send(await self.bot._(interaction, "bot_events.nothing-desc"))
            self.bot.dispatch("error", ValueError(f"'{self.current_event_id}' has no event description"), interaction)
            return
        # if current event has no objectives
        if not self.current_event_data["objectives"]:
            cmd_mention = await self.bot.get_command_mention("event info")
            await interaction.followup.send(await self.bot._(interaction, "bot_events.no-objectives", cmd=cmd_mention))
            return

        title = await self.bot._(interaction, "bot_events.rank-title")
        desc = await self.bot._(interaction, "bot_events.xp-howto")

        emb = discord.Embed(title=title, description=desc, color=self.current_event_data["theme_color"])
        emb.set_author(name=user.global_name, icon_url=user.display_avatar.replace(static_format="png", size=32))
        for field in await self.generate_user_profile_rank_fields(interaction, lang, user):
            emb.add_field(**field)
        # if user == interaction.user:
        #     if field := await self._generate_user_profile_top_rank_field(user):
        #         emb.add_field(**field)
        emb.add_field(**await self.generate_user_profile_collection_field(interaction, user))
        await interaction.followup.send(embed=emb)

    async def collect_cmd(self, interaction: discord.Interaction):
        "Collect your daily reward"
        current_event = self.current_event_id
        lang = await self.get_event_language(interaction)
        # if no event
        if self.get_event_translation(lang, "events_desc") is None:
            await interaction.followup.send(await self.bot._(interaction, "bot_events.nothing-desc"))
            self.bot.dispatch("error", ValueError(f"'{current_event}' has no event description"), interaction)
            return
        # if current event has no objectives
        if not self.current_event_data["objectives"]:
            cmd_mention = await self.bot.get_command_mention("event info")
            await interaction.followup.send(await self.bot._(interaction, "bot_events.no-objectives", cmd=cmd_mention))
            return

        # check last collect from this user
        last_collect_day = await self.get_last_user_calendar_day(interaction.user.id)
        due_days = await self.get_due_calendar_days(last_collect_day)
        gifts: list[EventItem] = []
        # claim the days before giving anything, so that concurrent commands can't give the same gifts twice
        if due_days and await self.db_claim_calendar_day(
            interaction.user.id, dt.date((await self.today()).year, 12, due_days[-1])
        ):
            gifts = await self.get_calendar_gifts(due_days)
            if gifts:
                await self.db_add_user_items(interaction.user.id, [item["item_id"] for item in gifts])
        txt = await self.generate_collect_message(interaction, gifts, due_days)
        # send result
        title = self.get_event_translation(lang, "events_title") or self.current_event
        emb = discord.Embed(title="✨ "+title, description=txt, color=self.current_event_data["theme_color"])
        emb.add_field(**await self.get_random_tip_field(interaction))
        emb.set_thumbnail(url="https://cdn-icons-png.flaticon.com/512/4213/4213958.png")
        await interaction.followup.send(embed=emb)
        # add points (and potentially grant reward rank card)
        # (the calendar has its own date column, so the reactions cooldown is left untouched)
        if gifts:
            await self.add_collect(
                interaction.user.id, sum(item["points"] for item in gifts),
                update_last_collect=False, send_notif_to_interaction=interaction
            )
        elif cog := self.bot.get_cog("BotEvents"):
            # no gift left, but a reward may have become available since the last collect (see objectives min_date)
            await cog.check_and_send_card_unlocked_notif(interaction, interaction.user)
            await cog.reload_event_rankcard(interaction.user)
            await cog.reload_event_special_role(interaction.user)

    @staticmethod
    @cached(TTLCache(maxsize=1, ttl=60*2)) # cache for 2min
    async def today() -> dt.date:
        "Return today's UTC date"
        return dt.datetime.now(dt.UTC).date()

    async def check_trigger_words(self, message: str):
        "Check if a word in the message triggers the event"
        if data := self.current_event_data.get("emojis"):
            message = message.lower()
            return any(trigger in message for trigger in data["triggers"])
        return False

    async def get_last_user_calendar_day(self, user_id: int) -> int:
        "Get the day of the month (1-24) of the last calendar collect of this year, or 0 if there is none"
        last_collect = await self.db_get_last_calendar_collect(user_id)
        today = await self.today()
        if last_collect is None or (last_collect.year, last_collect.month) != (today.year, 12):
            return 0
        return min(last_collect.day, 24)

    async def get_due_calendar_days(self, last_collect_day: int) -> range:
        "Get the calendar days (between 1 and 24) that the user can still collect today"
        today = await self.today()
        if today.month != 12:
            return range(0)
        today_day = min(today.day, 24)
        # make sure user can't get more than max_missed_days days (today included) in the past
        first_day = max(last_collect_day + 1, today_day - self.max_missed_days + 1, 1)
        return range(first_day, today_day + 1)

    async def get_calendar_gifts(self, days: range) -> list[EventItem]:
        "Get the list of the gifts from the advent calendar for the given days (duplicates are kept)"
        gifts_ids = [item_id for day in days for item_id in ADVENT_CALENDAR[day]]
        if not gifts_ids:
            return []
        items_by_id = {item["item_id"]: item for item in await self.db_get_event_items(self.current_event)}
        return [items_by_id[item_id] for item_id in gifts_ids if item_id in items_by_id]

    async def _generate_user_profile_top_rank_field(self, user: discord.User):
        "If user is in Top 3, returns an embed field indicating that they may win a Nitro prize"
        user_rank_query = await self.db_get_event_rank(user.id)
        if user_rank_query is None:
            return None
        rank = user_rank_query["rank"]
        if rank > 3:
            return None
        return {
            "name": ":wave: Hey, congrats!",
            "value": "Hey, it looks like you're in the **top 3!**\nDid you know that the top 3 players will win a Nitro prize at \
the end of the event? Don't forget to join our [support server](https://discord.gg/N55zY88) to claim your prize if you win!\n\
<:_nothing:446782476375949323>",
            "inline": False,
        }

    async def is_past_christmas(self):
        today = await self.today()
        return today.month == 12 and today.day >= 25

    async def generate_collect_message(self, interaction: discord.Interaction, items: list[EventItem], days: range):
        "Generate the message to send after a /collect command"
        if not items:
            if await self.is_past_christmas():
                return await self.bot._(interaction, "bot_events.calendar.collected-all")
            return await self.bot._(interaction, "bot_events.calendar.collected-day")
        # 1 item collected
        language = await self.bot._(interaction, "_used_locale")
        name_key = "french_name" if language in ("fr", "fr2") else "english_name"
        total_points = sum(item["points"] for item in items)
        text = "### "
        if len(days) <= 1:
            text += await self.bot._(interaction, "bot_events.calendar.today-gifts", points=total_points)
        else:
            text += await self.bot._(
                interaction, "bot_events.calendar.today-gifts-late", days=len(days) - 1, points=total_points
            )
        items_group: dict[int, int] = defaultdict(int)
        for item in items:
            items_group[item["item_id"]] += 1
        for item_id, count in items_group.items():
            item = next(item for item in items if item["item_id"] == item_id)
            item_name = item["emoji"] + " " + item[name_key]
            item_points = ('+' if item["points"] >= 0 else '') + str(item["points"] * count)
            text += f"\n**{item_name}** x{count} ({item_points} points)"
        return text

    @cached(TTLCache(maxsize=1, ttl=60*60*24))
    async def _get_suitable_reaction_items(self) -> list[EventItem]:
        "Get the list of items usable in reactions"
        items = await self.db_get_event_items(self.current_event)
        if len(items) == 0:
            return []
        return [item for item in items if emoji.emoji_count(item["emoji"]) == 1]

    async def get_random_item_for_reaction(self):
        "Get some random items to win during an event"
        items = await self._get_suitable_reaction_items()
        if not items:
            return None
        return choices(
            items,
            weights=[item["frequency"] for item in items],
        )[0]
