// A result card: something for the user to know from Atlas's own work or a
// routine. Its about line, Atlas's heading, what happened, the rep's next move on its Your move
// line (none when Atlas suggests none), the files the work made (opened like a chat's file
// cards) and what it rests on under "Why", with its Grow/Save/Answer tag on its top line; Not now
// and Dismiss, and Ask Atlas (or Open chat once a chat started from it), its one ink key. No
// status line: it waits on nothing from the user. A brief has no result card: it is a document
// (`resultWords`).
import { useEffect, useState } from "react";
import type { ExecutionCard } from "../../../contract/generated";
import { sessionFileOf } from "../../api/session-files";
import { useFilesApi } from "../../api/published-files";
import { executionSettled, resultWords, useDiscussion } from "../../api/executions";
import {
  CARD_KIND,
  CardAboutOpen,
  CardFoot,
  CardFrame,
  CardHead,
  CardHeading,
  CardMainKey,
  CardProblem,
  CardYourMove,
} from "../../components/card-frame";
import { Markdown } from "../../components/markdown";
import { withoutMedia } from "../../components/media-lines";
import { Button } from "../../components/ui/button";
import { Icon } from "../../components/icon";
import { CardMore } from "../../components/card-more";
import { StepLine } from "../session/StepLine";
import { READING } from "../session/steps";
import { attachedCardOf } from "../session/AttachedCardView";
import { useChatStores } from "../session/chat-context";
import { displayExecution } from "../../store/displayed-executions";
import { useNavigator } from "../../store/nav";
import { WorkCategoryTag, workBookOf, workMoney } from "../approvals/CategoryTag";
import { FigureSource } from "../approvals/FigureSource";
import { PictureViewer } from "../files/PictureViewer";
import { viewedPicture } from "../files/viewed-pictures";
import { WorkFileCard } from "../session/FileCards";
import { canvasPieceOf, openPiece } from "../make";
import { trailIdOfFile } from "../shell/links";
import { AppLogo } from "../approvals/app-logo";
import { resultIcon, resultLight, workLogo } from "./result-mark";
import { TaskDetails } from "./TaskDetails";
import { STOP_BRINGING, useCardAttention } from "./use-card-attention";

/** `bare`: the card's body alone, no frame, top line or heading (Home's Today's output). */
export function ResultCard({ work, bare = false }: { work: ExecutionCard; bare?: boolean }) {
  useEffect(() => displayExecution(work.id), [work.id]);
  const attention = useCardAttention(work);
  const nav = useNavigator();
  const { chat } = useChatStores();
  const canvasLink = canvasPieceOf(work.files);
  const followups = work.followups ?? [];
  const latest = followups.at(-1);
  const answering = !work.chat_session_id && !!latest && ANSWERING.has(latest.status);
  const logo = workLogo(work);
  const words = resultWords(work);
  const tag = <WorkCategoryTag work={work} />;
  const openChat = () => {
    if (work.primary_delivery) {
      nav.go("session", {
        id: work.primary_delivery.session_id,
        message: `s${work.primary_delivery.message_id}`,
      });
      return;
    }
    if (work.chat_session_id) {
      nav.go("session", { id: work.chat_session_id });
      return;
    }
    chat.startNew(null, attachedCardOf(work));
    nav.go("session");
  };
  const body = (
    <>
      <FigureSource of={workMoney(work)} />
      {words && <Markdown text={withoutMedia(words)} />}
      {work.your_move && <CardYourMove>{work.your_move}</CardYourMove>}
      <WorkFiles work={work} />
      <TaskDetails work={work} />
      {!work.chat_session_id && <Discussion work={work} />}
      {answering && (
        <div role="status">
          <StepLine steps={[READING]} />
        </div>
      )}
      {!work.chat_session_id && !answering && latest?.status === "failed" && (
        <p role="alert" className="m-0 text-meta text-ink-2">
          Atlas couldn&apos;t answer that. Ask it again.
        </p>
      )}
      <CardFoot
        menu={
          <CardMore
            align="start"
            items={[
              { label: "Not now", run: attention.notNow, disabled: attention.busy },
              ...(work.open_item?.tracking === "active"
                ? [{ label: "Pause", run: attention.pause, disabled: attention.busy }]
                : []),
              ...(work.open_item?.tracking === "paused" || work.open_item?.tracking === "stopped"
                ? [{ label: "Resume", run: attention.resume, disabled: attention.busy }]
                : []),
              ...(work.open_item?.tracking === "active" || work.open_item?.tracking === "paused"
                ? [{ label: "Stop", run: attention.stop, disabled: attention.busy }]
                : []),
              ...(work.own_work
                ? [{ label: STOP_BRINGING, run: attention.stopBringing, disabled: attention.busy }]
                : []),
            ]}
          />
        }
      >
        <Button size="sm" variant="ghost" disabled={attention.busy} onClick={attention.dismiss}>
          Dismiss
        </Button>
        {canvasLink && (
          <Button size="sm" variant="quiet" onClick={() => openPiece(nav, canvasLink.pieceId)}>
            <Icon name="dashboard" size="xs" />
            Open in Make
          </Button>
        )}
        {work.primary_delivery ? (
          <CardMainKey onClick={openChat}>Open the chat</CardMainKey>
        ) : work.chat_session_id ? (
          <CardMainKey onClick={openChat}>Open chat</CardMainKey>
        ) : (
          !answering &&
          executionSettled(work) && <CardMainKey onClick={openChat}>Ask Atlas</CardMainKey>
        )}
      </CardFoot>
      {attention.problem && <CardProblem>{attention.problem}</CardProblem>}
    </>
  );
  if (bare)
    return (
      <div data-open-row="" className="flex flex-col gap-2.5">
        <CardAboutOpen from={work} />
        {body}
      </div>
    );
  return (
    <CardFrame label={work.title} book={workBookOf(work)}>
      <CardHead
        icon={resultIcon(work)}
        light={resultLight(work)}
        mark={logo ? <AppLogo id={logo} className="size-5" /> : undefined}
        kind={CARD_KIND.result}
        from={work}
        tag={tag}
      />
      <CardHeading>{work.title}</CardHeading>
      {body}
    </CardFrame>
  );
}

function WorkFiles({ work }: { work: ExecutionCard }) {
  const nav = useNavigator();
  const filesApi = useFilesApi();
  const [viewing, setViewing] = useState<number | null>(null);
  const files = work.files ?? [];
  const prepared = files.filter((file) => work.prepared_files?.includes(file.id));
  const raw = prepared.length ? prepared : files;
  const shown = raw.map(sessionFileOf);
  if (!shown.length) return null;
  const pictures = shown.filter((file) => file.kind === "image");
  return (
    <div className="grid w-fit max-w-full gap-2">
      {shown.map((file, index) => {
        const rawFile = raw[index];
        const canvasLink = rawFile ? canvasPieceOf([rawFile]) : null;
        return (
          <WorkFileCard
            key={file.id}
            file={file}
            onOpen={() =>
              file.kind === "image"
                ? setViewing(pictures.indexOf(file))
                : canvasLink
                  ? openPiece(nav, canvasLink.pieceId)
                  : nav.go("trail", { id: trailIdOfFile(file.id) })
            }
          />
        );
      })}
      {viewing !== null && (
        <PictureViewer
          pictures={pictures.map((picture) => viewedPicture(filesApi, picture))}
          at={viewing}
          onClose={() => setViewing(null)}
        />
      )}
    </div>
  );
}

const ANSWERING = new Set(["ready", "running"]);

function Discussion({ work }: { work: ExecutionCard }) {
  const discussion = useDiscussion(work);
  const said = discussion.messages.filter(
    (message) => message.text && ["rep", "atlas"].includes(message.role),
  );
  if (!said.length) return null;
  const { missing } = discussion;
  const earlier = `${missing} earlier ${missing === 1 ? "message" : "messages"}`;
  return (
    <div className="flex flex-col gap-2 border-t border-hair-2 pt-3">
      {missing > 0 && !discussion.failed && (
        <p role="status" className="m-0 text-meta text-ink-3">
          Reading {earlier}…
        </p>
      )}
      {missing > 0 && discussion.failed && (
        <p role="alert" className="m-0 flex items-center gap-2 text-meta text-ink-2">
          Atlas couldn&apos;t read the {earlier}.{" "}
          <Button size="sm" variant="quiet" onClick={discussion.retry}>
            Try again
          </Button>
        </p>
      )}
      {said.map((message) => (
        <div key={message.id} className="flex flex-col gap-1">
          <b className="text-meta font-medium text-ink-3">
            {message.role === "rep" ? "You" : "Atlas"}
          </b>
          <Markdown text={withoutMedia(message.text)} />
        </div>
      ))}
    </div>
  );
}
