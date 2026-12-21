import { conceptLocation } from '../../../frontend/src/concept-location.ts';
import type { Semester } from '../practice/model';
export type WebFilePart = { field: string; name?: string; mime?: string; data?: string; text?: string };
export type WebFetchRequest = { id: string; type: 'fetch'; path: string; method: 'GET'|'POST'|'PATCH'|'DELETE'; headers: Record<string,string>; body?: string; parts?: WebFilePart[] };
export const tutorWebOrigin = 'https://didgo.tutor.local';
// 앱 인증 정보가 임의의 주소로 전달되지 않도록 내장 화면의 학생 API 경로만 허용
export function studentApiPath(value: string): string | null {
  try {
    const url = new URL(value,tutorWebOrigin);
    if (url.origin !== tutorWebOrigin || url.username || url.password || url.hash || !url.pathname.startsWith('/api/')) return null;
    const path = url.pathname.slice(4);
    if (!/^\/(?:submissions|ocr-jobs|tutor-sessions|tutor-types|learning-paths|mobile\/learning-records|me)(?:\/|$)/.test(path)) return null;
    if (/%(?:2f|5c|2e)|\\|\.\./i.test(path) || path.includes('//')) return null;
    return path+url.search;
  } catch { return null; }
}
export function webFetchRequest(value: unknown): WebFetchRequest | null {
  if (!value || typeof value !== 'object') return null;
  const v=value as Record<string,unknown>;
  if (v.type!=='fetch' || typeof v.id!=='string' || !/^[\w-]{1,100}$/.test(v.id) || typeof v.path!=='string' || !studentApiPath(v.path) ||
    typeof v.method!=='string' || !['GET','POST','PATCH','DELETE'].includes(v.method)) return null;
  if (v.body!==undefined && (typeof v.body!=='string' || v.body.length>12*1024*1024)) return null;
  // WebView가 인증 정보를 덮어쓸 수 없도록 형식 관련 헤더만 전달
  const headers:Record<string,string>={};
  if (v.headers && typeof v.headers==='object') for (const [key,value] of Object.entries(v.headers)) {
    if (['accept','content-type'].includes(key.toLowerCase()) && typeof value==='string' && value.length<200) headers[key.toLowerCase()]=value;
  }
  let parts:WebFilePart[]|undefined;
  if (v.parts!==undefined) {
    if (!Array.isArray(v.parts) || v.parts.length>12 || v.body!==undefined) return null;
    parts=[];
    for (const part of v.parts) {
      if (!part || typeof part.field!=='string' || !/^[\w-]{1,60}$/.test(part.field)) return null;
      if (typeof part.text==='string' && part.text.length<=24000) parts.push({field:part.field,text:part.text});
      else if (typeof part.name==='string' && part.name.length<=255 && typeof part.mime==='string' && /^(?:image\/(?:jpeg|png|webp)|audio\/(?:webm|mp4|ogg|mpeg|wav))(?:;[\w=.-]+)?$/.test(part.mime) &&
        typeof part.data==='string' && part.data.length<=42*1024*1024 && /^[A-Za-z0-9+/]*={0,2}$/.test(part.data)) parts.push({field:part.field,name:part.name,mime:part.mime,data:part.data});
      else return null;
    }
  }
  return {id:v.id,type:'fetch',path:v.path,method:v.method as WebFetchRequest['method'],headers,body:v.body as string|undefined,parts};
}
export function base64Bytes(value:string):Uint8Array {
  const decoded=atob(value),bytes=new Uint8Array(decoded.length);
  for(let i=0;i<decoded.length;i++)bytes[i]=decoded.charCodeAt(i);
  return bytes;
}
export function bytesBase64(bytes:Uint8Array):string {
  let binary='';for(let i=0;i<bytes.length;i+=8192)binary+=String.fromCharCode(...bytes.subarray(i,i+8192));
  return btoa(binary);
}
export type TutorWebRoute = { kind:'tutor'; session?:number; submission?:number; origin?:'today'|'continue'|'learning'; fresh?:boolean }
  | { kind:'concept'; hash:string; semester:Semester }
  | { kind:'native'; path:'/'|'today'|'continue'|'learning'|'practice'|'diagnostic'|'level-test'|'learning-record'; id?:string };
export function tutorWebRoute(href:string):TutorWebRoute|null {
  try {
    const url=new URL(href,tutorWebOrigin);if(url.origin!==tutorWebOrigin)return null;
    const hash=url.hash.slice(1),[route,query='']=hash.split('?'),params=new URLSearchParams(query);
    const origin=params.get('origin');
    const from=origin==='today'||origin==='continue'||origin==='learning'?origin:undefined;
    if(url.pathname==='/review' && /^\d+$/.test(url.searchParams.get('submission')??''))return {kind:'tutor',submission:Number(url.searchParams.get('submission'))};
    if(route==='tutor/new'||route==='question')return {kind:'tutor',fresh:true};
    const tutor=/^tutor\/(\d+)$/.exec(route);if(tutor)return {kind:'tutor',session:Number(tutor[1]),origin:from};
    const source=/^tutor\/from-submission\/(\d+)$/.exec(route);if(source)return {kind:'tutor',submission:Number(source[1]),origin:from};
    if(route==='home/today')return {kind:'native',path:'today'};
    if(route==='home/continue')return {kind:'native',path:'continue'};
    if(route.startsWith('history/'))return {kind:'native',path:'learning'};
    if(route.startsWith('practice/concepts/')){
      const [, , semester, lesson, concept, session, ...rest] = route.split('/');
      if (concept) {
        const hash = conceptLocation(concept);
        if (!hash || hash.split('/')[2] !== semester || hash.split('/')[3] !== lesson ||
            rest.length || (session !== undefined && !/^[1-9][0-9]*$/.test(session))) return null;
        return { kind:'concept', hash, semester:semester as Semester };
      }
    }
    if(route.startsWith('practice'))return {kind:'native',path:'practice'};
    if(route.startsWith('diagnostic'))return {kind:'native',path:'diagnostic'};
    if(route.startsWith('level-test'))return {kind:'native',path:'level-test'};
    if(!route||route==='home')return {kind:'native',path:'/'};
    return null;
  }catch{return null;}
}
