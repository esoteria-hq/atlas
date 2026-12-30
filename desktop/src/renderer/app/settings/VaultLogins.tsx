// Settings › Vault's website logins, each password always hidden; Atlas fills a login by reference
// (docs/specs/2026-10-29-cloud-computer.md, The Vault).
import { useState } from "react";
import type { VaultLogin } from "../../../contract/generated";
import { reason } from "../../../shared/engine-client";
import { useEngine } from "../../api/engine-context";
import { useVaultApi } from "../../api/engine-vault";
import { ModalField, ModalFields, ModalText } from "../../components/modal";
import { toast } from "../../components/toast";
import { Button } from "../../components/ui/button";
import { attempt } from "../../lib/attempt";
import { ServiceMark } from "./ServiceMark";
import { Fold } from "./settings-parts";
import { VAULT_ROW, VaultModal, lines } from "./vault-parts";

/** "acme" of "https://app.acme.com": what a login's mark is found by. */
const siteName = (site = "") =>
  site
    .replace(/^https?:\/\//, "")
    .split("/")[0]
    ?.split(".")
    .at(-2) ?? "";

export const loginName = (login: VaultLogin) =>
  login.nickname || (login.sites[0] ?? "").replace(/^https?:\/\//, "");

function formatCode(code: string): string {
  return code.length === 6 ? `${code.slice(0, 3)} ${code.slice(3)}` : code;
}

export function LoginRow({
  entryId,
  login,
  offline,
  onEdit,
  onRemove,
}: {
  entryId: string;
  login: VaultLogin;
  offline: boolean;
  onEdit: () => void;
  onRemove: () => void;
}) {
  const engine = useEngine();
  const [totp, setTotp] = useState<{ code: string; seconds: number } | null>(null);
  const [loadingTotp, setLoadingTotp] = useState(false);
  const name = loginName(login);
  const fetchTotp = async () => {
    setLoadingTotp(true);
    const read = await attempt(engine.request("vault.totp_code", { id: entryId }));
    setLoadingTotp(false);
    if (!read.ok) {
      toast(reason(read.error));
      return;
    }
    setTotp({ code: read.value.code, seconds: read.value.seconds_remaining });
    const clip = window.atlas?.clipboard;
    if (clip) clip.writeText(read.value.code);
    else if (navigator.clipboard)
      void navigator.clipboard.writeText(read.value.code).catch(() => undefined);
    toast("Copied 2FA code.");
  };
  return (
    <li aria-label={name} className={VAULT_ROW}>
      <ServiceMark name={siteName(login.sites[0]) || name} icon="lock" />
      <span className="flex min-w-[180px] flex-1 flex-col gap-0.5">
        <b className="font-medium">{name}</b>
        {login.sites.map((site) => (
          <span key={site} className="text-faint break-words text-ink-2">
            {site}
          </span>
        ))}
        <span className="text-faint break-words text-ink-2">{login.username}</span>
        <span className="text-faint text-ink-2" role="img" aria-label="Saved password, hidden">
          ••••••••
        </span>
        {totp && (
          <span className="text-faint font-mono text-ink">
            2FA code: {formatCode(totp.code)} ({totp.seconds}s)
          </span>
        )}
        {login.hint && <span className="text-faint text-ink-3">When to use: {login.hint}</span>}
      </span>
      <span className="flex flex-wrap items-center gap-1">
        {login.has_totp && (
          <Button
            size="sm"
            variant="quiet"
            disabled={offline || loadingTotp}
            onClick={() => void fetchTotp()}
          >
            {loadingTotp ? "Loading…" : "2FA code"}
          </Button>
        )}
        <Button size="sm" variant="quiet" disabled={offline} onClick={onEdit}>
          Edit
        </Button>
        <Button size="sm" variant="ghost" disabled={offline} onClick={onRemove}>
          Remove
        </Button>
      </span>
    </li>
  );
}

const LOWER = "abcdefghijkmnopqrstuvwxyz";
const UPPER = "ABCDEFGHJKLMNPQRSTUVWXYZ";
const DIGITS = "23456789";
const SYMBOLS = "!@#$%^&*-_+=";
const ALL_CHARS = LOWER + UPPER + DIGITS + SYMBOLS;

function generatePassword(length = 20): string {
  const bytes = new Uint32Array(length + 4);
  crypto.getRandomValues(bytes);
  const pick = (pool: string, at: number) => pool[(bytes[at] ?? 0) % pool.length] ?? pool[0] ?? "a";
  const chars = [pick(LOWER, 0), pick(UPPER, 1), pick(DIGITS, 2), pick(SYMBOLS, 3)];
  for (let i = 4; i < length; i++) chars.push(pick(ALL_CHARS, i));
  for (let i = chars.length - 1; i > 0; i--) {
    const j = (bytes[i + 4] ?? 0) % (i + 1);
    const temp = chars[i];
    chars[i] = chars[j] ?? "";
    chars[j] = temp ?? "";
  }
  return chars.join("");
}

export function LoginModal({
  saved,
  onClose,
}: {
  saved: { id: string; login: VaultLogin } | null;
  onClose: () => void;
}) {
  const vault = useVaultApi();
  const [site, setSite] = useState(saved?.login.sites[0] ?? "");
  const [others, setOthers] = useState((saved?.login.sites ?? []).slice(1).join("\n"));
  const [username, setUsername] = useState(saved?.login.username ?? "");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [totpSecret, setTotpSecret] = useState("");
  const [clearTotp, setClearTotp] = useState(false);
  const [nickname, setNickname] = useState(saved?.login.nickname ?? "");
  const [hint, setHint] = useState(saved?.login.hint ?? "");
  const login = {
    sites: lines(`${site}\n${others}`),
    username: username.trim(),
    nickname: nickname.trim(),
    hint: hint.trim(),
  };
  // What waits behind More, said on its line.
  const extras = [
    login.nickname,
    login.hint,
    (totpSecret.trim() || (saved?.login.has_totp && !clearTotp)) && "2FA",
    login.sites.length > 1 && `${login.sites.length} sites`,
  ]
    .filter(Boolean)
    .join(" · ");
  const complete = login.sites.length > 0 && !!login.username && (!!saved || !!password);
  return (
    <VaultModal
      title={saved ? `Edit ${loginName(saved.login)}` : "New login"}
      mark={<ServiceMark name={siteName(site.trim()) || login.nickname} icon="lock" />}
      ready={complete}
      write={() =>
        saved
          ? vault.editVaultLogin({
              id: saved.id,
              login: {
                ...login,
                password: password || null,
                ...(totpSecret.trim() ? { totp_secret: totpSecret.trim() } : {}),
                ...(clearTotp ? { clear_totp: true } : {}),
              },
            })
          : vault.saveVaultLogin({
              ...login,
              password,
              ...(totpSecret.trim() ? { totp_secret: totpSecret.trim() } : {}),
            })
      }
      done={`Saved the ${login.nickname || login.sites[0]} login in your Vault.`}
      onClose={onClose}
    >
      <ModalField
        label="Website"
        placeholder="acme.com"
        autoComplete="off"
        spellCheck={false}
        value={site}
        onChange={(event) => setSite(event.target.value)}
      />
      <ModalFields>
        <ModalField
          label="Username"
          autoComplete="off"
          value={username}
          onChange={(event) => setUsername(event.target.value)}
        />
        <ModalField
          label={saved ? "New password" : "Password"}
          type={showPassword ? "text" : "password"}
          autoComplete="new-password"
          placeholder={saved ? "Leave empty to keep it" : ""}
          value={password}
          onChange={(event) => setPassword(event.target.value)}
        />
        <div className="col-span-full flex flex-wrap items-center justify-end gap-2">
          <Button
            type="button"
            variant="ghost"
            size="sm"
            onClick={() => setShowPassword((shown) => !shown)}
          >
            {showPassword ? "Hide password" : "Show password"}
          </Button>
          <Button
            type="button"
            variant="quiet"
            size="sm"
            onClick={() => {
              setPassword(generatePassword());
              setShowPassword(true);
            }}
          >
            Generate password
          </Button>
        </div>
      </ModalFields>
      <Fold title="More" state={extras || "Name it, a second step, when to use it"}>
        <div className="flex flex-col gap-3">
          <ModalFields>
            <ModalField
              label="Nickname"
              value={nickname}
              onChange={(event) => setNickname(event.target.value)}
            />
            <ModalField
              label="When to use"
              placeholder="Work login"
              value={hint}
              onChange={(event) => setHint(event.target.value)}
            />
          </ModalFields>
          <ModalField
            label="Authenticator key (2FA)"
            type="password"
            autoComplete="off"
            placeholder={
              saved?.login.has_totp && !clearTotp
                ? "Saved (leave empty to keep)"
                : "Optional Base32 key or otpauth URI"
            }
            value={totpSecret}
            onChange={(event) => {
              setTotpSecret(event.target.value);
              if (event.target.value.trim()) setClearTotp(false);
            }}
          />
          {saved?.login.has_totp && (
            <Button
              type="button"
              variant="ghost"
              size="sm"
              className="self-start"
              onClick={() => {
                setClearTotp((was) => !was);
                setTotpSecret("");
              }}
            >
              {clearTotp ? "Keep saved 2FA key" : "Remove 2FA key"}
            </Button>
          )}
          <ModalText
            label="Other sites"
            hint="Where the same login works, one a line."
            value={others}
            onChange={(event) => setOthers(event.target.value)}
          />
        </div>
      </Fold>
    </VaultModal>
  );
}
