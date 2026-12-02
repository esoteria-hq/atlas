// An opened piece keeps its main key and its printed invitation in view (VERIFY-R6 F2, S13): the
// picture is sized to leave room for them, and the foot is brought into view as the piece opens.
import { waitFor } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { brought } from "../../src/renderer/lib/scroll-into-view";
import { FakeEngine } from "./fake-engine";
import { openMake, publish, tiles } from "./make-world";

afterEach(() => {
  brought.watch = null;
});

it("brings the opened piece's foot, its Download and its say line, into view", async () => {
  const engine = new FakeEngine();
  publish(engine, { name: "Wide demo.png" });
  const { user } = await openMake(engine);
  await waitFor(() => expect(tiles()).toHaveLength(1));
  const moved: HTMLElement[] = [];
  brought.watch = (element) => moved.push(element);
  await user.click(tiles()[0] as HTMLElement);
  await waitFor(() => {
    const foot = moved.find((element) => element.hasAttribute("data-piece-foot"));
    expect(foot?.querySelector("[data-main-key]")).toHaveTextContent("Download");
    expect(foot?.querySelector("[data-card-say]")).not.toBeNull();
  });
});
