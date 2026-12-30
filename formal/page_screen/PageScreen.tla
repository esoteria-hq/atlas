---------------------------- MODULE PageScreen ----------------------------
(***************************************************************************)
(* Ownership, tab/stream-generation tracking, settled crisp frame capture, *)
(* viewer input gating, and coding-job teardown in cloud_computer:         *)
(*                                                                         *)
(* - PageScreens / _PageScreen (cloud_computer/cloud_computer/page_screen) *)
(* - PageLens (cloud_computer/cloud_computer/page_screen_lens.py)          *)
(* - Control (cloud_computer/cloud_computer/screen.py)                     *)
(* - OwnAgentJobs._ended / cancel (cloud_computer/cloud_computer/          *)
(*   own_agent_jobs.py)                                                    *)
(* - LocalTerminal.run / stop_task (cloud_computer/cloud_computer/         *)
(*   terminal.py)                                                          *)
(*                                                                         *)
(* The service runs on one asyncio event loop. Each action is one atomic   *)
(* segment between awaits:                                                 *)
(* - _PageScreen._capture_settled awaits lens.capture_crisp(), so tab      *)
(*   switches, screencast restarts (stream_gen bumps), and viewport        *)
(*   resizes can interleave before the PNG returns (PR #457, a024d6301).   *)
(*   While the user holds the page, Chrome scales it to take the picture,  *)
(*   then puts back the layout from before it, so a press and a new layout *)
(*   wait for the picture (PageLens._picturing).                           *)
(* - PageScreens.serve enqueues viewer input into _PageScreen._input, and  *)
(*   _PageScreen._work awaits _has_input before calling _do; Take over and *)
(*   Hand back (Control) can interleave while input is queued or while an  *)
(*   Atlas automation step is draining.                                    *)
(* - OwnAgentJobs._ended awaits _terminal.stop, then for Codex             *)
(*   not_signed_in awaits _terminal.run("rm -f ...auth.json"), and only    *)
(*   then awaits _receipts.end (73f03166c).                                *)
(* - LocalTerminal.run spawns a child execution task registered in _calls  *)
(*   so LocalTerminal.stop_task cancels only the child execution and       *)
(*   returns Command(stopped=True), never cancelling the watcher task that *)
(*   writes the terminal receipt (PR #455, d6286bcdc).                     *)
(***************************************************************************)
EXTENDS Naturals, FiniteSets

CONSTANTS
    Tabs,               \* browser tabs, e.g. {"t1", "t2"}
    NoTab,              \* sentinel for no tab
    MaxGen,             \* bound on stream_gen increments
    MaxView,            \* bound on viewer resize versions
    WithInput,          \* TRUE to include viewer input queue + Control.may_input gating
    WithCodingJob,      \* TRUE to include coding-job teardown + LocalTerminal.stop_task
    IsolateTerminalRun  \* TRUE in fixed code (d6286bcdc); FALSE cancels caller task

VARIABLES
    \* Browser control & screen ownership (Control, Browsers, _PageScreen)
    holder,                 \* "atlas" | "user" (Control._holder: "atlas" | "rep")
    autoActive,             \* Control._active > 0 (Atlas automation in flight)
    viewerConnected,        \* whether a viewer is connected via PageScreens.serve
    atlasTab,               \* chrome.screen.front_tab
    userTab,                \* _PageScreen._user_tab
    lensTab,                \* PageLens.tab (currently aimed tab, or NoTab)
    streamGen,              \* PageLens.stream_gen
    viewVer,                \* _PageScreen._view version
    lensViewVer,            \* view version last applied by PageLens.aim
    crispState,             \* "idle" | "capturing" (_PageScreen._capturing_crisp)
    crispTab,               \* expected tab captured at start of _capture_settled
    crispGen,               \* expected stream_gen captured at start of _capture_settled
    crispView,              \* expected viewVer captured at start of _capture_settled
    seqBumped,              \* TRUE if _framed bumped _seq while crisp capture was in flight
    shownTab,               \* tab of last frame delivered to viewer (or NoTab)
    shownGen,               \* stream_gen of last frame delivered to viewer
    shownKind,              \* "none" | "jpeg" | "crisp"
    inputQueued,            \* whether viewer input is queued in _PageScreen._input
    staleFrameDelivered,    \* invariant latch for NoStaleFrameAfterTabOrGenSwitch
    inputWhileNotHeld,      \* invariant latch for InputOnlyWhileUserHoldsTask
    \* The picture under way (PageLens.capture_crisp)
    crispAttached,          \* TRUE while the lens still follows the page being pictured
    pressWhilePictured,     \* invariant latch for PressNeverMeetsAScaledPage
    layoutWhilePictured,    \* invariant latch for LayoutOutlastsPicture
    \* Coding job teardown & LocalTerminal.run / stop_task (OwnAgentJobs, LocalTerminal)
    jobState,               \* "idle" | "working" | "stopping_cmd" | "clearing_auth"
                            \* | "ready_to_end" | "ended" | "aborted"
    needsAuthClear,         \* Codex job with trouble = "not_signed_in"
    authClear,              \* "none" | "pending" | "done" | "interrupted"
    receiptTerminal,        \* _receipts.end completed
    stopRequested,          \* LocalTerminal.stop_task called for this task
    watcherCancelled        \* invariant latch for StopNeverCancelsWatcherReceipt

pictureVars == <<crispAttached, pressWhilePictured, layoutWhilePictured>>

screenVars == <<holder, autoActive, viewerConnected, atlasTab, userTab, lensTab, streamGen,
                viewVer, lensViewVer, crispState, crispTab, crispGen, crispView, seqBumped,
                shownTab, shownGen, shownKind, inputQueued, staleFrameDelivered,
                inputWhileNotHeld, pictureVars>>

jobVars == <<jobState, needsAuthClear, authClear, receiptTerminal, stopRequested,
             watcherCancelled>>

vars == <<holder, autoActive, viewerConnected, atlasTab, userTab, lensTab, streamGen,
          viewVer, lensViewVer, crispState, crispTab, crispGen, crispView, seqBumped,
          shownTab, shownGen, shownKind, inputQueued, staleFrameDelivered,
          inputWhileNotHeld, jobState, needsAuthClear, authClear, receiptTerminal,
          stopRequested, watcherCancelled, crispAttached, pressWhilePictured,
          layoutWhilePictured>>

\* Control.may_input: the user holds the task and Atlas's in-flight automation has drained.
MayInput == holder = "user" /\ ~autoActive

\* _PageScreen._look: which tab the lens should aim at right now.
DesiredTab ==
    IF holder = "user" /\ userTab \in Tabs THEN userTab ELSE atlasTab

\* Whether _PageScreen._look needs PageLens.aim to switch tab or restart the screencast.
NeedsAim ==
    viewerConnected /\ (lensTab # DesiredTab \/ lensViewVer # viewVer)

\* PageLens._picturing is held: Chrome has the page the lens follows scaled for a picture.
\* Letting go of the tab ends that page's scaling, and the next one gets a lock of its own.
BeingPictured == crispState = "capturing" /\ crispAttached

TypeOK ==
    /\ holder \in {"atlas", "user"}
    /\ autoActive \in BOOLEAN
    /\ viewerConnected \in BOOLEAN
    /\ atlasTab \in Tabs
    /\ userTab \in Tabs \cup {NoTab}
    /\ lensTab \in Tabs \cup {NoTab}
    /\ streamGen \in 0..MaxGen
    /\ viewVer \in 1..MaxView
    /\ lensViewVer \in 0..MaxView
    /\ crispState \in {"idle", "capturing"}
    /\ crispTab \in Tabs \cup {NoTab}
    /\ crispGen \in 0..MaxGen
    /\ crispView \in 0..MaxView
    /\ seqBumped \in BOOLEAN
    /\ shownTab \in Tabs \cup {NoTab}
    /\ shownGen \in 0..MaxGen
    /\ shownKind \in {"none", "jpeg", "crisp"}
    /\ inputQueued \in BOOLEAN
    /\ staleFrameDelivered \in BOOLEAN
    /\ inputWhileNotHeld \in BOOLEAN
    /\ jobState \in {"idle", "working", "stopping_cmd", "clearing_auth",
                     "ready_to_end", "ended", "aborted"}
    /\ needsAuthClear \in BOOLEAN
    /\ authClear \in {"none", "pending", "done", "interrupted"}
    /\ receiptTerminal \in BOOLEAN
    /\ stopRequested \in BOOLEAN
    /\ watcherCancelled \in BOOLEAN
    /\ crispAttached \in BOOLEAN
    /\ pressWhilePictured \in BOOLEAN
    /\ layoutWhilePictured \in BOOLEAN

Init ==
    /\ holder = "atlas"
    /\ autoActive = FALSE
    /\ viewerConnected = FALSE
    /\ atlasTab = CHOOSE t \in Tabs : TRUE
    /\ userTab = NoTab
    /\ lensTab = NoTab
    /\ streamGen = 0
    /\ viewVer = 1
    /\ lensViewVer = 0
    /\ crispState = "idle"
    /\ crispTab = NoTab
    /\ crispGen = 0
    /\ crispView = 0
    /\ seqBumped = FALSE
    /\ shownTab = NoTab
    /\ shownGen = 0
    /\ shownKind = "none"
    /\ inputQueued = FALSE
    /\ staleFrameDelivered = FALSE
    /\ inputWhileNotHeld = FALSE
    /\ jobState = "idle"
    /\ needsAuthClear = FALSE
    /\ authClear = "none"
    /\ receiptTerminal = FALSE
    /\ stopRequested = FALSE
    /\ watcherCancelled = FALSE
    /\ crispAttached = FALSE
    /\ pressWhilePictured = FALSE
    /\ layoutWhilePictured = FALSE

\* ------------------------------------------------------------------------------------------
\* Browser ownership & automation (Control)

\* Atlas enters Control.automation(): refused while user holds the task.
AtlasStepStarts ==
    /\ holder = "atlas"
    /\ ~autoActive
    /\ autoActive' = TRUE
    /\ UNCHANGED <<holder, viewerConnected, atlasTab, userTab, lensTab, streamGen, viewVer,
                   lensViewVer, crispState, crispTab, crispGen, crispView, seqBumped,
                   shownTab, shownGen, shownKind, inputQueued, staleFrameDelivered,
                   inputWhileNotHeld, jobState, needsAuthClear, authClear, receiptTerminal,
                   stopRequested, watcherCancelled, pictureVars>>

\* Atlas's automation step switches Chrome's front_tab while running.
AtlasSwitchesTab(t) ==
    /\ holder = "atlas"
    /\ autoActive
    /\ t \in Tabs
    /\ t # atlasTab
    /\ streamGen < MaxGen
    /\ atlasTab' = t
    /\ UNCHANGED <<holder, autoActive, viewerConnected, userTab, lensTab, streamGen, viewVer,
                   lensViewVer, crispState, crispTab, crispGen, crispView, seqBumped,
                   shownTab, shownGen, shownKind, inputQueued, staleFrameDelivered,
                   inputWhileNotHeld, jobState, needsAuthClear, authClear, receiptTerminal,
                   stopRequested, watcherCancelled, pictureVars>>

\* Atlas leaves Control.automation(): sets _drained when active reaches 0.
AtlasStepEnds ==
    /\ autoActive
    /\ autoActive' = FALSE
    /\ UNCHANGED <<holder, viewerConnected, atlasTab, userTab, lensTab, streamGen, viewVer,
                   lensViewVer, crispState, crispTab, crispGen, crispView, seqBumped,
                   shownTab, shownGen, shownKind, inputQueued, staleFrameDelivered,
                   inputWhileNotHeld, jobState, needsAuthClear, authClear, receiptTerminal,
                   stopRequested, watcherCancelled, pictureVars>>

\* User presses Take over (Control.take_over_safely): flips holder to "user" immediately;
\* MayInput becomes TRUE only once autoActive drains to FALSE.
UserTakesOver ==
    /\ holder = "atlas"
    /\ holder' = "user"
    /\ userTab' = IF userTab \in Tabs THEN userTab ELSE atlasTab
    /\ UNCHANGED <<autoActive, viewerConnected, atlasTab, lensTab, streamGen, viewVer,
                   lensViewVer, crispState, crispTab, crispGen, crispView, seqBumped,
                   shownTab, shownGen, shownKind, inputQueued, staleFrameDelivered,
                   inputWhileNotHeld, jobState, needsAuthClear, authClear, receiptTerminal,
                   stopRequested, watcherCancelled, pictureVars>>

\* User presses Hand back (Control.hand_back_safely + _PageScreen.handed_back):
\* brings the user's last tab to front for Atlas, clears _user_tab, returns holder to "atlas".
UserHandsBack ==
    /\ holder = "user"
    /\ ~autoActive
    /\ holder' = "atlas"
    /\ atlasTab' = IF userTab \in Tabs THEN userTab ELSE atlasTab
    /\ userTab' = NoTab
    /\ UNCHANGED <<autoActive, viewerConnected, lensTab, streamGen, viewVer, lensViewVer,
                   crispState, crispTab, crispGen, crispView, seqBumped, shownTab, shownGen,
                   shownKind, inputQueued, staleFrameDelivered, inputWhileNotHeld, jobState,
                   needsAuthClear, authClear, receiptTerminal, stopRequested,
                   watcherCancelled, pictureVars>>

\* ------------------------------------------------------------------------------------------
\* Viewer connection, viewport resize, aiming, JPEG frames, crisp capture, and input

\* Viewer joins PageScreens.serve.
ViewerConnects ==
    /\ ~viewerConnected
    /\ streamGen < MaxGen
    /\ viewerConnected' = TRUE
    /\ UNCHANGED <<holder, autoActive, atlasTab, userTab, lensTab, streamGen, viewVer,
                   lensViewVer, crispState, crispTab, crispGen, crispView, seqBumped,
                   shownTab, shownGen, shownKind, inputQueued, staleFrameDelivered,
                   inputWhileNotHeld, jobState, needsAuthClear, authClear, receiptTerminal,
                   stopRequested, watcherCancelled, pictureVars>>

\* Last viewer leaves PageScreens.serve -> _PageScreen.stop closes lens.
ViewerDisconnects ==
    /\ viewerConnected
    /\ viewerConnected' = FALSE
    /\ lensTab' = NoTab
    /\ lensViewVer' = 0
    /\ shownTab' = NoTab
    /\ shownGen' = 0
    /\ shownKind' = "none"
    /\ inputQueued' = FALSE
    /\ crispAttached' = FALSE
    /\ UNCHANGED <<holder, autoActive, atlasTab, userTab, streamGen, viewVer, crispState,
                   crispTab, crispGen, crispView, seqBumped, staleFrameDelivered,
                   inputWhileNotHeld, jobState, needsAuthClear, authClear, receiptTerminal,
                   stopRequested, watcherCancelled, pressWhilePictured, layoutWhilePictured>>

\* Viewer sends a View resize (_PageScreen.viewed): updates _view and clears cached crisp frame.
ViewerResizes ==
    /\ viewerConnected
    /\ viewVer < MaxView
    /\ streamGen < MaxGen
    /\ viewVer' = viewVer + 1
    /\ shownKind' = IF shownKind = "crisp" THEN "none" ELSE shownKind
    /\ UNCHANGED <<holder, autoActive, viewerConnected, atlasTab, userTab, lensTab, streamGen,
                   lensViewVer, crispState, crispTab, crispGen, crispView, seqBumped,
                   shownTab, shownGen, inputQueued, staleFrameDelivered, inputWhileNotHeld,
                   jobState, needsAuthClear, authClear, receiptTerminal, stopRequested,
                   watcherCancelled, pictureVars>>

\* User switches tab in the Screen pane (_PageScreen._do TabAction("switch") or _opened popup).
UserSwitchesTab(t) ==
    /\ viewerConnected
    /\ MayInput
    /\ t \in Tabs
    /\ t # DesiredTab
    /\ streamGen < MaxGen
    /\ userTab' = t
    /\ UNCHANGED <<holder, autoActive, viewerConnected, atlasTab, lensTab, streamGen, viewVer,
                   lensViewVer, crispState, crispTab, crispGen, crispView, seqBumped,
                   shownTab, shownGen, shownKind, inputQueued, staleFrameDelivered,
                   inputWhileNotHeld, jobState, needsAuthClear, authClear, receiptTerminal,
                   stopRequested, watcherCancelled, pictureVars>>

\* _PageScreen._look + PageLens.aim: aims the lens at DesiredTab with current viewVer,
\* stopping the old screencast, applying layout, and incrementing stream_gen. A new layout for the
\* page the lens already follows waits for a picture under way.
LookAim ==
    /\ NeedsAim
    /\ streamGen < MaxGen
    /\ ~(lensTab = DesiredTab /\ BeingPictured)
    /\ lensTab' = DesiredTab
    /\ lensViewVer' = viewVer
    /\ streamGen' = streamGen + 1
    /\ crispAttached' = (crispAttached /\ lensTab = DesiredTab)
    /\ layoutWhilePictured' =
        (layoutWhilePictured \/ (lensTab = DesiredTab /\ BeingPictured))
    /\ UNCHANGED <<holder, autoActive, viewerConnected, atlasTab, userTab, viewVer,
                   crispState, crispTab, crispGen, crispView, seqBumped, shownTab, shownGen,
                   shownKind, inputQueued, staleFrameDelivered, inputWhileNotHeld, jobState,
                   needsAuthClear, authClear, receiptTerminal, stopRequested,
                   watcherCancelled, pressWhilePictured>>

\* _PageScreen._framed: a screencast JPEG arrives from the currently aimed lens tab & stream_gen.
ScreencastFrame ==
    /\ viewerConnected
    /\ lensTab \in Tabs
    /\ lensViewVer = viewVer
    /\ shownTab' = lensTab
    /\ shownGen' = streamGen
    /\ shownKind' = "jpeg"
    /\ seqBumped' = IF crispState = "capturing" THEN TRUE ELSE seqBumped
    /\ UNCHANGED <<holder, autoActive, viewerConnected, atlasTab, userTab, lensTab, streamGen,
                   viewVer, lensViewVer, crispState, crispTab, crispGen, crispView,
                   inputQueued, staleFrameDelivered, inputWhileNotHeld, jobState,
                   needsAuthClear, authClear, receiptTerminal, stopRequested,
                   watcherCancelled, pictureVars>>

\* _PageScreen._capture_settled before `await lens.capture_crisp()`:
\* snapshots expected_stream = (lens.tab, lens.stream_gen) and expected_view = self._view.
StartCrispCapture ==
    /\ viewerConnected
    /\ lensTab \in Tabs
    /\ shownKind = "jpeg"
    /\ shownTab = lensTab
    /\ shownGen = streamGen
    /\ crispState = "idle"
    /\ crispState' = "capturing"
    /\ crispTab' = lensTab
    /\ crispGen' = streamGen
    /\ crispView' = viewVer
    /\ seqBumped' = FALSE
    /\ crispAttached' = TRUE
    /\ UNCHANGED <<holder, autoActive, viewerConnected, atlasTab, userTab, lensTab, streamGen,
                   viewVer, lensViewVer, shownTab, shownGen, shownKind, inputQueued,
                   staleFrameDelivered, inputWhileNotHeld, jobState, needsAuthClear,
                   authClear, receiptTerminal, stopRequested, watcherCancelled,
                   pressWhilePictured, layoutWhilePictured>>

\* _PageScreen._capture_settled after `await lens.capture_crisp()` returns:
\* drops the PNG if tab or stream_gen switched (a024d6301), view resized, or viewer left;
\* keeps the PNG if only _seq bumped while tab, stream_gen, and view stayed unchanged.
FinishCrispCapture ==
    /\ crispState = "capturing"
    /\ LET switched == (lensTab # crispTab \/ streamGen # crispGen)
           stale == switched \/ viewVer # crispView \/ ~viewerConnected
           actuallyStale == (lensTab # crispTab \/ streamGen # crispGen \/ viewVer # crispView)
       IN /\ crispState' = "idle"
          /\ crispTab' = NoTab
          /\ crispGen' = 0
          /\ crispView' = 0
          /\ seqBumped' = FALSE
          /\ crispAttached' = FALSE
          /\ IF ~stale
             THEN /\ shownTab' = crispTab
                  /\ shownGen' = crispGen
                  /\ shownKind' = "crisp"
                  /\ staleFrameDelivered' = (staleFrameDelivered \/ actuallyStale)
             ELSE UNCHANGED <<shownTab, shownGen, shownKind, staleFrameDelivered>>
    /\ UNCHANGED <<holder, autoActive, viewerConnected, atlasTab, userTab, lensTab, streamGen,
                   viewVer, lensViewVer, inputQueued, inputWhileNotHeld, jobState,
                   needsAuthClear, authClear, receiptTerminal, stopRequested,
                   watcherCancelled, pressWhilePictured, layoutWhilePictured>>

\* PageScreens.serve receives a viewer pointer/key input and gates it on Control.may_input.
ViewerSendsInput ==
    /\ WithInput
    /\ viewerConnected
    /\ ~inputQueued
    /\ MayInput
    /\ inputQueued' = TRUE
    /\ UNCHANGED <<holder, autoActive, viewerConnected, atlasTab, userTab, lensTab, streamGen,
                   viewVer, lensViewVer, crispState, crispTab, crispGen, crispView, seqBumped,
                   shownTab, shownGen, shownKind, staleFrameDelivered, inputWhileNotHeld,
                   jobState, needsAuthClear, authClear, receiptTerminal, stopRequested,
                   watcherCancelled, pictureVars>>

\* _PageScreen._work pops queued input, waits for a picture under way (PageLens.picture_taken),
\* and re-checks Control.may_input before calling _do, with no await between the two.
WorkDispatchesInput ==
    /\ inputQueued
    /\ ~BeingPictured
    /\ inputQueued' = FALSE
    /\ IF MayInput
       THEN /\ inputWhileNotHeld' = (inputWhileNotHeld \/ ~MayInput)
            /\ pressWhilePictured' = (pressWhilePictured \/ BeingPictured)
       ELSE UNCHANGED <<inputWhileNotHeld, pressWhilePictured>>
    /\ UNCHANGED <<holder, autoActive, viewerConnected, atlasTab, userTab, lensTab, streamGen,
                   viewVer, lensViewVer, crispState, crispTab, crispGen, crispView, seqBumped,
                   shownTab, shownGen, shownKind, staleFrameDelivered, jobState,
                   needsAuthClear, authClear, receiptTerminal, stopRequested,
                   watcherCancelled, crispAttached, layoutWhilePictured>>

\* ------------------------------------------------------------------------------------------
\* Coding job teardown & LocalTerminal.run / stop_task (OwnAgentJobs, LocalTerminal)

\* A coding job begins running (OwnAgentJobs._started -> _watched).
\* codexExpired = TRUE models a Codex job whose auth will fail with trouble="not_signed_in".
StartCodingJob(codexExpired) ==
    /\ WithCodingJob
    /\ jobState = "idle"
    /\ jobState' = "working"
    /\ needsAuthClear' = codexExpired
    /\ authClear' = IF codexExpired THEN "pending" ELSE "none"
    /\ receiptTerminal' = FALSE
    /\ stopRequested' = FALSE
    /\ UNCHANGED <<screenVars, watcherCancelled>>

\* OwnAgentJobs._looked (or cancel) detects job end, stops the command, enters _ended.
JobEntersTeardown ==
    /\ WithCodingJob
    /\ jobState = "working"
    /\ jobState' = "stopping_cmd"
    /\ UNCHANGED <<screenVars, needsAuthClear, authClear, receiptTerminal, stopRequested,
                   watcherCancelled>>

\* OwnAgentJobs._ended invokes LocalTerminal.run("rm -f ...auth.json", ..., task_id)
\* before calling _receipts.end (73f03166c).
StartAuthClear ==
    /\ WithCodingJob
    /\ jobState = "stopping_cmd"
    /\ needsAuthClear
    /\ jobState' = "clearing_auth"
    /\ UNCHANGED <<screenVars, needsAuthClear, authClear, receiptTerminal, stopRequested,
                   watcherCancelled>>

\* OwnAgentJobs._ended when no Codex auth clear is required.
SkipAuthClear ==
    /\ WithCodingJob
    /\ jobState = "stopping_cmd"
    /\ ~needsAuthClear
    /\ jobState' = "ready_to_end"
    /\ UNCHANGED <<screenVars, needsAuthClear, authClear, receiptTerminal, stopRequested,
                   watcherCancelled>>

\* The rm -f auth.json command completes cleanly before _receipts.end.
FinishAuthClear ==
    /\ WithCodingJob
    /\ jobState = "clearing_auth"
    /\ jobState' = "ready_to_end"
    /\ authClear' = "done"
    /\ UNCHANGED <<screenVars, needsAuthClear, receiptTerminal, stopRequested,
                   watcherCancelled>>

\* OwnAgentJobs._ended calls _receipts.end(record, state, ...), making the receipt terminal.
WriteTerminalReceipt ==
    /\ WithCodingJob
    /\ jobState = "ready_to_end"
    /\ jobState' = "ended"
    /\ receiptTerminal' = TRUE
    /\ UNCHANGED <<screenVars, needsAuthClear, authClear, stopRequested, watcherCancelled>>

\* LocalTerminal.stop_task(task_id): cancels tracked executions for the task.
\* With IsolateTerminalRun = TRUE (d6286bcdc), LocalTerminal.run catches the child
\* execution's cancellation and returns Command(stopped=True), so the watcher continues
\* to WriteTerminalReceipt. With IsolateTerminalRun = FALSE, stop_task cancels the
\* watcher task itself and no terminal receipt is ever written.
StopTask ==
    /\ WithCodingJob
    /\ jobState \in {"working", "stopping_cmd", "clearing_auth"}
    /\ ~stopRequested
    /\ stopRequested' = TRUE
    /\ IF jobState = "clearing_auth"
       THEN IF IsolateTerminalRun
            THEN /\ jobState' = "ready_to_end"
                 /\ authClear' = "interrupted"
                 /\ UNCHANGED watcherCancelled
            ELSE /\ jobState' = "aborted"
                 /\ watcherCancelled' = TRUE
                 /\ UNCHANGED authClear
       ELSE UNCHANGED <<jobState, authClear, watcherCancelled>>
    /\ UNCHANGED <<screenVars, needsAuthClear, receiptTerminal>>

Next ==
    \/ AtlasStepStarts
    \/ \E t \in Tabs : AtlasSwitchesTab(t)
    \/ AtlasStepEnds
    \/ UserTakesOver
    \/ UserHandsBack
    \/ ViewerConnects
    \/ ViewerDisconnects
    \/ ViewerResizes
    \/ \E t \in Tabs : UserSwitchesTab(t)
    \/ LookAim
    \/ ScreencastFrame
    \/ StartCrispCapture
    \/ FinishCrispCapture
    \/ ViewerSendsInput
    \/ WorkDispatchesInput
    \/ \E e \in BOOLEAN : StartCodingJob(e)
    \/ JobEntersTeardown
    \/ StartAuthClear
    \/ SkipAuthClear
    \/ FinishAuthClear
    \/ WriteTerminalReceipt
    \/ StopTask

Fair ==
    /\ WF_vars(LookAim)
    /\ WF_vars(FinishCrispCapture)
    /\ WF_vars(StartAuthClear)
    /\ WF_vars(SkipAuthClear)
    /\ WF_vars(FinishAuthClear)
    /\ WF_vars(WriteTerminalReceipt)

Spec == Init /\ [][Next]_vars /\ Fair

\* ------------------------------------------------------------------------------------------
\* Safety invariants

\* PR #457 (a024d6301): a crisp PNG captured for an old tab, stream_gen, or viewport is never
\* delivered after the lens moved on.
NoStaleFrameAfterTabOrGenSwitch == ~staleFrameDelivered

\* Viewer input reaches the page only while the user holds control and Atlas automation drained.
InputOnlyWhileUserHoldsTask == ~inputWhileNotHeld

\* The user's press lands where they pressed: never on a page scaled for a picture.
PressNeverMeetsAScaledPage == ~pressWhilePictured

\* A layout is never set while a picture is under way, whose end would undo it.
LayoutOutlastsPicture == ~layoutWhilePictured

\* 73f03166c: a Codex job failing with not_signed_in never writes a terminal receipt while
\* its expired auth.json clear is still pending.
AuthClearedBeforeTerminalReceipt ==
    receiptTerminal => (~needsAuthClear \/ authClear \in {"done", "interrupted"})

\* PR #455 (d6286bcdc): LocalTerminal.stop_task never cancels the caller's watcher task.
StopNeverCancelsWatcherReceipt == ~watcherCancelled

\* ------------------------------------------------------------------------------------------
\* Liveness properties

\* While a viewer stays connected and DesiredTab stays at t (within the streamGen bound),
\* the follower's _look eventually aims the lens at t.
ViewerEventuallySeesCurrentTab ==
    \A t \in Tabs :
        (viewerConnected /\ DesiredTab = t /\ lensTab # t /\ streamGen < MaxGen)
        ~> (lensTab = t \/ ~viewerConnected \/ DesiredTab # t)

\* Once a coding job enters teardown, it eventually writes its terminal receipt even if
\* LocalTerminal.stop_task fires mid-cleanup.
StoppedJobReachesTerminalReceipt ==
    (jobState \in {"stopping_cmd", "clearing_auth", "ready_to_end"})
    ~> receiptTerminal

=============================================================================
