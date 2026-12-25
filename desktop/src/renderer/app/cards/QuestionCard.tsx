// Question cards in chat and on Approvals: lettered options, the user's own words, and dismissal.
import { useQueryClient, type UseQueryResult } from "@tanstack/react-query";
import { useEffect, useId, useState } from "react";
import { answerOf, failureWords } from "../../api";
import type { AskedQuestion, TaskQuestionsResult, TaskView } from "../../../contract/generated";
import { useTaskQuestions } from "../../api/asked-cards";
import { useEngine } from "../../api/engine-context";
import { EXECUTIONS } from "../../api/executions";
import { attempt } from "../../lib/attempt";
import { dismissedNow } from "../session/use-tasks";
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
  suggestionOf,
  SOMETHING_ELSE,
  useSteps,
} from "./question-steps";

export type AnswerInput = Required<QuestionReply> & {
  questionId: TaskQuestionsResult["question_id"];
  fileIds: readonly string[];
};

/** True once the exact question's answer and attached file IDs were accepted. */
export type Answer = (input: AnswerInput) => Promise<boolean>;

export interface AnsweredQuestions {
  questions: readonly AskedQuestion[];
  answers: readonly string[];
}

const FILES_ONLY = "Use the attached files for this question.";
const DISMISS_FAILED = "Atlas couldn't dismiss this question. Try again in a moment.";

interface QuestionCardProps {
  task: TaskView;
  chatSessionId?: string | null | undefined;
  answer: Answer;
  canSend?: boolean | undefined;
  takesWords?: boolean | undefined;
  holdPress?: boolean | undefined;
  from?: CardFrom | null | undefined;
  work?: WorkWorth | null | undefined;
  meta?: string | undefined;
  problem?: string | null | undefined;
  notNow?:
    | {
        press: (question?: string | null) => void;
        dismiss: (question?: string | null) => void;
        busy: boolean;
        backNow?: (question?: string | null) => void;
        stopBringing?: () => void;
      }
    | undefined;
  settled?: boolean | undefined;
  inChat?: boolean | undefined;
}

export function QuestionCard(props: QuestionCardProps) {
  const asked = useTaskQuestions(props.task, {
    enabled: !props.settled,
    chatSessionId: props.chatSessionId,
  });
  return <Asked key={asked.data?.question_id ?? "asking"} asked={asked} {...props} />;
}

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
        outcome: "Answered",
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
            <Options
              question={question}
              answer={said}
              picks={picks}
              disabled
              readOnly
              onPick={() => {}}
            />
            {own.length > 0 && (
              <p className="m-0 px-2 text-meta text-ink-2">Your answer: {own.join(", ")}</p>
            )}
          </div>
        );
      })}
    </CardFrame>
  );
}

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
      <Unread
        task={task}
        from={from}
        meta={meta}
        failed={asked.isError}
        retrying={asked.isFetching}
        onRetry={() => void asked.refetch()}
      />
    ) : null;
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
        {!props.inChat && (
          <CardHead
            icon="help"
            kind={CARD_KIND.question}
            from={from ?? null}
            {...(meta !== undefined ? { meta } : {})}
            tag={<WorkCategoryTag work={work} />}
          />
        )}
        {!props.inChat && work && <FigureSource of={workMoney(work)} />}
        <CardHeading>{question.question}</CardHeading>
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
            <QuestionFiles files={files} disabled={disabled} />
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
                  attach={
                    question.answer_kind === "file" ? (
                      <AttachKey files={files} disabled={disabled} />
                    ) : undefined
                  }
                  onChange={steps.setDraft}
                  onEnter={main}
                />
              </div>
            )}
            <QuestionKeys
              task={task}
              asking={asking}
              notNow={notNow}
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
        {!outOfReach && (problem || asking.dismissProblem || files.problem || asked.isError) && (
          <CardProblem>
            {problem ||
              asking.dismissProblem ||
              files.problem ||
              "The question could not be read. Try again."}
          </CardProblem>
        )}
      </CardFrame>
    </div>
  );
}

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

function useAsking({
  task,
  chatSessionId,
  asked,
  answer,
  canSend = true,
  takesWords = false,
  holdPress = false,
  notNow,
  settled = false,
  inChat = false,
}: AskedProps) {
  const engine = useEngine();
  const queries = useQueryClient();
  const questions = asked.data?.questions ?? [];
  const quiet =
    settled ||
    setAside({
      lifecycle: { status: "pending", set_aside_until: asked.data?.set_aside_until ?? null },
    });
  const questionId = asked.data?.question_id;
  const chatSession = chatSessionId ?? task.session_id;
  const files = useQuestionFiles(task, asked, inChat);
  const litCard = useLitCard();
  const [sending, setSending] = useState(false);
  const [dismissing, setDismissing] = useState(false);
  const [dismissProblem, setDismissProblem] = useState<string | null>(null);
  const send = async ({ text, by, answers = [] }: QuestionReply) => {
    setSending(true);
    setDismissProblem(null);
    const went = await answer({ text, by, questionId, fileIds: [...files.ids], answers });
    setSending(false);
    if (went) void asked.refetch();
    return went;
  };
  const voice = useHeldAnswer({
    taskId: task.id,
    sessionId: task.session_id,
    ...(chatSessionId ? { chatSessionId } : {}),
    questionId: questionId ?? null,
    fileIds: files.ids,
  });
  const outOfReach = useKeysWait();
  const disabled =
    sending || dismissing || !!notNow?.busy || files.busy || !canSend || quiet || outOfReach;
  const dismissInChat =
    inChat && !notNow && questionId && !task.optional_question_id && asked.data?.blocking !== false
      ? () => {
          if (disabled) return;
          setDismissing(true);
          setDismissProblem(null);
          void attempt(
            engine
              .once("task.dismiss_question", {
                task_id: task.id,
                question_id: questionId,
              })
              .then(answerOf),
          )
            .then(async (done) => {
              if (!done.ok) {
                setDismissProblem(failureWords(done.error, DISMISS_FAILED));
                return;
              }
              if (!done.value.accepted) {
                setDismissProblem(DISMISS_FAILED);
                return;
              }
              await dismissedNow(queries, chatSession, task.id);
              void queries.invalidateQueries({ queryKey: EXECUTIONS });
            })
            .finally(() => setDismissing(false));
        }
      : undefined;
  const go = (reply: QuestionReply) => {
    if (!holdPress) return void send(reply);
    const { answers, ...base } = reply;
    voice.hold(reply.by === "spoken" && answers !== undefined ? { ...base, answers } : base);
  };
  const steps = useSteps({ questions, answer: go, disabled, tapAnswers: holdPress });
  const [wrote] = useState(() => new FocusForPress());
  const only = steps.several ? undefined : questions[0];
  useQuestionTakesWords({
    takes: takesWords && !!only && !voice.taken && !disabled,
    hold: voice.hold,
  });
  const listening = !voice.taken && !disabled;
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
    dismissInChat,
    dismissProblem,
    go,
    steps,
    ownWords: wrote.take,
    write,
    lit,
    waitingSaid,
  };
}

function QuestionKeys({
  task,
  asking,
  notNow,
  ready,
  onMain,
}: {
  task: TaskView;
  asking: ReturnType<typeof useAsking>;
  notNow: QuestionCardProps["notNow"];
  ready: boolean;
  onMain: () => void;
}) {
  const { questions, questionId, disabled, dismissInChat, steps } = asking;
  const { step, several, last, question } = steps;
  const mainWord =
    several && !last
      ? "Next"
      : several || (question?.multi_select && question.presentation !== "widget")
        ? DONE
        : steps.writing || question?.multi_select
          ? ANSWER
          : null;
  const arrived = useStore($arrived) === task.id;
  const words =
    !several && question && !question.multi_select
      ? question.options.filter((option) => !/^Something else/.test(option)).slice(0, 3)
      : undefined;
  return (
    <CardFoot
      card={task.id}
      lit={asking.lit || arrived}
      {...(words !== undefined ? { words } : {})}
      menu={
        several ? (
          <span className="text-meta text-ink-3">
            {step + 1} of {questions.length}
          </span>
        ) : undefined
      }
    >
      {notNow && (
        <>
          {notNow.stopBringing && (
            <CardMore items={[{ label: STOP_BRINGING, run: notNow.stopBringing, disabled }]} />
          )}
          <NotNowKey disabled={disabled} onClick={() => notNow.press(questionId)} />
          <Button
            size="sm"
            variant="ghost"
            disabled={disabled}
            onClick={() => notNow.dismiss(questionId)}
          >
            Stop
          </Button>
        </>
      )}
      {dismissInChat && (
        <Button size="sm" variant="decline" disabled={disabled} onClick={dismissInChat}>
          {several ? "Dismiss" : "Skip"}
        </Button>
      )}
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

function Unread({
  task,
  from,
  meta,
  failed,
  retrying,
  onRetry,
}: Pick<QuestionCardProps, "task" | "from" | "meta"> & {
  failed: boolean;
  retrying: boolean;
  onRetry: () => void;
}) {
  const outOfReach = useKeysWait();
  return (
    <CardFrame id={task.id} label="Question">
      <CardHead
        icon="help"
        kind={CARD_KIND.question}
        from={from ?? null}
        {...(meta !== undefined ? { meta } : {})}
      />
      {failed && !outOfReach ? (
        <>
          <CardProblem>The question could not be read. Try again.</CardProblem>
          <CardFoot card={task.id}>
            <Button type="button" size="sm" variant="ghost" disabled={retrying} onClick={onRetry}>
              Try again
            </Button>
          </CardFoot>
        </>
      ) : (
        <Skeleton />
      )}
    </CardFrame>
  );
}

export function Options({
  question,
  answer,
  picks = [],
  disabled,
  readOnly = false,
  onPick,
  other,
}: {
  question: AskedQuestion;
  answer: string | undefined;
  picks?: readonly string[] | undefined;
  disabled: boolean;
  readOnly?: boolean | undefined;
  onPick: (option: string) => void;
  other?: { open: boolean; onOpen: () => void } | undefined;
}) {
  const optionId = useId();
  const suggested = readOnly ? null : suggestionOf(question);
  if (question.options.length === 0) return null;
  return (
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
                suggested={suggested?.option === option}
                descriptionId={descriptionId}
              >
                {option}
              </OptionRow>
              {details?.description && (
                <p id={descriptionId} className="m-0 pb-1.5 pl-10 text-meta text-ink-3">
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
        <p className="m-0 px-2 text-faint text-ink-3">
          {readOnly ? "Skipped." : "Skipped. Pick one to answer it after all."}
        </p>
      )}
    </div>
  );
}

function OptionRow({
  letter,
  picked,
  primary = false,
  suggested = false,
  expanded,
  disabled,
  danger = false,
  descriptionId,
  quiet = false,
  onClick,
  children,
}: {
  letter: string;
  picked?: boolean | undefined;
  expanded?: boolean | undefined;
  disabled: boolean;
  danger?: boolean | undefined;
  primary?: boolean | undefined;
  suggested?: boolean | undefined;
  descriptionId?: string | undefined;
  quiet?: boolean | undefined;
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
        picked && "bg-paper-3",
        quiet ? "text-ink-3" : "text-ink",
      )}
    >
      <OptionLetter letter={letter} picked={picked} />
      <span className={cn((picked || primary) && "font-medium", danger && "text-warn")}>
        {children}
      </span>
      {suggested && <span className="flex-none text-meta text-ink-3">Suggested</span>}
    </button>
  );
}

export function OptionLetter({
  letter,
  picked = false,
}: {
  letter: string;
  picked?: boolean | undefined;
}) {
  return (
    <span
      aria-hidden="true"
      className={cn(
        "flex size-[22px] flex-none items-center justify-center rounded-[6px] text-faint font-medium",
        picked ? "bg-ink text-paper-2" : "bg-paper text-ink-2",
      )}
    >
      {letter}
    </span>
  );
}
