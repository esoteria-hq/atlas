// Question cards in chat and on Approvals: lettered options, the user's own words behind
// "Something else…", and dismissal. One pick (a click or its letter key) answers a single-choice
// question; a multi-select question's picks wait for Done; several questions step with Back, Skip
// and Next. In a chat an answered question stays as its settled line ("Question · Your answer ·
// Current"), and a dismissal leaves a note for Atlas; dismissing a question on Approvals stops its
// work.
import { useQuery, type UseQueryResult } from "@tanstack/react-query";
import { useEffect, useId, useState } from "react";
import type { AskedQuestion, TaskQuestionsResult, TaskView } from "../../../contract/generated";
import { useEngine } from "../../api/engine-context";
import { kept } from "../../api/page-copy";
import { useRepZone } from "../../api/settings";
import { useNow } from "../../lib/use-now";
import {
  CARD_KIND,
  CardFoot,
  CardFrame,
  type CardFrom,
  CardHead,
  CardHeading,
  CardMainKey,
  CardProblem,
} from "../../components/card-frame";
import { Markdown } from "../../components/markdown";
import { withoutMedia } from "../../components/media-lines";
import { Skeleton } from "../../components/page";
import { SayingBars, useSaid } from "../../components/say";
import { NotNowKey } from "../../components/not-now-key";
import { CardMore } from "../../components/card-more";
import { Button } from "../../components/ui/button";
import { STOP_BRINGING } from "./use-card-attention";
import { WorkCategoryTag, workBookOf, workMoney, type WorkWorth } from "../approvals/CategoryTag";
import { FigureSource } from "../approvals/FigureSource";
import { setAside, setAsideWords } from "../../../shared/card-outcome";
import { useLitCard } from "../../store/lit-card";
import { useStore } from "@nanostores/react";
import { FocusForPress } from "../shell/keep-place";
import { $arrived } from "../../store/voice";
import { useKeysWait } from "../../store/reach";
import { cn } from "../../lib/utils";
import {
  HeldAnswer,
  optionsToSay,
  useHeldAnswer,
  useQuestionTakesWords,
} from "../session/held-answer";
import type { QuestionReply } from "../../store/question-answers";
import { AnswerBox } from "./answer-box";
import { AttachKey, QuestionFiles, useQuestionFiles } from "./QuestionFiles";
import {
  ANSWER,
  answerToSay,
  choicesToSay,
  DONE,
  letterKey,
  letterOf,
  SKIPPED,
  SOMETHING_ELSE,
  useSteps,
} from "./question-steps";

export type AnswerInput = Required<QuestionReply> & {
  questionId: TaskQuestionsResult["question_id"];
  fileIds: readonly string[];
};

/** True once the exact question's answer and attached file IDs were accepted. */
export type Answer = (input: AnswerInput) => Promise<boolean>;

/** A chat's question once the user answered it: what was asked, and each question's answer (an
 * option, their words, picks one per line, or SKIPPED). */
export interface AnsweredQuestions {
  questions: readonly AskedQuestion[];
  answers: readonly string[];
}

const FILES_ONLY = "Use the attached files for this question.";

interface QuestionCardProps {
  task: TaskView;
  answer: Answer;
  /** An answer can go now. */
  canSend?: boolean;
  /** It is the one task waiting on the user: words said over the window answer its question. */
  takesWords?: boolean;
  /** A pick waits out the click's Undo before it goes (an Atlas card outside a chat). */
  holdPress?: boolean;
  from?: CardFrom | null;
  /** The work that asks: its figure's Grow or Save, else Answer; a question asked in a chat has
   * none and shows no tag. */
  work?: WorkWorth | null;
  /** After the kind, where no about line says more: a helper job's instruction in a chat. */
  meta?: string;
  /** Why the last answer didn't go. */
  problem?: string | null;
  /** An Atlas card's Not now (outside a chat), setting its work aside until the morning, and its
   * Dismiss, which stops that work and takes the card off. */
  notNow?: {
    press: (question?: string | null) => void;
    dismiss: (question?: string | null) => void;
    busy: boolean;
    backNow?: (question?: string | null) => void;
    /** Stop bringing these, behind More: on a question of Atlas's own work only. */
    stopBringing?: () => void;
  };
  /** The user dismissed it in a chat: it stays where it was asked, as its settled line. */
  settled?: boolean;
  /** A chat's own question, answered as the user's next message there: a question answered with
   * a file offers a picker whose files go on that message. */
  inChat?: boolean;
}

/** The task's questions as they stand now; a new version of them is a fresh card. */
export function QuestionCard(props: QuestionCardProps) {
  const engine = useEngine();
  const { task } = props;
  const asked = useQuery({
    queryKey: ["task-questions", task.id, task.optional_question_id ?? task.updated_at],
    queryFn: () => engine.request("task.questions", { task_id: task.id }),
    ...kept,
    // Dismissed, its run asks nothing now: the card keeps the words it was read with.
    enabled: !props.settled,
  });
  return <Asked key={asked.data?.question_id ?? "asking"} asked={asked} {...props} />;
}

/** An answered question in a chat, as its settled line: "Question · Your answer · Current", which
 * opens to the questions and what the user picked or wrote. */
export function AnsweredQuestionCard({
  id,
  answered,
}: {
  id: string;
  answered: AnsweredQuestions;
}) {
  const { questions, answers } = answered;
  return (
    <CardFrame
      id={id}
      label={questions[0]?.question ?? CARD_KIND.question}
      settled={{
        icon: "help",
        source: CARD_KIND.question,
        outcome: "Your answer",
        tone: "success",
        detail: answers.map(answerWords).join(" · "),
      }}
    >
      {questions.map((question, index) => {
        const said = answers[index] ?? SKIPPED;
        const picks = question.multi_select ? said.split("\n") : [];
        const own = (question.multi_select ? picks : [said]).filter(
          (one) => one !== SKIPPED && !question.options.includes(one),
        );
        return (
          <div key={`${index}:${question.question}`} className="flex flex-col gap-2">
            <CardHeading>{question.question}</CardHeading>
            <Options question={question} answer={said} picks={picks} disabled onPick={() => {}} />
            {own.length > 0 && (
              <p className="m-0 px-2 text-meta text-ink-2">Your answer: {own.join(", ")}</p>
            )}
          </div>
        );
      })}
    </CardFrame>
  );
}

/** One answer as its settled line says it: picks joined, a skip as Skipped. */
const answerWords = (said: string) => (said === SKIPPED ? "Skipped" : said.split("\n").join(", "));

type AskedProps = QuestionCardProps & { asked: UseQueryResult<TaskQuestionsResult> };

function Asked(props: AskedProps) {
  const outOfReach = useKeysWait();
  const { task, asked, from, work, meta, problem, notNow, settled = false } = props;
  const asking = useAsking(props);
  const { quiet, questionId, files, voice, disabled, steps, write, ownWords } = asking;
  const { step, several, last, question } = steps;
  if (!question)
    return (asked.isPending && !settled) || asked.isError ? (
      <Unread task={task} from={from} meta={meta} failed={asked.isError} />
    ) : null;
  // One question with files and no words: the files are the answer.
  const filesAnswer = !several && !steps.draft && files.ids.length > 0;
  const main = () => {
    if (several && !last) return steps.next();
    if (filesAnswer)
      return asking.go({
        text: FILES_ONLY,
        answers: [files.sent.map((file) => file.name).join(", ")],
        by: "pressed",
      });
    steps.done();
  };
  return (
    <div data-question-card={task.id}>
      <CardFrame
        id={task.id}
        label={question.question}
        lit={asking.lit}
        book={workBookOf(work)}
        settled={
          settled
            ? {
                icon: "help",
                source: CARD_KIND.question,
                outcome: "Dismissed",
                tone: "quiet",
                detail: question.question,
              }
            : null
        }
      >
        {/* In a chat the question is the card, as Grok Bot's: no top line (the user,
            2026-11-06). Off a chat it carries its about line and its tag. */}
        {!props.inChat && (
          <CardHead
            icon="help"
            kind={CARD_KIND.question}
            from={from}
            meta={meta}
            tag={<WorkCategoryTag work={work} />}
          />
        )}
        {/* Where its figure comes from, first under its Details (R131). */}
        {!props.inChat && work && <FigureSource of={workMoney(work)} />}
        <CardHeading>{question.question}</CardHeading>
        {/* What its top line said in a chat ("Research continues while you answer"), quietly. */}
        {props.inChat && meta && <p className="m-0 text-meta text-ink-3">{meta}</p>}
        {question.help_text && <p className="m-0 text-ink-2">{question.help_text}</p>}
        {from && asked.data?.happened && <Markdown text={withoutMedia(asked.data.happened)} />}
        <HeldAnswer held={voice.held} said={voice.said} onUndo={voice.undo} />
        {!voice.taken && !quiet && (
          <>
            <Options
              question={question}
              answer={steps.answers[step]}
              picks={steps.picks[step] ?? []}
              disabled={disabled}
              onPick={steps.pick}
              other={
                question.allow_custom !== false ? { open: steps.writing, onOpen: write } : undefined
              }
            />
            {asking.waitingSaid.length > 0 && <SayingBars waiting={asking.waitingSaid} />}
            <QuestionFiles files={files} />
            {steps.writing && (
              <div className="flex">
                <AnswerBox
                  label={
                    question.presentation === "widget" && question.options.length > 0
                      ? "Or write your own answer"
                      : "Your answer"
                  }
                  value={steps.drafts[step] ?? ""}
                  disabled={disabled}
                  ref={ownWords}
                  attach={question.answer_kind === "file" ? <AttachKey files={files} /> : undefined}
                  onChange={steps.setDraft}
                  onEnter={main}
                />
              </div>
            )}
            <QuestionKeys
              task={task}
              asking={asking}
              notNow={notNow}
              inChat={props.inChat ?? false}
              ready={steps.pending || filesAnswer}
              onMain={main}
            />
          </>
        )}
        {!settled && quiet && asked.data?.set_aside_until && notNow?.backNow && (
          <SetAsideFoot
            card={task.id}
            until={asked.data.set_aside_until}
            busy={notNow.busy}
            onBringBack={() => notNow.backNow?.(questionId)}
          />
        )}
        {/* R192: out of reach the card says nothing false: no problem line (its keys wait). */}
        {!outOfReach && (problem || files.problem || asked.isError) && (
          <CardProblem>
            {problem || files.problem || "The question could not be read. Try again."}
          </CardProblem>
        )}
      </CardFrame>
    </div>
  );
}

/** A question set aside (not dismissed): when it comes back, and the key that brings it back
 * now. */
function SetAsideFoot({
  card,
  until,
  busy,
  onBringBack,
}: {
  card: string;
  until: number;
  busy: boolean;
  onBringBack: () => void;
}) {
  const zone = useRepZone();
  const now = useNow(60_000);
  return (
    <>
      <p className="m-0 text-ink-2">{setAsideWords(until, now, zone)}</p>
      <CardFoot card={card}>
        <Button size="sm" variant="ghost" disabled={busy} onClick={onBringBack}>
          Bring it back now
        </Button>
      </CardFoot>
    </>
  );
}

/** A question card's answering: its questions and steps through them, its files, the answer the
 * voice holds, the letter keys and what can be said; `go` sends an answer (held for its Undo
 * outside a chat). */
function useAsking({
  task,
  asked,
  answer,
  canSend = true,
  takesWords = false,
  holdPress = false,
  settled = false,
  inChat = false,
}: AskedProps) {
  const questions = asked.data?.questions ?? [];
  // Set aside with Not now, or dismissed: the card stays where it is, with no keys, until its
  // morning (the toast said when).
  const quiet = settled || setAside({ set_aside_until: asked.data?.set_aside_until ?? null });
  const questionId = asked.data?.question_id;
  const files = useQuestionFiles(task, asked, inChat);
  const litCard = useLitCard();
  const [sending, setSending] = useState(false);
  const send = async ({ text, by, answers = [] }: QuestionReply) => {
    setSending(true);
    const went = await answer({ text, by, questionId, fileIds: [...files.ids], answers });
    setSending(false);
    if (went) void asked.refetch();
    return went;
  };
  const voice = useHeldAnswer({
    taskId: task.id,
    sessionId: task.session_id,
    questionId: questionId ?? null,
    fileIds: files.ids,
  });
  // R192 (merge B2): out of reach for 2 s, its answers, Skip, Back and Dismiss wait as main keys do
  // (RN2's clock, `useKeysWait`).
  const outOfReach = useKeysWait();
  const disabled = sending || files.busy || !canSend || quiet || outOfReach;
  const go = (reply: QuestionReply) =>
    holdPress
      ? voice.hold({ ...reply, answers: reply.by === "spoken" ? reply.answers : undefined })
      : void send(reply);
  const steps = useSteps({ questions, answer: go, disabled, tapAnswers: holdPress });
  // "Something else…" opened by the user: its box takes the focus, once for that press.
  const [wrote] = useState(() => new FocusForPress());
  const only = steps.several ? undefined : questions[0];
  useQuestionTakesWords({
    takes: takesWords && !!only && !voice.taken && !disabled,
    hold: voice.hold,
  });
  // Heard though no line names them: the ask box teaches the key.
  const listening = !voice.taken && !disabled;
  // Lit as the one place words said go, unless a card the voice acts on is lit already.
  const lit = takesWords && listening && !!only && litCard === null;
  const write = () => {
    wrote.press();
    steps.write();
  };
  useLetterKeys({ live: listening && !!steps.question, lit, card: task.id }, (event) =>
    letterKey(event, steps.question, steps.pick, write),
  );
  const waitingSaid = useSaid(
    !listening
      ? []
      : steps.several
        ? [
            ...choicesToSay({ questions, pickAt: steps.pickAt }),
            ...(steps.answered ? answerToSay(steps.sendAll) : []),
          ]
        : only?.multi_select
          ? [
              ...choicesToSay({ questions, pickAt: steps.pickAt }),
              ...(steps.pending ? answerToSay(steps.done) : []),
            ]
          : optionsToSay({
              options: only?.options ?? [],
              click: (option) => steps.settle({ said: option }),
              hold: voice.hold,
            }),
  );
  return {
    questions,
    quiet,
    questionId,
    files,
    voice,
    disabled,
    go,
    steps,
    ownWords: wrote.take,
    write,
    lit,
    waitingSaid,
  };
}

/** A waiting question's keys: off a chat Not now and Dismiss (which stops its work), in a chat
 * Dismiss (Atlas carries on without an answer, told so on its next turn); Back and Skip between
 * several questions; and its main key, Next, Done, or Answer once the user writes (a
 * single-choice question's pick answers it, so it has none until then). */
function QuestionKeys({
  task,
  asking,
  notNow,
  inChat,
  ready,
  onMain,
}: {
  task: TaskView;
  asking: ReturnType<typeof useAsking>;
  notNow: QuestionCardProps["notNow"];
  inChat: boolean;
  /** The question has words, picks or files to answer with. */
  ready: boolean;
  onMain: () => void;
}) {
  const engine = useEngine();
  const { questions, questionId, disabled, steps } = asking;
  const { step, several, last, question } = steps;
  // In a chat, Dismiss lets Atlas carry on without an answer, told so on its next turn.
  const dismissInChat =
    inChat && !notNow && questionId
      ? () =>
          void engine.once("task.dismiss_question", {
            task_id: task.id,
            question_id: questionId,
          })
      : undefined;
  const mainWord =
    several && !last
      ? "Next"
      : several || (question?.multi_select && question.presentation !== "widget")
        ? DONE
        : steps.writing || question?.presentation === "question" || question?.multi_select
          ? ANSWER
          : null;
  // Lit (by a pick, or on arrival at Needs you, N6), a single-choice question prints its options as
  // the words to say (backlog 5); its options register themselves, so they are only printed here.
  const arrived = useStore($arrived) === task.id;
  const words =
    !several && question && !question.multi_select
      ? question.options.filter((option) => !/^Something else/.test(option)).slice(0, 3)
      : undefined;
  return (
    <CardFoot
      card={task.id}
      lit={asking.lit || arrived}
      words={words}
      menu={
        several ? (
          <span className="text-meta text-ink-3 tabular-nums">
            {step + 1} of {questions.length}
          </span>
        ) : undefined
      }
    >
      {notNow && (
        <>
          {notNow.stopBringing && (
            <CardMore
              items={[{ label: STOP_BRINGING, run: notNow.stopBringing, disabled: notNow.busy }]}
            />
          )}
          <NotNowKey disabled={notNow.busy} onClick={() => notNow.press(questionId)} />
          <Button
            size="sm"
            variant="ghost"
            disabled={notNow.busy}
            onClick={() => notNow.dismiss(questionId)}
          >
            {/* Stop says what it does here: Atlas stops this work (the user, 2026-11-06). */}
            Stop
          </Button>
        </>
      )}
      {dismissInChat && (
        // A quiet Skip, as Grok Bot's question is put away; with several questions, whose own Skip
        // steps past one, it puts them all away as Dismiss.
        <Button size="sm" variant="decline" disabled={disabled} onClick={dismissInChat}>
          {several ? "Dismiss" : "Skip"}
        </Button>
      )}
      {/* One question has no Skip: Dismiss already lets it go, and stops the work asking. */}
      {several && (
        <>
          <Button size="sm" variant="quiet" disabled={disabled || step === 0} onClick={steps.back}>
            Back
          </Button>
          <Button size="sm" variant="quiet" disabled={disabled} onClick={steps.skip}>
            Skip
          </Button>
        </>
      )}
      {mainWord && (
        <CardMainKey disabled={disabled || (!several && !ready)} onClick={onMain}>
          {mainWord}
        </CardMainKey>
      )}
    </CardFoot>
  );
}

/** A question card's letter keys: pressed anywhere in the card, or anywhere at all while the card
 * is lit, though never in another card or a field the user types in (`letterKey`). */
function useLetterKeys(
  { live, lit, card }: { live: boolean; lit: boolean; card: string },
  onKey: (event: KeyboardEvent) => void,
) {
  useEffect(() => {
    if (!live) return;
    const press = (event: KeyboardEvent) => {
      const target = event.target instanceof Element ? event.target : null;
      const inCard = target?.closest("[data-question-card]");
      if (inCard ? inCard.getAttribute("data-question-card") !== card : !lit) return;
      if (!inCard && target?.closest("[data-card]")) return;
      onKey(event);
    };
    window.addEventListener("keydown", press);
    return () => window.removeEventListener("keydown", press);
  });
}

/** The card while its question is read, or when it couldn't be: never a blank. */
function Unread({
  task,
  from,
  meta,
  failed,
}: Pick<QuestionCardProps, "task" | "from" | "meta"> & { failed: boolean }) {
  const outOfReach = useKeysWait();
  return (
    <CardFrame id={task.id} label="Question">
      <CardHead icon="help" kind={CARD_KIND.question} from={from} meta={meta} />
      {failed && !outOfReach ? (
        <CardProblem>The question could not be read. Try again.</CardProblem>
      ) : (
        <Skeleton />
      )}
    </CardFrame>
  );
}

/** A question's options, lettered for their keys, and "Something else…" after them when `other`
 * offers the user's own words; what the user picked or skipped. A multi-select question's picks
 * are its answer's lines; a destructive option reads in red. */
export function Options({
  question,
  answer,
  picks = [],
  disabled,
  onPick,
  other,
}: {
  question: AskedQuestion;
  /** A single-choice question's answer: the option picked, the user's words, or SKIPPED. */
  answer: string | undefined;
  /** A multi-select question's picks. */
  picks?: readonly string[];
  disabled: boolean;
  onPick: (option: string) => void;
  other?: { open: boolean; onOpen: () => void };
}) {
  const optionId = useId();
  if (question.options.length === 0) return null;
  return (
    // A group of options to pick from; a question with none has only the user's own words.
    <div role="group" aria-label={question.question} className="flex flex-col gap-2">
      {question.multi_select && (
        <p className="m-0 px-2 text-meta text-ink-3">Choose all that apply</p>
      )}
      <ul className="m-0 flex list-none flex-col gap-0.5 p-0">
        {question.options.map((option, index) => {
          const details = question.option_details?.[option];
          const descriptionId = details?.description ? `${optionId}-${index}` : undefined;
          return (
            <li key={option}>
              <OptionRow
                letter={letterOf(index)}
                picked={question.multi_select ? picks.includes(option) : answer === option}
                disabled={disabled}
                onClick={() => onPick(option)}
                danger={details?.style === "danger" || option === question.danger}
                primary={details?.style === "primary"}
                descriptionId={descriptionId}
              >
                {option}
              </OptionRow>
              {details?.description && (
                <p id={descriptionId} className="m-0 pb-1.5 pl-11 text-meta text-ink-3">
                  {details.description}
                </p>
              )}
            </li>
          );
        })}
        {other && (
          <li>
            <OptionRow
              letter={letterOf(question.options.length)}
              expanded={other.open}
              disabled={disabled}
              onClick={other.onOpen}
              quiet
            >
              {SOMETHING_ELSE}
            </OptionRow>
          </li>
        )}
      </ul>
      {answer === SKIPPED && (
        <p className="m-0 px-2 text-faint text-ink-3">Skipped. Pick one to answer it after all.</p>
      )}
    </div>
  );
}

/** One lettered row: its letter in a badge, filled once picked. */
function OptionRow({
  letter,
  picked,
  expanded,
  disabled,
  danger = false,
  primary = false,
  descriptionId,
  quiet = false,
  onClick,
  children,
}: {
  letter: string;
  picked?: boolean;
  /** "Something else…": whether the user's own words are open. */
  expanded?: boolean;
  disabled: boolean;
  danger?: boolean;
  primary?: boolean;
  descriptionId?: string;
  quiet?: boolean;
  onClick: () => void;
  children: string;
}) {
  return (
    <button
      data-raw="row"
      type="button"
      disabled={disabled}
      aria-pressed={picked}
      aria-expanded={expanded}
      aria-keyshortcuts={letter}
      aria-describedby={descriptionId}
      onClick={onClick}
      className={cn(
        "flex w-full cursor-pointer items-center gap-2.5 rounded-inset px-2 py-1 text-left outline-offset-2 hover:bg-paper disabled:cursor-default disabled:opacity-60",
        picked && "bg-grow-soft",
        quiet ? "text-ink-3" : "text-ink",
      )}
    >
      <OptionLetter letter={letter} picked={picked} />
      {/* A destructive option keeps the warning colour: a caution directly before a yes that
          cannot be undone (Fable 2026-11-13). */}
      <span className={cn((picked || primary) && "font-medium", danger && "text-warn")}>
        {children}
      </span>
    </button>
  );
}

/** An option's letter in its badge, filled once picked: on a question card's rows, and on a
 * chat's question as Needs you shows it. */
export function OptionLetter({ letter, picked = false }: { letter: string; picked?: boolean }) {
  return (
    <span
      aria-hidden="true"
      className={cn(
        "flex size-[22px] flex-none items-center justify-center rounded-[6px] text-faint font-medium",
        picked ? "bg-grow text-paper-2" : "bg-paper text-ink-2",
      )}
    >
      {letter}
    </span>
  );
}
