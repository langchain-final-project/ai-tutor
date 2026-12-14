import React, { useEffect, useState } from 'react';
import { createRoot } from 'react-dom/client';
import { ConceptBrowser } from '../../frontend/src/ConceptBrowser';
import { ExamPractice } from '../../frontend/src/ExamPractice';

const send = (message) => window.ReactNativeWebView?.postMessage(JSON.stringify(message));
function reportRoute() { send({ type: 'route', hash: location.hash }); }
window.didgoPracticeBack = () => {
  const zoom = document.querySelector('dialog.concept-zoom[open]');
  if (zoom) { zoom.close(); return; }
  const parts = location.hash.slice(1).split('/');
  if (parts[1] === 'grades' && parts[3]) {
    location.hash = parts[4] === 'answers' ? parts.slice(0, 4).join('/') : parts.slice(0, 3).join('/');
  } else if (parts[1] === 'concepts' && parts[3]) {
    const parent = [...document.querySelectorAll('.concept-breadcrumbs a')].reverse().find(a => {
      const path = a.hash.slice(1).split('/');
      return path[2] === parts[2] && path[3] !== parts[3];
    });
    location.hash = parent?.hash || parts.slice(0, 3).join('/');
  } else send({ type: 'menu' });
};
document.addEventListener('click', event => {
  const link = event.target.closest('a');
  if (!link) return;
  if (link.hash === '#practice') { event.preventDefault(); send({ type: 'menu' }); }
  else if (link.hash === '#practice/concepts' || link.hash === '#practice/grades') {
    event.preventDefault(); send({ type: 'semester' });
  } else if (!link.hash.startsWith('#practice/')) event.preventDefault();
});
function Reader() {
  const [hash, setHash] = useState(location.hash);
  useEffect(() => {
    const changed = () => { setHash(location.hash); reportRoute(); };
    window.addEventListener('hashchange', changed); reportRoute();
    return () => window.removeEventListener('hashchange', changed);
  }, []);
  useEffect(() => {
    // Scroll only when the lesson/paper changes. Number anchors use the web's exact scrolling code.
    const parts = hash.split('/');
    if (parts.length <= 4 || parts[4] === 'answers' && !parts[5]) window.scrollTo(0, 0);
    send({ type: 'ready' });
  }, [hash]);
  return <main>{hash.startsWith('#practice/concepts/') ? <ConceptBrowser /> : <ExamPractice />}</main>;
}
class Guard extends React.Component {
  state = { failed: false };
  static getDerivedStateFromError() { return { failed: true }; }
  componentDidCatch() { send({ type: 'error' }); }
  render() { return this.state.failed ? <p role="alert">내용을 불러오지 못했어요. 상단 뒤로 버튼으로 돌아가 다시 열어 주세요.</p> : this.props.children; }
}
createRoot(document.getElementById('root')).render(<Guard><Reader /></Guard>);
