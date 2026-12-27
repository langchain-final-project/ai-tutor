const paths = {
  diagnostic: <><rect x="4" y="3" width="16" height="18" rx="3"/><path d="m8 12 3 3 5-6"/></>,
  plus: <path d="M5 12h14M12 5v14"/>,
  minus: <path d="M5 12h14"/>,
  keyboard: <><rect x="2" y="5" width="20" height="14" rx="3"/><path d="M6 9h.1M10 9h.1M14 9h.1M18 9h.1M6 12h.1M10 12h.1M14 12h.1M18 12h.1M8 15h8"/></>,
  pen: <><path d="m15 4 5 5M4 20l4-1 12-12a2 2 0 0 0-5-3L3 16l-1 5z"/></>,
  eraser: <><path d="m8 19-5-5a2 2 0 0 1 0-3l8-8a2 2 0 0 1 3 0l7 7a2 2 0 0 1 0 3l-6 6H8ZM8 7l10 10M13 19h8"/></>,
  hand: <path d="M8 12V5a1.5 1.5 0 0 1 3 0v6-7a1.5 1.5 0 0 1 3 0v7-5a1.5 1.5 0 0 1 3 0v6-3a1.5 1.5 0 0 1 3 0v7c0 4-3 6-6 6h-2c-2 0-4-1-5-3l-4-6a1.5 1.5 0 0 1 2-2l3 3"/>,
  undo: <><path d="M9 5 3 11l6 6M3 11h11a6 6 0 0 1 6 6v2"/></>,
  redo: <><path d="m15 5 6 6-6 6M21 11H10a6 6 0 0 0-6 6v2"/></>,
  expand: <path d="M9 3H3v6M15 3h6v6M3 15v6h6M21 15v6h-6"/>,
  'image-plus': <><path d="M14 3H5a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2v-9M3 17l6-6 5 5 3-3 4 4M19 1v6m-3-3h6"/><circle cx="8" cy="7" r="1"/></>,
  home: <><path d="m3 10 9-7 9 7v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/><path d="M9 21v-8h6v8"/></>,
  tutor: <><path d="M21 11.5a9 9 0 0 1-9 9 10 10 0 0 1-4-.8L3 21l1.3-5A9 9 0 1 1 21 11.5Z"/><path d="M9.5 9a2.5 2.5 0 1 1 4 2c-1 .6-1.5 1.2-1.5 2"/><path d="M12 16h.01"/></>,
  practice: <><path d="M12 5c-3-2-6-2-9-1v15c3-1 6-1 9 1 3-2 6-2 9-1V4c-3-1-6-1-9 1Z"/><path d="M12 5v15"/></>,
  history: <><path d="M17 4H5v17h14V10M8 9h4M8 13h3M8 17h7"/><path d="m13 9 6-6 2 2-6 6-3 1 1-3Z"/></>,
  'level-test': <><rect x="5" y="4" width="14" height="17" rx="2"/><path d="M9 8h6m-6 5 2 2 4-4m-6 7h6"/></>,
  calendar: <><rect x="4" y="5" width="16" height="16" rx="3"/><path d="M8 3v4M16 3v4M4 10h16m-12 5 2 2 5-4"/></>,
  settings: <><path d="m9 3-.6 2.2-2 .9-2.1-.8-2 3.4 1.6 1.5v2.4L2.3 14l2 3.5 2.1-.8 2 .9.6 2.4h4l.6-2.4 2-.9 2.1.8 2-3.5-1.6-1.4v-2.4l1.6-1.5-2-3.4-2.1.8-2-.9L13 3z"/><circle cx="11" cy="11.5" r="3"/></>,
  chevron: <path d="m9 6 6 6-6 6"/>,
  arrow: <path d="M4 12h16m-5-5 5 5-5 5"/>,
  refresh: <path d="M20.5 10a8.7 8.7 0 0 0-14.7-4.2L3 8.5m0-5v5h5m-4.5 5.5a8.7 8.7 0 0 0 14.7 4.2l2.8-2.7m0 5v-5h-5"/>,
  check: <path d="m4.5 12 5 5 10-10"/>,
  resume: <><path d="M3 11a9 9 0 1 1 3 8M3 4v7h7"/><path d="M12 7v5l3 2"/></>,
};
export type StudentIconName = keyof typeof paths;
export function StudentIcon({ name }: { name: StudentIconName }) {
  return <svg className="student-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.65" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">{paths[name]}</svg>;
}
