// Settings › Vault's website logins, each password always hidden; Atlas fills a login by reference
// (docs/specs/2026-10-29-cloud-computer.md, The Vault).
import { useState } from "react";
import type { VaultLogin } from "../../../contract/generated";
import { reason } from "../../../shared/engine-client";
import { useEngine } from "../../api/engine-context";
import { useVaultApi } from "../../api/engine-vault";
import { DrawerField, DrawerFields, DrawerText } from "../../components/drawer";
import { toast } from "../../components/toast";
import { Button } from "../../components/ui/button";
import { attempt } from "../../lib/attempt";
import { VAULT_ROW, VaultDrawer, lines } from "./vault-parts";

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

export function LoginDrawer({
  saved,
  onClose,
}: {
  saved: { id: string; login: VaultLogin } | null;
  onClose: () => void;
}) {
  const vault = useVaultApi();
  const [sites, setSites] = useState((saved?.login.sites ?? []).join("\n"));
  const [username, setUsername] = useState(saved?.login.username ?? "");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [totpSecret, setTotpSecret] = useState("");
  const [clearTotp, setClearTotp] = useState(false);
  const [nickname, setNickname] = useState(saved?.login.nickname ?? "");
  const [hint, setHint] = useState(saved?.login.hint ?? "");
  const login = {
    sites: lines(sites),
    username: username.trim(),
    nickname: nickname.trim(),
    hint: hint.trim(),
  };
  const complete = login.sites.length > 0 && !!login.username && (!!saved || !!password);
  return (
    <VaultDrawer
      title={saved ? `Edit ${loginName(saved.login)}` : "New login"}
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
      <DrawerText
        label="Sites"
        hint="One a line, such as acme.com."
        value={sites}
        onChange={(event) => setSites(event.target.value)}
      />
      <DrawerFields>
        <DrawerField
          label="Username"
          autoComplete="off"
          value={username}
          onChange={(event) => setUsername(event.target.value)}
        />
        <DrawerField
          label={saved ? "New password" : "Password"}
          type={showPassword ? "text" : "password"}
          autoComplete="new-password"
          placeholder={saved ? "Leave empty to keep it" : ""}
          value={password}
          onChange={(event) => setPassword(event.target.value)}
        />
        <div className="col-span-full flex flex-wrap items-center gap-2">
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
        <DrawerField
          label="Nickname"
          value={nickname}
          onChange={(event) => setNickname(event.target.value)}
        />
        <DrawerField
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
          <div className="col-span-full flex items-center gap-2">
            <Button
              type="button"
              variant="ghost"
              size="sm"
              onClick={() => {
                setClearTotp((was) => !was);
                setTotpSecret("");
              }}
            >
              {clearTotp ? "Keep saved 2FA key" : "Remove 2FA key"}
            </Button>
          </div>
        )}
      </DrawerFields>
      <DrawerField
        label="When to use"
        alone
        placeholder="Work login"
        value={hint}
        onChange={(event) => setHint(event.target.value)}
      />
    </VaultDrawer>
  );
}
