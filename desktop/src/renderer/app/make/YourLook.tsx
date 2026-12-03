// Your look (FIX-SPEC-R6 S15; REDESIGN-R6 5.6): one flat row at Make's foot. Until the engine
// serves the brand kit as a read (`brand.get`, an engine ask: V35), the desktop cannot tell whether
// one was learned, so the row claims nothing: `Teach Atlas your look`, whose Teach puts the start of
// the ask in the box for the user to finish. With the read, the row shows the kit (palette as
// squares, never dots: dots are the books' and the light's), and opens it in place.
import { useState } from "react";
import { useSources } from "../../api/sources";
import { Section } from "../../components/page";
import { Button } from "../../components/ui/button";
import { usePicture } from "../files/PictureViewer";
import { viewedPicture } from "../files/viewed-pictures";
import { learnedFrom, MAKE_WORDS } from "./make-words";

/** The brand kit as `brand.get` will serve it (engine ask 6). Built against this typed shape;
 * nothing in the product feeds it yet. */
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
  /** The kit when the engine serves one; null with no read, or none learned. */
  kit: BrandKit | null;
  /** Puts `Learn our brand from ` in the box, kind Anything, focus there; nothing is sent. */
  onTeach: () => void;
  /** Atlas can't be reached: Teach waits. */
  disabled: boolean;
}) {
  const [open, setOpen] = useState(false);
  return (
    <Section label={MAKE_WORDS.yourLook} className="mt-0">
      {kit ? (
        open ? (
          <Kit kit={kit} onTeach={onTeach} disabled={disabled} />
        ) : (
          <button
            type="button"
            data-raw="row"
            data-your-look=""
            aria-expanded={false}
            onClick={() => setOpen(true)}
            className="flex h-[54px] w-full flex-col justify-center gap-0.5 rounded-[10px] px-3 text-left hover:bg-paper-3"
          >
            <span className="flex items-center gap-3">
              <Palette colours={kit.palette.slice(0, 6)} />
              {kit.type[0] && <span className="text-row text-ink">{kit.type[0]}</span>}
              {kit.logos[0] && <Logo fileId={kit.logos[0].file_id} size={20} />}
            </span>
            <span className="text-meta text-ink-3">{learnedFrom(kit.learned_from)}</span>
          </button>
        )
      ) : (
        <div data-your-look="" className="flex h-11 items-center justify-between gap-3 px-3">
          <span className="text-row text-ink">{MAKE_WORDS.teachRow}</span>
          <Button variant="ghost" size="sm" disabled={disabled} onClick={onTeach}>
            {MAKE_WORDS.teach}
          </Button>
        </div>
      )}
    </Section>
  );
}

function Palette({ colours, hex = false }: { colours: readonly string[]; hex?: boolean }) {
  return (
    <span className="flex flex-wrap items-center gap-1.5">
      {colours
        .filter((colour) => HEX.test(colour))
        .map((colour) => (
          <span key={colour} className="flex items-center gap-1.5">
            <span
              aria-hidden="true"
              data-swatch=""
              style={{ backgroundColor: colour }}
              className="block size-3 rounded-[4px] shadow-(--shadow-line)"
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

/** The kit opened in place: the palette with its values, the type, the logo on light and on dark,
 * and one key to teach it again. */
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
    <div className="flex flex-col gap-4 px-3" data-your-look-open="">
      <Palette colours={kit.palette} hex />
      {kit.type.length > 0 && <p className="m-0 text-row text-ink">{kit.type.join(", ")}</p>}
      {(light || dark) && (
        <span className="flex items-center gap-4">
          {light && <Logo fileId={light.file_id} size={32} />}
          {dark && <Logo fileId={dark.file_id} size={32} dark />}
        </span>
      )}
      <p className="m-0 text-meta text-ink-3">{learnedFrom(kit.learned_from)}</p>
      <Button
        variant="ghost"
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
