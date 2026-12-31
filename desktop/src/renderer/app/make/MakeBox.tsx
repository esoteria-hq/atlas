// Make's box: one line holding focus on arrival, with the kind key and, for a picture, ratio and
// references.
import type { ClipboardEvent, DragEvent, FormEvent, KeyboardEvent, Ref } from "react";
import { useRef } from "react";
import { AskFrame, AskSend } from "../../components/ask-frame";
import { Icon } from "../../components/icon";
import { rowAfter } from "../../components/use-roving-list";
import { Button } from "../../components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuRadioGroup,
  DropdownMenuRadioItem,
  DropdownMenuTrigger,
} from "../../components/ui/dropdown-menu";
import { PromptField } from "../../components/ui/prompt-field";
import { appendMarkupPrompt } from "../../lib/image-markup";
import { type CanvasSelection, REFERENCE_PICTURES } from "../../../contract/generated";
import { FileChips, type MessageFiles, PickedChip } from "../session";
import type { Maker, MakerChoice } from "./makers";
import {
  AUDIO_VOICES,
  type AudioVoice,
  DEFAULT_AUDIO_VOICE,
  DEFAULT_VIDEO_DURATION,
  DEFAULT_VIDEO_RATIO,
  type MakeKind,
  type Shape,
  SHAPE_WORDS,
  SHAPES,
  ratioFrame,
  sentenceKind,
  takesShape,
  VIDEO_DURATIONS,
  VIDEO_RATIOS,
  type VideoDuration,
  type VideoRatio,
} from "./kinds";
import { comingName, MAKE_WORDS } from "./make-words";

export const REFERENCES_REFUSED = `Up to ${REFERENCE_PICTURES.most} pictures, ${REFERENCE_PICTURES.mostBytes / 1024 / 1024} MB each.`;

export function referencesOf(
  files: readonly File[],
  setFiles: (files: File[]) => void,
  refusal: string | null,
  setRefusal: (why: string | null) => void,
): MessageFiles {
  const add = (more: File[]) => {
    const pictures = more.filter(
      (file) =>
        (REFERENCE_PICTURES.types as readonly string[]).includes(file.type) &&
        file.size <= REFERENCE_PICTURES.mostBytes,
    );
    const next = [...files, ...pictures].slice(0, REFERENCE_PICTURES.most);
    setRefusal(next.length < files.length + more.length ? REFERENCES_REFUSED : null);
    setFiles(next);
  };
  return {
    files: [...files],
    refusal,
    add,
    replace: (at, file) => {
      if (at < 0 || at >= files.length) return;
      const valid =
        (REFERENCE_PICTURES.types as readonly string[]).includes(file.type) &&
        file.size <= REFERENCE_PICTURES.mostBytes;
      if (!valid) {
        setRefusal(REFERENCES_REFUSED);
        return;
      }
      setFiles(files.map((each, index) => (index === at ? file : each)));
      setRefusal(null);
    },
    remove: (at) => {
      setFiles(files.filter((_, i) => i !== at));
      setRefusal(null);
    },
    clear: () => {
      setFiles([]);
      setRefusal(null);
    },
    keep: setRefusal,
    onPaste: () => undefined,
  };
}

export function MakeBox({
  kinds,
  kind,
  onKind,
  ratio,
  onRatio,
  videoRatio = DEFAULT_VIDEO_RATIO,
  onVideoRatio,
  videoDuration = DEFAULT_VIDEO_DURATION,
  onVideoDuration,
  audioVoice = DEFAULT_AUDIO_VOICE,
  onAudioVoice,
  makers = [],
  maker = "auto",
  onMaker,
  words,
  onWords,
  references,
  onSubmit,
  disabled,
  changing,
  fieldRef,
  picked = null,
  onUnpick,
  holds = null,
  needsSetup,
  hint = null,
}: {
  kinds: readonly MakeKind[];
  kind: MakeKind;
  onKind: (kind: MakeKind) => void;
  ratio: Shape;
  onRatio: (ratio: Shape) => void;
  videoRatio?: VideoRatio;
  onVideoRatio?: (ratio: VideoRatio) => void;
  videoDuration?: VideoDuration;
  onVideoDuration?: (duration: VideoDuration) => void;
  audioVoice?: AudioVoice;
  onAudioVoice?: (voice: AudioVoice) => void;
  /** Who can make a picture; fewer than two leave nothing to choose. */
  makers?: readonly MakerChoice[];
  maker?: Maker;
  onMaker?: (maker: Maker) => void;
  words: string;
  onWords: (words: string) => void;
  references: MessageFiles;
  onSubmit: () => void;
  disabled: boolean;
  changing: boolean;
  fieldRef?: Ref<HTMLTextAreaElement>;
  picked?: CanvasSelection | null;
  onUnpick?: () => void;
  holds?: string | null;
  needsSetup?: ReadonlySet<string>;
  /** What the thing under the hand would ask for, shown in the empty box. */
  hint?: string | null;
}) {
  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (!disabled && words.trim()) onSubmit();
  };
  const down = (event: KeyboardEvent<HTMLTextAreaElement>) => {
    if (
      event.key === "Escape" &&
      !event.nativeEvent.isComposing &&
      sentenceKind(kind) &&
      !event.currentTarget.value.trim()
    ) {
      const any = kinds.find((one) => one.id === "any");
      if (any) {
        event.preventDefault();
        event.stopPropagation();
        onKind(any);
      }
      return;
    }
    if (event.nativeEvent.isComposing) return;
    if (event.key === "ArrowUp" && !event.currentTarget.value) {
      // The box is at the foot, so what stands over it is up.
      const stop = document.querySelector<HTMLElement>(
        "main [data-walk] [data-roving][tabindex='0']",
      );
      if (!stop) return;
      event.preventDefault();
      stop.focus();
      return;
    }
    if (event.key !== "ArrowDown") return;
    if (event.currentTarget.value.includes("\n")) return;
    const row = rowAfter(event.currentTarget);
    if (!row) return;
    event.preventDefault();
    row.focus();
  };
  // Anything still offers a picture's shape and references once the words ask for one.
  const picture = !changing && takesShape(kind, words, references.files.length);
  const addPictures = (event: ClipboardEvent | DragEvent, given: DataTransfer) => {
    if (changing || disabled || !given.files.length) return;
    event.preventDefault();
    references.add(Array.from(given.files));
  };
  const toField = () => {
    if (fieldRef && typeof fieldRef === "object") fieldRef.current?.focus();
  };
  const video = kind.id === "video" && !changing;
  const audio = kind.id === "audio" && !changing;
  return (
    <div
      className="flex flex-col"
      onPaste={(event) => addPictures(event, event.clipboardData)}
      onDragOver={(event) => {
        if (!changing && !disabled) event.preventDefault();
      }}
      onDrop={(event) => addPictures(event, event.dataTransfer)}
    >
      {changing && picked && (
        <PickedChip picked={picked} {...(onUnpick !== undefined ? { onRemove: onUnpick } : {})} />
      )}
      <AskFrame onSubmit={submit}>
        {!changing && (
          <KindKey
            kinds={kinds}
            kind={kind}
            onKind={onKind}
            disabled={disabled}
            needsSetup={needsSetup}
            onPicked={toField}
          />
        )}
        {changing && holds && (
          <span
            data-box-holds=""
            className="flex max-w-[200px] flex-none items-center self-center truncate rounded-[10px] px-3 text-body font-medium text-ink"
          >
            {holds}
          </span>
        )}
        {picture && (
          <RatioKey ratio={ratio} onRatio={onRatio} disabled={disabled} onPicked={toField} />
        )}
        {picture && makers.length > 1 && onMaker && (
          <MakerKey
            makers={makers}
            maker={maker}
            onMaker={onMaker}
            disabled={disabled}
            onPicked={toField}
          />
        )}
        {picture && <ReferencesKey references={references} disabled={disabled} />}
        {video && onVideoRatio && (
          <OptionKey
            label={MAKE_WORDS.videoRatioLabel}
            value={videoRatio}
            options={VIDEO_RATIOS}
            onPick={onVideoRatio}
            disabled={disabled}
            minWidth="calc(4ch + 30px)"
            dataKey="video-ratio"
            tabular
          />
        )}
        {video && onVideoDuration && (
          <OptionKey
            label={MAKE_WORDS.videoDurationLabel}
            value={videoDuration}
            options={VIDEO_DURATIONS}
            onPick={onVideoDuration}
            disabled={disabled}
            minWidth="calc(3ch + 30px)"
            dataKey="video-duration"
            tabular
          />
        )}
        {audio && onAudioVoice && (
          <OptionKey
            label={MAKE_WORDS.audioVoiceLabel}
            value={audioVoice}
            options={AUDIO_VOICES}
            onPick={onAudioVoice}
            disabled={disabled}
            minWidth="calc(8ch + 30px)"
            dataKey="audio-voice"
          />
        )}
        <PromptField
          ref={fieldRef}
          aria-label={changing ? MAKE_WORDS.placeholderChange : MAKE_WORDS.placeholder}
          data-make-box=""
          data-search-field=""
          placeholder={
            disabled
              ? MAKE_WORDS.placeholderOffline
              : changing
                ? MAKE_WORDS.placeholderChange
                : sentenceKind(kind)
                  ? // A kind with a sentence shows its start, as an area's box shows a starter's.
                    `${kind.startsWith.trimEnd()} …`
                  : (hint ?? MAKE_WORDS.placeholder)
          }
          disabled={disabled}
          dir="auto"
          value={words}
          onChange={(event) => onWords(event.target.value)}
          onKeyDown={down}
          className="flex-1 self-center py-2 text-base leading-6"
        />
        <AskSend
          ready={!disabled && words.trim().length > 0}
          label={changing ? "Change" : "Start"}
        />
      </AskFrame>
      {picture && (references.files.length > 0 || references.refusal) && (
        <FileChips
          files={references}
          onAppendText={(prompt) => onWords(appendMarkupPrompt(words, prompt))}
        />
      )}
    </div>
  );
}

function KindKey({
  kinds,
  kind,
  onKind,
  disabled,
  needsSetup,
  onPicked,
}: {
  kinds: readonly MakeKind[];
  kind: MakeKind;
  onKind: (kind: MakeKind) => void;
  disabled: boolean;
  needsSetup?: ReadonlySet<string> | undefined;
  onPicked: () => void;
}) {
  const back = useBackToField(onPicked);
  const ready = kinds.filter((one) => !one.coming);
  const coming = kinds.filter((one) => one.coming);
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <Button
          type="button"
          variant="ghost"
          size="sm"
          disabled={disabled}
          aria-label={`${MAKE_WORDS.kindLabel}: ${kind.word}`}
          data-kind-key=""
          className="mb-[5px] self-end"
        >
          {kind.word}
          <Icon name="down" size="xs" className="size-2.5 text-ink-3" />
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent
        align="start"
        aria-label={MAKE_WORDS.kindLabel}
        onCloseAutoFocus={back.closed}
      >
        <DropdownMenuRadioGroup
          value={kind.id}
          onValueChange={(id) => {
            const picked = ready.find((one) => one.id === id);
            if (!picked) return;
            back.picked();
            onKind(picked);
          }}
        >
          {ready.map((one) => {
            const setup = needsSetup?.has(one.id) ?? false;
            return (
              <DropdownMenuRadioItem
                key={one.id}
                value={one.id}
                mark={one.mark}
                aria-label={one.word}
                data-needs-setup={setup ? "" : undefined}
              >
                <span className="flex flex-1 items-center justify-between gap-2">
                  <span>{one.word}</span>
                  {setup && (
                    <span
                      aria-hidden="true"
                      className="rounded-[6px] bg-paper px-1.5 py-0.5 text-[11px] font-medium text-ink-3 shadow-[inset_0_0_0_1px_var(--color-hair-2)]"
                    >
                      Set up
                    </span>
                  )}
                </span>
              </DropdownMenuRadioItem>
            );
          })}
        </DropdownMenuRadioGroup>
        {coming.length > 0 && <div aria-hidden="true" className="mx-2.5 my-1 h-px bg-hair-2" />}
        {coming.map((one) => (
          <DropdownMenuItem
            key={one.id}
            aria-disabled="true"
            aria-label={comingName(one.word)}
            data-coming=""
            mark={one.mark}
            onSelect={(event) => event.preventDefault()}
            className="text-ink-3 data-[highlighted]:bg-transparent"
          >
            <span className="flex-1">{one.word}</span>
            <span className="text-faint text-ink-3">{MAKE_WORDS.coming}</span>
          </DropdownMenuItem>
        ))}
      </DropdownMenuContent>
    </DropdownMenu>
  );
}

function RatioKey({
  ratio,
  onRatio,
  disabled,
  onPicked,
}: {
  ratio: Shape;
  onRatio: (ratio: Shape) => void;
  disabled: boolean;
  onPicked: () => void;
}) {
  const back = useBackToField(onPicked);
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <Button
          type="button"
          variant="ghost"
          size="sm"
          disabled={disabled}
          aria-label={`${MAKE_WORDS.ratioLabel}: ${ratio === "auto" ? SHAPE_WORDS.auto : ratio}`}
          data-ratio-key=""
          style={{ minWidth: "calc(5ch + 30px)" }}
          className="mb-[5px] self-end"
        >
          <span className="flex-1 text-left">{ratio === "auto" ? MAKE_WORDS.shapeKey : ratio}</span>
          <Icon name="down" size="xs" className="size-2.5 text-ink-3" />
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent
        align="start"
        aria-label={MAKE_WORDS.ratioLabel}
        onCloseAutoFocus={back.closed}
      >
        <DropdownMenuRadioGroup
          value={ratio}
          onValueChange={(picked) => {
            const one = SHAPES.find((shape) => shape === picked);
            if (!one) return;
            back.picked();
            onRatio(one);
          }}
        >
          {SHAPES.map((one) => (
            <DropdownMenuRadioItem
              key={one}
              value={one}
              aria-label={one === "auto" ? SHAPE_WORDS.auto : `${SHAPE_WORDS[one]}, ${one}`}
            >
              <span className="flex flex-1 items-center gap-2.5">
                {one === "auto" ? <span className="size-4 flex-none" /> : <ShapeMark ratio={one} />}
                <span className="flex-1">{SHAPE_WORDS[one]}</span>
                {one !== "auto" && (
                  <span className="text-faint text-ink-3 tabular-nums">{one}</span>
                )}
              </span>
            </DropdownMenuRadioItem>
          ))}
        </DropdownMenuRadioGroup>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}

function MakerKey({
  makers,
  maker,
  onMaker,
  disabled,
  onPicked,
}: {
  makers: readonly MakerChoice[];
  maker: Maker;
  onMaker: (maker: Maker) => void;
  disabled: boolean;
  onPicked: () => void;
}) {
  const back = useBackToField(onPicked);
  const now = makers.find((one) => one.id === maker) ?? makers[0];
  if (!now) return null;
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <Button
          type="button"
          variant="ghost"
          size="sm"
          disabled={disabled}
          aria-label={`${MAKE_WORDS.makerLabel}: ${now.word}`}
          data-maker-key=""
          className="mb-[5px] self-end"
        >
          <span className="max-w-[140px] flex-1 truncate text-left">{now.word}</span>
          <Icon name="down" size="xs" className="size-2.5 text-ink-3" />
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent
        align="start"
        aria-label={MAKE_WORDS.makerLabel}
        onCloseAutoFocus={back.closed}
      >
        <DropdownMenuRadioGroup
          value={now.id}
          onValueChange={(picked) => {
            const one = makers.find((each) => each.id === picked);
            if (!one) return;
            back.picked();
            onMaker(one.id);
          }}
        >
          {makers.map((one) => (
            <DropdownMenuRadioItem
              key={one.id}
              value={one.id}
              aria-label={`${one.word}. ${one.note}.`}
              className="h-auto py-1.5"
            >
              <span className="flex flex-1 flex-col">
                <span>{one.word}</span>
                <span className="text-faint text-ink-3">{one.note}</span>
              </span>
            </DropdownMenuRadioItem>
          ))}
        </DropdownMenuRadioGroup>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}

/** After a choice the caret is back in the words, so typing and Return go on; a menu closed
 * without one gives focus back to its key, as menus do. */
function useBackToField(toField: () => void) {
  const chose = useRef(false);
  return {
    picked: () => {
      chose.current = true;
    },
    closed: (event: Event) => {
      if (!chose.current) return;
      chose.current = false;
      event.preventDefault();
      toField();
    },
  };
}

/** The shape itself, drawn. */
function ShapeMark({ ratio }: { ratio: Shape }) {
  const [w, h] = ratioFrame(ratio);
  const long = Math.max(w, h);
  return (
    <span aria-hidden="true" className="grid size-4 flex-none place-items-center">
      <i
        className="box-border block border-[1.5px] border-ink-3"
        style={{ width: `${(16 * w) / long}px`, height: `${(16 * h) / long}px` }}
      />
    </span>
  );
}

function OptionKey<T extends string>({
  label,
  value,
  options,
  onPick,
  disabled,
  minWidth,
  dataKey,
  tabular = false,
}: {
  label: string;
  value: T;
  options: readonly T[];
  onPick: (value: T) => void;
  disabled: boolean;
  minWidth: string;
  dataKey: string;
  tabular?: boolean;
}) {
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <Button
          type="button"
          variant="ghost"
          size="sm"
          disabled={disabled}
          aria-label={`${label}: ${value}`}
          data-option-key={dataKey}
          style={{ minWidth }}
          className="mb-[5px] self-end"
        >
          <span className={tabular ? "flex-1 text-left" : "flex-1 text-left"}>{value}</span>
          <Icon name="down" size="xs" className="size-2.5 text-ink-3" />
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="start" aria-label={label}>
        <DropdownMenuRadioGroup
          value={value}
          onValueChange={(picked) => {
            const one = options.find((item) => item === picked);
            if (one) onPick(one);
          }}
        >
          {options.map((one) => (
            <DropdownMenuRadioItem key={one} value={one}>
              {one}
            </DropdownMenuRadioItem>
          ))}
        </DropdownMenuRadioGroup>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}

function ReferencesKey({ references, disabled }: { references: MessageFiles; disabled: boolean }) {
  const pick = useRef<HTMLInputElement>(null);
  return (
    <>
      <input
        ref={pick}
        type="file"
        multiple
        hidden
        tabIndex={-1}
        accept={REFERENCE_PICTURES.types.join(",")}
        aria-label={MAKE_WORDS.addReferences}
        onChange={(event) => {
          references.add(Array.from(event.target.files ?? []));
          event.target.value = "";
        }}
      />
      <Button
        type="button"
        variant="faint"
        size="icon"
        aria-label={MAKE_WORDS.addReferences}
        title={MAKE_WORDS.addReferences}
        disabled={disabled}
        onClick={() => pick.current?.click()}
        className="mb-[5px] self-end"
      >
        <Icon name="clip" size="s" />
      </Button>
    </>
  );
}
