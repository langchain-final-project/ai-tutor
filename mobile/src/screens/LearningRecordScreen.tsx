import { useCallback, useMemo, useRef, useState } from 'react';
import { ActivityIndicator, BackHandler, ScrollView, Text, View } from 'react-native';
import { router, useFocusEffect, useLocalSearchParams } from 'expo-router';
import { useSession } from '../auth/SessionProvider';
import { StudyHeader } from '../components/StudyHeader';
import { Button, Pill, ui } from '../learning/components';
import { learningRecordsApi } from '../learning/client';
import { notes, scopeLabel, storedSolution, titleOf } from '../learning/model';
import { useRecords } from '../learning/useRecords';
import { readablePlainText } from '../question/math-html';
import { MathText } from '../question/MathText';
import { recordDescription } from '../../../frontend/src/learning-report';
import { reviewQuestions } from '../../../frontend/src/learning-review';
import { ProblemPhoto } from '../question/Photo';
import { questionMessage } from '../question/api';
import type { TutorSnapshot, TutorTurn } from '../question/types';
import { colors } from '../theme';
export function LearningRecordScreen(){
  const {profile}=useSession(); const params=useLocalSearchParams<{id?:string;solution?:string}>();
  const id=Number(params.id);if(!Number.isSafeInteger(id)||id<1)return <View style={ui.page}><StudyHeader title="복습 노트" back={()=>router.back()}/><View style={ui.center}><Text style={ui.body}>문제를 다시 선택해 주세요.</Text></View></View>;
  return <Record key={`${profile?.user_id}:${id}`} id={id} solution={params.solution==='1'}/>;
}
function Record({id,solution}:{id:number;solution:boolean}){
  const {data,refresh,error:recordsError}=useRecords('home');const [session,setSession]=useState<TutorSnapshot|null>(null);const [error,setError]=useState('');const [busy,setBusy]=useState(false);
  const pending=useRef<TutorTurn|null>(null);const lock=useRef(false);const controller=useRef<AbortController|null>(null);
  const [rechecking,setRechecking]=useState(false);
  const load=useCallback(()=>{
    controller.current?.abort();
    const c=new AbortController();controller.current=c;
    setError('');setBusy(true);
    learningRecordsApi.session(id,c.signal).then(s=>{
      if(c.signal.aborted)return;
      setSession(s);
      if(storedSolution(s)) pending.current=null;
      else if(s.pending_request?.intent==='answer'&&s.pending_request.status==='running')
        setError('정답과 풀이를 준비하고 있어요. 잠시 후 저장 상태를 다시 확인해 주세요.');
    }).catch(e=>{if(!c.signal.aborted)setError(questionMessage(e));})
      .finally(()=>{if(!c.signal.aborted)setBusy(false);});
  },[id]);
  useFocusEffect(useCallback(()=>{load();return()=>controller.current?.abort();},[load]));
  useFocusEffect(useCallback(()=>{const sub=BackHandler.addEventListener('hardwareBackPress',()=>{if(solution){router.setParams({solution:''});return true;}return false;});return()=>sub.remove();},[solution]));
  const linked=data?.paths.find(p=>p.source_session_id===id||p.history.some(h=>h.session_id===id));
  const source=session?.id===linked?.source_session_id?session:data?.sessions.find(s=>s.id===linked?.source_session_id)??session;
  const note=source?notes([source],data?.paths??[])[0]:null;
  const stored=useMemo(()=>session?storedSolution(session):null,[session]);
  const questions=useMemo(()=>reviewQuestions(session?.events??[]),[session]);
  async function recheckType(){
    if(lock.current||!session)return;
    lock.current=true;setBusy(true);setRechecking(true);setError('');const signal=controller.current?.signal;
    try{
      const result=await learningRecordsApi.recheckType(id,signal);
      if(!signal?.aborted){setSession(result);void refresh();if(!result.type_match?.selected_type)setError('유형을 확정하지 못했어요. 원본 문제와 인식된 내용을 확인해 주세요.');}
    }catch(e){if(!signal?.aborted)setError(questionMessage(e));}
    finally{lock.current=false;if(!signal?.aborted){setBusy(false);setRechecking(false);}}
  }
  async function show(){
    router.setParams({solution:'1'});
    if(lock.current||!session||stored||!session.is_current||session.can_submit===false)return;
    lock.current=true;setBusy(true);setError('');const signal=controller.current?.signal;
    try{const result=await learningRecordsApi.reveal(id,pending.current,value=>pending.current=value,signal);if(!signal?.aborted){setSession(result);if(storedSolution(result)){pending.current=null;refresh();}else setError(result.pending_request?.status==='running'?'정답과 풀이를 준비하고 있어요. 잠시 후 저장 상태를 다시 확인해 주세요.':'저장된 응답을 확인해 주세요.');}}
    catch(e){if(!signal?.aborted)setError(questionMessage(e));}
    finally{lock.current=false;if(!signal?.aborted)setBusy(false);}
  }
  return <View style={ui.page}><StudyHeader title="복습 노트" back={()=>solution?router.setParams({solution:''}):router.back()}/><ScrollView contentContainerStyle={ui.content}>
    {!!error&&<View style={ui.card}><Text accessibilityRole="alert" style={ui.error}>{error}</Text><Button plain disabled={busy} text={session&&solution?'저장 상태 다시 확인':'다시 불러오기'} onPress={()=>{load();if(session&&solution)void refresh();}}/></View>}
    {!session&&!error?<View style={ui.center}><ActivityIndicator color={colors.navy}/></View>:session&&<>
      {!!recordsError&&<View style={ui.card}><Text style={ui.error}>복습 상태를 불러오지 못했어요.</Text><Button plain text="복습 상태 다시 확인" onPress={refresh}/></View>}<Text style={ui.caption}>{scopeLabel(session,linked)}</Text><Text style={ui.h2}>{readablePlainText(titleOf(session,linked))}</Text><View style={ui.row}><Pill text={!data?'복습 상태 확인 중':note?.status||'저장한 문제'}/><Text style={[ui.caption,{flex:1}]}>{note?.description||recordDescription(session)}</Text></View>
      {(note?.needsTypeReview??!session.type_match?.selected_type)&&session.is_current&&!session.learning_context&&session.attempt_mode==='practice'&&<Button plain text={rechecking?'유형 확인 중…':'유형 다시 확인'} disabled={busy} onPress={()=>{void recheckType();}}/>}
      <View style={ui.card}><Text style={ui.h3}>저장한 문제</Text>{session.input_kind==='photo'&&<ProblemPhoto id={session.submission_id}/>}<View style={ui.math}><MathText text={session.target_text}/></View>{session.source_text!==session.target_text&&<><Text style={ui.caption}>확인한 원문</Text><MathText text={session.source_text}/></>}</View>
      {!!questions.length&&<View style={ui.card}><Text style={ui.h3}>당시 내 질문</Text><MathText text={questions.join('\n\n')}/></View>}
      <Button text="내 손글씨와 튜터 대화 보기" plain onPress={()=>router.navigate({pathname:'/(tabs)/question',params:{session:String(id),origin:'learning',fresh:'',resume:''}})}/>
      <Button text={busy?'정답과 풀이를 불러오고 있어요…':solution?'풀이 접기':'풀이 보기'} plain={solution} disabled={busy} onPress={()=>{if(solution)router.setParams({solution:''});else void show();}}/>
      {solution&&<View style={ui.card}><Text style={ui.h3}>정답과 풀이</Text>{busy?<ActivityIndicator color={colors.navy}/>:stored?<>
        {stored.kind==='verified'?<>
          <View style={ui.math}><Text style={ui.caption}>정답 · 확인된 나의 풀이</Text><MathText text={stored.answer}/></View>
          <MathText text={stored.steps}/>
          {!!stored.checks.length&&<><Text style={ui.h3}>검산·보조 계산</Text><MathText text={stored.checks}/></>}
          {!!stored.explanation&&<><Text style={ui.h3}>저장된 해설</Text><MathText text={stored.explanation}/></>}
          {!!stored.text&&<><Text style={ui.caption}>당시 선생님의 확인</Text><MathText text={stored.text}/></>}
        </>:<MathText text={stored.text}/>}
        <Text style={ui.caption}>저장된 풀이 기록이에요. 내용을 확인한 것만으로 복습이 완료되지는 않아요.</Text>
      </>:<><Text style={ui.body}>{session.is_current&&session.can_submit!==false?'아직 정답·풀이가 저장되지 않았어요.':'이 문제에는 저장된 정답·풀이가 없어요.'}</Text>{session.is_current&&session.can_submit!==false&&<><Text style={ui.caption}>정답을 요청하면 기존 튜터의 도움을 받은 기록으로 남아요.</Text><Button text="정답과 풀이 불러오기" onPress={()=>{void show();}}/></>}</>}</View>}
    </>}
  </ScrollView></View>;
}
