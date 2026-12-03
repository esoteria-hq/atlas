// The Glance watcher over a fake helper, for a window of an app's site or a mail app: a mail page
// or mail app goes only when it names an account the user connected there and no other address;
// any other page of an app goes unless its address names a workspace or account the user didn't
// connect (decision B).
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { Glance } from "../../src/contract/generated";
import { GlanceTally } from "../../src/main/glances/tally";
import { GlanceWatcher, PAUSE_MS } from "../../src/main/glances/watcher";
import { type ConnectedAccounts, UNREAD } from "../../src/main/glances/app-accounts";
import { ATLAS_PID, FakeHelper, mac, page } from "./glance-watcher-harness";

describe("the Glance watcher", () => {
  let helper: FakeHelper;
  let kept: Glance[];
  let tally: GlanceTally;
  let watcher: GlanceWatcher;
  let ids = 0;
  /** Whether a Compose or Dictate press is under way. */
  let pressing = false;
  /** The user's accounts on each app they connected, as the engine lists them. */
  let connected: ConnectedAccounts = new Map();

  const start = (platform = "darwin") => {
    watcher = new GlanceWatcher({
      helper,
      accessibility: async () => helper.accessible,
      outbox: {
        put: async (glance) => {
          kept.push(glance);
        },
      },
      tally,
      ownPid: ATLAS_PID,
      now: Date.now,
      newId: () => `glance-${ids++}`,
      platform,
      pressing: () => pressing,
      accounts: () => connected,
    });
    return watcher;
  };
  /** Switched on, and the first read of what's in front done. */
  const running = async () => {
    start().switched(true);
    await vi.advanceTimersByTimeAsync(PAUSE_MS);
  };
  const moveAndPause = async (event: Parameters<GlanceWatcher["moved"]>[0]) => {
    watcher.moved(event);
    await vi.advanceTimersByTimeAsync(PAUSE_MS);
  };

  beforeEach(() => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date("2026-11-05T09:00:00Z"));
    helper = new FakeHelper();
    kept = [];
    tally = new GlanceTally(() => undefined);
    ids = 0;
    pressing = false;
    connected = new Map();
  });

  afterEach(() => {
    watcher.switched(false);
    vi.useRealTimers();
  });

  describe("an app's site for an account the user didn't connect", () => {
    const gmail = (address: string, over: Record<string, unknown> = {}) =>
      page({
        title: `Inbox (3) - ${address} - Gmail`,
        url: "https://mail.google.com/mail/u/1/#inbox",
        text: "Findymail: your API use agreement is ready to sign",
        ...over,
      });

    beforeEach(() => {
      connected = new Map([["google", new Set(["dana@northwind.example"])]]);
    });

    describe("a mail page, which goes only when it names a mailbox the user connected", () => {
      it("sends no Glance of a mailbox whose address the user never connected", async () => {
        helper.front = gmail("sasha@example.com");
        await running();

        expect(kept).toEqual([]);
        expect(tally.notConnected).toBe(1);
      });

      it("sends the Glance of the connected account's own mailbox as before", async () => {
        helper.front = gmail("dana@northwind.example");
        await running();

        expect(kept).toMatchObject([
          { title: "Inbox (3) - dana@northwind.example - Gmail", text: expect.any(String) },
        ]);
        expect(tally.notConnected).toBe(0);
      });

      it("sends none when the mailbox doesn't show which account it is", async () => {
        helper.front = gmail("", { title: "Inbox (3) - Gmail" });
        await running();
        helper.front = page({ title: "Mail - Outlook", url: "https://outlook.office.com/mail/" });
        await moveAndPause({ event: "click" });

        expect(kept).toEqual([]);
        expect(tally.notConnected).toBe(2);
      });

      it("sends none when the window names another address beside the connected one", async () => {
        helper.front = gmail("sasha@example.com", {
          title: "Intro to dana@northwind.example - sasha@example.com - Gmail",
        });
        await running();
        helper.front = gmail("kash@northwind.example", {
          title: "Inbox - xdana@northwind.example - Gmail",
        });
        await moveAndPause({ event: "click" });

        expect(kept).toEqual([]);
      });

      it("sends none when the window shows an address it can't read beside the connected one", async () => {
        helper.front = gmail("sasha@example.com", {
          title: "Intro to dana@northwind.example - josé@acme.example - Gmail",
        });
        await running();
        helper.front = gmail("dana@northwind.example", {
          title: "Inbox - dana@northwind.example - Gmail",
          url: "https://mail.google.com/mail/?authuser=sasha%2540esoteria.ai",
        });
        await moveAndPause({ event: "click" });
        helper.front = gmail("dana@northwind.example", {
          title: "Lunch @ noon - dana@northwind.example - Gmail",
        });
        await moveAndPause({ event: "click" });

        expect(kept).toEqual([]);
      });

      it("reads a mail site's address written with a trailing dot as mail", async () => {
        helper.front = gmail("sasha@example.com", {
          url: "https://mail.google.com./mail/u/1/#inbox",
        });
        await running();
        helper.front = page({
          title: "Mail - sasha@example.com - Outlook",
          url: "https://OUTLOOK.office.com./mail/inbox",
        });
        await moveAndPause({ event: "click" });

        expect(kept).toEqual([]);
      });

      it("reads Outlook on its newer address as Outlook", async () => {
        connected = new Map([["microsoft", new Set(["dana@northwind.example"])]]);
        helper.front = page({
          title: "Mail - sasha@example.com - Outlook",
          url: "https://outlook.cloud.microsoft/mail/inbox",
        });
        await running();

        expect(kept).toEqual([]);
      });

      it("sends none of an app the user connected no account of", async () => {
        helper.front = page({
          title: "Inbox - sasha@example.com - Outlook",
          url: "https://outlook.office.com/mail/",
        });
        await running();

        expect(kept).toEqual([]);
      });

      it("reads every account as not connected until the engine has said which are", async () => {
        connected = new Map();
        helper.front = gmail("dana@northwind.example");
        await running();

        expect(kept).toEqual([]);
      });
    });

    it("leaves a page of no app Atlas can connect as it was", async () => {
      helper.front = page({ title: "sasha@example.com - Profile", url: "https://acme.com/me" });
      await running();

      expect(kept).toHaveLength(1);
    });

    describe.each([
      {
        mailApp: "Apple Mail",
        window: (title: string) => mac("Mail", "com.apple.mail", title),
        named: (address: string) => `Inbox – ${address} (12 messages, 3 unread)`,
        unnamed: "All Inboxes (40 messages, 7 unread)",
      },
      {
        mailApp: "Outlook for Mac",
        window: (title: string) => mac("Microsoft Outlook", "com.microsoft.Outlook", title),
        named: (address: string) => `Inbox • ${address}`,
        unnamed: "Inbox",
      },
      {
        mailApp: "Superhuman's Mac app",
        window: (title: string) => mac("Superhuman", "com.superhuman.electron", title),
        named: (address: string) => `Superhuman - ${address}`,
        unnamed: "Superhuman",
      },
      {
        mailApp: "Superhuman on the web",
        window: (title: string) => page({ title, url: "https://mail.superhuman.com/" }),
        named: (address: string) => `Superhuman - ${address}`,
        unnamed: "Superhuman",
      },
      {
        mailApp: "Mimestream",
        window: (title: string) => mac("Mimestream", "com.mimestream.Mimestream", title),
        named: (address: string) => `Inbox – ${address}`,
        unnamed: "All Inboxes",
      },
      {
        mailApp: "Spark",
        window: (title: string) => mac("Spark Desktop", "com.readdle.SparkDesktop", title),
        named: (address: string) => `Inbox - ${address}`,
        unnamed: "Smart Inbox",
      },
      {
        mailApp: "Spark Classic",
        window: (title: string) => mac("Spark", "com.readdle.smartemail-Mac", title),
        named: (address: string) => `Inbox - ${address}`,
        unnamed: "Smart Inbox",
      },
      {
        mailApp: "Airmail",
        window: (title: string) => mac("Airmail 5", "it.bloop.airmail2", title),
        named: (address: string) => `Inbox - ${address}`,
        unnamed: "All Inboxes",
      },
      {
        mailApp: "HEY's Mac app",
        window: (title: string) => mac("HEY", "com.hey.app.desktop", title),
        named: (address: string) => `Imbox - ${address}`,
        unnamed: "Imbox",
      },
      {
        mailApp: "HEY on the web",
        window: (title: string) => page({ title, url: "https://app.hey.com/imbox" }),
        named: (address: string) => `Imbox - ${address}`,
        unnamed: "Imbox",
      },
      {
        mailApp: "Canary Mail",
        window: (title: string) => mac("Canary Mail", "io.canarymail.mac", title),
        named: (address: string) => `Inbox - ${address}`,
        unnamed: "All Inboxes",
      },
      {
        mailApp: "Thunderbird",
        window: (title: string) => mac("Thunderbird", "org.mozilla.thunderbird", title),
        named: (address: string) => `Inbox - ${address} - Mozilla Thunderbird`,
        unnamed: "Unified Folders - Mozilla Thunderbird",
      },
    ])("a mailbox in $mailApp", ({ window, named, unnamed }) => {
      it("sends no Glance of a mailbox whose address the user never connected", async () => {
        helper.front = window(named("sasha@example.com"));
        await running();

        expect(kept).toEqual([]);
        expect(tally.notConnected).toBe(1);
      });

      it("sends the Glance of the connected account's own mailbox", async () => {
        helper.front = window(named("dana@northwind.example"));
        await running();

        expect(kept).toMatchObject([{ title: named("dana@northwind.example") }]);
        expect(tally.notConnected).toBe(0);
      });

      it("sends a Microsoft account's mailbox the user connected too", async () => {
        connected = new Map([["microsoft", new Set(["dana@contoso.example"])]]);
        helper.front = window(named("dana@contoso.example"));
        await running();

        expect(kept).toHaveLength(1);
      });

      it("sends none when the window doesn't show which mailbox it is", async () => {
        helper.front = window(unnamed);
        await running();

        expect(kept).toEqual([]);
        expect(tally.notConnected).toBe(1);
      });
    });

    it.each([
      "Mail",
      "Microsoft Outlook",
      "Superhuman",
      "Mimestream",
      "Spark Desktop",
      "Spark",
      "Airmail",
      "Airmail 5",
      "HEY",
      "Canary Mail",
      "Thunderbird",
    ])("knows %s by its name when the helper doesn't know its bundle id", async (app) => {
      helper.front = mac(app, null, "Inbox – sasha@example.com (12 messages, 3 unread)");
      await running();

      expect(kept).toEqual([]);
      expect(tally.notConnected).toBe(1);
    });

    describe.each([
      {
        mailApp: "Apple Mail",
        window: (title: string) => mac("Mail", "com.apple.mail", title),
        reply: "Re: Invoice – dana@northwind.example",
        mailboxes: [
          "Inbox – dana@northwind.example (12 messages, 3 unread)",
          "Inbox — dana@northwind.example",
        ],
      },
      {
        mailApp: "Outlook for Mac",
        window: (title: string) => mac("Microsoft Outlook", "com.microsoft.Outlook", title),
        reply: "Re: Invoice • dana@northwind.example",
        mailboxes: ["Inbox • dana@northwind.example"],
      },
    ])("a message opened in its own $mailApp window", ({ window, reply, mailboxes }) => {
      it("sends no Glance when only its subject names the connected address", async () => {
        helper.front = window("Your invoice for dana@northwind.example");
        await running();
        helper.front = window("dana@northwind.example");
        await moveAndPause({ event: "click" });
        helper.front = window("Re: Lunch – dana@northwind.example on Friday");
        await moveAndPause({ event: "click" });
        helper.front = window(reply);
        await moveAndPause({ event: "click" });

        expect(kept).toEqual([]);
        expect(tally.notConnected).toBe(4);
      });

      it("still sends the connected address's mailbox window", async () => {
        helper.front = window(mailboxes[0] ?? "");
        await running();
        for (const title of mailboxes.slice(1)) {
          helper.front = window(title);
          await moveAndPause({ event: "click" });
        }

        expect(kept.map(({ title }) => title)).toEqual(mailboxes);
      });
    });

    it("leaves a Mac app that isn't a mail app as it was", async () => {
      helper.front = mac("Slack", "com.tinyspeck.slackmacgap", "sasha@example.com (DM) - Acme");
      await running();

      expect(kept).toHaveLength(1);
    });

    it("sends none of an Apple Mail mailbox titled by its account's name, as Google", async () => {
      helper.front = mac("Mail", "com.apple.mail", "Inbox – Google (12 messages, 3 unread)");
      await running();

      expect(kept).toEqual([]);
      expect(tally.notConnected).toBe(1);
    });

    describe("a page of an app that isn't mail, which goes unless its address names another account", () => {
      beforeEach(() => {
        connected = new Map([
          ["google", new Set(["dana@northwind.example", "dana+work@northwind.example"])],
          ["microsoft", new Set(["dana@northwind.example"])],
          ["slack", new Set(["dana@northwind.example", "t0acme", "acme.slack.com"])],
          ["hubspot", new Set(["dana@northwind.example", "4512345"])],
          ["github", new Set(["dana"])],
          ["notion", new Set(["dana@northwind.example", "5e2d7f3a-0b1c-4d2e-9f8a-1b2c3d4e5f60"])],
          ["linear", new Set(["dana@northwind.example", "org-one", "acme"])],
        ]);
      });

      /** The front window is each of `urls` in turn, titled `title`; the addresses kept. */
      async function sent(title: string, ...urls: string[]): Promise<(string | null)[]> {
        for (const [at, url] of urls.entries()) {
          helper.front = page({ title, url });
          if (at === 0) await running();
          else await moveAndPause({ event: "click" });
        }
        return kept.map((glance) => glance.url);
      }

      describe("before the engine has said which accounts are connected", () => {
        beforeEach(() => {
          connected = UNREAD;
        });

        it("sends no page whose address names a workspace or account, any of which may be another's", async () => {
          const urls = await sent(
            "Atlas",
            "https://globex.slack.com/archives/C024BE91L",
            "https://app.slack.com/client/T0ACME/C024BE91L",
            "https://app.hubspot.com/contacts/9988776/objects/0-3/views/all/list",
            "https://linear.app/globex/issue/GLO-12",
            "https://docs.google.com/document/d/1a2b3c/edit?authuser=sasha@example.com",
            "https://teams.microsoft.com/v2/?login_hint=sasha%40esoteria.ai",
          );

          expect(urls).toEqual([]);
          expect(tally.notConnected).toBe(6);
        });

        it("sends a page whose address names none, as when nothing of its app is connected", async () => {
          const urls = await sent(
            "Atlas",
            "https://www.notion.so/acme/Q4-plan-1a2b3c",
            "https://github.com/acme/atlas/pull/12",
            "https://docs.google.com/document/d/1a2b3c/edit",
            "https://acme.lightning.force.com/lightning/o/Account/list",
          );

          expect(urls).toEqual([
            "https://www.notion.so/acme/Q4-plan-1a2b3c",
            "https://github.com/acme/atlas/pull/12",
            "https://docs.google.com/document/d/1a2b3c/edit",
            "https://acme.lightning.force.com/lightning/o/Account/list",
          ]);
        });

        it("sends no mail page, as before", async () => {
          helper.front = page({
            title: "Inbox (3) - dana@northwind.example - Gmail",
            url: "https://mail.google.com/mail/u/0/#inbox",
          });
          await running();

          expect(kept).toEqual([]);
        });
      });

      it("sends the connected Google account's Docs, Drive and Calendar, and none whose authuser names another address", async () => {
        const urls = await sent(
          "Q4 plan",
          "https://docs.google.com/document/d/1a2b3c/edit",
          "https://drive.google.com/drive/folders/0B7xQ4plan",
          "https://calendar.google.com/calendar/u/0/r/week",
          "https://drive.google.com/drive/folders/0B7xQ4plan?authuser=Dana%40Northwind.example",
          "https://calendar.google.com/calendar/u/1/r/week?authuser=1",
          "https://drive.google.com/drive/folders/0B7xQ4plan?authuser=dana+work@northwind.example",
          "https://drive.google.com/drive/folders/0B7xQ4plan?authuser=sasha%40esoteria.ai",
          "https://docs.google.com/document/d/1a2b3c/edit?authuser=sasha%2540esoteria.ai",
          "https://docs.google.com/document/u/sasha@example.com/d/1a2b3c/edit",
          "https://drive.google.com/drive/u/sasha%40esoteria.ai/my-drive",
          "https://docs.google.com/document/u/dana@northwind.example/d/1a2b3c/edit",
        );

        expect(urls).toEqual([
          "https://docs.google.com/document/d/1a2b3c/edit",
          "https://drive.google.com/drive/folders/0B7xQ4plan",
          "https://calendar.google.com/calendar/u/0/r/week",
          "https://drive.google.com/drive/folders/0B7xQ4plan?authuser=Dana%40Northwind.example",
          "https://calendar.google.com/calendar/u/1/r/week?authuser=1",
          "https://drive.google.com/drive/folders/0B7xQ4plan?authuser=dana+work@northwind.example",
          "https://docs.google.com/document/u/dana@northwind.example/d/1a2b3c/edit",
        ]);
        expect(tally.notConnected).toBe(4);
      });

      it("sends a page whose title shows another address: a HubSpot contact, a shared Doc, a Slack DM", async () => {
        helper.front = page({
          title: "sasha@example.com | Contact | HubSpot",
          url: "https://app.hubspot.com/contacts/4512345/record/0-1/901",
        });
        await running();
        helper.front = page({
          title: "Notes from sasha@example.com - Google Docs",
          url: "https://docs.google.com/document/d/1a2b3c/edit",
        });
        await moveAndPause({ event: "click" });
        helper.front = page({
          title: "sasha@example.com (DM) - Acme - Slack",
          url: "https://app.slack.com/client/T0ACME/D024BE91L",
        });
        await moveAndPause({ event: "click" });

        expect(kept.map((glance) => glance.title)).toEqual([
          "sasha@example.com | Contact | HubSpot",
          "Notes from sasha@example.com - Google Docs",
          "sasha@example.com (DM) - Acme - Slack",
        ]);
        expect(tally.notConnected).toBe(0);
      });

      it("sends a Slack page of the connected workspace or with no sign, and none of another workspace's", async () => {
        const urls = await sent(
          "general (Channel) - Acme - Slack",
          "https://app.slack.com/client/T0ACME/C024BE91L",
          "https://acme.slack.com/archives/C024BE91L",
          "https://app.slack.com/client/T0GLOBEX/C024BE91L",
          "https://globex.slack.com/archives/C024BE91L",
          "https://app.slack.com/",
          "https://app.slack.com/client/acme.slack.com/C024BE91L",
        );

        expect(urls).toEqual([
          "https://app.slack.com/client/T0ACME/C024BE91L",
          "https://acme.slack.com/archives/C024BE91L",
          "https://app.slack.com/",
          "https://app.slack.com/client/acme.slack.com/C024BE91L",
        ]);
        expect(tally.notConnected).toBe(2);
      });

      it("sends no Slack page whose address names another workspace: an Enterprise Grid org, a huddle, a canvas", async () => {
        const urls = await sent(
          "Huddle - Globex - Slack",
          "https://app.slack.com/client/E0GLOBEX/C024BE91L",
          "https://app.slack.com/huddle/T0GLOBEX/C024BE91L",
          "https://app.slack.com/docs/T0GLOBEX/F024BE91L",
          "https://app.slack.com/huddle/T0ACME/C024BE91L",
          "https://app.slack.com/docs/T0ACME/F024BE91L",
        );

        expect(urls).toEqual([
          "https://app.slack.com/huddle/T0ACME/C024BE91L",
          "https://app.slack.com/docs/T0ACME/F024BE91L",
        ]);
        expect(tally.notConnected).toBe(3);
      });

      it("sends no HubSpot page whose portalId names another portal", async () => {
        const urls = await sent(
          "Contacts | HubSpot",
          "https://app.hubspot.com/l/contacts?portalId=9988776",
          "https://app.hubspot.com/l/contacts?portalId=4512345",
        );

        expect(urls).toEqual(["https://app.hubspot.com/l/contacts?portalId=4512345"]);
        expect(tally.notConnected).toBe(1);
      });

      it("sends a HubSpot page of the connected portal or with no sign, and none of another portal's", async () => {
        const urls = await sent(
          "Deals | HubSpot",
          "https://app.hubspot.com/contacts/4512345/objects/0-3/views/all/list",
          "https://app-eu1.hubspot.com/contacts/9988776/objects/0-3/views/all/list",
          "https://app.hubspot.com/myaccounts-beta",
        );

        expect(urls).toEqual([
          "https://app.hubspot.com/contacts/4512345/objects/0-3/views/all/list",
          "https://app.hubspot.com/myaccounts-beta",
        ]);
        expect(tally.notConnected).toBe(1);
      });

      it("sends a Linear page of the connected workspace or with no sign, and none of another workspace's", async () => {
        const urls = await sent(
          "ACM-12 Ship the Q4 plan",
          "https://linear.app/Acme/issue/ACM-12/ship-the-q4-plan",
          "https://linear.app/acme/team/ACM/active",
          "https://linear.app/globex/issue/GLO-7/renewal",
          "https://linear.app/",
          "https://uploads.linear.app/acme/1a2b3c/plan.png",
        );

        expect(urls).toEqual([
          "https://linear.app/Acme/issue/ACM-12/ship-the-q4-plan",
          "https://linear.app/acme/team/ACM/active",
          "https://linear.app/",
          "https://uploads.linear.app/acme/1a2b3c/plan.png",
        ]);
        expect(tally.notConnected).toBe(1);
      });

      it("sends a Notion page and a GitHub organisation's pull request: no page of theirs names an account", async () => {
        const urls = await sent(
          "Q4 plan",
          "https://www.notion.so/acme/Q4-plan-1a2b3c4d5e6f40718293a4b5c6d7e8f9",
          "https://www.notion.so/Q4-plan-1a2b3c4d5e6f40718293a4b5c6d7e8f9",
          "https://github.com/acme-org/atlas/pull/12",
          "https://github.com/Dana/notes/pulls",
        );

        expect(urls).toEqual([
          "https://www.notion.so/acme/Q4-plan-1a2b3c4d5e6f40718293a4b5c6d7e8f9",
          "https://www.notion.so/Q4-plan-1a2b3c4d5e6f40718293a4b5c6d7e8f9",
          "https://github.com/acme-org/atlas/pull/12",
          "https://github.com/Dana/notes/pulls",
        ]);
        expect(tally.notConnected).toBe(0);
      });

      it("sends a page of an app the user connected nothing of, as Salesforce", async () => {
        const urls = await sent(
          "Acme renewal | Opportunity | Salesforce",
          "https://acme.lightning.force.com/lightning/r/Opportunity/0065g00000XyZ12AAB/view",
        );

        expect(urls).toEqual([
          "https://acme.lightning.force.com/lightning/r/Opportunity/0065g00000XyZ12AAB/view",
        ]);
      });

      it("sends Outlook's calendar, Teams, OneDrive and SharePoint, and none whose login_hint names another address", async () => {
        const urls = await sent(
          "Calendar - Outlook",
          "https://outlook.office.com/calendar/view/week",
          "https://outlook.live.com/calendar/0/view/month",
          "https://teams.microsoft.com/v2/?login_hint=dana%40northwind.example",
          "https://onedrive.live.com/?id=root&cid=4F2A",
          "https://acme.sharepoint.com/sites/Sales/Shared%20Documents",
          "https://acme-my.sharepoint.com/personal/sasha/_layouts/15/onedrive.aspx?login_hint=sasha%40esoteria.ai",
          "https://teams.microsoft.com/v2/?login_hint=sasha@example.com",
        );

        expect(urls).toEqual([
          "https://outlook.office.com/calendar/view/week",
          "https://outlook.live.com/calendar/0/view/month",
          "https://teams.microsoft.com/v2/?login_hint=dana%40northwind.example",
          "https://onedrive.live.com/?id=root&cid=4F2A",
          "https://acme.sharepoint.com/sites/Sales/Shared%20Documents",
        ]);
        expect(tally.notConnected).toBe(2);
      });
    });
  });
});
