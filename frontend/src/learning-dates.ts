// 시간대 없는 SQLite UTC 값과 ISO 시각을 모두 한국 날짜로 환산
export const recordTimestamp = (value: string) =>
  /^\d{4}-\d\d-\d\d[ T]\d\d:\d\d(?::\d\d(?:\.\d+)?)?$/.test(value)
    ? value.replace(' ', 'T') + 'Z' : value;
export const studyTimestamp = (value?: string | null) => value ? Date.parse(recordTimestamp(value)) : NaN;
export function dateKey(value: string | number) {
  const at = typeof value === 'number' ? value : studyTimestamp(value);
  return Number.isFinite(at) ? new Date(at + 9 * 3600000).toISOString().slice(0, 10) : '';
}
const label = new Intl.DateTimeFormat('ko-KR', { timeZone:'Asia/Seoul', month:'long', day:'numeric' });
export function formatRecordDate(value?: string | null) {
  const at = studyTimestamp(value);
  return Number.isFinite(at) ? label.format(at) : '';
}
export function weekDays(now = Date.now()) {
  const midday = new Date(dateKey(now) + 'T12:00:00+09:00');
  const weekday = (midday.getUTCDay() + 6) % 7;
  return ['월','화','수','목','금','토','일'].map((label,i) => ({
    label, date: dateKey(midday.getTime() + (i - weekday) * 86400000),
  }));
}
