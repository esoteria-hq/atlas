// What a Windows release adds to electron-builder's: how it is signed, from the settings given, and
// what its NSIS installer carries beyond electron-builder's own (docs/specs/2026-10-10-desktop-updates-and-releases.md,
// Signing a Windows release).

const PUBLISHER = "ATLAS_WINDOWS_PUBLISHER";

/** Each way a Windows release can be signed, and the settings it takes besides the publisher. A
 * certificate file is read by electron-builder from CSC_LINK and CSC_KEY_PASSWORD; Azure Trusted
 * Signing signs in with the AZURE_* service principal and names its account and profile. */
const WAYS = {
  certificate: {
    settings: ["CSC_LINK", "CSC_KEY_PASSWORD"],
    win: (env) => ({ signtoolOptions: { publisherName: env[PUBLISHER], signingHashAlgorithms: ["sha256"] } }),
  },
  trustedSigning: {
    settings: ["AZURE_TENANT_ID", "AZURE_CLIENT_ID", "AZURE_CLIENT_SECRET", "ATLAS_WINDOWS_SIGNING_ENDPOINT", "ATLAS_WINDOWS_SIGNING_ACCOUNT", "ATLAS_WINDOWS_SIGNING_PROFILE"],
    win: (env) => ({
      azureSignOptions: {
        publisherName: env[PUBLISHER],
        endpoint: env.ATLAS_WINDOWS_SIGNING_ENDPOINT,
        codeSigningAccountName: env.ATLAS_WINDOWS_SIGNING_ACCOUNT,
        certificateProfileName: env.ATLAS_WINDOWS_SIGNING_PROFILE,
      },
    }),
  },
};

/** Whether the release is signed and electron-builder's `win` options for it. Signed only when
 * every setting of one way is given, with ATLAS_WINDOWS_PUBLISHER, the name the updater then holds
 * each later update's signature to. Unsigned, no publisher reaches the app's app-update.yml, so the
 * updater checks none: a publisher there with no signature would refuse every update. Throws on
 * settings half given, or on a publisher without a signature. */
export function windowsSigning(env) {
  const given = (name) => Boolean(env[name]);
  const started = Object.values(WAYS).filter((way) => way.settings.some(given));
  if (started.length > 1) throw new Error("Windows signing settings are given for both a certificate and Trusted Signing; give one way.");
  const [way] = started;
  if (!way) {
    if (given(PUBLISHER)) throw new Error(`${PUBLISHER} is set but no Windows signing settings are: an unsigned release naming a publisher refuses every update. Unset it, or give the signing settings.`);
    return { signed: false, win: { verifyUpdateCodeSignature: false } };
  }
  const missing = [...way.settings, PUBLISHER].filter((name) => !given(name));
  if (missing.length) throw new Error(`Missing Windows signing settings: ${missing.join(", ")}`);
  return { signed: true, win: { verifyUpdateCodeSignature: true, ...way.win(env) } };
}

/** The Electron fuses a build gets, or null for Electron's defaults. A Windows release turns off
 * running Atlas as Node and Node's options and inspector, so nothing can run its own code as Atlas,
 * and loads only its app.asar, checked against the digest sealed in Atlas.exe. A smoke build
 * stays open for verify-atlas, which drives it through the inspector; a Mac or Linux release
 * keeps the defaults until its own package is proven with them. */
export function releaseFuses(platform, release) {
  if (platform !== "win32" || !release) return null;
  return {
    runAsNode: false,
    enableNodeOptionsEnvironmentVariable: false,
    enableNodeCliInspectArguments: false,
    onlyLoadAppFromAsar: true,
    enableEmbeddedAsarIntegrityValidation: true,
  };
}

/** What the user runs to remove the engine once the app, and the install.ps1 it carries, are gone:
 * main's install.ps1, read into PowerShell with its flag. In an NSIS string, so its quotes are
 * escaped. */
const ENGINE_UNINSTALL =
  'powershell -ExecutionPolicy Bypass -c $\\"& ([scriptblock]::Create((irm https://raw.githubusercontent.com/esoteria-hq/atlas/main/scripts/install.ps1))) -Uninstall$\\"';

/** The NSIS include: the release identity the updater reads from a downloaded installer before it
 * installs it (src/main/update-identity.ts), and the uninstall of what the app set up beyond its
 * own folder. electron-builder runs the installed version's uninstaller on every update too, with
 * --updated, so that part runs only when the user uninstalls: Atlas's engine and its two tasks
 * (install.ps1 -Uninstall, which keeps the user's data in ~\.atlas, as install.sh --uninstall
 * does), the login item, the app's own data and its downloaded updates. Its PowerShell would
 * inherit ATLAS_INSTALL_PARTS from the user's environment and run steps from elsewhere than the
 * ones the app carries, so the uninstaller removes it from its own first. */
export function installerInclude({ version, commit }) {
  return `!macro customHeader
  VIAddVersionKey /LANG=1033 "Comments" "Atlas:${version}:${commit}"
!macroend

!macro customUnInstall
  \${ifNot} \${isUpdated}
    System::Call 'kernel32::SetEnvironmentVariable(t "ATLAS_INSTALL_PARTS", p 0)'
    nsExec::Exec '"$SYSDIR\\WindowsPowerShell\\v1.0\\powershell.exe" -NoProfile -NonInteractive -ExecutionPolicy Bypass -File "$INSTDIR\\resources\\install.ps1" -Uninstall -Machine'
    Pop $0
    \${if} $0 != "0"
      MessageBox MB_OK|MB_ICONEXCLAMATION "Atlas's engine couldn't be removed, so it still starts when you sign in. Atlas itself is removed. To remove the engine, run this in PowerShell:$\\n$\\n${ENGINE_UNINSTALL}" /SD IDOK
    \${endIf}
    DeleteRegValue HKCU "Software\\Microsoft\\Windows\\CurrentVersion\\Run" "electron.app.\${PRODUCT_NAME}"
    DeleteRegValue HKCU "Software\\Microsoft\\Windows\\CurrentVersion\\Explorer\\StartupApproved\\Run" "electron.app.\${PRODUCT_NAME}"
    RMDir /r "$APPDATA\\\${APP_PACKAGE_NAME}"
    RMDir /r "$LOCALAPPDATA\\\${APP_PACKAGE_NAME}-updater"
  \${endIf}
!macroend
`;
}
