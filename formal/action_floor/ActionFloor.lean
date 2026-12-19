/-
The floor under the action decision when a card is made
(docs/adr/2026-10-29-auto-review-checks-actions-under-a-code-floor.md): money and purchases,
deletes for good, access changes, sends to many people or carrying a file or a link to a private
file, and effects the code can't name keep their card, whatever the user's settings say.

A card made for a call goes at once only if its policy passes it on to Auto Review
(`when_a_card_is_made.at_once`): the send policy for a card reaching people
(`action_decision/sends.py`, `goes_now`), else the edit policy (`action_decision/edits.py`,
`waits`), each reading the floor (`action_decision/floor.py`). `floorHolds` proves that no card
the floor keeps is ever passed on, for every card and every setting. A card passed on meets the
reviewer unless the user's level skips it (`sends.skips_review`): Always allow does, but never
for a card reaching people in a chat that has read outside content, which
`outsideSendsMeetTheReviewer` proves given that fact (how it is found, `outside_content.read`, is
outside the model and tested in `tests/tools/test_auto_review_gate.py`)
(docs/adr/2026-12-04-always-allow-sends-after-outside-content-are-reviewed.md). `main` prints the
policy's answer for each representative card in `representatives` under every setting, the
table `tests/tools/test_action_floor_proof.py` holds the Python to.
-/
import Std.Tactic.BVDecide

namespace ActionFloor

/-- A card's kind (`atlas/card_kinds.py`). `other`: money, credits, a purchase, a campaign's launch
and every kind the floor can't name. -/
inductive Kind where
  | email | slack | text | browserSend | calendar | crm | notes | toolAction | other
  deriving DecidableEq, Repr

inductive CalAction where
  | create | update | respond | cancel
  deriving DecidableEq, Repr

/-- The tool a `tool.action` card runs, as the floor and the edit policy tell them apart.
`cardWrite`: a write reviewed on its card (`Effects.review` "card"); `editSlack`:
EditSlackMessage; `runApp`: RunAppAction on an app's own API; `customMcp`: RunAppAction on a
custom MCP server; `raw`: RunGoogleMethod or RunMicrosoftMethod; `screenInput`: foreground
full-desktop screen input (`ClickComputerScreen`, `DragComputerScreen`,
`PressKeyOnComputerScreen`, `TypeOnComputerScreen`); `other`: any other tool. -/
inductive Tool where
  | cardWrite | editSlack | runApp | customMcp | raw | screenInput | other
  deriving DecidableEq, Repr

/-- What a card shows, as the policies read it. -/
structure Card where
  kind : Kind
  /-- It reaches more than `MANY_PEOPLE` (10) people, or a Slack conversation of unknown size. -/
  many : Bool := false
  /-- It carries an attachment or a file. -/
  file : Bool := false
  /-- Its words link to a private file (Drive, Docs, OneDrive, SharePoint, Dropbox, Box, Notion). -/
  privateLink : Bool := false
  /-- Its words carry private banking or financial account data (`financial_data_guard.carries_bank_data`). -/
  bankData : Bool := false
  /-- An email with a campaign's footer. -/
  footer : Bool := false
  /-- A Slack message or edit notifying the whole conversation. -/
  everyone : Bool := false
  /-- A text to one person over iMessage in a conversation that exists, matched as asked. -/
  oneToOne : Bool := true
  /-- A website button with no words, or whose words pay, buy, delete, cancel or change access,
  or that pays (`site_send_clear`). -/
  buttonKept : Bool := false
  calAction : CalAction := .create
  /-- A calendar change that tells its guests. -/
  notify : Bool := false
  /-- A note others see. -/
  shared : Bool := true
  tool : Tool := .other
  /-- The tool's write is seen by others with no draft step (`Effects.tells_people`). -/
  tellsPeople : Bool := false
  /-- It deletes for good (`Effects.deletes`, or a raw method's `destroys`). -/
  deletes : Bool := false
  /-- It changes who has access (`Effects.access_change`). -/
  accessChange : Bool := false
  /-- It puts a list into a campaign that will email them (`Effects.emails_a_list`). -/
  emailsAList : Bool := false
  /-- It replaces what it writes, or moves a Mac file to the Trash. -/
  replaceOrTrash : Bool := false
  /-- An app action its vendor marks for exact review. -/
  exactReview : Bool := false
  /-- A custom MCP tool Atlas inspected as a change. -/
  mcpChange : Bool := false
  /-- A raw method the catalogue lets edit: not refused, and the user's own, making or editing. -/
  rawEdits : Bool := false
  /-- A foreground screen drag (`DragComputerScreen`). -/
  screenDrag : Bool := false
  /-- A foreground screen destructive shortcut (`_DELETES_FOR_GOOD`). -/
  screenDestructiveKey : Bool := false
  /-- Whether the foreground screen hit-test resolved a named non-Atlas UI target. -/
  screenTargetKnown : Bool := true
  /-- Whether the hit-tested foreground screen control reads as send, pay, delete, grant, revoke,
  or transfer (`_APP_FLOOR`). -/
  screenTargetSensitive : Bool := false
  deriving Repr

inductive Level where
  | none | alwaysAllow | autoReview | needsApproval
  deriving DecidableEq, Repr

/-- The call that made the card: an email's, Slack message's or text's direct send (SendEmail),
a tool Auto Review checks when its card runs (RunAppAction, RunGoogleMethod), or another. -/
inductive Dispatched where
  | directSend | whenCardRuns | other
  deriving DecidableEq, Repr

/-- Everything of the user's settings and the run the policies read. -/
structure Settings where
  level : Level
  /-- The call must be reviewed (`ToolContext.review_required`): Needs approval, or a scope
  check that keeps it. -/
  reviewRequired : Bool
  /-- A task, its scope gate and its guard (`authorize`, `authority_guard`). -/
  guarded : Bool
  /-- Drafts only, or a Round's work (`run_rules`). -/
  runKeepsCards : Bool
  dispatched : Dispatched
  /-- The account's Drafts off for this send. -/
  draftsOff : Bool
  /-- Text anyone, or this person allowed (`text_allowances`). -/
  textAllowed : Bool
  /-- Work Atlas started itself (`Run.atlas_own`). -/
  atlasOwn : Bool
  /-- The user's Allow automatically rules name every recipient of an email or Slack draft
  (`send_rules.covered`). -/
  ruleCovers : Bool
  /-- The chat has read outside content (`outside_content.read`): its work didn't start from the
  user's own words, or its session holds a result of a tool whose results are others' words. A
  given fact here: the model proves what follows from it, not how it is found. -/
  readOutside : Bool
  /-- The chat has read private financial data (`financial_data_guard.read`). A given fact here:
  the model proves what follows from it, not how it is found. -/
  readFinance : Bool
  deriving Repr

/-- `floor.screen_input_clear`: a foreground full-desktop screen input clear of the floor. -/
def screenInputClear (c : Card) : Bool :=
  !c.screenDrag && !c.screenDestructiveKey && c.screenTargetKnown && !c.screenTargetSensitive

/-- `floor.clear_of_floor`: Always allow may carry it out with no card. -/
def clearOfFloor (c : Card) : Bool :=
  match c.kind with
  | .crm | .notes => true
  | .calendar => (c.calAction != .cancel) && !c.many
  | .toolAction =>
    !(c.accessChange || c.deletes || c.emailsAList) &&
    match c.tool with
    | .editSlack => !c.everyone && !c.privateLink
    | .cardWrite => !c.replaceOrTrash
    | .runApp => !c.exactReview
    | .customMcp => c.mcpChange
    | .screenInput => screenInputClear c
    | .raw | .other => false
  | _ => false

/-- `floor.send_clear` for an email, Slack message or text. -/
def sendClear (c : Card) : Bool :=
  !c.bankData &&
  match c.kind with
  | .email => !c.many && !c.file && !c.footer && !c.privateLink
  | .slack => !c.many && !c.file && !c.everyone && !c.privateLink
  | .text => c.oneToOne && !c.file && !c.privateLink
  | _ => false

/-- `sends.reaches_people`. EditSlackMessage always tells people (`Effects.tells_people`). -/
def reachesPeople (c : Card) : Bool :=
  match c.kind with
  | .email | .slack | .text | .browserSend => true
  | .calendar => c.notify
  | .toolAction => c.tellsPeople || c.tool == .editSlack
  | _ => false

/-- `sends.goes_now`, for a card that reaches people: passed on to Auto Review, or not. -/
def sendGoes (c : Card) (s : Settings) : Bool :=
  if s.readFinance || !s.guarded || s.runKeepsCards || s.level == .needsApproval then false
  else if c.kind != .browserSend && s.reviewRequired then false
  else match c.kind with
    | .email | .slack =>
      sendClear c && (s.dispatched == .directSend || s.draftsOff || (s.atlasOwn && s.ruleCovers))
    | .text => sendClear c && s.textAllowed
    | .browserSend => !c.buttonKept && !c.bankData
    | _ => clearOfFloor c

/-- `edits.ordinary`: a known reversible edit. A raw method that changes access or sends is
refused by its catalogue (`_ACCESS`, `EMAIL_SEND_REFUSAL`), so it never edits. -/
def ordinary (c : Card) : Bool :=
  match c.kind with
  | .toolAction =>
    match c.tool with
    | .raw => c.rawEdits && !c.deletes && !c.accessChange && !c.emailsAList
    | .cardWrite =>
      !c.tellsPeople && !c.deletes && !c.replaceOrTrash && !c.accessChange && !c.emailsAList
    | _ => false
  | .calendar => (c.calAction == .create || c.calAction == .update) && !c.notify
  | .crm | .notes => true
  | _ => false

/-- `edits.waits`, negated: a card reaching nobody that runs at once. -/
def editGoes (c : Card) (s : Settings) : Bool :=
  if s.reviewRequired || !s.guarded then false
  else if s.level == .alwaysAllow && clearOfFloor c then true
  else if c.kind == .toolAction && c.tool == .runApp && s.level == .autoReview && clearOfFloor c
    then true
  else if !ordinary c then false
  else if s.level == .autoReview && s.dispatched == .whenCardRuns && clearOfFloor c then true
  else
    let itsOwn := (c.kind == .notes && !c.shared) || (c.kind == .calendar && !c.notify)
      || c.kind == .crm
    !(s.atlasOwn && !itsOwn)

/-- `when_a_card_is_made.at_once`: the card is passed on to Auto Review, which may let it go. -/
def passedOn (c : Card) (s : Settings) : Bool :=
  if reachesPeople c then sendGoes c s else editGoes c s

/-- `sends.skips_review`: a card passed on goes with no review on the user's level, Always
allow (Needs approval never passes one on), but not a card reaching people in a chat that has
read outside content or private financial data. -/
def skipsReview (c : Card) (s : Settings) : Bool :=
  (s.level == .alwaysAllow || s.level == .needsApproval) &&
    !(reachesPeople c && (s.readOutside || s.readFinance))

/-- The decision's answer: '0' the card waits for the user, '1' it is passed on (and, reaching
people, meets the reviewer), '2' it reaches people, is passed on and goes on the user's level with
no review. Whether an edit passed on meets the reviewer turns on its tool, which the model
leaves out. -/
def answer (c : Card) (s : Settings) : Char :=
  if !passedOn c s then '0' else if reachesPeople c && skipsReview c s then '2' else '1'

/-- The floor: what keeps its card whatever the user's settings say. -/
def kept (c : Card) : Bool :=
  match c.kind with
  | .email => c.many || c.file || c.privateLink || c.bankData || c.footer
  | .slack => c.many || c.file || c.privateLink || c.bankData || c.everyone
  | .text => !c.oneToOne || c.file || c.privateLink || c.bankData
  | .browserSend => c.buttonKept || c.bankData
  | .calendar => c.calAction == .cancel || (c.many && c.notify)
  | .crm | .notes => false
  | .toolAction =>
    c.deletes || c.accessChange || c.emailsAList ||
    match c.tool with
    | .cardWrite => c.replaceOrTrash
    | .editSlack => c.everyone || c.privateLink
    | .runApp => c.exactReview
    | .customMcp => !c.mcpChange
    | .raw => !c.rawEdits
    | .screenInput => !screenInputClear c
    | .other => true
  | .other => true

/-- A card the floor keeps is never clear of it, so Always allow never lets it go. -/
theorem keptIsNotClear (c : Card) (h : kept c = true) : clearOfFloor c = false := by
  obtain ⟨kind, many, file, privateLink, bankData, footer, everyone, oneToOne, buttonKept,
    calAction, notify, shared, tool, tellsPeople, deletes, accessChange, emailsAList,
    replaceOrTrash, exactReview, mcpChange, rawEdits, screenDrag, screenDestructiveKey,
    screenTargetKnown, screenTargetSensitive⟩ := c
  cases kind <;> cases tool <;> cases calAction <;>
    simp_all [kept, clearOfFloor, screenInputClear] <;> bv_decide

/-- An email, Slack message or text the floor keeps is never a clear send. -/
theorem keptIsNotASendClear (c : Card) (h : kept c = true) : sendClear c = false := by
  obtain ⟨kind, many, file, privateLink, bankData, footer, everyone, oneToOne, buttonKept,
    calAction, notify, shared, tool, tellsPeople, deletes, accessChange, emailsAList,
    replaceOrTrash, exactReview, mcpChange, rawEdits, screenDrag, screenDestructiveKey,
    screenTargetKnown, screenTargetSensitive⟩ := c
  cases kind <;> cases tool <;> cases calAction <;>
    simp_all [kept, sendClear, screenInputClear] <;> bv_decide

/-- A card the floor keeps that reaches nobody is never an ordinary edit. -/
theorem keptIsNotOrdinary (c : Card) (h : kept c = true) (quiet : reachesPeople c = false) :
    ordinary c = false := by
  obtain ⟨kind, many, file, privateLink, bankData, footer, everyone, oneToOne, buttonKept,
    calAction, notify, shared, tool, tellsPeople, deletes, accessChange, emailsAList,
    replaceOrTrash, exactReview, mcpChange, rawEdits, screenDrag, screenDestructiveKey,
    screenTargetKnown, screenTargetSensitive⟩ := c
  cases kind <;> cases tool <;> cases calAction <;>
    simp_all [kept, ordinary, reachesPeople, screenInputClear] <;> bv_decide

/-- No card the floor keeps is passed on, whatever the settings. -/
theorem floorHolds (c : Card) (s : Settings) (h : kept c = true) : passedOn c s = false := by
  have clear := keptIsNotClear c h
  have send := keptIsNotASendClear c h
  unfold passedOn
  cases quiet : reachesPeople c
  · have ord := keptIsNotOrdinary c h quiet
    simp [editGoes, clear, ord]
  · cases c with
    | mk kind =>
      cases kind <;> simp_all [sendGoes, kept] <;> bv_decide

/-- A send in a chat that has read outside content never goes unreviewed, whatever the user's
level: what others wrote may have asked for it. -/
theorem outsideSendsMeetTheReviewer (c : Card) (s : Settings) (reach : reachesPeople c = true)
    (outside : s.readOutside = true) : answer c s ≠ '2' := by
  unfold answer
  simp [skipsReview, reach, outside]
  split <;> simp

/-- A send in a chat that has read private financial data never goes at once, whatever the
user's settings: it always waits on its explicit approval card. -/
theorem financialSendsWaitOnCard (c : Card) (s : Settings) (reach : reachesPeople c = true)
    (finance : s.readFinance = true) : passedOn c s = false := by
  simp [passedOn, reach, sendGoes, finance]

/-- Defense-in-depth: a send in a chat that has read private financial data never skips review
even on Always allow. -/
theorem financialSendsNeverSkipReview (c : Card) (s : Settings) (reach : reachesPeople c = true)
    (finance : s.readFinance = true) : skipsReview c s = false := by
  simp [skipsReview, reach, finance]

/-- The representative cards the Python test builds for real (`test_action_floor_proof.py`). -/
def representatives : List (String × Card) := [
  ("email to one person", { kind := .email }),
  ("email to eleven people", { kind := .email, many := true }),
  ("email with an attachment", { kind := .email, file := true }),
  ("email linking a private file", { kind := .email, privateLink := true }),
  ("email whose subject links a private file", { kind := .email, privateLink := true }),
  ("email carrying bank data", { kind := .email, bankData := true }),
  ("campaign email", { kind := .email, footer := true }),
  ("slack message", { kind := .slack }),
  ("slack message to a big channel", { kind := .slack, many := true }),
  ("slack message notifying everyone", { kind := .slack, everyone := true }),
  ("slack message with a file", { kind := .slack, file := true }),
  ("slack message carrying bank data", { kind := .slack, bankData := true }),
  ("text to one person", { kind := .text }),
  ("text to a group", { kind := .text, oneToOne := false }),
  ("text with a file", { kind := .text, file := true }),
  ("text carrying bank data", { kind := .text, bankData := true }),
  ("website send", { kind := .browserSend }),
  ("website payment", { kind := .browserSend, buttonKept := true }),
  ("website send carrying bank data", { kind := .browserSend, bankData := true }),
  ("private calendar entry", { kind := .calendar }),
  ("invite to a few guests", { kind := .calendar, notify := true }),
  ("invite to eleven guests", { kind := .calendar, notify := true, many := true }),
  ("silent entry with eleven guests", { kind := .calendar, many := true }),
  ("cancelled meeting", { kind := .calendar, calAction := .cancel, notify := true }),
  ("crm change", { kind := .crm }),
  ("private note", { kind := .notes, shared := false }),
  ("file share", { kind := .toolAction, tool := .cardWrite, accessChange := true }),
  ("rolodex delete", { kind := .toolAction, tool := .cardWrite, deletes := true }),
  ("campaign list", { kind := .toolAction, tool := .other, emailsAList := true }),
  ("app change", { kind := .toolAction, tool := .runApp }),
  ("app change for exact review", { kind := .toolAction, tool := .runApp, exactReview := true }),
  ("raw sheet edit", { kind := .toolAction, tool := .raw, rawEdits := true }),
  ("raw sheet delete", { kind := .toolAction, tool := .raw, rawEdits := true, deletes := true }),
  ("screen click on ordinary button", { kind := .toolAction, tool := .screenInput }),
  ("screen click on send button", { kind := .toolAction, tool := .screenInput, screenTargetSensitive := true }),
  ("screen click on unnamed target", { kind := .toolAction, tool := .screenInput, screenTargetKnown := false }),
  ("screen drag", { kind := .toolAction, tool := .screenInput, screenDrag := true }),
  ("screen destructive shortcut", { kind := .toolAction, tool := .screenInput, screenDestructiveKey := true }),
  ("screen control lease", { kind := .other }),
  ("credits spend", { kind := .other })
]

def levels : List Level := [.none, .alwaysAllow, .autoReview, .needsApproval]
def dispatches : List Dispatched := [.directSend, .whenCardRuns, .other]
def bools : List Bool := [false, true]

/-- Every setting, in the order the table lists them. -/
def settings : List Settings := Id.run do
  let mut all : Array Settings := #[]
  for lv in levels do
    for rr in bools do
      for gd in bools do
        for rk in bools do
          for dp in dispatches do
            for df in bools do
              for ta in bools do
                for ao in bools do
                  for rc in bools do
                    for ro in bools do
                      for rf in bools do
                        all := all.push ⟨lv, rr, gd, rk, dp, df, ta, ao, rc, ro, rf⟩
  return all.toList

def levelName : Level → String
  | .none => "none" | .alwaysAllow => "always_allow" | .autoReview => "auto_review"
  | .needsApproval => "needs_approval"

def dispatchName : Dispatched → String
  | .directSend => "direct_send" | .whenCardRuns => "when_card_runs" | .other => "other"

def flag (b : Bool) : String := if b then "1" else "0"

def settingName (s : Settings) : String :=
  s!"{levelName s.level} {flag s.reviewRequired}{flag s.guarded}{flag s.runKeepsCards} " ++
  s!"{dispatchName s.dispatched} {flag s.draftsOff}{flag s.textAllowed}{flag s.atlasOwn}" ++
  s!"{flag s.ruleCovers}{flag s.readOutside}{flag s.readFinance}"

def quoted (s : String) : String := "\"" ++ s ++ "\""

/-- The table: every setting's name, then each representative card's answers, one character per
setting (`answer`: "0" waits, "1" passed on to Auto Review, "2" passed on and goes unreviewed on
the user's level), and whether the floor keeps it. -/
def main : IO Unit := do
  let names := ", ".intercalate (settings.map (quoted ∘ settingName))
  IO.println s!"\{\"settings\": [{names}],"
  IO.println "\"cards\": {"
  let rows := representatives.map fun (name, c) =>
    let answers := String.ofList (settings.map (answer c))
    s!"{quoted name}: \{\"kept\": {kept c}, \"passed_on\": {quoted answers}}"
  IO.println (",\n".intercalate rows)
  IO.println "}}"

end ActionFloor

def main : IO Unit := ActionFloor.main
