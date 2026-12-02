// An isolated packaged-app probe reports the code, helper and coding skills actually installed,
// without a profile.
import { existsSync, readdirSync, readFileSync, writeFileSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { app } from "electron";
import { codingSkillsFolder } from "./coding-jobs/skills";
import { isRecord } from "../shared/narrow";

export function packageSmoke(): boolean {
  const index = process.argv.indexOf("--atlas-package-smoke");
  if (index < 0) return false;
  const report = process.argv[index + 1];
  if (!report || !app.isPackaged) {
    app.exit(1);
    return true;
  }
  app.setPath("userData", dirname(resolve(report)));
  void app.whenReady().then(() => {
    try {
      const identity: unknown = JSON.parse(
        readFileSync(join(process.resourcesPath, "atlas-release.json"), "utf8"),
      );
      if (!isRecord(identity)) {
        app.exit(1);
        return;
      }
      const helper = join(
        process.resourcesPath,
        process.platform === "win32" ? "atlas-helper.exe" : "atlas-helper",
      );
      writeFileSync(
        report,
        JSON.stringify({
          version: app.getVersion(),
          build: identity["commit"],
          identityVersion: identity["version"],
          helper: existsSync(helper),
          codingSkills: carriesSkills(),
          platform: process.platform,
          arch: process.arch,
        }),
        { mode: 0o600 },
      );
      app.exit(0);
    } catch {
      app.exit(1);
    }
  });
  return true;
}

/** Whether the package carries Atlas's coding skills, each a folder with its SKILL.md. */
function carriesSkills(): boolean {
  const folder = codingSkillsFolder({ packaged: true, resources: process.resourcesPath, app: "" });
  if (!existsSync(folder)) return false;
  const skills = readdirSync(folder).filter((name) => existsSync(join(folder, name, "SKILL.md")));
  return skills.length > 0;
}
