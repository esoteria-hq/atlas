# Connect Google says what Atlas does with the data first

Status: accepted (2026-12-08).

Google's Workspace API user data policy, as updated in 2026-09, asks an app that sends Google data
to an AI for an in-app notice right before Google's consent page (not only in a privacy policy), an
affirmative opt-in, a prominent link to the privacy policy, and help on how users delete their data.
Reviewers of a restricted-scope app also look for a clear way to delete what it stored. Before
this, the Connect Google drawer listed what Atlas reads and asks first, had no privacy link, named
no AI provider, and said disconnecting deletes nothing Atlas read.

## Decision

- **A notice comes before Google's page, wherever a Google sign-in starts.** The Connect drawer,
  Add another account, Switch account, a chat's Connect card, Home's mail offer and onboarding's
  Connect all say it first (`app/connectors/data-notice.tsx`; `useSignInHere` opens it as a drawer).
  It says what Atlas reads (Gmail, Calendar, the Drive files it makes, Docs, Sheets and Slides),
  what it drafts and when it sends, what it changes when asked, that what it reads stays on the
  computer Atlas runs on, every company that can get some of it, and links Esoteria's privacy
  policy, how to delete your data and esoteria.ai. Only its "Agree and continue to Google" starts
  `connection.start`; "Not now" starts nothing.
- **What it changes is what Google's catalogue lets it call** (`integrations/google_catalogue.py`,
  `tools/calendar.py`): it edits Docs, Sheets and Slides; adds, moves and cancels events and
  answers invites; labels and archives mail; makes files in Drive and shares only those it made.
  It refuses every other delete, so the notice says it never deletes mail or files.
- **Every company that can get some of it is named, in one slot.** `model_key.get` answers
  `recipients` (`api/data_recipients.py`): the AI Atlas runs on first, which gets everything, then
  each other company a call can take some of it to under the settings and keys this engine has
  now, with what it gets. One line a company: a company that already gets everything gets no
  second line. The notice lists them, and Agree waits until they are read. It never says whether a
  company trains on the data: how Atlas treats one that may is decided later, as a rule per entry
  of that list (block or warn), with no change to its shape.
- **Disconnect Google asks: keep what Atlas read, or delete it.** Keep is the default and works as
  before. Delete sends `connection.remove` with `forget`, which deletes what Atlas kept from that
  account (`store.connection_forget`), even when Google won't sign Atlas out, in one
  transaction with the connection, so a removal that stopped before it keeps the connection to
  press again, or to reconnect as it was. The connection is kept as forgotten in that same
  transaction, and each table holding what Atlas read refuses a row for it (a trigger per table),
  so a Gmail notice, first look or chat run still reading when the delete finished keeps nothing;
  the account connected again comes back under a new id. The chats, Rolodex, memory, cards, meetings
  Atlas recorded and the files it put in Drive stay: they are what the user and Atlas made, and
  Forget everything deletes them. Only Google offers the choice for now.
- **Switch account asks the same about the account it lets go**, and passes the answer to that
  account's removal once the new one lands.
- **What Atlas already sent elsewhere is outside its delete**, and both Delete it and the help page
  say so: each company keeps it under its own terms.
- **Settings › Privacy links the privacy policy, how to delete your data and esoteria.ai.**
  [`docs/delete-your-data.md`](../delete-your-data.md) is the help page's text; the app links where
  it is published, `https://esoteria.ai/privacy#delete-your-data`.

## Where Google data can go

Each route below is one `data_recipients.recipients` names when it is live. "Off the
subscription" means the user's own key's company while that key works
(`OwnModel.transport`), else the company of the model's API on Atlas's own key
(`model_keys.use`), else nowhere.

1. **The AI Atlas runs on: everything it reads.** A subscription's company (Claude: Anthropic,
   ChatGPT: OpenAI, `loop.on_subscription`), else the own key's (OpenRouter passes it on to the
   maker of the model chosen there), else Atlas's own model's (`config.model_api`). Side calls
   (titles, summaries, memory upkeep) go the same way (`openai_transport.OpenAITransport.stream`).
2. **Pictures on a subscription: off the subscription.** A subscription takes no call that shows a
   picture (`subscription_choice.plan_answers`): `look_at`, scanned PDF pages from Drive or mail
   attachments (`tools/files.py`, `file_words.py`), rendered pages of files it made.
3. **Auto Review: off the subscription when Atlas isn't on one**, on `llm.reviewer`'s model
   (`harness/auto_review.py`); a subscription takes its one-tool call.
4. **Helpers on a model of their own** (`llm.subagents`, none by default): off the subscription
   (`Agent._model_of`, `loop.on_subscription`).
5. **Videos from mail and Drive**, while the key file holds Gemini's key (`config.watches_videos`):
   off the subscription on Gemini's model, so the own key's company while one works
   (`GeminiTransport` keeps `OwnModel`), else Gemini (`subagents.py`, `delegation._media`).
6. **TypeSafe: each new email, calendar or Drive change** with the two emails before it, to decide
   whether it wakes Atlas, whenever `TYPESAFE_API_KEY` is set (`api/ambient_decision.py`).
7. **Deepgram: the sound of a video** handed to a helper, voice memos read aloud, and the names of
   people and companies from the Rolodex and the connected accounts, which dictation and a
   meeting's transcription listen for, while `DEEPGRAM_API_KEY` is set
   (`integrations/deepgram.py`, `deepgram_speak.py`, `api/voice_memos.py`, `voice/vocabulary.py`).
8. **Web search: what the model searches for and pages it reads.** Tavily (`TAVILY_API_KEY`), and
   Perplexity behind it when `PERPLEXITY_API_KEY` is set too (`integrations/tavily.py`,
   `perplexity_search.py`). Perplexity also gets what a routine's web watch looks for whenever its
   key is set, Tavily or not (`api/web_watch.py`). Blitz for people and company lookups once this
   profile has its share (`blitz.lookups_configured`).
9. **OpenAI's images: the description of a picture the user asks for, and any picture they give
   it to work from**, while OpenAI's key is set and the image model is priced
   (`openai_images.images_configured`).
10. **Langfuse: a copy of each model call**, while config.yaml names its address and the key file
    its keys (`langfuse_config.langfuse_settings`), named with its host.

Not named, because no fixed company is behind them and each is the user's or model's choice of
destination: websites Atlas's browser or public research sources visit, other connected apps and
MCP servers a tool call writes to, and the cloud computer. Coding jobs go through the model relay
to route 1's company off the subscription.
