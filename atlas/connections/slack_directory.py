"""The names behind Slack's codes in one workspace, for one call: who wrote each message, who each
mention and DM is, who is in a group DM, and each channel a message mentions. They are looked up
through users.info, conversations.members and conversations.info, at most once each, and kept no
longer than the call (Slack's terms allow no lasting copies)."""

import asyncio
from collections.abc import Iterable

import httpx

from atlas.connections.clients import Slack
from atlas.connections.reach import Reach
from atlas.integrations.errors import ProviderError
from atlas.integrations.slack_text import mentioned, readable
from atlas.integrations.slack_web import SlackChannel, SlackPerson

# How `Directory.place` names a DM and a group DM, before the other people's names.
DM_WITH, GROUP_DM_WITH = "DM with ", "Group DM with "


class Directory:
    """The people and channels of one workspace Atlas has looked up during one call. A name Slack
    can't say is left as Slack's code; the call still answers."""

    def __init__(self, reach: Reach, slack: Slack) -> None:
        self._reach, self._slack = reach, slack
        self._people: dict[str, SlackPerson | None] = {}
        self._groups: dict[str, list[str]] = {}
        self._channels: dict[str, str] = {}

    async def learn(
        self, channels: Iterable[SlackChannel], authors: Iterable[str], texts: Iterable[str]
    ) -> None:
        """Look up everything needed to show messages from `authors` (member ids) with `texts`
        in `channels`: the authors, each DM's other person, the people of each group DM, and
        every person and channel the texts mention."""
        channels, texts = list(channels), list(texts)
        mentions = [mentioned(text) for text in texts]
        await self._learn_groups(c.channel_id for c in channels if c.kind == "mpim")
        await self._learn_channels(place for _, places in mentions for place in places)
        await self._learn_people(
            [
                *authors,
                *(channel.name for channel in channels if channel.kind == "im"),
                *(member for members in self._groups.values() for member in members),
                *(person for people, _ in mentions for person in people),
            ]
        )

    def name(self, member_id: str, fallback: str = "") -> str:
        person = self._people.get(member_id)
        return person.name if person else fallback or member_id

    def names_in(self, text: str) -> tuple[dict[str, str], dict[str, str]]:
        """The names of the people and of the channels `text` mentions, by id, as learned."""
        people, channels = mentioned(text)
        return (
            {member: self.name(member) for member in people},
            {channel: self._channels.get(channel, channel) for channel in channels},
        )

    def others_in(self, channel: SlackChannel) -> list[str]:
        """The names of everyone in a group DM but the rep."""
        return [
            self.name(member)
            for member in self._groups.get(channel.channel_id, [])
            if not self._is_rep(member)
        ]

    def addresses_in(self, channel: SlackChannel) -> list[str]:
        """The email addresses of a DM's other person, or of a group DM's people but the rep, as
        learned; none for a channel."""
        people = [self._people.get(member) for member in self.members_of(channel)]
        return [person.email for person in people if person and person.email]

    def members_of(self, channel: SlackChannel) -> list[str]:
        """The member ids of a DM's other person, or of a group DM's people but the user, as
        learned; none for a channel."""
        if channel.kind == "im":
            return [channel.name]
        if channel.kind == "mpim":
            members = self._groups.get(channel.channel_id, [])
            return [member for member in members if not self._is_rep(member)]
        return []

    def place(self, channel: SlackChannel) -> str:
        """The channel as the rep reads it: `#acme-deal`, `DM with Priya Rao`, `Group DM with
        Priya Rao, Sam Lee` (everyone in it but the rep)."""
        if channel.kind == "im":
            return f"{DM_WITH}{self.name(channel.name)}"
        if channel.kind == "mpim":
            others = self.others_in(channel)
            return f"{GROUP_DM_WITH}{', '.join(others)}" if others else f"Group DM {channel.name}"
        return f"#{channel.name}"

    def readable(self, text: str) -> str:
        """`text` as the rep reads it in Slack, with the names learned."""
        names = {member: person.name for member, person in self._people.items() if person}
        return readable(text, names, self._channels)

    def by_the_user(self, member_id: str) -> bool:
        """Whether `member_id` is the user: the member whose email is the connected account's."""
        return self._is_rep(member_id)

    def _is_rep(self, member_id: str) -> bool:
        person = self._people.get(member_id)
        return person is not None and person.email.lower() == self._reach.account

    async def _learn_groups(self, channel_ids: Iterable[str]) -> None:
        missing = [c for c in dict.fromkeys(channel_ids) if c not in self._groups]
        found = await asyncio.gather(*(self._members(channel_id) for channel_id in missing))
        self._groups.update(zip(missing, found, strict=True))

    async def _learn_channels(self, channel_ids: Iterable[str]) -> None:
        missing = [c for c in dict.fromkeys(channel_ids) if c not in self._channels]
        found = await asyncio.gather(*(self._channel_name(channel) for channel in missing))
        self._channels.update(zip(missing, found, strict=True))

    async def _learn_people(self, member_ids: Iterable[str]) -> None:
        missing = [m for m in dict.fromkeys(member_ids) if m and m not in self._people]
        found = await asyncio.gather(*(self._look_up(member_id) for member_id in missing))
        self._people.update(zip(missing, found, strict=True))

    async def _channel_name(self, channel_id: str) -> str:
        try:
            return (await self._slack.channel(self._reach, channel_id)).name
        except (ProviderError, httpx.HTTPError):
            return channel_id

    async def _members(self, channel_id: str) -> list[str]:
        try:
            return await self._slack.members(self._reach, channel_id)
        except (ProviderError, httpx.HTTPError):
            return []

    async def _look_up(self, member_id: str) -> SlackPerson | None:
        try:
            return await self._slack.person(self._reach, member_id)
        except (ProviderError, httpx.HTTPError):
            return None
