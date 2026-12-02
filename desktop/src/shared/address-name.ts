// The calendar's name for an attendee's address, where main and the main window both need it.

/** "dana.kim@keelmarine.com" is "Dana Kim"; a name already ("Priya Shah") stays one. */
export function nameOfAddress(address: string): string {
  const at = address.indexOf("@");
  return (at > 0 ? address.slice(0, at) : address)
    .split(/[._-]+/)
    .filter(Boolean)
    .map((w) => (w[0] ?? "").toUpperCase() + w.slice(1))
    .join(" ")
    .trim();
}
