// Native package updater: bind downloads to the checked release and verify before quitting.
import { autoUpdater as nativeUpdater } from "electron";
import electronUpdater from "electron-updater";
import type { ReleaseChannel } from "../shared/client-version";
import { readReleaseNotes } from "../shared/release-notes";
import { installAppImage } from "./appimage";
import { RELEASE_KEYS, SignedFeed } from "./signed-feed";
import { channelFeedUrl, packagedFeed } from "./startups";
import { verifyPackageIdentity } from "./update-identity";
import type { DesktopTarget, UpdateDriver } from "./updater";

// electron-updater's own AppImage install started the new copy from this Atlas, handing it every
// descriptor Atlas held open; made only on Linux, as its class is read when this runs.
function appImageInstaller(): electronUpdater.AppImageUpdater {
  class AppImageInstaller extends electronUpdater.AppImageUpdater {
    // A feed read any other way (a package naming no https feed) is no update, never an unsigned one.
    protected override async getUpdateInfoAndProvider() {
      const found = await super.getUpdateInfoAndProvider();
      if (!(found.provider instanceof SignedFeed))
        throw new Error("This AppImage has no signed update feed to read.");
      return found;
    }

    protected override doInstall(options: { readonly isForceRunAfter: boolean }): boolean {
      const update = this.installerPath;
      if (update === null) throw new Error("The update payload is missing.");
      if (
        !installAppImage(
          update,
          process.env,
          process.execPath,
          process.pid,
          options.isForceRunAfter,
        )
      )
        throw new Error("Atlas doesn't run from its own AppImage, so it can't update it.");
      return true;
    }
  }
  const installer = new AppImageInstaller();
  const url = packagedFeed();
  if (url)
    installer.setFeedURL({
      provider: "custom",
      updateProvider: SignedFeed,
      url,
      keys: RELEASE_KEYS,
    });
  return installer;
}

/** Call check, download, prepare, then install. Mac preparation stages and verifies natively;
 * download/preparation reject, and native errors also reach failed. Downloads alone never stage. */
export function nativeUpdateDriver(
  platform: string,
  failed: (error: Error) => void,
  channel: () => ReleaseChannel = () => "stable",
): UpdateDriver {
  const updater =
    platform === "darwin"
      ? new electronUpdater.MacUpdater()
      : platform === "linux"
        ? appImageInstaller()
        : new electronUpdater.NsisUpdater();
  updater.autoDownload = false;
  updater.autoInstallOnAppQuit = false;
  updater.autoRunAppAfterInstall = true;
  updater.allowDowngrade = false;
  updater.allowPrerelease = channel() === "nightly";
  updater.disableWebInstaller = true;
  updater.logger = console;
  updater.on("error", failed);
  let checked: DesktopTarget | null = null;
  let prepared: { version: string; commit: string } | null = null;
  let installAttempted = false;
  let activeChannel: ReleaseChannel | null = null;
  const applyChannel = () => {
    const next = channel();
    updater.allowPrerelease = next === "nightly";
    if (next === activeChannel) return;
    activeChannel = next;
    const base = packagedFeed();
    if (!base) return;
    const url = channelFeedUrl(base, next);
    if (platform === "linux") {
      updater.setFeedURL({
        provider: "custom",
        updateProvider: SignedFeed,
        url,
        keys: RELEASE_KEYS,
      });
    } else {
      updater.setFeedURL({ provider: "generic", url });
    }
  };
  return {
    check: async () => {
      applyChannel();
      const result = await updater.checkForUpdates();
      if (!result) throw new Error("This installed build cannot check for updates.");
      const commit = result.updateInfo.releaseName;
      if (typeof commit !== "string" || !/^[0-9a-f]{40}$/.test(commit))
        throw new Error("The release has no verified build identity.");
      checked = {
        version: result.updateInfo.version,
        commit,
        available: result.isUpdateAvailable,
        notes: readReleaseNotes(result.updateInfo.releaseNotes),
      };
      return checked;
    },
    download: async (target, progress) => {
      if (checked?.version !== target.version || checked.commit !== target.commit)
        throw new Error("The release changed. Check again before downloading.");
      prepared = null;
      installAttempted = false;
      const heard = (value: { percent: number }) => progress(Math.round(value.percent));
      updater.on("download-progress", heard);
      try {
        const files = await updater.downloadUpdate();
        if (!files[0]) throw new Error("The update payload is missing.");
        await verifyPackageIdentity(platform, files[0], target);
      } finally {
        updater.off("download-progress", heard);
      }
    },
    prepare: async () => {
      if (platform !== "darwin") return;
      if (checked && prepared?.version === checked.version && prepared.commit === checked.commit)
        return;
      const target = checked;
      await new Promise<void>((resolve, reject) => {
        const finish = (error?: Error) => {
          clearTimeout(timeout);
          nativeUpdater.off("error", refused);
          nativeUpdater.off("update-downloaded", ready);
          if (error) reject(error);
          else {
            if (target) prepared = { version: target.version, commit: target.commit };
            resolve();
          }
        };
        const refused = (error: Error) => finish(error);
        const ready = () => finish();
        const timeout = setTimeout(
          () => finish(new Error("The signed update could not be prepared. Try again.")),
          120_000,
        );
        nativeUpdater.once("error", refused);
        nativeUpdater.once("update-downloaded", ready);
        try {
          nativeUpdater.checkForUpdates();
        } catch (error) {
          finish(error instanceof Error ? error : new Error(String(error)));
        }
      });
    },
    install: (relaunch) => {
      if (installAttempted && "quitAndInstallCalled" in updater) {
        // BaseUpdater latches quitAndInstallCalled so a retry after a stalled quit would no-op.
        Reflect.set(updater, "quitAndInstallCalled", false);
      }
      installAttempted = true;
      updater.autoRunAppAfterInstall = relaunch;
      let error: Error | null = null;
      const refused = (value: Error) => {
        error = value;
      };
      updater.on("error", refused);
      try {
        updater.quitAndInstall(true, relaunch);
      } finally {
        updater.off("error", refused);
      }
      if (error) throw error;
    },
  };
}
