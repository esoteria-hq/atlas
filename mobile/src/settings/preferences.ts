export function spendCap(input: string) {
  const value = input.trim();
  if (!value) return null;
  if (
    !/^\d+(?:\.\d{1,2})?$/.test(value) ||
    Number(value) <= 0 ||
    !Number.isFinite(Number(value))
  )
    throw new Error(
      "Enter a positive dollar amount with up to two decimals, or clear the field for no limit.",
    );
  return Number(value);
}
export function writing(start: string, end: string, limit: string) {
  const time = /^(?:[01]\d|2[0-3]):[0-5]\d$/;
  if ((start || end) && (!time.test(start) || !time.test(end)))
    throw new Error(
      "Enter both times in 24-hour format, such as 09:00 and 18:00.",
    );
  if (limit && (!/^\d+$/.test(limit) || Number(limit) > 100))
    throw new Error("Choose a daily total from 0 to 100.");
  return {
    hours: start ? { start, end } : null,
    notifications_a_day: limit ? Number(limit) : null,
  };
}

export function setupFor(
  use: import("../../../desktop/src/contract/generated").ModelUse,
  empty: boolean,
  hasCalendar: boolean,
  dismissed: boolean,
) {
  if (use === "needs-key" || use === "key-refused") return "provider";
  if (!empty || hasCalendar) return null;
  return dismissed ? "ready" : "apps";
}
