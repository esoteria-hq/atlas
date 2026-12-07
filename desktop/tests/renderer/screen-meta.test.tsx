// What a page tells the shell about itself: its crumbs, its title and its own Back.
import { act, render } from "@testing-library/react";
import { useState } from "react";
import { expect, it } from "vitest";
import {
  type ScreenMeta,
  ScreenMetaHost,
  useScreenMeta,
  useShellMeta,
} from "../../src/renderer/app/shell/screen-meta";

it("the shell's Back runs what the page says now, though the crumbs it published are older", () => {
  const closed: string[] = [];
  const bar: { meta: ScreenMeta | null } = { meta: null };
  let open: (piece: string) => void = () => undefined;
  function Page() {
    const [piece, setPiece] = useState("Q4 deck");
    open = setPiece;
    useScreenMeta({ crumbs: [["Make"], ["Piece"]], back: () => closed.push(piece) });
    return null;
  }
  function Bar() {
    bar.meta = useShellMeta();
    return null;
  }
  render(
    <ScreenMetaHost>
      <Page />
      <Bar />
    </ScreenMetaHost>,
  );
  const published = bar.meta;

  act(() => open("Pricing sheet"));
  expect(bar.meta).toBe(published);
  act(() => bar.meta?.back?.());

  expect(closed).toEqual(["Pricing sheet"]);
});
