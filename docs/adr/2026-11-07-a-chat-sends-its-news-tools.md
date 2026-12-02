# A chat sends its news tools

A headline card shows only when the run that talks to the user calls the tool that found the
story ([Info cards show by id](2026-11-07-info-cards-show-by-id.md)). Grok Bot's render cards come
the same way, from search tools its chat agent calls itself
(`~/code/grok-re/system-prompt/cards/CARD-TYPES.md:154-161`).

Atlas's chat sent its 21 Grok Bot tools and the web tools, and left the news tools to be found
with `GetDynamicTools`, while `WebFetch` and `Task` were in front of it. In verify run
2026-11-07-09-39-24-17491, asked for the top Hacker News stories about AI agents, the chat called
`WebFetch` on hn.algolia.com. Asked for a market scan of Hacker News and Reddit, it handed the
scan to a Subagent. Both answered with links in prose and no cards. (Hacker News was also
switched off in that run's Profile and Reddit wasn't connected, so only `ReadFeed` was in its
catalog; this decision is about the chat that has them.)

So a chat now sends `SearchHackerNews`, `ListHackerNewsStories`, `SearchReddit`,
`ListSubredditPosts` and `ReadFeed` with every request (`discovery.NEWS_TOOLS`). Each is sent only
while it works, as every sent tool is: Hacker News while it is switched on in Connectors, Reddit
while it is connected. `ReadFeed` needs nothing more. Each one's description tells the chat to
call it itself for stories the user wants to see, not `WebFetch` on the same site or a Subagent
(`info_card_ids.CALL_IT_YOURSELF`). The market-scan skill reads Reddit with these tools and falls
back to a `site:reddit.com` web search only while Reddit isn't connected.

What this costs: up to five more definitions in every chat request, cached with the rest.

Sending the tools wasn't enough. In verify run 2026-11-07-13-58-51-78826 (case 7), with Hacker
News on, the chat called `SearchHackerNews` and `ListHackerNewsStories` itself, got card ids, and
then handed "rank the live AI-agent stories" to a Subagent. The user waited about 3.5 minutes
for a list in words. So each description now also says to pick and rank the stories from what
the tool returned and show them in the same turn, and not to hand a ranking or a pick of the top
few to a Subagent, which gets no card ids (`CALL_IT_YOURSELF`). If the chat does delegate, the
ids it was given still show when the Subagent reports
([Info cards show by id](2026-11-07-info-cards-show-by-id.md), How long an id lasts).

## Considered options

- **A catalog hint instead.** Rejected: the hint sits in the prompt beside a tool the chat still
  has to look up, and in the run above it never looked.
- **Give a Subagent card ids.** Rejected: a Subagent can't talk to the user, and its report is
  read by the chat, not shown. Grok Bot's cards come only from the chat agent's own calls.
