// Where keys and sign-ins are kept is off-limits to Files on this Mac at any depth, as on the
// engine's own Device (atlas/devices/local_folders.py): a project's .ssh or .aws, a copy of an old
// home folder among the user's documents, reached by name or through a link. The names both share
// are one list, atlas/devices/off_limits.json.
import { mkdirSync, readdirSync, realpathSync, statSync, symlinkSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import shared from "../../../atlas/devices/off_limits.json";
import type { DeviceAsk, DeviceMethods } from "../../src/contract/generated";
import { answerer, type DeviceMethod } from "../../src/main/device/asks";
import { macFiles } from "../../src/main/mac-files/files";
import { offLimitsOn } from "../../src/main/mac-files/off-limits";
import { SEARCH, TestMac } from "./anywhere-mac";
import { ON_WINDOWS } from "./posix-only";

const PROJECT = "~/Documents/my-project";
const SECRETS = [
  `${PROJECT}/.ssh/config`,
  `${PROJECT}/.aws/credentials`,
  `${PROJECT}/.kube/config`,
  `${PROJECT}/.azure/accessTokens.json`,
  `${PROJECT}/.docker/config.json`,
  `${PROJECT}/.config/gcloud/credentials.db`,
  `${PROJECT}/.config/gh/hosts.yml`,
  `${PROJECT}/.config/git/credentials`,
  `${PROJECT}/.password-store/bank.gpg`,
  `${PROJECT}/.git-credentials`,
  "~/Documents/old mac/Library/Keychains/login.keychain-db",
  "~/Documents/old mac/Library/Application Support/Google/Chrome/Default/Login Data",
];
const LOOK_ALIKES = [
  `${PROJECT}/ssh-notes/plan.md`,
  `${PROJECT}/.docker/Dockerfile`,
  `${PROJECT}/.config/app.yaml`,
  `${PROJECT}/.config/git/ignore`,
  "~/Documents/dotfiles/.zshrc",
];

/** A Mac whose documents hold secret places below the home folder, beside names like them, each
 * file holding the word "zebra". */
function macWithSecrets(): TestMac {
  const mac = new TestMac();
  for (const path of [...SECRETS, ...LOOK_ALIKES]) mac.put(path, "zebra");
  return mac;
}

const read = (path: string) => ({ path, fingerprint: null, offset: 0 });

describe("a secret place below the home folder", () => {
  it.skipIf(ON_WINDOWS)(
    "is left out of a folder's listing, hidden entries shown or not",
    async () => {
      const mac = macWithSecrets();

      const listed = await mac.ask("files.list", { path: PROJECT, hidden: true, limit: 100 });
      const docker = await mac.ask("files.list", {
        path: `${PROJECT}/.docker`,
        hidden: true,
        limit: 100,
      });
      const config = await mac.ask("files.list", {
        path: `${PROJECT}/.config`,
        hidden: true,
        limit: 100,
      });

      expect(listed.entries.map((entry) => entry.name).sort()).toEqual([
        ".config",
        ".docker",
        "ssh-notes",
      ]);
      expect(docker.entries.map((entry) => entry.name)).toEqual(["Dockerfile"]);
      expect(config.entries.map((entry) => entry.name).sort()).toEqual(["app.yaml", "git"]);
    },
  );

  it.skipIf(ON_WINDOWS)(
    "is refused when listed, searched in or read, by name or through a link",
    async () => {
      const mac = macWithSecrets();
      symlinkSync(mac.at(`${PROJECT}/.ssh`), mac.at("~/Documents/keys"));
      symlinkSync(mac.at(`${PROJECT}/.aws/credentials`), mac.at("~/Documents/notes.txt"));

      const refusals = await Promise.all([
        mac.refusal("files.list", { path: `${PROJECT}/.ssh`, hidden: true, limit: 9 }),
        mac.refusal("files.list", { path: `${PROJECT}/.config/gcloud`, hidden: true, limit: 9 }),
        mac.refusal("files.list", { path: "~/Documents/keys", hidden: true, limit: 9 }),
        mac.refusal("files.search", { ...SEARCH, words: "zebra", folder: `${PROJECT}/.aws` }),
        mac.refusal("files.read", read("~/Documents/notes.txt")),
        ...SECRETS.map((path) => mac.refusal("files.read", read(path))),
      ]);

      expect(refusals.map((refused) => refused.code)).toEqual(refusals.map(() => "off_limits"));
    },
  );

  it.skipIf(ON_WINDOWS)("is never found by a search, Spotlight's hits filtered too", async () => {
    const mac = macWithSecrets();

    const found = await mac.ask("files.search", { ...SEARCH, words: "zebra" });

    expect(found.files.map((file) => file.path).sort()).toEqual([...LOOK_ALIKES].sort());
  });

  it("leaves names only like one readable", async () => {
    const mac = macWithSecrets();

    for (const path of LOOK_ALIKES) {
      const file = await mac.ask("files.read", read(path));
      expect(Buffer.from(file.data, "base64").toString()).toBe("zebra");
    }
  });

  it.skipIf(ON_WINDOWS)("is never written into, nor a folder holding one moved", async () => {
    const mac = macWithSecrets();
    mac.put("~/Documents/plan.md", "plan");
    const change = (params: Partial<DeviceMethods["files.change"]["params"]>) => ({
      action: "copy" as const,
      path: "~/Documents/plan.md",
      to: null,
      name: null,
      replace: false,
      ...params,
    });

    const refusals = await Promise.all([
      mac.refusal("files.change", change({ to: `${PROJECT}/.ssh` })),
      mac.refusal("files.change", change({ action: "move", path: PROJECT, to: "~/Desktop" })),
      mac.refusal("files.write", {
        path: `${PROJECT}/.aws/config`,
        upload: "0123456789abcdef",
        offset: 0,
        data: Buffer.from("x").toString("base64"),
        end: true,
        replace: false,
      }),
    ]);

    expect(refusals.map((refused) => refused.code)).toEqual([
      "off_limits",
      "off_limits",
      "off_limits",
    ]);
    expect(readdirSync(mac.at(`${PROJECT}/.ssh`))).toEqual(["config"]);
  });

  it.skipIf(ON_WINDOWS)(
    "is never among the files changed that Files reads in the background",
    async () => {
      const mac = new TestMac();
      mac.put("~/Documents/old mac/notes.md", "notes");
      mac.put("~/Documents/old mac/Library/Application Support/1Password/export.csv", "a,b");
      const answer = answerer(
        () => ["mac_files"],
        macFiles({
          home: mac.home,
          foldersOn: () => ["documents"],
          foldersOpen: () => true,
          spotlight: {
            changed: async (folders) => folders.flatMap(everyFile),
            sized: async () => [],
            pages: async () => new Map(),
          },
          notDownloaded: async () => new Set(),
        }),
      );
      const ask = { type: "ask", id: "1", method: "files.changed" as DeviceMethod } as const;

      const listed = (await answer({
        ...ask,
        params: { since: null, before: null, cursor: null, most_bytes: 1e7, most_pages: 250 },
      } as DeviceAsk)) as DeviceMethods["files.changed"]["result"];

      expect(listed.files.map((file) => file.path)).toEqual(["~/Documents/old mac/notes.md"]);
    },
  );
});

describe("the names off-limits on the Mac and on the engine's own Device", () => {
  const offLimits = offLimitsOn("/Users/dana", [], "/Users/dana");

  it("refuses every shared secret name at any depth, in either case and on the data volume", () => {
    for (const name of shared.secrets) {
      for (const at of [
        `/Users/dana/${name}`,
        `/Users/dana/Documents/project/${name}/inside`,
        `/Volumes/T7/Backup/${name.toUpperCase()}`,
        `/System/Volumes/Data/Users/dana/Desktop/copy/${name}`,
      ])
        expect(offLimits(at), at).toBe(true);
    }
  });

  it("refuses where Linux keeps keyrings, browsers' profiles, password managers and NSS's keys, at any depth", () => {
    const linux = offLimitsOn("/home/dana", [], "/home/dana");
    for (const at of [
      "/home/dana/.local/share/keyrings/login.keyring",
      "/home/dana/.local/share/kwalletd/kdewallet.kwl",
      "/home/dana/.mozilla/firefox/abc.default/logins.json",
      "/home/dana/.thunderbird/abc.default/key4.db",
      "/home/dana/.config/google-chrome/Default/Login Data",
      "/home/dana/.config/chromium/Default/Cookies",
      "/home/dana/.config/BraveSoftware/Brave-Browser/Default/Login Data",
      "/home/dana/.config/microsoft-edge/Default/Login Data",
      "/home/dana/.config/vivaldi/Default/Login Data",
      "/home/dana/.config/opera/Login Data",
      "/home/dana/.config/1Password/settings/settings.json",
      "/home/dana/.config/Bitwarden/data.json",
      "/home/dana/.config/keepassxc/keepassxc.ini",
      "/home/dana/.pki/nssdb/key4.db",
      "/home/dana/.local/share/pki/nssdb/key4.db",
      "/home/dana/.config/mozilla/firefox/abc.default/logins.json",
      "/home/dana/Documents/old-laptop/.local/share/pki/nssdb/key4.db",
      "/home/dana/snap/chromium/common/chromium/Default/Cookies",
      "/home/dana/snap/firefox/common/.mozilla/firefox/abc.default/logins.json",
      "/home/dana/.var/app/com.google.Chrome/config/google-chrome/Default/Login Data",
      "/home/dana/.var/app/org.chromium.Chromium/config/chromium/Default/Cookies",
      "/home/dana/.var/app/com.brave.Browser/config/BraveSoftware/Brave-Browser/Default/Login Data",
      "/home/dana/.var/app/com.microsoft.Edge/config/microsoft-edge/Default/Login Data",
      "/home/dana/.var/app/com.vivaldi.Vivaldi/config/vivaldi/Default/Login Data",
      "/home/dana/.var/app/com.opera.Opera/config/opera/Login Data",
      "/home/dana/.var/app/com.github.Eloston.UngoogledChromium/config/chromium/Default/Cookies",
      "/home/dana/.var/app/io.github.ungoogled_software.ungoogled_chromium/config/chromium/Local State",
      "/home/dana/.var/app/com.bitwarden.desktop/config/Bitwarden/data.json",
      "/home/dana/.var/app/org.keepassxc.KeePassXC/config/keepassxc/keepassxc.ini",
      "/home/dana/.var/app/org.mozilla.firefox/.mozilla/firefox/abc.default/logins.json",
      "/home/dana/Documents/old laptop/.var/app/com.google.Chrome/config/google-chrome/Local State",
      "/home/dana/Documents/old laptop/.mozilla/firefox/abc.default/logins.json",
      "/Users/dana/Documents/old laptop/.local/share/keyrings/login.keyring",
    ]) {
      expect(linux(at), at).toBe(true);
      expect(offLimits(at.replace("/home/", "/Users/")), at).toBe(true);
    }
    for (const at of [
      "/home/dana/.local/share/pnpm/pnpm",
      "/home/dana/.local/share/applications/editor.desktop",
      "/home/dana/.config/Code/User/settings.json",
      "/home/dana/code/site/config/chromium/flags.json",
      "/home/dana/snap/chromium/common/Downloads/report.pdf",
      "/home/dana/snap/project/common/chromium/notes.md",
      "/home/dana/.var/app/org.gnome.TextEditor/config/notes.txt",
      "/home/dana/.var/app/org.libreoffice.LibreOffice/config/libreoffice/4/user/registrymodifications.xcu",
    ]) {
      expect(linux(at), at).toBe(false);
    }
  });

  it.skipIf(ON_WINDOWS)(
    "refuses every shared name off-limits at a root only at the home folder's",
    () => {
      for (const name of shared.at_roots) {
        expect(offLimits(`/Users/dana/${name}`), name).toBe(true);
        expect(offLimits(`/Users/dana/Documents/project/${name}`), name).toBe(false);
      }
    },
  );

  it.skipIf(ON_WINDOWS)("refuses a place at home where it really is, when it is a link", () => {
    const home = realpathSync(new TestMac().home);
    mkdirSync(join(home, "Documents/dotfiles"), { recursive: true });
    symlinkSync(join(home, "Documents/dotfiles"), join(home, ".docker"));
    const here = offLimitsOn(home, [], home);

    expect(here(join(home, "Documents/dotfiles/settings.json"))).toBe(true);
    expect(here(join(home, "Documents/other/settings.json"))).toBe(false);
  });
});

/** Every file under `folder`, as an index of all of it would hold. */
function everyFile(folder: string): string[] {
  return readdirSync(folder, { withFileTypes: true, recursive: true })
    .filter((entry) => entry.isFile() && statSync(join(entry.parentPath, entry.name)).isFile())
    .map((entry) => join(entry.parentPath, entry.name));
}
