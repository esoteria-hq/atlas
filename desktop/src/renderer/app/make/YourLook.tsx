// Your look: a header trigger that opens the brand kit popover, or teaches Atlas your look.
import { DismissableLayer } from "@radix-ui/react-dismissable-layer";
import { useRef, useState } from "react";
import { useSources } from "../../api/sources";
import { Button } from "../../components/ui/button";
import { usePicture } from "../files/PictureViewer";
import { viewedPicture } from "../files/viewed-pictures";
import { learnedFrom, MAKE_WORDS } from "./make-words";

export interface BrandKit {
  palette: readonly string[];
  type: readonly string[];
  logos: readonly { file_id: string; on: "light" | "dark" }[];
  learned_from: string;
  updated_at: number;
}

const HEX = /^#[0-9a-f]{3,8}$/i;

export function YourLook({
  kit,
  onTeach,
  disabled,
}: {
  kit: BrandKit | null;
  onTeach: () => void;
  disabled: boolean;
}) {
  const [open, setOpen] = useState(false);
  const triggerRef = useRef<HTMLButtonElement>(null);

  const teach = () => {
    setOpen(false);
    onTeach();
  };

  return (
    <div className="relative" data-your-look="">
      <Button
        ref={triggerRef}
        type="button"
        variant="quiet"
        size="sm"
        aria-expanded={open}
        aria-haspopup="dialog"
        onClick={() => setOpen((was) => !was)}
      >
        {kit && kit.palette.length > 0 && <Palette colours={kit.palette.slice(0, 3)} compact />}
        {MAKE_WORDS.yourLook}
      </Button>
      {open && (
        <DismissableLayer
          asChild
          onEscapeKeyDown={(event) => {
            event.preventDefault();
            setOpen(false);
          }}
          onPointerDownOutside={(event) => {
            const target = event.target;
            if (target instanceof Node && triggerRef.current?.contains(target)) return;
            setOpen(false);
          }}
        >
          <section
            aria-label={MAKE_WORDS.yourLook}
            data-your-look-open=""
            className="absolute top-[calc(100%+8px)] right-0 z-20 flex w-[280px] flex-col gap-3 rounded-paper bg-paper-2 p-4 shadow-(--shadow-pop)"
          >
            {kit ? (
              <Kit kit={kit} onTeach={teach} disabled={disabled} />
            ) : (
              <div className="flex flex-col gap-3">
                <p className="m-0 text-body font-medium text-ink">{MAKE_WORDS.teachRow}</p>
                <Button
                  variant="quiet"
                  size="sm"
                  disabled={disabled}
                  onClick={teach}
                  className="self-start"
                >
                  {MAKE_WORDS.teach}
                </Button>
              </div>
            )}
          </section>
        </DismissableLayer>
      )}
    </div>
  );
}

function Palette({
  colours,
  hex = false,
  compact = false,
}: {
  colours: readonly string[];
  hex?: boolean;
  compact?: boolean;
}) {
  return (
    <span
      className={compact ? "inline-flex items-center gap-1" : "flex flex-wrap items-center gap-1.5"}
    >
      {colours
        .filter((colour) => HEX.test(colour))
        .map((colour) => (
          <span key={colour} className="flex items-center gap-1.5">
            <span
              aria-hidden="true"
              data-swatch=""
              style={{ backgroundColor: colour }}
              className={
                compact
                  ? "block size-2.5 rounded-[4px] shadow-(--shadow-line)"
                  : "block size-3 rounded-[4px] shadow-(--shadow-line)"
              }
            />
            {hex && <span className="text-meta text-ink-2 tabular-nums">{colour}</span>}
          </span>
        ))}
    </span>
  );
}

function Logo({ fileId, size, dark = false }: { fileId: string; size: number; dark?: boolean }) {
  const sources = useSources();
  const { attach, bytes } = usePicture(viewedPicture(sources, { id: fileId, name: "logo.png" }));
  return (
    <span
      style={{ height: size }}
      className={dark ? "flex items-center rounded-[4px] bg-ink px-2" : "flex items-center"}
    >
      {bytes && <img ref={attach} alt="Logo" style={{ height: size }} className="w-auto" />}
    </span>
  );
}

function Kit({
  kit,
  onTeach,
  disabled,
}: {
  kit: BrandKit;
  onTeach: () => void;
  disabled: boolean;
}) {
  const light = kit.logos.find((logo) => logo.on === "light") ?? kit.logos[0];
  const dark = kit.logos.find((logo) => logo.on === "dark");
  return (
    <div className="flex flex-col gap-3">
      <Palette colours={kit.palette.slice(0, 6)} hex />
      {kit.type.length > 0 && <p className="m-0 text-body text-ink">{kit.type.join(", ")}</p>}
      {(light || dark) && (
        <span className="flex items-center gap-4">
          {light && <Logo fileId={light.file_id} size={28} />}
          {dark && <Logo fileId={dark.file_id} size={28} dark />}
        </span>
      )}
      <p className="m-0 text-meta text-ink-3">{learnedFrom(kit.learned_from)}</p>
      <Button
        variant="quiet"
        size="sm"
        disabled={disabled}
        onClick={onTeach}
        className="self-start"
      >
        {MAKE_WORDS.teachAgain}
      </Button>
    </div>
  );
}
