const STAMP = /(20\d{2})[-_.]?(\d{2})[-_.]?(\d{2})[T _-]?(\d{2})[-_.:h]?(\d{2})(?:[-_.:m]?(\d{2}))?(?!\d)/;

/** "VSKP_20261230_101500.wav" -> "2026-12-30T10:15:00" for a date and time field; "" when there is none. */
export function timeInName(name: string): string {
  const m = STAMP.exec(name);
  if (!m) return '';
  const text = `${m[1]}-${m[2]}-${m[3]}T${m[4]}:${m[5]}:${m[6] ?? '00'}`;
  const at = new Date(text);
  // 31 February would silently become 3 March.
  return !Number.isNaN(at.getTime()) && at.getDate() === Number(m[3]) && at.getMonth() + 1 === Number(m[2]) ? text : '';
}

/** Letters directly before the date are taken as the station code. */
export function stationInName(name: string): string {
  return timeInName(name) ? (/^([A-Za-z]{2,10})[-_ ]+20\d{2}/.exec(name)?.[1] ?? '').toUpperCase() : '';
}
