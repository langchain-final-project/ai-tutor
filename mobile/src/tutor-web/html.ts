import {scriptJson} from '../practice/html.ts';
import type {TutorValues} from './storage';
export function tutorHtml(config:{userId:string;hash:string;storage:TutorValues},js:string,css:string){
  return `<!doctype html><html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta http-equiv="Content-Security-Policy" content="default-src 'none';script-src 'unsafe-inline';style-src 'unsafe-inline';font-src data:;img-src data: blob:;media-src blob:;connect-src 'none';object-src 'none';base-uri 'none';form-action 'none'"><title>딛고 튜터</title><style>${css.replace(/<\/style/gi,'<\\/style')}</style></head><body><div id="root"></div><script>window.__DIDGO_TUTOR_CONFIG=${scriptJson(config)};</script><script>${js.replace(/<\/script/gi,'<\\/script')}</script></body></html>`;
}
