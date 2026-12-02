// The email a first connection tells Google or Microsoft to sign in as (`login_hint`), so it skips
// its account chooser: the one the user signed in to Atlas with, at that same provider, when the
// provider can take it (at most 254 characters, as ConnectionStartParams checks, and nothing that
// would split the sign-in's address). Any other connector, or an email it can't take, gets none.
import type { AccountView } from "../../contract/generated";

const HINTABLE = /^[^@\s&?#=]+@[^@\s&?#=]+$/;
const HINT_MOST = 254;

export function loginHint({
  connector,
  account,
}: {
  connector: string;
  account: Pick<AccountView, "email" | "signed_in_with"> | null | undefined;
}): string | undefined {
  const email = account?.email;
  if (!email || account.signed_in_with !== connector) return undefined;
  return email.length <= HINT_MOST && HINTABLE.test(email) ? email : undefined;
}
