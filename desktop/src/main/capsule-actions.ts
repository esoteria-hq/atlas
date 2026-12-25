// What the capsule's window sends main (its mic, its keys and buttons), passed to Dictate, Compose
// and the meeting it shows; a notice's key carried out.
import { isWritingAction } from "../preload/capsule";
import { shell } from "electron";
import type { CapsuleAction, MicEvent, NoticeAct } from "../preload/bridge";
import type { CapsuleWindow } from "./capsule";
import type { CapsuleFront } from "./capsule-front";
import type { Compose } from "./compose";
import type { Dictate } from "./dictate";
import { askGrant, micSettingsUrl, soundSettingsUrl } from "./grants";
import type { Helper } from "./helper";
import { systemGrantPorts } from "./permissions";
import { answer } from "./answer";
import { capsuleEdge } from "../preload/edges/capsule";
import type { MeetingController } from "./meetings/controller";
import { showMainPage, showMainWindow } from "./windows";

export function bindCapsule(
  capsule: CapsuleWindow,
  dictate: Dictate,
  compose: Compose,
  meetings: MeetingController,
  front: CapsuleFront | null,
  helper: Helper,
  onScreenControlStop?: () => void,
): void {
  const grants = systemGrantPorts(helper);
  const noticeDeps: NoticeActDeps = {
    askAccessibility: () => askGrant(grants, "accessibility"),
    openExternal: (url) => shell.openExternal(url),
  };
  answer(capsuleEdge, {
    sendMic: (event, mic: MicEvent) => {
      if (!capsule.owns(event.sender)) return;
      dictate.controller.micEvent(mic);
      compose.controller.micEvent(mic);
    },
    act: (event, action: CapsuleAction) => {
      if (!capsule.owns(event.sender)) return;
      front?.heard(action);
      if (action.kind === "ready") capsule.rendererReady();
      else if (action.kind === "height") capsule.fitHeight(action.height, action.solid);
      else if (action.kind === "glass") capsule.glass(action.over);
      else if (action.kind === "painted") capsule.painted(action.view);
      else if (action.kind === "reading") compose.controller.readingPressed(action.held);
      else if (action.kind === "notice-act") {
        const act = capsule.takeNoticeAct();
        if (act) carryOutNoticeAct(act, noticeDeps);
      } else if (action.kind === "retry-dictation") dictate.controller.retryPressed();
      else if (action.kind === "close") {
        if (dictate.controller.recovering) dictate.controller.closePressed();
        else compose.controller.closePressed();
      } else if (action.kind === "copy") {
        if (dictate.controller.recovering) dictate.controller.copyPressed(action.text);
        else compose.controller.copyPressed(action.text);
      } else if (action.kind === "writing") {
        if (isWritingAction(action)) void dictate.controller.writing?.act(action.id, action.act);
      } else if (action.kind === "insert") compose.controller.insertPressed(action.id);
      else if (action.kind === "meeting-answer")
        void meetings.answer(action.yes).catch(() => undefined);
      else if (action.kind === "meeting-stop")
        meetings
          .stop()
          .catch((error: unknown) =>
            console.error(
              `[meetings] Stop failed: ${error instanceof Error ? (error.stack ?? error.message) : String(error)}`,
            ),
          );
      else if (action.kind === "meeting-keep") meetings.keep();
      else if (action.kind === "meeting-brief") meetings.openBrief();
      else if (action.kind === "screen-control-stop") onScreenControlStop?.();
      else if (action.kind === "answers") compose.controller.answered(action.answers);
      else if (action.kind === "decide")
        compose.controller.decidePressed(action.card, action.decision);
      else if (action.kind === "open-approvals")
        compose.controller.openApprovalsPressed(action.card);
      else if (action.kind === "seen-act") compose.controller.seenActPressed();
      else if (action.kind === "connect") compose.controller.connectPressed();
      else if (action.kind === "open-in-atlas") compose.controller.doorPressed();
      else if (action.kind === "point-start" || action.kind === "point-repick")
        void compose.controller.pointStartPressed();
      else if (action.kind === "type-start") compose.controller.typePressed(action.id);
      else if (action.kind === "type-cancel") compose.controller.typeCancelled(action.id);
      else if (
        action.kind === "point-submit" &&
        (action.id === undefined || event.sender.isFocused())
      )
        compose.controller.pointSubmitted(action.text, action.id);
    },
  });
}

interface NoticeActDeps {
  askAccessibility: () => Promise<unknown>;
  openExternal: (url: string) => Promise<void>;
}

export function carryOutNoticeAct(act: NoticeAct, deps: NoticeActDeps): void {
  if (act.does === "mic-settings") {
    const url = micSettingsUrl(process.platform);
    if (url) void deps.openExternal(url);
  } else if (act.does === "sound-settings") {
    const url = soundSettingsUrl(process.platform);
    if (url) void deps.openExternal(url);
  } else if (act.does === "typing-settings") {
    void deps.askAccessibility();
  } else if (act.does === "open-card" && act.card)
    showMainPage({ section: "approvals", card: act.card });
  else if (act.does === "model-settings") showMainPage({ section: "settings", tab: "model" });
  else if (act.does === "speech-settings") showMainPage({ section: "settings", tab: "speech" });
  else showMainWindow();
}
