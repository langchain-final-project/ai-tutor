import type { PracticeMode, Semester, StorageValues } from './model';
import type { PracticeContent } from './content';
export function scriptJson(value: unknown) { return JSON.stringify(value).replace(/</g, '\\u003c').replace(/\u2028/g, '\\u2028').replace(/\u2029/g, '\\u2029'); }
export function practiceHtml(mode: PracticeMode, semester: Semester, content: PracticeContent, storage: StorageValues, js: string, css: string, initialHash?: string) {
  return `<!doctype html><html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta http-equiv="Content-Security-Policy" content="default-src 'none';script-src 'unsafe-inline';style-src 'unsafe-inline';font-src data:;img-src data:;connect-src 'none';object-src 'none';base-uri 'none';form-action 'none'"><title>딛고 단원 연습</title><style>${css.replace(/<\/style/gi, '<\\/style')}</style></head><body><div id="root"></div><script>
  const bundle=${scriptJson(content)};
  function images(v){if(Array.isArray(v))return v.map(images);if(v&&typeof v==='object')return Object.fromEntries(Object.entries(v).map(([k,x])=>[k,images(x)]));return typeof v==='string'&&bundle.assets[v]?bundle.assets[v]:v;}
  window.__DIDGO_PRACTICE_DATA=images(bundle.data);
  const saved=${scriptJson(storage)};
  window.__DIDGO_STORAGE={getItem:k=>saved[k]??null,setItem:(k,v)=>{saved[k]=String(v);window.ReactNativeWebView?.postMessage(JSON.stringify({type:'storage',values:{[k]:saved[k]}}));}};
  location.replace(${scriptJson(initialHash ?? `#practice/${mode}/${semester}`)});
  window.addEventListener('error',()=>window.ReactNativeWebView?.postMessage(JSON.stringify({type:'error'})));
  </script><script>${js.replace(/<\/script/gi, '<\\/script')}</script></body></html>`;
}
