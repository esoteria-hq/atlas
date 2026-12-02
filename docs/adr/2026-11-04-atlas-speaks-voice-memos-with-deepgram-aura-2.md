# Atlas speaks voice memos with Deepgram's Aura-2

Status: accepted.

When the user asks to hear an answer spoken, for a voice memo, voice note or recording, or for
something meant to be heard (a poem, a song), Atlas sends a voice memo the way Grok Bot does: one
SendToUser with type text and `voice_memo: true`, its words written as spoken sentences, and
nothing else that turn. The chat shows it as a memo the user plays.

- **The memo is words the app speaks, not a file.** Grok Bot's SendToUser takes `voice_memo`
  ("type:text without images or channel. Speaks content as a voice memo"), and its app turns the
  words into speech when the memo plays. Atlas does the same: the message keeps its words and the
  flag (`message.sent` and `session.history` carry `voice_memo`), and no audio file is made at
  send time. Grok Bot's harness rules come with it: a memo with images is refused, and an audio
  file attached after a memo in the same turn is refused with Grok's words ("A voice memo already
  carries this answer; don't also send an audio file."). The prompt's "How a turn works" carries
  Grok's pointer (skip the text acknowledgement, load the `voice` skill, the memo is the turn's
  only message), and the opening rule says memo turns follow it instead; the `voice` skill is
  Grok's, its Voice memos section only, since Atlas has no live voice calls.
- **Speech is made when the user presses play, a stretch at a time, and kept.** As Grok Bot's
  renderer does, the memo is cut between words into at most five stretches: the first at most 280
  characters, so it starts soon, then up to 1,500 each; words past the fifth aren't spoken and
  the memo says so. The desktop asks `voice_memo.segments`, then `voice_memo.audio` for each
  stretch in turn, fetching the next while one plays. The engine speaks a stretch the first time
  it is asked for and keeps it (`voice_memo_audio`, gone with its chat), so an unplayed memo costs
  nothing and a replayed one nothing more.
- **Deepgram's Aura-2 speaks it**, the `aura-2-thalia-en` voice from `config/models.yaml`'s
  `tts.voice`, with the server's `DEEPGRAM_API_KEY`: `POST /v1/speak` with the words as JSON,
  `encoding=mp3` and `mip_opt_out=true`. Deepgram already hears the user's audio for Atlas, so
  this adds no vendor and no key. A request takes at most 2,000 characters (Deepgram's limit,
  413 past it), above Grok's 1,500-character stretches.
- **It costs Aura-2's list price.** deepgram.com/pricing, read 2026-11-04: "Aura-2 | $0.030 /1k
  characters" on Pay as you go ($0.027 on Growth). Each stretch reserves its price through
  `allowances.reserve` before it is spoken and settles at it after, as GenerateImage's picture
  does; a refusal costs nothing, and a stretch that got no answer stays uncertain. A memo of the
  most words (about 6,300 characters) costs about $0.19.

The bubble marks the word being spoken by how far the stretch has played, as Grok Bot's does when
it has no word times: Aura-2 returns none. A pressed word plays from there.

## Considered options

- **OpenAI's speech model** (`gpt-4o-mini-tts`), on the server's OpenAI key: tone can be steered
  in words, but it is a second vendor for the user's audio, and Deepgram already holds that role.
- **xAI's voice**, which Grok Bot most likely uses (its speech comes from Cursor's server, so the
  provider isn't visible): a new key and vendor for no gain the developer asked for.
- **An audio file made at send time**: what Grok Bot doesn't do. It costs for memos never played
  and adds a file to every memo turn, which Grok's own rule forbids.

Not built: a voice picker or speed in Settings (Grok has one per bot), and stopping a memo while
Dictate listens.
