// Settings' Invite: the user's own invite link as a QR code to scan in person and a link to copy,
// how many of its places are left, and who has joined through it, each with whether their free
// week has started. Nothing broken where no gateway answers it.
import { screen, within } from "@testing-library/react";
import { afterAll, beforeAll, describe, expect, it } from "vitest";
import type { InviteView } from "../../src/contract/generated";
import { FakeAccount } from "./fake-bridge";
import { FakeEngine } from "./fake-engine";
import { openMainWindow, settingsTo, signIn } from "./open-main-window";

const ZONE = process.env.TZ;
beforeAll(() => {
  process.env.TZ = "America/New_York";
});
afterAll(() => {
  if (ZONE === undefined) delete process.env.TZ;
  else process.env.TZ = ZONE;
});

const LINK = "https://atlas.esoteria.ai/invite/k3Xq9vTa";

const FRESH: InviteView = {
  link: LINK,
  phone_page: `${LINK}/show`,
  places: 10,
  places_left: 10,
  guests: [],
};

async function inviteOf(invite: InviteView | null, platform?: string) {
  signIn.verdict = "signed-in";
  const account = new FakeAccount(null);
  account.invite = invite;
  const copied: string[] = [];
  const opened = await openMainWindow({
    engine: new FakeEngine(),
    bridge: {
      account: account.bridge,
      clipboard: {
        readText: async () => copied.at(-1) ?? "",
        writeText: async (text) => {
          copied.push(text);
          return true;
        },
      },
    },
    platform,
  });
  const section = await settingsTo(opened.user, "Invite");
  return { ...opened, section, copied, account };
}

describe("Settings' Invite", () => {
  it("shows the invite link as a QR code to scan and as a link, with every place left", async () => {
    const { section } = await inviteOf(FRESH);

    expect(
      await within(section).findByRole("img", { name: "QR code of your invite link" }),
    ).toBeInTheDocument();
    expect(section).toHaveTextContent(LINK);
    expect(section).toHaveTextContent("10 places left");
    expect(section).toHaveTextContent("Nobody has joined yet.");
  });

  it("Copy link puts the link on the clipboard and says so", async () => {
    const { section, user, copied } = await inviteOf(FRESH);

    await user.click(await within(section).findByRole("button", { name: "Copy link" }));

    expect(copied).toEqual([LINK]);
    expect(await screen.findByText("Invite link copied.")).toBeInTheDocument();
  });

  it("Put it on my phone shows a second code, to open the invite on the user's phone", async () => {
    const { section, user } = await inviteOf(FRESH);
    const phone = { name: "QR code to open your invite on your phone" };
    expect(within(section).queryByRole("img", phone)).toBeNull();

    await user.click(await within(section).findByRole("button", { name: "Put it on my phone" }));

    expect(within(section).getByRole("img", phone)).toBeInTheDocument();
    expect(section).toHaveTextContent(
      "Scan this with your phone's camera, then Add to Home Screen.",
    );
  });

  it("Email it to me asks the server to email the phone page and says so", async () => {
    const { section, user, account } = await inviteOf(FRESH);

    await user.click(await within(section).findByRole("button", { name: "Put it on my phone" }));
    await user.click(within(section).getByRole("button", { name: "Email it to me" }));

    expect(account.invitesEmailed).toBe(1);
    expect(
      await screen.findByText("Atlas emails it to you within a minute. Open it on your phone."),
    ).toBeInTheDocument();
    expect(screen.queryByText(/^Sent/)).toBeNull();
  });

  it("when the email can't be asked for, says why", async () => {
    const { section, user, account } = await inviteOf(FRESH);
    account.refusal = "Your account has no email address to send it to.";

    await user.click(await within(section).findByRole("button", { name: "Put it on my phone" }));
    await user.click(within(section).getByRole("button", { name: "Email it to me" }));

    expect(
      await screen.findByText("Your account has no email address to send it to."),
    ).toBeInTheDocument();
    expect(account.invitesEmailed).toBe(0);
  });

  it("lists who joined, the first first, and whether each one's free week has started", async () => {
    const { section } = await inviteOf({
      ...FRESH,
      places_left: 8,
      guests: [
        {
          name: "Dana Reyes",
          email: "dana@acme.com",
          joined_at: Date.UTC(2026, 10, 20, 15) / 1000,
          started_at: Date.UTC(2026, 10, 21, 15) / 1000,
        },
        {
          name: null,
          email: "lee@acme.com",
          joined_at: Date.UTC(2026, 10, 24, 15) / 1000,
          started_at: null,
        },
      ],
    });

    const joined = await within(section).findByRole("list", { name: "Who joined" });
    const [dana, lee] = within(joined).getAllByRole("listitem");
    expect(dana).toHaveTextContent("Dana Reyes");
    expect(dana).toHaveTextContent("dana@acme.com");
    expect(dana).toHaveTextContent("Free week started 21 November 2026");
    expect(lee).toHaveTextContent("lee@acme.com");
    expect(lee).toHaveTextContent("Joined 24 November 2026");
    expect(lee).toHaveTextContent("Week not started");
    expect(section).toHaveTextContent("8 places left");
  });

  it("with every place taken says so in place of the code, as the phone page does", async () => {
    const { section } = await inviteOf({
      ...FRESH,
      places: 1,
      places_left: 0,
      guests: [
        { name: "Lee Park", email: "lee@acme.com", joined_at: 1_764_000_000, started_at: null },
      ],
    });

    expect(
      await within(section).findByText(
        "Every place on your invite is taken: everyone it had room for has joined.",
      ),
    ).toBeInTheDocument();
    expect(within(section).queryByRole("img")).toBeNull();
    expect(within(section).queryByRole("button", { name: "Copy link" })).toBeNull();
    expect(within(section).queryByRole("button", { name: "Put it on my phone" })).toBeNull();
    expect(within(section).getByRole("list", { name: "Who joined" })).toHaveTextContent("Lee Park");
  });

  it("when the invite can't be read, says so with Try again, never that invites aren't open", async () => {
    signIn.verdict = "signed-in";
    const account = new FakeAccount(null);
    account.invite = FRESH;
    account.inviteFails = true;
    const { user } = await openMainWindow({
      engine: new FakeEngine(),
      bridge: { account: account.bridge },
    });
    const section = await settingsTo(user, "Invite");

    expect(
      await within(section).findByText(
        "Atlas couldn't read your invite link. Nothing was changed.",
      ),
    ).toBeInTheDocument();
    expect(section).not.toHaveTextContent("Invites aren't open on this server.");
    account.inviteFails = false;
    await user.click(within(section).getByRole("button", { name: "Try again" }));

    expect(
      await within(section).findByRole("img", { name: "QR code of your invite link" }),
    ).toBeInTheDocument();
  });

  it("where no server answers the invite, says so and draws no code", async () => {
    const { section } = await inviteOf(null);

    expect(
      await within(section).findByText("Invites aren't open on this server."),
    ).toBeInTheDocument();
    expect(within(section).queryByRole("img")).toBeNull();
    expect(within(section).queryByRole("button", { name: "Copy link" })).toBeNull();
    expect(within(section).queryByRole("button", { name: "Put it on my phone" })).toBeNull();
  });

  it("is on the website too", async () => {
    const { section } = await inviteOf(FRESH, "web");

    expect(section).toHaveTextContent(LINK);
  });
});
