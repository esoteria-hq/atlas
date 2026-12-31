// Question cards in chat and on Approvals: lettered options, the user's own words, and dismissal.
import { type Ref, useRef } from "react";
import type { AskedQuestion, TaskView } from "../../../contract/generated";
import { useTaskQuestions } from "../../api/asked-cards";
import { useRepZone } from "../../api/settings";
import { useSettles } from "../../lib/use-settles";
import { useNow } from "../../lib/use-now";
import {
  CARD_KIND,
  CardFoot,
  CardFrame,
  CardHead,
  CardHeading,
  CardMainKey,
  CardMark,
  CardProblem,
} from "../../components/card-frame";
import { Markdown } from "../../components/markdown";
import { withoutMedia } from "../../components/media-lines";
import { Skeleton } from "../../components/page";
import { SayingBars } from "../../components/say";
import { NotNowKey } from "../../components/not-now-key";
import { CardMore } from "../../components/card-more";
import { Button } from "../../components/ui/button";
import { STOP_BRINGING, STOP_TASK } from "./use-card-attention";
import { WorkCategoryTag, workBookOf, workMoney } from "../approvals/CategoryTag";
import { FigureSource } from "../approvals/FigureSource";
import { setAsideWords } from "../../../shared/card-outcome";
import { useStore } from "@nanostores/react";
import { $arrived } from "../../store/voice";
import { useKeysWait } from "../../store/reach";
import { HeldAnswer } from "../session/held-answer";
import { AnswerKeycap, AnswerTray } from "./AnswerTray";
import { AttachKey, QuestionFiles } from "./QuestionFiles";
import { ANSWER, DONE, letterOf, SKIPPED, SOMETHING_ELSE, useSteps } from "./question-steps";
import {
  type AnsweredQuestions,
  type AskedProps,
  type QuestionCardProps,
  useAsking,
} from "./use-asking";

const FILES_ONLY = "Use the attached files for this question.";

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
  const card = useRef<HTMLDivElement>(null);
  useSettles(card, { id, open: false });
  return (
    <div ref={card} data-answered="">
      <CardFrame
        id={id}
        label={questions[0]?.question ?? CARD_KIND.question}
        settled={answeredLine(questions, answers)}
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
              {question.options.length > 0 && (
                <AnswerTray
                  question={question}
                  answer={said}
                  picks={picks}
                  disabled
                  readOnly
                  onPick={() => {}}
                />
              )}
              {own.length > 0 && (
                <p className="m-0 px-2 text-meta text-ink-2">Your answer: {own.join(", ")}</p>
              )}
            </div>
          );
        })}
      </CardFrame>
    </div>
  );
}

/** What was asked, then what was said: `answer-tray.css` gives the question the room to run. */
const answeredLine = (questions: readonly AskedQuestion[], answers: readonly string[]) =>
  ({
    icon: "help",
    source: questions.map((each) => each.question).join(" "),
    outcome: answers.map(answerWords).join(" · "),
    tone: "success",
  }) as const;

const answerWords = (said: string) => (said === SKIPPED ? "Skipped" : said.split("\n").join(", "));

function Asked(props: AskedProps) {
  const outOfReach = useKeysWait();
  const { task, asked, from, work, meta, problem, notNow, settled = false } = props;
  const card = useRef<HTMLDivElement>(null);
  const ownWords = useRef<HTMLInputElement>(null);
  const pressedAt = useRef(0);
  const asking = useAsking(props, { card, ownWords });
  const { quiet, questionId, files, voice, disabled, steps } = asking;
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
  const ready = steps.pending || filesAnswer;
  // One question answered in words has its key beside them; every other key is at the card's foot.
  const answersHere =
    !several &&
    !question.multi_select &&
    !asking.going &&
    (ready || question.options.length === 0 || question.answer_kind === "file");
  const ownGoing =
    !!asking.going && !question.multi_select && !question.options.includes(asking.going.words);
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
    <div
      ref={card}
      data-question-card={task.id}
      // The second press of a pair is for the question the first answered, not the one after it.
      onClickCapture={(event) => {
        if (event.detail < 2) pressedAt.current = step;
        else if (pressedAt.current !== step) event.stopPropagation();
      }}
      data-keys-on-card={asking.keysOnCard ? "" : undefined}
      data-answered={asking.gone ? "" : undefined}
    >
      <CardFrame
        id={task.id}
        label={question.question}
        lit={asking.lit}
        book={workBookOf(work)}
        settled={
          asking.gone
            ? answeredLine(asking.questions, [asking.gone])
            : settled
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
        {props.inChat && <CardMark icon="help" />}
        {!props.inChat && work && <FigureSource of={workMoney(work)} />}
        <CardHeading>{question.question}</CardHeading>
        {props.inChat && meta && <p className="m-0 text-meta text-ink-3">{meta}</p>}
        {question.help_text && <p className="m-0 text-ink-2">{question.help_text}</p>}
        {from && asked.data?.happened && <Markdown text={withoutMedia(asked.data.happened)} />}
        {!quiet && several && voice.taken && (
          <HeldAnswer held={voice.held} said={voice.said} onUndo={voice.undo} />
        )}
        {!quiet && !(several && voice.taken) && (
          <>
            {question.multi_select && (
              <p className="m-0 text-meta text-ink-3">Choose all that apply</p>
            )}
            <AnswerTray
              question={question}
              answer={steps.answers[step]}
              picks={steps.picks[step]}
              going={asking.going}
              disabled={disabled || (voice.taken && !voice.held)}
              step={step}
              drafting={steps.draft !== ""}
              onPick={asking.pick}
              keyless={asking.keyless}
              files={
                <QuestionFiles
                  files={files}
                  disabled={disabled || voice.taken}
                  drops={question.answer_kind === "file" && question.options.length === 0}
                />
              }
              own={
                steps.writing || ownGoing ? (
                  <>
                    {question.options.length > 0 && (
                      <AnswerKeycap picked={ownGoing} icon={asking.inChatBox ? "pen" : undefined}>
                        {letterOf(question.options.length)}
                      </AnswerKeycap>
                    )}
                    <OwnWords
                      ref={ownWords}
                      question={question}
                      value={ownGoing ? (asking.going?.words ?? "") : (steps.drafts[step] ?? "")}
                      disabled={disabled}
                      readOnly={!!asking.going}
                      onChange={steps.setDraft}
                      onEnter={main}
                      onFirst={asking.onFirst}
                    />
                    {question.answer_kind === "file" && question.options.length > 0 && (
                      <AttachKey files={files} disabled={disabled || voice.taken} />
                    )}
                    {answersHere && (
                      <CardMainKey size="sm" disabled={disabled || !ready} onClick={main}>
                        {ANSWER}
                      </CardMainKey>
                    )}
                  </>
                ) : undefined
              }
            />
            {asking.waitingSaid.length > 0 && <SayingBars waiting={asking.waitingSaid} />}
            {asking.going ? (
              <GoingFoot card={task.id} asking={asking} words={asking.going.words} />
            ) : (
              <QuestionKeys
                task={task}
                asking={asking}
                notNow={notNow}
                ready={ready}
                onMain={main}
              />
            )}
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
        : question?.multi_select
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
      menu={several ? <Trail questions={questions} steps={steps} /> : undefined}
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
            {STOP_TASK}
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

/** What was said to each question so far, each a press from being changed. */
function Trail({
  questions,
  steps,
}: {
  questions: readonly AskedQuestion[];
  steps: ReturnType<typeof useSteps>;
}) {
  return (
    <>
      <span className="flex-none text-meta text-ink-3">
        {steps.step + 1} of {questions.length}
      </span>
      {questions.map((question, index) => {
        const said = steps.answers[index];
        if (said === undefined || index === steps.step) return null;
        return (
          <Button
            key={index}
            size="sm"
            variant="ghost"
            aria-label={`${question.question} ${answerWords(said)}. Change`}
            onClick={() => steps.goTo(index)}
            className="max-w-36 min-w-0"
          >
            <span className="truncate">{answerWords(said)}</span>
          </Button>
        );
      })}
    </>
  );
}

/** While an answer waits out its Undo, in its keys' place. */
function GoingFoot({
  card,
  asking,
  words,
}: {
  card: string;
  asking: ReturnType<typeof useAsking>;
  words: string;
}) {
  const { held, problem, again } = asking.voice;
  return (
    <div data-going-foot="" className="mt-auto">
      <CardFoot
        card={card}
        menu={
          problem ? (
            <CardProblem>{problem}</CardProblem>
          ) : (
            <>
              <span role="status" className="text-meta text-ink-3">
                Telling Atlas <span className="sr-only">“{answerWords(words)}”</span>
              </span>
              <Button size="sm" variant="ghost" disabled={!held} onClick={asking.takeBack}>
                Undo
              </Button>
            </>
          )
        }
      >
        {problem ? (
          <>
            <Button size="sm" variant="ghost" onClick={asking.takeBack}>
              Change
            </Button>
            <CardMainKey disabled={asking.disabled} onClick={again}>
              Try again
            </CardMainKey>
          </>
        ) : (
          <Button size="sm" variant="quiet" disabled={!held} onClick={asking.sendNow}>
            Send now
          </Button>
        )}
      </CardFoot>
    </div>
  );
}

function OwnWords({
  ref,
  question,
  value,
  disabled,
  readOnly,
  onChange,
  onEnter,
  onFirst,
}: {
  ref: Ref<HTMLInputElement>;
  question: AskedQuestion;
  value: string;
  disabled: boolean;
  readOnly: boolean;
  onChange: (words: string) => void;
  onEnter: () => void;
  /** A key in the box while it is empty. */
  onFirst: (event: KeyboardEvent) => void;
}) {
  const beside = question.options.length > 0;
  return (
    <input
      ref={ref}
      type="text"
      value={value}
      disabled={disabled}
      readOnly={readOnly}
      aria-label={
        question.presentation === "widget" && beside ? "Or write your own answer" : "Your answer"
      }
      placeholder={beside ? SOMETHING_ELSE : "Your answer"}
      onChange={(event) => onChange(event.target.value)}
      onKeyDown={(event) => {
        if (value === "" && !readOnly) onFirst(event.nativeEvent);
        if (event.key !== "Enter" || event.nativeEvent.isComposing || readOnly) return;
        if (event.metaKey || event.ctrlKey) return;
        event.preventDefault();
        onEnter();
      }}
    />
  );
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

/** A question's answers alone, for a card that keeps its own keys. */
export function Options({
  question,
  answer,
  disabled,
  onPick,
}: {
  question: AskedQuestion;
  answer: string | undefined;
  disabled: boolean;
  onPick: (option: string) => void;
}) {
  return <AnswerTray question={question} answer={answer} disabled={disabled} onPick={onPick} />;
}
