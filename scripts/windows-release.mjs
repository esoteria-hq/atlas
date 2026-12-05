// What a Windows release adds to electron-builder's: how it is signed and what its NSIS installer
// carries (docs/specs/2026-10-10-desktop-updates-and-releases.md, Signing a Windows release).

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

/** Whether the release is signed and electron-builder's `win` options for it. Unsigned, no
 * publisher reaches app-update.yml: one there with no signature would refuse every update. Throws
 * on settings half given, or on a publisher without a signature. */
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

/** The Electron fuses a build gets, or null for Electron's defaults: a Windows release turns off
 * running Atlas as Node and loads only its checked app.asar. */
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

/** The NSIS include: the release identity the updater reads from a downloaded installer, and the
 * uninstall of what the app set up beyond its own folder, run only when the user uninstalls. */
export function installerInclude({ version, commit }) {
  return `!macro customHeader
  VIAddVersionKey /LANG=1033 "Comments" "Atlas:${version}:${commit}"
!macroend

!macro customUnInstall
  \${ifNot} \${isUpdated}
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
