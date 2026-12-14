import { useCallback, useEffect, useRef, useState } from 'react';
import { ApiError } from './auth';
import { homeApi } from './student-home-api';
import type { HomeRecords } from './student-home-model';
export function useLearningRecords(loginUrl: string, userId: string) {
  const [data,setData] = useState<HomeRecords|null>(null), [error,setError] = useState('');
  const [loading,setLoading] = useState(true), [now,setNow] = useState(Date.now);
  const controller = useRef<AbortController|null>(null);
  const refresh = useCallback(() => {
    controller.current?.abort(); const request = new AbortController(); controller.current = request;
    setLoading(true); setError('');
    homeApi.records(request.signal, 'summary').then(result => {
      if (!request.signal.aborted) {setData(result);setNow(Date.now());}
    }).catch(e => {
      if (request.signal.aborted) return;
      if (e instanceof ApiError && e.status === 401) location.replace(loginUrl);
      else setError('학습 기록을 불러오지 못했어요. 연결 상태를 확인한 뒤 다시 시도해 주세요.');
    }).finally(() => {if (!request.signal.aborted) {controller.current=null;setLoading(false);}});
  },[loginUrl,userId]);
  useEffect(() => {
    refresh();
    const visible = () => {if (!document.hidden && !controller.current) refresh();};
    window.addEventListener('focus',visible);document.addEventListener('visibilitychange',visible);
    const timer = window.setInterval(() => setNow(Date.now()),60000);
    return () => {controller.current?.abort();window.removeEventListener('focus',visible);document.removeEventListener('visibilitychange',visible);window.clearInterval(timer);};
  },[refresh]);
  return {data,error,loading,now,refresh};
}
