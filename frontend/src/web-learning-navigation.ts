import { isPracticeSemester, type PracticeSemester } from './practice-navigation';
export type LearningView = 'analysis' | 'notes' | 'record' | 'growth' | 'tests';
export type LearningRoute = {
  view: LearningView; id?: number; solution: boolean; invalidRecord: boolean;
  semester: 'all' | 'unknown' | PracticeSemester; guide: 'next' | 'continue' | 'today';
  fromGrowth: boolean; type?: string;
};
export function readLearningLocation(hash: string): LearningRoute {
  const [path, query] = hash.replace(/^#/, '').split('?');
  const [, tab, token, page] = path.split('/');
  const params = new URLSearchParams(query);
  const term = params.get('semester'), guide = params.get('guide'), type = params.get('type');
  const notebook = tab === 'notes' || tab === 'mistakes';
  const valid = !!token && /^[1-9]\d*$/.test(token) && Number.isSafeInteger(Number(token));
  return {
    view: notebook ? token ? 'record' : 'notes' : tab === 'growth' || tab === 'tests' ? tab : 'analysis',
    id: notebook && valid ? Number(token) : undefined, solution: page === 'solution',
    invalidRecord: notebook && !!token && !valid,
    semester: term === 'unknown' || isPracticeSemester(term) ? term : 'all',
    guide: guide === 'today' || guide === 'continue' ? guide : 'next',
    fromGrowth: params.get('from') === 'growth',
    type: type && /^(?:[789][12]\d{5}|unknown)$/.test(type) ? type : undefined,
  };
}
export function notesHref(semester: LearningRoute['semester'] = 'all') {
  return '#history/notes' + (semester === 'all' ? '' : `?semester=${semester}`);
}
export function growthHref(type?: string) {
  return '#history/growth' + (type ? `?type=${encodeURIComponent(type)}` : '');
}
export function noteHref(id: number, route: Pick<LearningRoute,'semester'|'fromGrowth'|'type'>, solution = false) {
  if (!Number.isSafeInteger(id) || id < 1) throw new Error('Invalid record ID');
  const query = new URLSearchParams();
  if (route.semester !== 'all') query.set('semester', route.semester);
  if (route.fromGrowth) query.set('from', 'growth');
  if (route.type) query.set('type', route.type);
  return `#history/notes/${id}${solution ? '/solution' : ''}${query.size ? '?' + query : ''}`;
}
export function recordBackHref(route: LearningRoute) {
  return route.fromGrowth ? growthHref(route.type) : notesHref(route.semester);
}
