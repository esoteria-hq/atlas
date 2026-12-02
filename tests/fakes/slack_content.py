"""What a pretend Slack workspace holds (its people, channels, messages and files) and the Web API
methods that read and post in it: `search.messages`, `users.info`, `users.lookupByEmail`,
`users.list`, `conversations.list`, `conversations.info`, `conversations.members`,
`conversations.history`, `conversations.replies`, `conversations.open`, `files.info` (with
where a file was shared, `shares`), `chat.postMessage` (`post`, which an upload's completion
also posts through, with its files) and `chat.getPermalink`; and the files Slack's files host
serves (`download`).

    acme = fake.content(ACME)
    acme.add(
        SlackMember("U0RAJ", "raj@acme.com", real_name="Raj Patel", handle="raj"),
        SlackChannel("C0DEAL", "acme-deal", shared=True, members=("U0PRIYA", "U0RAJ")),
        SlackChannel("D0RAJ", kind="im", members=("U0PRIYA", "U0RAJ")),
        SlackPost("C0DEAL", "U0RAJ", "1791558000.000100", "Pricing is <@U0PRIYA|priya>'s call"),
    )

Each method answers as the member signed in sees the workspace: public channels, and the private
channels, DMs and group DMs they are in. Search takes Slack's documented modifiers (`from:<@U…>`,
`from:@handle`, `in:#name` or `in:name` for a channel or group DM, `in:<@U…>` for a DM,
`after:`, `before:`) and otherwise matches every word; a match gives its channel as Slack does (a
DM's name is the other person's member id), and a reply in a thread carries `thread_ts` in its
permalink. History gives a channel's messages newest first without the replies in its threads (a
thread's first message carries `thread_ts` and `reply_count`); replies give a thread's first
message and its replies in order (`thread_not_found` for a ts nobody wrote there); both keep to
`oldest` and `latest` (neither included unless `inclusive`). `conversations.open` answers the
rep's DM with a person, made when there is none yet, and with several people (`users=U1,U2`)
their group DM. Lists follow cursors, pages of
`limit`, and history and replies say `has_more`; `conversations.list` lists the `types` asked
for (`public_channel`, `private_channel`, `im` with the other person as `user`, `mpim`). A post
goes into the conversation as the member's message (in its thread with `thread_ts`), its text kept
as Slack keeps it (`kept_text`: `&`, `<` and `>` outside its markup escaped, a bare web address
linked), refused as Slack refuses it: `channel_not_found`, `not_in_channel` for a channel the
member isn't in, `is_archived`, `no_text`. A member from another company names their workspace
(`team_id`).

`chat.update` and `chat.delete` change or remove the member's own message
(`cant_update_message`, `cant_delete_message` for anyone else's, `message_not_found`);
`reactions.add` and `reactions.remove` keep each message's reactions as (name, member) in
`reactions`, by (channel, ts) (`already_reacted`, `no_reaction`); `users.profile.set` keeps the
member's status fields in `statuses`.
"""

import json
import re
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime
from typing import Any, Literal

type Json = dict[str, Any]

# One piece of Slack's markup: a mention, a channel, a link, @here.
_MARKUP = re.compile(r"<[^<>]*>")
# A web address written bare, which Slack links; a sentence's last mark after it isn't in it.
_ADDRESS = re.compile(r"https?://[^\s<>]*[^\s<>.,!?)]")


@dataclass(frozen=True)
class SlackWorkspace:
    """A workspace: Slack calls it a team. `domain` is its Slack address before .slack.com."""

    team_id: str
    name: str
    domain: str


@dataclass(frozen=True)
class SlackMember:
    member_id: str
    email: str
    real_name: str = ""
    display_name: str = ""
    handle: str = "priya"
    tz: str = "Asia/Kolkata"
    title: str = ""
    deleted: bool = False
    bot: bool = False
    # The workspace they belong to, when it isn't this one: someone from another company.
    team_id: str = ""


@dataclass(frozen=True)
class SlackChannel:
    """A channel (public or private), a DM (`im`) or a group DM (`mpim`)."""

    channel_id: str
    name: str = ""
    private: bool = False
    # Shared with another company (Slack's `is_ext_shared`).
    shared: bool = False
    members: tuple[str, ...] = ()
    kind: Literal["channel", "im", "mpim"] = "channel"
    # How many people are in it, when that's more than `members` lists.
    people: int | None = None
    # Whether conversations.list gives its member count; conversations.info always can.
    counted_in_list: bool = True
    archived: bool = False

    @property
    def num_members(self) -> int:
        return self.people if self.people is not None else len(self.members)


@dataclass(frozen=True)
class SlackPost:
    """A message: its channel, author, `ts` ("epoch.micro"), text in Slack's markup, the thread it
    replies in (the first message's ts), its files as (id, name), and the text of a message it
    shares (`shared`), which Slack gives as an attachment beside its own text."""

    channel_id: str
    user: str
    ts: str
    text: str
    thread_ts: str | None = None
    files: tuple[tuple[str, str], ...] = ()
    shared: str | None = None


@dataclass(frozen=True)
class SlackFile:
    """A file posted in the workspace by `user`: its bytes, kept by Slack, or only a link to a file
    kept elsewhere (`external`)."""

    file_id: str
    name: str
    content: bytes = b""
    user: str = "U0RAJ"
    mimetype: str = "application/pdf"
    filetype: str = "pdf"
    external: bool = False
    # Where files.info says to download it, when not from Slack's own files host.
    download_url: str = ""
    # The size files.info says it is, when that isn't its content's.
    size: int | None = None


class SlackContent:
    def __init__(self, workspace: SlackWorkspace) -> None:
        self.workspace = workspace
        self.people: list[SlackMember] = []
        self.channels: list[SlackChannel] = []
        self.posts: list[SlackPost] = []
        self.files: list[SlackFile] = []
        # Where each shared file went, by file id, as files.info gives it (`shares`).
        self.shares: dict[str, Json] = {}
        # Each message's reactions, as (emoji name, member id), by (channel id, ts).
        self.reactions: dict[tuple[str, str], list[tuple[str, str]]] = {}
        # Each member's status fields, as users.profile.set last set them.
        self.statuses: dict[str, Json] = {}

    def add(self, *things: SlackMember | SlackChannel | SlackPost | SlackFile) -> None:
        for thing in things:
            match thing:
                case SlackMember():
                    self.people.append(thing)
                case SlackChannel():
                    self.channels.append(thing)
                case SlackPost():
                    self.posts.append(thing)
                case SlackFile():
                    self.files.append(thing)

    def download(self, path: str) -> SlackFile | None:
        """The file Slack's files host serves at `path` (its private address, or that address's
        download form)."""
        for file in self.files:
            private = f"/files-pri/{self.workspace.team_id}-{file.file_id}"
            if path in (f"{private}/{file.name}", f"{private}/download/{file.name}"):
                return file
        return None

    def _dm(self, me: SlackMember, member_id: str) -> SlackChannel | None:
        """The DM between `me` and `member_id`, if they have one."""
        both = {me.member_id, member_id}
        found = [c for c in self.channels if c.kind == "im" and set(c.members) == both]
        return found[0] if found else None

    def answer(self, me: SlackMember, method: str, params: dict[str, str]) -> Json | None:
        """Slack's answer to `method` for `me`; None for a method this fake doesn't know."""
        match method:
            case "search.messages":
                return self._search(me, params)
            case "users.info":
                person = self._people(me).get(params.get("user", ""))
                return _ok(user=self._user(person)) if person else _not_ok("user_not_found")
            case "users.lookupByEmail":
                email = params.get("email", "").lower()
                found = [m for m in self._people(me).values() if m.email.lower() == email]
                return _ok(user=self._user(found[0])) if found else _not_ok("users_not_found")
            case "users.list":
                members = [self._user(m) for m in self._people(me).values()]
                return _page(members, "members", params)
            case "conversations.list":
                return self._channels(me, params)
            case "conversations.info":
                channel = self._channel(me, params.get("channel", ""))
                if channel is None:
                    return _not_ok("channel_not_found")
                counted = params.get("include_num_members") == "true"
                return _ok(channel=self._listed(me, channel, counted=counted))
            case "conversations.members":
                channel = self._channel(me, params.get("channel", ""))
                if channel is None:
                    return _not_ok("channel_not_found")
                return _page(list(channel.members), "members", params)
            case "conversations.history" | "conversations.replies":
                return self._conversation(me, method, params)
            case "conversations.open":
                return self._open(me, params.get("users", ""))
            case "chat.getPermalink":
                return self._permalink(me, params.get("channel", ""), params.get("message_ts", ""))
            case "files.info":
                found = self.file_json(params.get("file", ""))
                return _ok(file=found) if found else _not_ok("file_not_found")
            case "chat.update" | "chat.delete":
                return self._change(me, method, params)
            case "reactions.add" | "reactions.remove":
                return self._react(me, method, params)
            case "users.profile.set":
                profile = json.loads(params.get("profile") or "{}")
                self.statuses[me.member_id] = profile
                return _ok(profile=profile)
            case _:
                return None

    def _change(self, me: SlackMember, method: str, params: dict[str, str]) -> Json:
        """chat.update or chat.delete of the member's own message."""
        channel, ts = params.get("channel", ""), params.get("ts", "")
        found = [p for p in self.posts if p.channel_id == channel and p.ts == ts]
        if not found:
            return _not_ok("message_not_found")
        post = found[0]
        if post.user != me.member_id:
            return _not_ok(
                "cant_update_message" if method == "chat.update" else "cant_delete_message"
            )
        at = self.posts.index(post)
        if method == "chat.delete":
            del self.posts[at]
            return _ok(channel=channel, ts=ts)
        text = kept_text(params.get("text", ""))
        self.posts[at] = replace(post, text=text)
        return _ok(channel=channel, ts=ts, text=text)

    def _react(self, me: SlackMember, method: str, params: dict[str, str]) -> Json:
        """reactions.add or reactions.remove on a message the member can see."""
        channel, ts, name = (
            params.get("channel", ""),
            params.get("timestamp", ""),
            params.get("name", ""),
        )
        if not any(p.channel_id == channel and p.ts == ts for p in self.posts):
            return _not_ok("message_not_found")
        mine = (name, me.member_id)
        on = self.reactions.setdefault((channel, ts), [])
        if method == "reactions.add":
            if mine in on:
                return _not_ok("already_reacted")
            on.append(mine)
        elif mine in on:
            on.remove(mine)
        else:
            return _not_ok("no_reaction")
        return _ok()

    def file_json(self, file_id: str) -> Json | None:
        """The file as files.info gives it: a file kept elsewhere has only its own address."""
        found = [f for f in self.files if f.file_id == file_id]
        return self._file(found[0]) if found else None

    def shares_of(self, me: SlackMember, channel_id: str, ts: str, thread_ts: str | None) -> Json:
        """Where a file shared by `me` in a message at `ts` went, as Slack's `shares` say it."""
        channel = self._channel(me, channel_id)
        public = channel is not None and channel.kind == "channel" and not channel.private
        share: Json = {
            "ts": ts,
            "channel_name": channel.name if channel else "",
            "team_id": self.workspace.team_id,
            "share_user_id": me.member_id,
        }
        if thread_ts:
            share["thread_ts"] = thread_ts
        return {"public" if public else "private": {channel_id: [share]}}

    def _file(self, file: SlackFile) -> Json:
        domain, team = self.workspace.domain, self.workspace.team_id
        private = f"https://files.slack.com/files-pri/{team}-{file.file_id}/{file.name}"
        download = f"https://files.slack.com/files-pri/{team}-{file.file_id}/download/{file.name}"
        if file.external:
            private = download = f"https://drive.google.com/file/d/{file.file_id}/view"
        return {
            "id": file.file_id,
            "name": file.name,
            "title": file.name.rsplit(".", 1)[0],
            "mimetype": file.mimetype,
            "filetype": file.filetype,
            "size": file.size if file.size is not None else len(file.content),
            "user": file.user,
            "url_private": private,
            "url_private_download": file.download_url or download,
            "permalink": f"https://{domain}.slack.com/files/{file.user}/{file.file_id}/{file.name}",
            "is_external": file.external,
            "shares": self.shares.get(file.file_id, {}),
        }

    def _conversation(self, me: SlackMember, method: str, params: dict[str, str]) -> Json:
        """A channel's messages, newest first, or a thread's, in order: one page."""
        channel = self._channel(me, params.get("channel", ""))
        if channel is None:
            return _not_ok("channel_not_found")
        here = [post for post in self.posts if post.channel_id == channel.channel_id]
        if method == "conversations.history":
            posts = [post for post in here if post.thread_ts in (None, post.ts)]
            posts.sort(key=lambda post: float(post.ts), reverse=True)
        else:
            ts = params.get("ts", "")
            if not any(post.ts == ts for post in here):
                return _not_ok("thread_not_found")
            posts = [post for post in here if post.ts == ts or post.thread_ts == ts]
            posts.sort(key=lambda post: float(post.ts))
        shown = [self._message(post) for post in posts if _within(post, params)]
        body = _page(shown, "messages", params)
        body["has_more"] = bool(body["response_metadata"]["next_cursor"])
        return body

    def _message(self, post: SlackPost) -> Json:
        """A message as history and replies give it: a thread's first message says how many
        replies it has."""
        replies = [
            other.ts
            for other in self.posts
            if other.channel_id == post.channel_id
            and other.thread_ts == post.ts
            and other.ts != post.ts
        ]
        message: Json = {"type": "message", "user": post.user, "text": post.text, "ts": post.ts}
        if post.thread_ts:
            message["thread_ts"] = post.thread_ts
        if replies:
            message |= {"thread_ts": post.ts, "reply_count": len(replies)}
            message["latest_reply"] = max(replies, key=float)
        if post.files:
            message["files"] = [{"id": file_id, "name": name} for file_id, name in post.files]
        if post.shared is not None:
            message["attachments"] = [
                {"is_share": True, "is_msg_unfurl": True, "text": post.shared}
            ]
        return message

    def post(
        self,
        me: SlackMember,
        params: dict[str, str],
        ts: str,
        *,
        files: tuple[tuple[str, str], ...] = (),
    ) -> Json:
        """chat.postMessage as `me`: the message, at `ts`, goes into the conversation, with
        `files` as (id, name) when an upload's completion shares them."""
        channel = self._channel(me, params.get("channel", ""))
        if channel is None:
            return _not_ok("channel_not_found")
        if channel.archived:
            return _not_ok("is_archived")
        if me.member_id not in channel.members:
            return _not_ok("not_in_channel")
        text, thread_ts = kept_text(params.get("text", "")), params.get("thread_ts") or None
        if not text and not files:
            return _not_ok("no_text")
        self.posts.append(SlackPost(channel.channel_id, me.member_id, ts, text, thread_ts, files))
        message: Json = {"type": "message", "user": me.member_id, "text": text, "ts": ts}
        if thread_ts:
            message["thread_ts"] = thread_ts
        return _ok(channel=channel.channel_id, ts=ts, message=message)

    def _permalink(self, me: SlackMember, channel_id: str, ts: str) -> Json:
        channel = self._channel(me, channel_id)
        if channel is None:
            return _not_ok("channel_not_found")
        found = [p for p in self.posts if p.channel_id == channel_id and p.ts == ts]
        if not found:
            return _not_ok("message_not_found")
        address = f"https://{self.workspace.domain}.slack.com/archives/{channel_id}"
        link = f"{address}/p{ts.replace('.', '')}"
        if found[0].thread_ts and found[0].thread_ts != ts:
            link += f"?thread_ts={found[0].thread_ts}&cid={channel_id}"
        return _ok(channel=channel_id, permalink=link)

    def _open(self, me: SlackMember, users: str) -> Json:
        """The DM with one member, or the group DM with several, made when there is none yet."""
        member_ids = [member for member in users.split(",") if member]
        if not member_ids or any(m not in self._people(me) for m in member_ids):
            return _not_ok("user_not_found")
        if len(member_ids) > 1:
            return _ok(channel={"id": self._group_dm(me, member_ids).channel_id})
        member_id = member_ids[0]
        dm = self._dm(me, member_id)
        if dm is None:
            dm = SlackChannel(f"D{member_id}", kind="im", members=(me.member_id, member_id))
            self.channels.append(dm)
        return _ok(channel={"id": dm.channel_id})

    def _group_dm(self, me: SlackMember, member_ids: list[str]) -> SlackChannel:
        everyone = {me.member_id, *member_ids}
        found = [c for c in self.channels if c.kind == "mpim" and set(c.members) == everyone]
        if found:
            return found[0]
        group = SlackChannel(
            f"G0MP{len(self.channels)}", kind="mpim", members=(me.member_id, *member_ids)
        )
        self.channels.append(group)
        return group

    def _people(self, me: SlackMember) -> dict[str, SlackMember]:
        return {member.member_id: member for member in (me, *self.people)}

    def _user(self, member: SlackMember) -> Json:
        return {
            "id": member.member_id,
            "team_id": member.team_id or self.workspace.team_id,
            "name": member.handle,
            "real_name": member.real_name,
            "deleted": member.deleted,
            "is_bot": member.bot,
            "tz": member.tz,
            "profile": {
                "email": member.email,
                "display_name": member.display_name,
                "real_name": member.real_name,
                "title": member.title,
            },
        }

    def _sees(self, me: SlackMember, channel: SlackChannel) -> bool:
        public = channel.kind == "channel" and not channel.private
        return public or me.member_id in channel.members

    def _channel(self, me: SlackMember, channel_id: str) -> SlackChannel | None:
        found = [c for c in self.channels if c.channel_id == channel_id and self._sees(me, c)]
        return found[0] if found else None

    def _channels(self, me: SlackMember, params: dict[str, str]) -> Json:
        kinds = set(params.get("types", "public_channel").split(","))
        listed = [
            self._listed(me, channel, counted=channel.counted_in_list)
            for channel in self.channels
            if self._sees(me, channel)
            and _type(channel) in kinds
            and not (channel.archived and params.get("exclude_archived") == "true")
        ]
        return _page(listed, "channels", params)

    def _listed(self, me: SlackMember, channel: SlackChannel, *, counted: bool) -> Json:
        listed: Json = {
            "id": channel.channel_id,
            "name": self._name(me, channel),
            "is_channel": channel.kind == "channel",
            "is_im": channel.kind == "im",
            "is_mpim": channel.kind == "mpim",
            "is_private": channel.private or channel.kind != "channel",
            "is_archived": channel.archived,
            "is_shared": channel.shared,
            "is_ext_shared": channel.shared,
            "is_member": me.member_id in channel.members,
        }
        if channel.kind == "im":
            listed["user"] = listed["name"]
        if counted:
            listed["num_members"] = channel.num_members
        return listed

    def _name(self, me: SlackMember, channel: SlackChannel) -> str:
        """The channel's name as search gives it: a DM's is the other person's member id, a group
        DM's is made of its people's handles."""
        if channel.kind == "im":
            others = [m for m in channel.members if m != me.member_id]
            return (others or [me.member_id])[0]
        if channel.kind == "mpim":
            people = self._people(me)
            handles = [people[m].handle if m in people else m for m in channel.members]
            return f"mpdm-{'--'.join(handles)}-1"
        return channel.name

    def _search(self, me: SlackMember, params: dict[str, str]) -> Json:
        query = params.get("query", "")
        count, page = int(params.get("count", "20")), int(params.get("page", "1"))
        channels = {c.channel_id: c for c in self.channels}
        hits = [
            post
            for post in self.posts
            if (channel := channels.get(post.channel_id)) is not None
            and self._sees(me, channel)
            and self._matches(me, post, channel, query)
        ]
        if params.get("sort_dir") != "asc":
            hits.sort(key=lambda post: float(post.ts), reverse=True)
        shown = hits[(page - 1) * count : page * count]
        pages = max(1, -(-len(hits) // count))
        return _ok(
            query=query,
            messages={
                "total": len(hits),
                "paging": {"count": count, "total": len(hits), "page": page, "pages": pages},
                "matches": [self._match(me, post, channels[post.channel_id]) for post in shown],
            },
        )

    def _matches(self, me: SlackMember, post: SlackPost, channel: SlackChannel, query: str) -> bool:
        people = self._people(me)
        author = people.get(post.user)
        day = datetime.fromtimestamp(float(post.ts), UTC).date()
        for token in query.split():
            key, _, value = token.partition(":")
            if key == "from" and value.startswith("<@"):
                ok = post.user == value[2:-1].split("|")[0]
            elif key == "from" and value.startswith("@"):
                ok = author is not None and author.handle == value[1:]
            # Slack documents only "in:channel_name, in:group_name, or in:<@UserID>"
            # (docs.slack.dev/reference/methods/search.messages); `in:<#C…>` and `in:@handle`
            # aren't among them, so they narrow nothing here and match as words.
            elif key == "in" and value.startswith("<@"):
                ok = channel.kind == "im" and value[2:-1].split("|")[0] in channel.members
            elif key == "in" and not value.startswith(("<", "@")):
                ok = channel.kind != "im" and self._name(me, channel) == value.removeprefix("#")
            elif key in ("after", "before"):
                limit = date.fromisoformat(value)
                ok = day > limit if key == "after" else day < limit
            else:
                ok = token.lower() in post.text.lower()
            if not ok:
                return False
        return True

    def _match(self, me: SlackMember, post: SlackPost, channel: SlackChannel) -> Json:
        author = self._people(me).get(post.user)
        address = f"https://{self.workspace.domain}.slack.com/archives/{channel.channel_id}"
        link = f"{address}/p{post.ts.replace('.', '')}"
        if post.thread_ts and post.thread_ts != post.ts:
            link += f"?thread_ts={post.thread_ts}&cid={channel.channel_id}"
        match: Json = {
            "iid": f"iid-{post.ts}",
            "team": self.workspace.team_id,
            "channel": {
                key: value
                for key, value in self._listed(me, channel, counted=False).items()
                if key != "is_archived"
            },
            "type": "message",
            "user": post.user,
            "username": author.handle if author else "",
            "ts": post.ts,
            "text": post.text,
            "permalink": link,
        }
        if post.files:
            match["files"] = [{"id": file_id, "name": name} for file_id, name in post.files]
        return match


def _type(channel: SlackChannel) -> str:
    """The channel's type as conversations.list's `types` names it."""
    if channel.kind != "channel":
        return channel.kind
    return "private_channel" if channel.private else "public_channel"


def kept_text(text: str) -> str:
    """A posted message's text as Slack keeps it and gives it back: its markup (`<…>`) as it was,
    and elsewhere `&`, `<` and `>` escaped and each bare web address linked (`<https://…>`)."""
    kept: list[str] = []
    end = 0
    for piece in _MARKUP.finditer(text):
        kept += [_escaped(text[end : piece.start()]), piece.group(0)]
        end = piece.end()
    return "".join([*kept, _escaped(text[end:])])


def _escaped(text: str) -> str:
    escaped = re.sub(r"&(?!amp;|lt;|gt;)", "&amp;", text).replace("<", "&lt;").replace(">", "&gt;")
    return _ADDRESS.sub(lambda address: f"<{address.group(0)}>", escaped)


def _within(post: SlackPost, params: dict[str, str]) -> bool:
    """Whether `post` is inside history's or replies' `oldest` and `latest`."""
    ts, inclusive = float(post.ts), params.get("inclusive") == "true"
    oldest, latest = params.get("oldest"), params.get("latest")
    after = oldest is None or ts > float(oldest) or (inclusive and ts == float(oldest))
    before = latest is None or ts < float(latest) or (inclusive and ts == float(latest))
    return after and before


def _page(items: list[Any], key: str, params: dict[str, str]) -> Json:
    """One page of `items` from the cursor (an offset), `limit` long, and the next cursor."""
    start, size = int(params.get("cursor") or 0), int(params.get("limit") or 100)
    following = str(start + size) if start + size < len(items) else ""
    return _ok(**{key: items[start : start + size]}, response_metadata={"next_cursor": following})


def _ok(**body: Any) -> Json:
    return {"ok": True, **body}


def _not_ok(error: str) -> Json:
    return {"ok": False, "error": error}
