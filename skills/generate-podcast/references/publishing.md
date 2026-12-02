# Publish and deliver an episode

## Deliver the episode

- Publish the episode with `PublishFile`, then put the title as plain text above its MEDIA: line:

```text
{title}
MEDIA:work/podcasts/{slug}/{slug}.mp3
```

- After delivering, offer what applies:
  - When the episode is not published and was not blocked, offer a personal podcast feed. It is an RSS feed the user can add to Apple Podcasts, Overcast, Pocket Casts or most other podcast players, and future published episodes appear there automatically. Published episodes are public, so anyone with the link can listen.

  - When no schedule exists, offer a new episode on a regular schedule, such as every morning.

- The first time a feed comes up in a conversation, explain it in a sentence as above. Use shorter wording after that.

- When the user asks to hear their podcast or about their episodes, find them with `SearchPublishedFiles` and give each on its own MEDIA: line.

## Choose the feed

Atlas can't do this step yet: podcast feeds
- Keep one feed unless the user asks for a separate show. Run `manifest read` before publishing: `feeds` lists every show and `feed` is the one published most recently. When either has a non-empty `feed_url`, reuse that feed's `feed_title` exactly.

- The feed title picks the show. A title that matches an existing feed adds to it and any other title creates a new feed, so reuse a title character for character and never reuse one for a different show.

- For the first feed, choose a title from the name the user gave Atlas, such as "Today with Alex".

## Publish

- Publish an episode generated without `--publish`:

```sh
scripts/podcast-helper (missing) publish \
  --slug <slug> \
  --feed-title "Today with Alex" \
  --feed-description "Daily news and tech updates"
```

- It prints `feed_url`, `episode_url` and `subscription_links`. The helper refuses an episode that is already published, because publishing appends a new entry and would duplicate the episode in every subscriber's feed.

- A publish that brings a new show cover replaces the covers of that feed's episodes in the catalog. A series show keeps its series cover, and an episode changed with `update-cover` keeps the show's existing cover when published. Other feeds keep their own artwork.

## Handle a refused publication

- Public publishing goes through a content review. A result with `"blocked": true` was not published. Relay its `error` plainly and stop, without retrying, rewording the script or trying another way to publish. The local audio and catalog entry remain, and saving to the user's own Spotify is not affected by this review.

- A result with `"retryable": true` means the review could not run. Tell the user publication can be retried later with the `publish` command above, reusing the feed's exact `feed_title`.

- When `generate --publish` returns `published: false` with `publish_error`, the audio was generated but publication failed. Relay the error and do not say the episode reached the feed.

## Present published links

- After publishing, show the listen link again. Confirm in plain words that the episode is on the user's personal feed, the RSS feed they subscribe to in a podcast app, and that published episodes are public, so anyone with the feed link can listen.

- On the first episode published to a feed, present the subscription links from the result. Skip them for later episodes in the same feed.

```text
Subscribe to your personal feed:

RSS feed URL (copy and paste into any podcast player):
`{subscription_links.rss}`

Or open directly in a podcast app:

- [Open in Apple Podcasts]({subscription_links.apple_podcasts})

- [Open in Overcast]({subscription_links.overcast})

- [Open in Pocket Casts]({subscription_links.pocket_casts})
```

- Show every published `https://` URL, such as the feed or an episode, as copyable code in backticks. Never show it as a bare URL or a `[label](https://...)` link, because native clients may fail to open it and the user should copy it. Do not offer direct episode download links.

- Only MEDIA: listen lines and the podcast-app links (`podcast://`, `overcast://`, `pktc://`) may be clickable.

## Move a feed to the current format

- Move a feed only when the user agrees:

```sh
scripts/podcast-helper (missing) migrate-feed \
  --feed-title "Today with Alex"
```

- The command starts a new feed for the show by moving its most recent episode into it, and new episodes publish there from then on. The old feed stays up as a read-only archive titled "ARCHIVE: <title>" with the earlier episodes and receives no new ones. Schedules that publish to the show by its title keep working unchanged.

- On success, present `subscription_links` as above, mention that the new feed starts with `seed_episode_title`, and tell the user to switch their podcast app to the new feed. Older episodes remain in the archive feed.

- An error saying the show already uses the current format means there is nothing to move.

- A result with `"catalog_update_failed": true` means the show did move, but recording it failed. Present its `subscription_links` so the user can switch, then run the same `migrate-feed` again to finish recording it. If it fails again, tell the user the move finishes automatically the next time the show publishes, and that publishing it is refused until then.

- An error saying switching over did not complete means the move was interrupted. Run the same `migrate-feed` again to finish it.

- A publish that returns `"feed_move_completed": true` first finished an earlier interrupted move to a new feed. Present `moved_feed.subscription_links` and tell the user to switch their podcast app, whether or not this episode published; report the episode's own result separately.

- Relay any other error plainly; new episodes keep going to the old feed.

## Schedule a series

- Create the requested series with `UpdateRoutine`, action "create", giving its name, instruction and schedule. A run can't see this conversation, so the instruction carries the topic, angle, cast, a reminder to research live sources, and whether to publish.

- A scheduled run never asks the user, so it makes the episode and reports it; publishing waits for the user's yes.
