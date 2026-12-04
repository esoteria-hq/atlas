// Whether the keys work, and what the rep is told when one doesn't (old Atlas
// apps/desktop/src/renderer/components/atlas/FnDoorNotice.tsx, main/hotkey.ts's fallback ladder,
// main/fn-usage.ts; old Atlas ADR-670, ADR-747, ADR-911): why the helper's tap isn't hearing the
// keys, the backup chord Dictate is on meanwhile, the chords another app holds, and what macOS
// does with the globe key besides Atlas. The words live here once, so Settings and the capsule
// never disagree; each names the key that does work, and never blames the keyboard. Shared by main
// and the renderer.
import {
  type Chord,
  type KeyChoices,
  type KeyName,
  FN_STAND_IN,
  accelerator,
  chordName,
  keyNameFor,
  keysHold,
  sameChord,
} from "./keys";

/** Why the tap isn't hearing the keys. */
export type KeyTrouble =
  | "accessibility_denied"
  | "input_monitoring_denied"
  /** The helper isn't on this computer, or can't be run. */
  | "helper_missing"
  /** It is, but didn't start, stopped, or its tap was refused. */
  | "helper_failed";

export interface KeysHealth {
  /** Null while the tap hears the keys, and before onboarding first arms them. */
  trouble: KeyTrouble | null;
  /** The chord Dictate is on while fn can't be heard; null when it needs none or none was free. */
  backup: Chord | null;
  /** The chords another app holds, so pressing them never reaches Atlas; on Linux Dictate too when
   * another app holds every backup chord, its only keys there. */
  taken: KeyName[];
  /** What macOS also does when the globe key is let go (a verb phrase); null for Do Nothing, off
   * a Mac, or Dictate not on fn. */
  globeKeyAlso: string | null;
  /** A running app that also opens on Talk to Atlas's key, by its name ("ChatGPT"); null when
   * none Atlas knows of is running, or the key isn't one such apps use. */
  composeAlso: string | null;
  /** The app macOS lists in Privacy settings for these keys: Atlas, or while developing the app
   * that started it. */
  app: string;
}

export const HEALTHY: KeysHealth = {
  trouble: null,
  backup: null,
  taken: [],
  globeKeyAlso: null,
  composeAlso: null,
  app: "Atlas",
};

/** The macOS permission each trouble waits on, and its pane's name; null for the helper's own. */
const PERMISSION: Record<
  KeyTrouble,
  { grant: "accessibility" | "input_monitoring"; pane: string } | null
> = {
  accessibility_denied: { grant: "accessibility", pane: "Accessibility" },
  input_monitoring_denied: { grant: "input_monitoring", pane: "Input Monitoring" },
  helper_missing: null,
  helper_failed: null,
};

/** Whether the rep fixes `trouble` in macOS's Privacy settings, rather than Atlas's helper. */
export const isPermission = (trouble: KeyTrouble): boolean => PERMISSION[trouble] !== null;

/** The helper's `keys` error as the trouble it means. */
export function troubleOf(error: string): KeyTrouble {
  if (error === "accessibility_denied" || error === "input_monitoring_denied") return error;
  return error === "helper_missing" ? "helper_missing" : "helper_failed";
}

// Dictate's backup chords, tried in order (old Atlas FALLBACK_SUMMON_HOTKEY and its ladder): each
// one Carbon can hold, none macOS keeps or typing sets off.
export const BACKUP_DICTATE: readonly Chord[] = [
  FN_STAND_IN,
  { code: "Space", keycode: 49, modifiers: ["control", "shift"] },
  { code: "KeyD", keycode: 2, modifiers: ["option", "shift"] },
];

/** The first backup that isn't the Compose key's accelerator and `hold` takes; null when none. */
export function pickBackup(
  composeAccelerator: string,
  hold: (accelerator: string) => boolean,
): Chord | null {
  for (const chord of BACKUP_DICTATE) {
    const each = accelerator(chord);
    if (each !== composeAccelerator && hold(each)) return chord;
  }
  return null;
}

/** The keys as Dictate is pressed on them now, for the words that name it: on Linux, which has no
 * helper (docs/adr/2026-12-03-atlas-ships-a-linux-appimage.md), fn is never heard, so Dictate is
 * its backup chord, tapped, and none before main holds one; elsewhere the user's own choice. */
export function dictateKeysNow(
  choices: KeyChoices,
  health: KeysHealth,
  platform: string,
): KeyChoices | null {
  if (platform !== "linux" || choices.dictate !== "fn") return choices;
  return health.backup ? { ...choices, dictate: health.backup, dictateMode: "tap" } : null;
}

/** Dictate's key as Settings, the tray and the notices name it: the key it is pressed on now, or,
 * with none held, the one chosen, which another app then has (`KeysHealth.taken`). */
export const dictateKeyWord = (choices: KeyChoices, health: KeysHealth, platform: string): string =>
  keyNameFor({ key: (dictateKeysNow(choices, health, platform) ?? choices).dictate, platform });

/** A chord as this computer names it: ⌥⇧Space on a Mac, Alt+Shift+Space on Windows. */
export const chordWord = (chord: Chord, platform: string): string =>
  platform === "darwin" ? chordName(chord) : accelerator(chord).replace("Control", "Ctrl");

/** What macOS does on letting go of the globe key, by `AppleFnUsageType`; null for Do Nothing. */
export function globeKeyUse(value: number | null): string | null {
  switch (value) {
    case 0:
      return null;
    case 1:
      return "changes the input source";
    case 2:
      return "opens the emoji picker";
    case 3:
      return "starts Apple's own dictation";
    case null:
    default:
      return "does its own thing";
  }
}

/** What a notice's button does. */
export type KeyFix =
  | { kind: "grant"; grant: "accessibility" | "input_monitoring"; label: string }
  | { kind: "retry"; label: string }
  | { kind: "globe"; label: string }
  /** Opens that key's picker, listening for a new chord (on a Mac and Linux). */
  | { kind: "change"; key: KeyName; label: string };

export interface KeyNotice {
  /** Which key it is about, for the notice's name. */
  key: KeyName;
  title: string;
  body: string;
  fix: KeyFix | null;
}

/** The keys as the rep knows them, for the sentences. */
export interface KeyWords {
  /** "fn", or the chord Dictate is on. */
  dictate: string;
  /** "⌥Space". */
  compose: string;
  platform: string;
}

/** The tap's trouble as the user is told it. Linux has no helper
 * (docs/adr/2026-12-03-atlas-ships-a-linux-appimage.md), so there it is nothing the user can fix,
 * and nothing is said. */
const troubleSaid = (health: KeysHealth, platform: string): KeyTrouble | null =>
  platform === "linux" ? null : health.trouble;

/** Each thing wrong with the keys, in the order the rep should fix them; empty when all is well. */
export function keyNotices(health: KeysHealth, words: KeyWords): KeyNotice[] {
  const notices: KeyNotice[] = [];
  const trouble = troubleSaid(health, words.platform);
  if (trouble) notices.push(troubleNotice(health, trouble, words));
  for (const key of health.taken) {
    const name = key === "dictate" ? words.dictate : words.compose;
    notices.push({
      key,
      title: `Another app uses ${name}.`,
      body: `So ${key === "dictate" ? "Dictate" : "Talk to Atlas"} can't. Change that app's shortcut, or choose another key here.`,
      fix:
        words.platform === "darwin" || words.platform === "linux"
          ? { kind: "change", key, label: "Choose another key" }
          : null,
    });
  }
  if (health.composeAlso && !health.taken.includes("compose"))
    notices.push({
      key: "compose",
      title: `${health.composeAlso} also opens on ${words.compose}.`,
      body: `Each ${words.compose} press starts ${health.composeAlso} as well as Talk to Atlas. Change ${health.composeAlso}'s shortcut, or choose another key here.`,
      fix:
        words.platform === "darwin"
          ? { kind: "change", key: "compose", label: "Choose another key" }
          : null,
    });
  if (health.globeKeyAlso && !health.trouble)
    notices.push({
      key: "dictate",
      title: "Your Mac also uses the globe key.",
      body: `macOS ${health.globeKeyAlso} each time you let go of it, on top of Atlas listening. Set "Press 🌐 key to" to Do Nothing and the key is Atlas's alone.`,
      fix: { kind: "globe", label: "Set the globe key to Do Nothing" },
    });
  return notices;
}

/** The button that opens the Privacy pane a permission trouble waits on. */
function grantFix(trouble: "accessibility_denied" | "input_monitoring_denied"): KeyFix {
  const { grant, pane } = PERMISSION[trouble] ?? { grant: "accessibility", pane: "Accessibility" };
  return { kind: "grant", grant, label: `Open ${pane} settings` };
}

function troubleNotice(health: KeysHealth, trouble: KeyTrouble, words: KeyWords): KeyNotice {
  const mac = words.platform === "darwin";
  const key = words.dictate;
  const meanwhile = health.backup
    ? ` Meanwhile Dictate is on ${chordWord(health.backup, words.platform)}: tap it to start and tap it again to stop.`
    : "";
  const compose = ` ${words.compose} still works as a tap: tap to start, tap again to stop.`;
  switch (trouble) {
    case "accessibility_denied":
      return {
        key: "dictate",
        title: `${key} can't listen yet.`,
        body: `macOS hasn't let ${health.app} watch the keys or type for you. Turn on Accessibility for ${health.app}, then come back.${meanwhile}${compose}`,
        fix: grantFix("accessibility_denied"),
      };
    case "input_monitoring_denied":
      return {
        key: "dictate",
        title: "Atlas needs one more keyboard permission.",
        body: `Hearing a key takes two macOS permissions and ${health.app} has only one. Turn on Input Monitoring for ${health.app}, then come back.${meanwhile}${compose}`,
        fix: grantFix("input_monitoring_denied"),
      };
    case "helper_missing":
      return {
        key: "dictate",
        // Plain words (RULINGS-R5-VERDICT ruling 10): what she can tell is true, not our wiring.
        title: `Atlas can't hear ${key} on this ${mac ? "Mac" : "PC"}.`,
        body: `The small helper Atlas uses to hear ${key} isn't on this ${mac ? "Mac" : "PC"}. Nothing is wrong with your keyboard; reinstalling Atlas puts the helper back.${meanwhile}${compose}`,
        fix: { kind: "retry", label: "Try again" },
      };
    case "helper_failed":
      return {
        key: "dictate",
        title: `Atlas couldn't start listening for ${key}.`,
        body: `Its key helper is on this ${mac ? "Mac" : "PC"} but didn't start. Atlas keeps trying by itself.${meanwhile}${compose}`,
        fix: { kind: "retry", label: "Try again" },
      };
  }
}

/** The Dictate card's line while fn can't be heard and a backup chord stands in; null without one.
 * On Linux fn is never heard and the backup is simply Dictate's key, so it is said only when another
 * app has Alt+Shift+Space and Dictate is on a later one. */
export function backupLine(health: KeysHealth, words: KeyWords): string | null {
  if (!health.backup) return null;
  const backup = chordWord(health.backup, words.platform);
  if (!keysHold(words.platform))
    return sameChord(health.backup, FN_STAND_IN)
      ? null
      : `Another app uses ${chordWord(FN_STAND_IN, words.platform)}, so Dictate is on ${backup}.`;
  return `${words.dictate} can't be heard right now, so Dictate is on ${backup} for now: tap it to start and tap it again to stop.`;
}

/** The capsule's one line when the keys first can't start this launch: what's wrong, the key that
 * works meanwhile, and where the fix is. */
export function keysCapsuleLine(health: KeysHealth, words: KeyWords): string | null {
  const trouble = troubleSaid(health, words.platform);
  if (!trouble) return null;
  const backup = health.backup
    ? `, so Dictate is on ${chordWord(health.backup, words.platform)} for now`
    : "";
  const permission = PERMISSION[trouble];
  const why = permission ? `${health.app} needs ${permission.pane}` : "its helper didn't start";
  return `${words.dictate} can't start Dictate yet: ${why}${backup}. See Settings, Voice and keys`;
}

/** The capsule's line at launch when the keys work but macOS also acts on the globe key. */
export function globeCapsuleLine(health: KeysHealth): string | null {
  if (health.trouble || !health.globeKeyAlso) return null;
  return `macOS also ${health.globeKeyAlso} on every fn press. Settings, Voice and keys can set the globe key to Do Nothing`;
}
