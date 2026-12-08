import { useCallback, useRef, useState } from 'react';
import { AppState } from 'react-native';
import { useFocusEffect } from 'expo-router';
import { useSession } from '../auth/SessionProvider';
import { questionMessage } from '../question/api';
import { learningRecordsApi } from './client';
import type { LearningRecords } from './api';
export function useRecords() {
  const { profile }=useSession(); const owner=profile?.user_id;
  const [result,setResult]=useState<{owner?:string;data?:LearningRecords;error?:string}>({});
  const [now,setNow]=useState(()=>Date.now());const [refreshing,setRefreshing]=useState(false); const ticket=useRef(0); const controller=useRef<AbortController|null>(null);
  const load=useCallback(async (signal:AbortSignal) => {
    const current=++ticket.current;
    try { const data=await learningRecordsApi.list(signal); if(!signal.aborted&&current===ticket.current){setResult({owner,data});setNow(Date.now());} }
    catch(e){if(!signal.aborted&&current===ticket.current)setResult(previous=>({owner,data:previous.owner===owner?previous.data:undefined,error:questionMessage(e)}));}
    finally{if(!signal.aborted&&current===ticket.current)setRefreshing(false);}
  },[owner]);
  useFocusEffect(useCallback(()=>{const c=new AbortController();controller.current=c;void load(c.signal);const sub=AppState.addEventListener('change',state=>{if(state==='active')void load(c.signal);});return()=>{c.abort();sub.remove();};},[load]));
  const refresh=()=>{if(controller.current&&!controller.current.signal.aborted){setRefreshing(true);void load(controller.current.signal);}};
  return {now,data:result.owner===owner?result.data:undefined,error:result.owner===owner?result.error:undefined,refreshing,refresh};
}
