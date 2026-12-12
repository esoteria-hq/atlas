import type { Storage } from "./cache";
import { signOut, type Profile } from "./connection";

export function profiles(db: Storage) {
  const saved: Profile[] = JSON.parse(db.get("profiles") ?? "[]");
  return {
    saved,
    active: saved.find((p) => p.id === db.get("current")) ?? null,
  };
}
export function saveProfile(db: Storage, profile: Profile) {
  const { saved } = profiles(db);
  db.set(
    "profiles",
    JSON.stringify([...saved.filter((p) => p.id !== profile.id), profile]),
  );
  db.set("current", profile.id);
}
export function chooseProfile(db: Storage, id: string) {
  if (!profiles(db).saved.some((p) => p.id === id))
    throw new Error("Connect to that Atlas again.");
  db.set("current", id);
}
export function forgetProfile(db: Storage, id: string) {
  const { saved, active } = profiles(db);
  if (active?.id === id) db.set("current", null);
  db.removeProfile(id);
  db.set("profiles", JSON.stringify(saved.filter((p) => p.id !== id)));
}
export function revokeProfile(db: Storage, id: string) {
  if (profiles(db).active?.id !== id) return;
  forgetProfile(db, id);
  const next = profiles(db).saved[0];
  if (next) chooseProfile(db, next.id);
  return profiles(db);
}
export async function signOutProfile(
  db: Storage,
  profile: Profile,
  api = fetch,
) {
  await signOut(profile, api);
  return revokeProfile(db, profile.id);
}
