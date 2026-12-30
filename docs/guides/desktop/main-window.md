# The main window

The main window's frame: the keyboard, the look, the shell (rail, top bar, ⌘K, toasts), work sections and Make, reaching Atlas, the page frame and page asks, and what Atlas keeps for itself. Moved from `desktop/AGENTS.md`.

Old Atlas's paper-and-ink front end, ported a page per ticket.

**Keyboard** (`components/use-roving-list.ts`, `lib/keyboard-focus.ts`). Each
page has one list the arrows walk; its stops are its rows and, when one is open, the open card, in
visual order (Home: its row at the foot; Needs you: every tile and the open card; Settings: the
list of sections); on a lane Left and Right go along it. A letter typed with nothing focused opens
the page's box, unless the page takes it first (`components/orb/use-reach.ts`). With nothing
focused, ArrowDown enters the list at the lit card if there is one, else the first row; ArrowUp
from rest does nothing until a stop was focused. ArrowDown and ArrowUp move the raise from stop to
stop, Home and End go to the first and last, and in a grid ArrowLeft and ArrowRight go tile to
tile while ArrowDown and ArrowUp go to the nearest tile on the next line. Return on a row opens it
in place as the lit card (`show`, so the user picked it); Return on the open card itself does
nothing, so the main key is never one stray Return away. ⌘Return anywhere in the lit card presses
its main key exactly as a click does (a purchase still asks for the passkey; a disabled key stays
put). Tab walks a card's fields and then its keys left to right, ending on the main key. Escape
closes the open card to its row wherever focus is, in the card, on a row beside it or in the rail
(Rule B, `components/open-layer.tsx`): 150 ms, `animate-close`, the raise and focus on that row and
nothing lit (`$unlit`). With nothing open, Escape on a row keeps it and follows the page's crumb,
if it has one. The arrows, Home and End count as keyboard use, as Tab does, so the focus ring shows
after them; typing in a field never does. A lit card's mark is its light, so it wears no ring while
it holds focus, except under more contrast or forced colours (R83, `card-frame.tsx`). Moving the
raise never moves the light: only opening a row does, so a spoken yes never lands on a row the
user only walked past.

- The look: `app/main-window.css` makes old Atlas's tokens the Tailwind theme (`bg-paper`,
  `text-ink-2`, `border-hair-2`, `text-grow`, `font-display`, `text-page`, `rounded-paper`,
  `shadow-pop`); what each is for: `docs/design.md`. Satoshi is the one face
  (`brand-font.ts`), and the system's mono is only for code. Old Atlas's enamel keys, keycap and chips
  are the one component stylesheet, `components/ui/paper.css`, which `Button`'s variants
  (`primary`, `provider`, `yes`, `save`, `quiet`, `soft`, `ghost`, `faint`, `deny`, `plain`,
  `outline`, `link`, `picker`; sizes `default`, `sm`, `lg`, `icon`, `icon-lg`, `icon-sm`, `icon-xs`)
  put on; Textarea's variants `default` and `paper`, its sizes `default`, `lines` and `grows`. Icons are Atlas's own
  one family (`components/icon.tsx`, its paths in `components/icon-paths.ts`), never lucide or an
  emoji. The pages are plain paper (`docs/design.md`, "Light and
  dark"). The orb everywhere
  (`components/orb/atlas-orb.js`, `Orb.tsx`) is brand v5's one engine, the logo's and the
  website's: one shared animation frame draws every running orb, Reduce Motion and the screen's
  pixel ratio are followed live, small orbs that only drift (at rest, or gathered and waiting on the
  user) are drawn about 20 times a second instead of on every frame, and an idle orb settles (its light eases to rest in about 300 ms,
  then stops) while Atlas is behind another app, moving again on focus. The shell draws one for
  every page (`app/shell/PageOrb.tsx`) and a page draws none
  (`docs/adr/2026-12-25-atlas-is-the-sun.md`). It is the sun over the page (`AtlasSun.tsx`, its place
  from `components/orb/SunWay.tsx`), sits in a box while one is open, or stays where the user set it down
  (`$perch`).

- The shell (`app/shell/`): the rail, the top bar and the page, as old Atlas's `Shell.tsx`.
  `nav.ts` holds where the window can go (`Places`, which each folder's `page.ts` fills in, and
  so `Section`) and how the rail, crumbs and ⌘K name each place; `nav-stack.ts` is old
  Atlas's back/forward stack (Back returns where the user came from, with its `id`, `tab` and how
  the page was set); `store/nav.ts` holds it per window. A page names its crumbs with
  `useScreenMeta`, and gives the bar its own Back (`back`) when what it shows is a view in its own
  place that is no step of the history: Make's open piece or site, which Back closes. Escape leaves a field, then closes the one open thing, then follows the page's
  crumb, never history (Rule B); ⌘[ and ⌘] go Back and Forward, as two fingers swipe (`swipe.ts`). ⌘K
  (`Palette.tsx`, ranked by `palette-rows.ts`) finds pages and sessions, by title and by words
  said in them (`session.search`, the matched words marked), and its last row asks Atlas in a new
  session. Its rows come from `palette-sources.ts`: a page that joins ⌘K adds its hook there. Menus and dialogs are Radix through shadcn (`components/ui/dropdown-menu.tsx`,
  `dialog.tsx`) in old Atlas's paper look.
  `components/toast.tsx` is the one toast host, at the window's bottom right, each toast carrying
  a close button (`×`): plain toasts (`toast`, `toastWithSilentUndo`) stay 3.2 s, Undo banners
  (`toastWithUndo`) stay 5 s, and both keep their `⌘Z` entry on `store/undo.ts` for 30 s even
  after fading or being closed; what is pinned at the
  window's foot (the chat's message box, Home's row, a lane's rule, a window's keys) is a floor
  (`useToastFloor`) that a toast over it rises above, so it never covers their keys; one beside the
  toast (the message box with the side pane open) leaves it at the foot. `components/crash.tsx`
  catches a page that throws.
  Tell us sits in Settings (`settings/TellUsTab.tsx`, behind the line beside Updates on desktop and
  at the bottom of Settings on the website), hidden on a Self-hosted Atlas, whose notes nobody at
  Esoteria reads. Send stays off while the box is blank and sends the note once (`feedback.send`,
  under one request key); a sent note clears the box with the thanks toast, and one that couldn't
  go keeps its words and offers Try again. Return makes a new line there; only Send sends.

- The rail (`shell/Rail.tsx`, the Work row in `RailWork.tsx`, the account menu in
  `RailMenus.tsx`), top to bottom: the brand, Search or ask (⌘K), the pages in three groups a gap
  apart, named only to a screen reader (`nav.ts`): "Your day" (Home, Needs you, Calendar), "Your
  business" (the Work row, People, Library) and "Atlas" (Routines, Plugins); then the Team, then
  Chats, with New chat as the + beside the word, taking all the room left, and at the foot a new
  Atlas's card while one is ready, then the account row. The Work row (a briefcase) opens the Work page
  (`work/WorkOverview.tsx`); the arrow at its end (`Work areas`) opens a menu beside the rail: All
  work, Sales, Marketing, Finance, Operations and Make. Each area's item opens its page and carries the count of what needs the
  user there, by the area page's own rule (`needsIn` in `work/area-of.ts`), and its description
  says "Atlas is stopped on something here" while Atlas is stopped there; the Work row reads as
  current on an area's page and says it for them. A page with no row of its own lights its parent's
  (`RAIL_PARENT`): a document Library's, a meeting Calendar's, a person's page People's. No rail row
  draws a pause mark (removed 2026-12-07 at the user's request: it read as a pause button); a chat that waits on
  the user says ", waits on you" in its name. The Right arrow on the Work row opens its menu on the
  first item; Escape closes it. The account row (initials, name, its company's domain, an
  up-chevron) opens a menu upward, by a click, Return or the Up arrow: the account line (the
  mailbox), which opens Settings' Account, then Settings, Memory, Activity and Send feedback; while
  a connector is lost, "Connectors need a look" too, carrying the count of lost connectors that
  Needs you does not already say (R70). While a connector is lost the initials wear an ink dot, the second line reads
  "Connectors need a look" and the row's name ends ", connectors need a look", so the warning is
  never only in the menu. Folded (64 px), the pages are their icons alone, with no
  chevron, the chats one Chats mark and the account row its initials, opening its menu beside the
  rail; on a narrow window the
  rail is the menu over the page and keeps the open rail's rows. Activity and
  Settings are reached too from the app menu, their keys, ⌘K and other pages' links. Every menu the
  rail opens takes the dropdown's rail look (`look="rail"` on `DropdownMenuContent`: a brighter
  panel, 36 px rows in the body's size, the page the window is on lit), and the rail's icons are the
  app's one family, filled on the page the window is on.
- Work sections and Make. Every area's name, mark, other names, apps,
  routine suggestions (Atlas noticed, each tile led by the faces of the people its evidence
  names and ending in its money when the engine sends them) and starters come from one table,
  `app/work/areas.ts`; an area page's connect tile says the engine's `why` in place of its fixed
  line and comes first when it has one; no other file types
  an area's label. An area is drawn (on the rail, in ⌘K, the phrases, the links and the Go menu)
  only while its `rail` is true, which is all five today (R208). Where the engine cannot yet place
  work in an area (an engine ask, V29) its page says `Atlas has nothing to show here yet.`, which is
  never false; turning `rail` false is the whole change that takes an area off every door. The
  Work page (`app/work/WorkOverview.tsx`) is the areas as places side by side (`AreaTile.tsx`): each
  its name, one live figure (`area-figure.ts`), what needs the user there and
  what can be started, the whole card the way in; then what Make can be asked for. Its numbers are the area pages' own (`useAreas`, `app/work/area-of.ts`, which reads
  the engine's `area` on cards, acts and files, and places connectors by their category). An area
  page (`app/work/WorkPage.tsx`) is one lane: what needs the user, the area's own board and
  shelves, its routines, chats and what is done, then `Start something` (`StartGallery.tsx`) and
  its apps (`ConnectTile.tsx`). On both, a start under the pointer says its words beside Atlas, and
  what is typed in the box lights the starts it names. A live card on a Work page carries
  `data-work-lit` (`components/lit-card.ts`), which focus and scroll code find as they find
  `.dotlight` elsewhere (neither draws a dot halo). The Go keys
  are fixed by the table's order over all five areas and never move: ⌘1 Home, ⌘2 Needs you, ⌘3
  Make, ⌘4 Sales, ⌘5 Marketing, ⌘6 Finance, ⌘7 Operations, ⌘8 Calendar, ⌘9 People, ⌘0
  Routines; a key whose area is not drawn does nothing. The window gives the menu bar its Go list
  (`menu.setGo`, from `nav.ts` `GO_MENU`), so the rail's areas and the menu bar cannot
  disagree.

- Reaching Atlas (`store/reach.ts`, shown by `app/shell/Banners.tsx`): the banner shows main's one
  connection state (`window.atlas.reach`, `shared/reach.ts`), the one the tray shows, with the
  window's own chat socket in one place (`windowReach`): while Atlas is reached but only this
  window's socket is down, the banner says "Checking connection…" (this chat isn't connected) and
  the tray still Connected. The window owns its chat socket and reports each move of it to main;
  main told Atlas answers on its own socket, the window's dials at once, and every read that
  failed reads again when the window's socket opens. While its socket isn't open, the window asks
  main's sign-in check (`api/sign-in.ts` → `main/sign-in.ts`, the server's `/health` with the
  token), because a refused token looks like a dead socket. A 401 (the key refused), or with no
  socket open a 403 or the gateway's wrong-token 429, or no client.json at all ("Sign in to
  Atlas"), opens the Signed out takeover (`app/access/SignedOut.tsx`): Sign in signs this computer
  in through the user's browser (`window.atlas.signIn.start`, `main/browser-sign-in.ts`: a loopback
  address on 127.0.0.1 while it waits, PKCE, the gateway's `/desktop/authorize` and
  `/desktop/token`, the key saved in client.json by `connection.ts`'s `saveConnection`, to the
  server client.json names or `DEFAULT_SERVER_URL`), then Atlas reopens so every socket and the
  device line start with the new key; Check again asks again. A Self-hosted Atlas has no
  Esoteria sign-in. Its Signed out offers Sign in on this Mac when the Atlas is the one this
  computer's installer set up (`window.atlas.selfHosting.signInHere`,
  `main/self-hosting/sign-in-here.ts`: that Atlas's own `atlas setup`, only once it refuses the
  app's key with a 401 and the profile keeps no key, then Atlas reopens; held while a Sign out
  here is still forgetting, `$signingOut`; where it can't, it says to run `atlas setup`); for an Atlas on another computer, the connect code's
  box, for a code from `atlas connect` there; otherwise it says to run `atlas setup` where Atlas
  runs. Each offers Check again. After a Sign out pressed here that couldn't delete part of what
  this computer kept (`$notForgotten`), Signed out names those parts with Try deleting again, which asks
  main again and reopens Atlas once all are gone. Out of reach, the banner says
  "Checking connection…" before any socket has opened, "Reconnecting to Atlas…" once the last
  open one dropped, and "Atlas is offline." only once Atlas hasn't answered for 20 seconds (no
  socket open, no check answered) and the last check failed (a quick engine restart never says
  it); the website, with no main, keeps
  the same state itself (`web/bridge.ts`). A socket opening as the window opens gets a second
  before the first check; while it isn't open the window checks every second while it is on
  screen, offline included, and a check the server answers has it dial within 250 ms, so Atlas
  back shows as connected within about a second however long it was out of reach. Hidden or
  minimised (main says which, `window.atlas.mainWindow.onShown`: with background throttling off
  the page's own visibility always says visible) it checks every 10 s, and at once when shown
  again. "Atlas is back." follows offline or Signed out, never a
  short drop. Atlas on this computer that stopped as it started (an engine without the Vault key
  its sealed sign-ins need, or with one that opens none of them) left why in the profile's
  `engine-cant-start.txt`; while Atlas can't
  be reached, main reads it (`main/engine-cant-start.ts`, only for an Atlas at this computer's own
  address, `window.atlas.reach.cantStart`) and the window shows its words in an ink banner named
  "Atlas didn't start" over every page (`Banners.tsx` `CantStartLine`), asked again each time the
  reach moves and every 5 s while Atlas can't be reached, so an engine started again while the
  window stays Offline shows its new words or takes them away. Words older than the moment the
  window last reached Atlas (the file's modified time against `useOutOfReachSince`) stay hidden:
  a hand-run engine's, left while the window reached the service's engine. Atlas in Docker leaves
  its words inside the container's volume, which main doesn't read: there the window shows only
  that Atlas is out of reach, and `docker logs atlas` says why. A 402 is signed in
  with a Plan that stops Atlas (`shared/sign-in-verdict.ts` reads its reason for main and the web
  bridge alike): no-plan, setting-up, full or locked opens the Plan
  takeover (`app/access/PlanScreen.tsx`), checked again every 5 s so paying or the build moves the
  window on by itself. No plan shows Start your Atlas: the orb, the price `/account/plan` reads
  from Stripe and what a Plan gives (each line ticked), and Continue to payment
  (`window.atlas.account.startPlan`: the website
  posts `/plan/start`, which goes on to Stripe's checkout; the app opens the Plan's page in the
  user's browser) over the link "Already paid? Check again"; with no price, paying isn't set up
  and only Check again shows. Setting up your Atlas shows the orb working, a progress line
  ("Setting up") and where the user is: "Payment received" (only for a paid Plan; a Free plan is
  built too) and "Building your private Atlas"; nothing comes after it but Atlas, since a
  computer with permissions still to ask shows onboarding meanwhile. Each of the four has Check
  again, which asks the server now, reads the Plan and the account again and says what it found
  (or that Atlas couldn't be reached: the screen then keeps the server's last word, never falling
  back to Start your Atlas), and a foot with who the app is signed in as and Sign out, the one
  Settings › Account has (`app/settings/SignOut.tsx`). The app and the website sign in apart, so
  the app's foot also says the website may be on another account (not while Atlas is being built).
  A Plan that stops Atlas takes no recording either, so Sign out there first says how many
  meeting recordings waiting on this computer it deletes. Settings' Billing
  (`app/settings/BillingTab.tsx`) holds the Plan
  (`PlanSection.tsx`: its state, next charge, member since, billed to), and for a Plan paid
  through Stripe the card, the year's invoices with View, and Cancel plan, which Atlas asks about
  on its own confirm and carries out itself (`account.cancelPlan`; Keep my plan is
  `account.keepPlan`), with no trip to Stripe. Update card opens Stripe's card box on the page at
  the website (`CardSheet.tsx`, `account.cardBox`, `web/card-box.ts`) once the server has a
  publishable key (`/account/billing`'s `card_box`); the app opens that page in the browser
  (`/?card=1#billing`), and with no key it opens Stripe's card page (`account.openBilling`, only
  a `billing.stripe.com` address), which returns to `/#billing` (the web bridge's
  `mainWindow.takeNavigation`, told by `onNavigate` on a `hashchange` when the tab didn't reload).
  A failed renewal puts a banner on top. Then the Atlas balance. Account keeps Delete my account (the Plan's
  page) and, at the website, Get the Mac app once `/account`'s `mac_app` names a published one,
  as does Home's dismissible line (`app/shell/Banners.tsx`). A renewal whose payment failed shows
  a line under the banner whose Update card opens Billing (`api/plan.ts`). The health line (the one thing most in need of fixing: "Atlas can't reach its AI model" with
  the engine's reason while `model.health` has one, the engine holding the work meanwhile; for an
  invited guest whose free week's AI allowance is used up, `allowance_used`, "Your free week's AI
  allowance is used up" with Start a plan, which opens the Plan's page offering each Plan in the
  week's place (`account.startPlan`: from the app with `?from=app`, ending on Payment received,
  back to the app; at the website `/plan`); with `fix` `yours`, Atlas held on the user's own AI,
  the words for what Settings › Language offers there (`shared/no-ai.ts`): "Atlas has no AI to run on
  yet" with the subscriptions and the key on a self-hosted Atlas with nothing chosen, "Atlas can't
  use your Claude subscription" with the engine's reason on a subscription that can't run, else
  "Atlas needs your AI key" with the engine's reason, each with Open Settings › Language; else the
  engine's first connection that needs reconnecting, `engine-connectors.ts`'s `healthOf` over
  `connector.list`, its Reconnect opening that connection's window; else, on a Self-hosted Atlas
  whose own Chrome can't start, `browser.health`'s "Atlas can't browse here" and why,
  its fix in the title, Copy command putting the command on the clipboard) sits under the banner, above the top bar. Takeovers draw no rail or bar and sit in
  `components/takeover.tsx`'s frame; a newer Atlas shows on them as the update note at the top
  right (`UpdateNote`), since they have no rail for its card.

- Pages share one frame (`components/page.tsx`: `Page` with its title, one line under it and the
  Atlas line; `Section`, whose label is its heading and whose `count` follows it (`Your routines · 4`); `Tabs`,
  one Tab stop and one look, the one that is up a flat key of ink, for a page's parts and a list's
  filters alike; `Empty`;
  `Skeleton`, never a spinner or a zero). The frame stretches each child to the page's width
  except screen-reader-only ones (`sr-only`), which keep their 1px: stretched, one stands past the
  right edge and scrolls the window sideways (`tests/renderer/status-line-width.test.tsx`). A page that asks keeps its ask in `app/page-ask/`: its
  words and what it shows in `page-asks.ts` (pure, tested on their own; no fixed suggestions), what Atlas suggests asking there in `useSuggestedAsks`
  (the sources' `suggestAsks`, `page.suggest` from the page's lines and, on a page that is one
  thing, its `subject`: the meeting page, a Rolodex page and a document name theirs by id, a list
  none; asked again on each visit, as the engine keeps its answer while its facts stand; a
  recorded call asks only once its write-up is read; none when Atlas suggests none, and the
  "Say …" line hides; the line never wraps: a suggestion it can't hold whole keeps its room unseen
  (`useMeasuredFitting`) and is neither reached nor said, the first always shown, its words cut
  with an ellipsis on a line too narrow; the `Suggestions` group reports what it shows once a visit and the chip
  picked, by click or by voice, through the sources' `reportSuggestions`
  (`api/suggestion-reports.ts`), a failed report changing nothing), and `PageAsk`. A page has no box
  at its foot: what can be asked floats beside Atlas, and the box unfolds round them when it is
  reached for, its answers under it (`components/ask-float.tsx`; whether it is open,
  `store/atlas-box.ts`). `PageAsk` holds the page's asks in `usePageAsk` and draws
  `PageAnswers.tsx`. Answers come from `askAboutPage` in the
  sources (null hides every
  page's ask; `pageAsks` lists the page kinds the engine answers about, and every other page's
  ask stays hidden); a page with a conversation of its own names it, and `keptConversation` gives
  back what was asked there before. Words said over the window that are no say phrase and no card
  word are asked in the ask showing, with `on_screen` (`askAboutPage`'s `onScreen`, `page.ask`'s
  and `meeting.ask`'s `on_screen`); while it can't ask (still answering, or what was asked before
  not open) they are refused, "Atlas is still answering here." (`usePageAsk` `refusal`), and the
  box keeps what the user typed. An answer names the session the page's asks are kept in
  (`PageAnswer.session`, the engine's `session_id`); a routine Atlas saved or changed answering
  there shows no card: Atlas's own words confirm it. In every build `api/live-page-asks.ts` answers a meeting
  (`meeting.ask`, its Chat tab), a person's page and a document (`page.ask`, kept after the page's
  content through `PageAsk`'s `kept`); the list pages' asks wait for an engine method. Continue in a chat starts a session with the question. Home's box, the page
  asks and Work's, Routines' and Memory's boxes share `components/ask-float.tsx`; a chat, a new
  chat and Make keep theirs in sight.

- What Atlas keeps for itself has no page, card or control: its skills
  (`docs/adr/2026-10-12-the-app-never-shows-the-llm-wiki-skills-or-projects.md`; the Rolodex's
  pages replace the LLM wiki's; Projects are gone). The rail, a Rolodex page and a chat never read
  `skill.*`; ⌘K and the work areas read `skill.list` only to tell which starters can be listed,
  and no skill's name, description or file reaches the page (`api/skills.ts`). A routine is set up without a Project.
