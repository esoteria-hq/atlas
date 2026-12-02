// Settings › Vault's website logins: each listed with its sites, username and "When to use" line
// and its password always hidden, as Grok Bot's "Saved password, hidden": no one, the user
// included, can show a saved password. Added and edited in a drawer, where a new password replaces
// the saved one and an empty one keeps it. Atlas itself never sees or changes a password; it fills
// a login into a page by reference (.scratch/cloud-computer-grok/spec.md, The Vault).
import { useState } from "react";
import type { VaultLogin } from "../../../contract/generated";
import { useSources } from "../../api/sources";
import { DrawerField, DrawerFields, DrawerText } from "../../components/drawer";
import { Button } from "../../components/ui/button";
import { VAULT_ROW, VaultDrawer, lines } from "./vault-parts";

/** What the user calls a login: its nickname, else its first site without the scheme. */
export const loginName = (login: VaultLogin) =>
  login.nickname || (login.sites[0] ?? "").replace(/^https?:\/\//, "");

export function LoginRow({
  login,
  offline,
  onEdit,
  onRemove,
}: {
  login: VaultLogin;
  offline: boolean;
  onEdit: () => void;
  onRemove: () => void;
}) {
  const name = loginName(login);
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
        {login.hint && <span className="text-faint text-ink-3">When to use: {login.hint}</span>}
      </span>
      <span className="flex flex-wrap items-center gap-1">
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

/** Adding a login (`saved` null) or editing one. */
export function LoginDrawer({
  saved,
  onClose,
}: {
  saved: { id: string; login: VaultLogin } | null;
  onClose: () => void;
}) {
  const sources = useSources();
  const [sites, setSites] = useState((saved?.login.sites ?? []).join("\n"));
  const [username, setUsername] = useState(saved?.login.username ?? "");
  const [password, setPassword] = useState("");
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
          ? sources.editVaultLogin({
              id: saved.id,
              login: { ...login, password: password || null },
            })
          : sources.saveVaultLogin({ ...login, password })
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
          type="password"
          autoComplete="new-password"
          placeholder={saved ? "Leave empty to keep it" : ""}
          value={password}
          onChange={(event) => setPassword(event.target.value)}
        />
        <DrawerField
          label="Nickname"
          value={nickname}
          onChange={(event) => setNickname(event.target.value)}
        />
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
