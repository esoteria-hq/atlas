// A result card (GLOSSARY: Result card): something for the rep to know from Atlas's own work or a
// routine. Its about line, Atlas's heading, what happened, the rep's next move on its Your move
// line (none when Atlas suggests none), the files the work made (opened like a chat's file
// cards) and what it rests on under "Why", with its Grow/Save/Answer tag on its top line; Not now
// and Dismiss, and asking Atlas about it, its one ink key. A question asked shows at once with the chat's working
// line (the orb, "Reading your ask.") until Atlas's answer lands, or says it couldn't (live
// 2026-10-22: the answer came after a while with nothing on the card meanwhile). No status line:
// it waits on nothing from the user. A brief has no result card: it is a document (`resultWords`).
import { answerOf } from "../../api";
import { useEffect, useState } from "react";
import type { ExecutionCard } from "../../../contract/generated";
import { useEngine } from "../../api/engine-context";
import { sessionFileOf } from "../../api/session-files";
import { useSources } from "../../api/sources";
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
import { CardMore } from "../../components/card-more";
import { StepLine } from "../session/StepLine";
import { READING } from "../session/steps";
import { displayExecution } from "../../store/displayed-executions";
import { useNavigator } from "../../store/nav";
import { WorkCategoryTag, workBookOf, workMoney } from "../approvals/CategoryTag";
import { FigureSource } from "../approvals/FigureSource";
import { PictureViewer } from "../files/PictureViewer";
import { viewedPicture } from "../files/viewed-pictures";
import { WorkFileCard } from "../session/FileCards";
import { trailIdOfFile } from "../shell/links";
import { TaskDetails } from "./TaskDetails";
import { STOP_BRINGING, useCardAttention } from "./use-card-attention";
import { useCardRequest } from "./use-card-request";

/** `bare`: the card's body alone, no frame, top line or heading, for a row that opens in place
 * and already says those (Home's Today's output). */
export function ResultCard({ work, bare = false }: { work: ExecutionCard; bare?: boolean }) {
  useEffect(() => displayExecution(work.id), [work.id]);
  const attention = useCardAttention(work);
  const [asking, setAsking] = useState(false);
  // The question just sent, shown until the card's next read carries its follow-up.
  const [sent, setSent] = useState<{ text: string; taskId: string } | null>(null);
  const followups = work.followups ?? [];
  if (sent && followups.some((task) => task.id === sent.taskId)) setSent(null);
  const latest = followups.at(-1);
  const answering = !!sent || (!!latest && ANSWERING.has(latest.status));
  const words = resultWords(work);
  const tag = <WorkCategoryTag work={work} />;
  const body = (
    <>
      {/* Where its figure comes from, first under its Details (R131). */}
      <FigureSource of={workMoney(work)} />
      {words && <Markdown text={withoutMedia(words)} />}
      {work.your_move && <CardYourMove>{work.your_move}</CardYourMove>}
      <WorkFiles work={work} />
      <Why work={work} />
      <TaskDetails work={work} />
      <Discussion work={work} sent={sent?.text ?? null} />
      {answering && (
        <div role="status">
          <StepLine steps={[READING]} />
        </div>
      )}
      {!answering && latest?.status === "failed" && (
        <p role="alert" className="m-0 text-meta text-ink-2">
          Atlas couldn&apos;t answer that. Ask it again.
        </p>
      )}
      {asking && (
        <AskAbout
          work={work}
          onAsked={(text, taskId) => {
            setSent({ text, taskId });
            setAsking(false);
          }}
        />
      )}
      {/* Three word keys, then More (R4, R86): Stop bringing these, on Atlas's own work, waits
          behind More, first on the right; Not now and Dismiss, its Open item's tracking while there
          is one, and Ask Atlas, the result's own next step, rightmost and alone in black. */}
      <CardFoot>
        <CardMore
          items={
            work.own_work
              ? [{ label: STOP_BRINGING, run: attention.stopBringing, disabled: attention.busy }]
              : []
          }
        />
        <Button size="sm" variant="ghost" disabled={attention.busy} onClick={attention.notNow}>
          Not now
        </Button>
        <Button size="sm" variant="decline" disabled={attention.busy} onClick={attention.dismiss}>
          Dismiss
        </Button>
        {/* Its Open item's tracking as it stands: none once the item closed. */}
        {work.tracking === "active" && (
          <Button size="sm" variant="ghost" disabled={attention.busy} onClick={attention.pause}>
            Pause
          </Button>
        )}
        {(work.tracking === "paused" || work.tracking === "stopped") && (
          <Button size="sm" variant="ghost" disabled={attention.busy} onClick={attention.resume}>
            Resume
          </Button>
        )}
        {(work.tracking === "active" || work.tracking === "paused") && (
          <Button size="sm" variant="ghost" disabled={attention.busy} onClick={attention.stop}>
            Stop
          </Button>
        )}
        {!asking && !answering && executionSettled(work) && (
          <CardMainKey onClick={() => setAsking(true)}>Ask Atlas</CardMainKey>
        )}
      </CardFoot>
      {attention.problem && <CardProblem>{attention.problem}</CardProblem>}
    </>
  );
  if (bare)
    return (
      <div data-open-row="" className="flex flex-col gap-2">
        <CardAboutOpen from={work} />
        {body}
      </div>
    );
  return (
    <CardFrame label={work.title} book={workBookOf(work)}>
      <CardHead icon="doc" kind={CARD_KIND.result} from={work} tag={tag} />
      <CardHeading>{work.title}</CardHeading>
      {body}
    </CardFrame>
  );
}

/** The files the work's words link, else every file it made, each a file card: a picture opens
 * large where the card is, with ‹ › to the card's other pictures; any other file on What Atlas
 * did. */
function WorkFiles({ work }: { work: ExecutionCard }) {
  const nav = useNavigator();
  const sources = useSources();
  const [viewing, setViewing] = useState<number | null>(null);
  const files = work.files ?? [];
  const prepared = files.filter((file) => work.prepared_files?.includes(file.id));
  const shown = (prepared.length ? prepared : files).map(sessionFileOf);
  if (!shown.length) return null;
  const pictures = shown.filter((file) => file.kind === "image");
  return (
    <div className="grid w-fit max-w-full gap-2">
      {shown.map((file) => (
        <WorkFileCard
          key={file.id}
          file={file}
          onOpen={() =>
            file.kind === "image"
              ? setViewing(pictures.indexOf(file))
              : nav.go("trail", { id: trailIdOfFile(file.id) })
          }
        />
      ))}
      {viewing !== null && (
        <PictureViewer
          pictures={pictures.map((picture) => viewedPicture(sources, picture))}
          at={viewing}
          onClose={() => setViewing(null)}
        />
      )}
    </div>
  );
}

/** What the result rests on and what the rep told Atlas for it, folded away behind the same
 * open marker as Task details: live 2026-10-20 an unmarked "Why" over the card's Answer line read
 * as a heading with nothing under it. */
function Why({ work }: { work: ExecutionCard }) {
  const evidence = work.evidence ?? [];
  const answers = work.answers ?? [];
  if (!evidence.length && !answers.length) return null;
  return (
    <details className="group text-meta text-ink-3">
      <summary className="w-fit cursor-pointer text-ink-2 underline decoration-hair underline-offset-[3px] hover:text-ink">
        Why
      </summary>
      <ul className="m-0 mt-2 flex list-disc flex-col gap-1 pl-5">
        {evidence.map((fact, index) => (
          <li key={`${index}:${fact}`}>
            <Markdown text={fact} />
          </li>
        ))}
        {answers.map((answer) => (
          <li key={answer.task_id + answer.question_id}>
            You told Atlas: {answer.answer}
            {(answer.files ?? []).map((file) => ` (attached ${file.name})`).join("")}
          </li>
        ))}
      </ul>
    </details>
  );
}

/** A question's follow-up still going: Atlas is answering it. */
const ANSWERING = new Set(["ready", "running"]);

/** What the user asked Atlas about this result, and its answers; `sent`, a question just asked
 * that the card's next read will carry, shows as the user's meanwhile. The list carries only the
 * newest exchange; the earlier messages show once read, and until then a line says they're
 * coming. */
function Discussion({ work, sent }: { work: ExecutionCard; sent: string | null }) {
  const discussion = useDiscussion(work);
  const stored = discussion.messages.filter(
    (message) => message.text && ["rep", "atlas"].includes(message.role),
  );
  const said = sent ? [...stored, { id: "sent", role: "rep" as const, text: sent }] : stored;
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

/** Asking Atlas about the result: a separate follow-up of its own (`execution.ask`). */
function AskAbout({
  work,
  onAsked,
}: {
  work: ExecutionCard;
  onAsked: (text: string, taskId: string) => void;
}) {
  const engine = useEngine();
  const [text, setText] = useState("");
  const { busy, problem, request } = useCardRequest();
  const ask = () =>
    request(async () => {
      const asked = await engine.once("execution.ask", { task_id: work.id, text }).then(answerOf);
      setText("");
      onAsked(text, asked.task_id);
    }, "Atlas could not take this question.");
  return (
    <div className="flex flex-col gap-1.5">
      <div className="flex items-center gap-2 rounded-[14px] bg-paper px-3 py-1.5 shadow-[inset_0_0_0_1px_var(--color-hair-2)]">
        <input
          aria-label="Ask Atlas about this result"
          autoFocus
          value={text}
          placeholder="Ask Atlas about this result"
          onChange={(event) => setText(event.target.value)}
          onKeyDown={(event) => {
            if (event.key === "Enter" && text.trim() && !busy) void ask();
          }}
          className="h-8 min-w-0 flex-1 bg-transparent text-row leading-[1.55] text-ink outline-none placeholder:text-ink-3"
        />
        <CardMainKey disabled={busy || !text.trim()} onClick={() => void ask()}>
          Ask
        </CardMainKey>
      </div>
      {problem && <CardProblem>{problem}</CardProblem>}
    </div>
  );
}
