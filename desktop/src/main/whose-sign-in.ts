// Whose sign-in something kept on this computer belongs to: a digest of the server and this
// computer's token, which every sign-in mints anew. What an outbox keeps carries it, so only the
// sign-in it was taken under ever sends it.
import { createHash } from "node:crypto";
import type { ServerConnection } from "../preload/bridge";

export const signInOf = (connection: ServerConnection): string =>
  createHash("sha256")
    .update(connection.serverUrl)
    .update("\0")
    .update(connection.token)
    .digest("hex");
