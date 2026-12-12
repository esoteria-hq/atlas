// The system authentication session handles the callback. Keep its code out of navigation.
export function redirectSystemPath({
  path,
}: {
  path: string;
  initial: boolean;
}) {
  return path.includes("/oauth/callback") ? "/" : path;
}
