import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { Page } from "../../src/renderer/components/page";
import { openMainWindow, railTo } from "./open-main-window";

describe("workspace page width and heading alignment", () => {
  afterEach(() => {
    cleanup();
  });

  it("keeps every workspace page in the wide column shared with Routines", async () => {
    const { user } = await openMainWindow();

    const railPages: readonly [string, string | RegExp][] = [
      ["Routines", "Routines"],
      ["Needs you", "Needs you"],
      ["Work", "Work"],
      ["Sales", "Sales"],
      ["Marketing", "Marketing"],
      ["Finance", "Finance"],
      ["Operations", "Operations"],
      ["Make", "Make"],
      ["Calendar", /Calendar/],
      ["Rolodex", "Rolodex"],
      ["Activity", "Activity"],
      ["Connectors", "Connectors"],
      ["Settings", "Settings"],
    ];

    for (const [label, heading] of railPages) {
      await railTo(user, label);
      await screen.findByRole("heading", { level: 1, name: heading });
      expect(document.querySelector("main [data-page-column]")).toHaveAttribute(
        "data-page-column",
        "wide",
      );
    }

    for (const [query, heading] of [
      ["Documents", "Documents"],
      ["What Atlas knows", "What Atlas knows"],
    ] as const) {
      await user.keyboard("{Meta>}k{/Meta}");
      await user.type(screen.getByRole("combobox", { name: "Search" }), query);
      await user.keyboard("{Enter}");
      await screen.findByRole("heading", { level: 1, name: heading });
      expect(document.querySelector("main [data-page-column]")).toHaveAttribute(
        "data-page-column",
        "wide",
      );
    }
  });

  it("pins the page heading to the top of its header row even beside taller right-side controls", () => {
    render(
      <Page title="Calendar" right={<button type="button">New meeting</button>}>
        <p>Body</p>
      </Page>,
    );
    const heading = screen.getByRole("heading", { level: 1, name: "Calendar" });
    expect(heading.parentElement?.className).toContain("self-start");
  });
});
