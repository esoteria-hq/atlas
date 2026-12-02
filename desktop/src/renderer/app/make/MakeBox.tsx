// Make's box (FIX-SPEC-R6 S11; REDESIGN-R6 5.2): Home's ask frame, one line, holding focus on
// arrival. Inside it at the left the kind key, a ghost key as wide as its widest word, whose menu
// lists what Atlas can make, Video and Audio last and coming (ruling 2); with Picture chosen, the
// ratio key and a paperclip for reference pictures. The Compose keycaps at its right end, once. No
// frame is drawn under it (R184): the making tile is where a new piece appears.
import type { FormEvent, KeyboardEvent, Ref } from "react";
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
import type { CanvasSelection } from "../../../contract/generated";
import { FileChips, type MessageFiles, PickedChip } from "../session";
import { KIND_KEY_CH, type MakeKind, RATIOS, type Ratio, sentenceKind } from "./kinds";
import { comingName, MAKE_WORDS } from "./make-words";

/** What a reference picture may be (the engine's GenerateImage takes these), and how many. */
export const REFERENCE_TYPES = ["image/png", "image/jpeg", "image/webp"] as const;
export const MOST_REFERENCES = 16;
export const MOST_REFERENCE_BYTES = 50 * 1024 * 1024;
export const REFERENCES_REFUSED = "Up to 16 pictures, 50 MB each.";

/** The reference pictures chosen, with what was refused, as the composer's chips show them. */
export function referencesOf(
  files: readonly File[],
  setFiles: (files: File[]) => void,
  refusal: string | null,
  setRefusal: (why: string | null) => void,
): MessageFiles {
  const add = (more: File[]) => {
    const pictures = more.filter(
      (file) =>
        (REFERENCE_TYPES as readonly string[]).includes(file.type) &&
        file.size <= MOST_REFERENCE_BYTES,
    );
    const next = [...files, ...pictures].slice(0, MOST_REFERENCES);
    setRefusal(next.length < files.length + more.length ? REFERENCES_REFUSED : null);
    setFiles(next);
  };
  return {
    files: [...files],
    refusal,
    add,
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
}: {
  kinds: readonly MakeKind[];
  kind: MakeKind;
  onKind: (kind: MakeKind) => void;
  ratio: Ratio;
  onRatio: (ratio: Ratio) => void;
  words: string;
  onWords: (words: string) => void;
  references: MessageFiles;
  onSubmit: () => void;
  /** Atlas can't be reached, or its model is off: nothing can be made. */
  disabled: boolean;
  /** A piece is open: the words change it, the keys and keycaps step aside (S13). */
  changing: boolean;
  fieldRef?: Ref<HTMLTextAreaElement>;
  /** The part of the open Canvas the next words are about, pinned to the box (S34). */
  picked?: CanvasSelection | null;
  onUnpick?: () => void;
  /** A site view is open (FIX-SPEC-CODING-1 C1-R6): the key shows the project's name, which the
   * words go to. */
  holds?: string | null;
}) {
  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (!disabled && words.trim()) onSubmit();
  };
  // ArrowDown from a one-line box walks into the gallery (S12), as a search field's does.
  const down = (event: KeyboardEvent<HTMLTextAreaElement>) => {
    // C1-R3: with a sentence's kind chosen and no words, Escape returns the key to `Anything`.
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
    if (event.key !== "ArrowDown" || event.nativeEvent.isComposing) return;
    if (event.currentTarget.value.includes("\n")) return;
    const row = rowAfter(event.currentTarget);
    if (!row) return;
    event.preventDefault();
    row.focus();
  };
  const picture = kind.id === "picture" && !changing;
  return (
    <div className="flex flex-col">
      {changing && picked && <PickedChip picked={picked} onRemove={onUnpick} />}
      <AskFrame onSubmit={submit}>
        {!changing && <KindKey kinds={kinds} kind={kind} onKind={onKind} disabled={disabled} />}
        {changing && holds && (
          <span
            data-box-holds=""
            className="flex max-w-[200px] flex-none items-center self-center truncate rounded-[10px] px-3 text-body font-medium text-ink"
          >
            {holds}
          </span>
        )}
        {picture && <RatioKey ratio={ratio} onRatio={onRatio} disabled={disabled} />}
        {picture && <ReferencesKey references={references} disabled={disabled} />}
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
                  ? // C1-R3: a kind with a sentence shows its start, as an area's box shows a
                    // starter's: `Build me a little tool where …`.
                    `${kind.startsWith.trimEnd()} …`
                  : MAKE_WORDS.placeholder
          }
          disabled={disabled}
          dir="auto"
          value={words}
          onChange={(event) => onWords(event.target.value)}
          onKeyDown={down}
          className="flex-1 self-center py-2 text-base leading-6"
        />
        {/* While a piece is open its own line is the page's one invitation (S13). */}
        {!changing && <AskSend ready={!disabled && words.trim().length > 0} label="Start" />}
        {changing && words.trim() && <AskSend ready label="Change" />}
      </AskFrame>
      {picture && <FileChips files={references} />}
    </div>
  );
}

/** The kind key: the kind's word and a 10 px chevron, never changing width; ArrowDown opens its
 * menu. Video and Audio sit last under a hairline, grey, `Coming`: the arrows land on them and
 * nothing else does (no pick, no tint, the menu stays open). */
function KindKey({
  kinds,
  kind,
  onKind,
  disabled,
}: {
  kinds: readonly MakeKind[];
  kind: MakeKind;
  onKind: (kind: MakeKind) => void;
  disabled: boolean;
}) {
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
          style={{ minWidth: `calc(${KIND_KEY_CH}ch + 30px)` }}
          className="mb-[7px] self-end"
        >
          <span className="flex-1 text-left">{kind.word}</span>
          <Icon name="down" size="xs" className="size-2.5 text-ink-3" />
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="start" aria-label={MAKE_WORDS.kindLabel}>
        <DropdownMenuRadioGroup
          value={kind.id}
          onValueChange={(id) => {
            const picked = ready.find((one) => one.id === id);
            if (picked) onKind(picked);
          }}
        >
          {ready.map((one) => (
            <DropdownMenuRadioItem key={one.id} value={one.id} mark={one.mark}>
              {one.word}
            </DropdownMenuRadioItem>
          ))}
        </DropdownMenuRadioGroup>
        {coming.length > 0 && <div aria-hidden="true" className="mx-2.5 my-1 h-px bg-hair-2" />}
        {coming.map((one) => (
          <DropdownMenuItem
            key={one.id}
            aria-disabled="true"
            aria-label={comingName(one.word)}
            data-coming=""
            mark={one.mark}
            // Nothing happens: the menu stays open and the kind stays as it was.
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
}: {
  ratio: Ratio;
  onRatio: (ratio: Ratio) => void;
  disabled: boolean;
}) {
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <Button
          type="button"
          variant="ghost"
          size="sm"
          disabled={disabled}
          aria-label={`${MAKE_WORDS.ratioLabel}: ${ratio}`}
          data-ratio-key=""
          style={{ minWidth: "calc(4ch + 30px)" }}
          className="mb-[7px] self-end"
        >
          <span className="flex-1 text-left tabular-nums">{ratio}</span>
          <Icon name="down" size="xs" className="size-2.5 text-ink-3" />
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="start" aria-label={MAKE_WORDS.ratioLabel}>
        <DropdownMenuRadioGroup
          value={ratio}
          onValueChange={(picked) => {
            const one = RATIOS.find((r) => r === picked);
            if (one) onRatio(one);
          }}
        >
          {RATIOS.map((one) => (
            <DropdownMenuRadioItem key={one} value={one}>
              {one}
            </DropdownMenuRadioItem>
          ))}
        </DropdownMenuRadioGroup>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}

/** The paperclip: the file picker, PNG, JPEG and WebP only. */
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
        accept={REFERENCE_TYPES.join(",")}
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
        className="mb-[7px] self-end"
      >
        <Icon name="clip" size="s" />
      </Button>
    </>
  );
}
