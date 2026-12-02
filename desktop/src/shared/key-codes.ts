// Physical Windows scan codes and virtual key codes for the browser's key positions.
const ROWS = [
  "Digit1 Digit2 Digit3 Digit4 Digit5 Digit6 Digit7 Digit8 Digit9 Digit0 Minus Equal",
  "KeyQ KeyW KeyE KeyR KeyT KeyY KeyU KeyI KeyO KeyP BracketLeft BracketRight",
  "KeyA KeyS KeyD KeyF KeyG KeyH KeyJ KeyK KeyL Semicolon Quote",
  "KeyZ KeyX KeyC KeyV KeyB KeyN KeyM Comma Period Slash",
];
export const WINDOWS_SCAN: Record<string, number> = Object.fromEntries(
  ROWS.flatMap((row, group) =>
    row
      .split(" ")
      .map((code, at) => [code, (group === 0 ? 2 : group === 1 ? 16 : group === 2 ? 30 : 44) + at]),
  ),
);
Object.assign(WINDOWS_SCAN, {
  Space: 57,
  Backquote: 41,
  Backslash: 43,
  IntlBackslash: 86,
  Enter: 28,
  Tab: 15,
  Backspace: 14,
  ArrowLeft: 75,
  ArrowRight: 77,
  ArrowUp: 72,
  ArrowDown: 80,
  Home: 71,
  End: 79,
  PageUp: 73,
  PageDown: 81,
  Insert: 82,
  Delete: 83,
  ...Object.fromEntries(
    Array.from({ length: 20 }, (_v, at) => [
      `F${at + 1}`,
      at < 10 ? 59 + at : at < 12 ? 87 + at - 10 : 100 + at - 12,
    ]),
  ),
});
const VK: Record<string, number> = {
  Space: 32,
  Tab: 9,
  Enter: 13,
  Backspace: 8,
  Delete: 46,
  Insert: 45,
  Home: 36,
  End: 35,
  PageUp: 33,
  PageDown: 34,
  ArrowLeft: 37,
  ArrowUp: 38,
  ArrowRight: 39,
  ArrowDown: 40,
  Semicolon: 186,
  Equal: 187,
  Comma: 188,
  Minus: 189,
  Period: 190,
  Slash: 191,
  Backquote: 192,
  BracketLeft: 219,
  Backslash: 220,
  BracketRight: 221,
  Quote: 222,
  IntlBackslash: 226,
};
export function windowsKey(code: string): number {
  if (/^Key[A-Z]$/.test(code)) return code.charCodeAt(3);
  if (/^Digit[0-9]$/.test(code)) return code.charCodeAt(5);
  if (/^F\d+$/.test(code)) return 111 + Number(code.slice(1));
  return VK[code] ?? 0;
}
export const extendedKey = (code: string): boolean =>
  /^(Arrow|Home|End|Page|Insert|Delete)/.test(code);
