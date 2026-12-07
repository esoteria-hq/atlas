// The email a first Google or Microsoft connection signs in as (`login_hint`), so it skips the
// account chooser.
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
