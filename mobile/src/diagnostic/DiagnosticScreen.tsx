import { router } from 'expo-router';
import { useEffect, useState } from 'react';
import { ActivityIndicator, Image, Pressable, ScrollView, StyleSheet, Text, TextInput, View } from 'react-native';
import { api } from '../api';
import { useDiagnostic } from './client';
import { MathText } from '../question/MathText';
import { colors, fonts } from '../theme';
function Figure({ id, revision }: {id: string; revision: number}) {
  const [uri,setUri] = useState<string | null>(null); const [failed,setFailed] = useState(false);
  useEffect(() => {
    let live=true; const reader=new FileReader();
    api.photo(`/diagnostics/${id}/image`).then(blob => {
      if (!live) return;
      reader.onload=() => {if(live)setUri(String(reader.result));};
      reader.onerror=() => {if(live)setFailed(true);};
      reader.readAsDataURL(blob);
    }).catch(() => {if(live)setFailed(true);});
    return () => {live=false; if(reader.readyState===1)reader.abort();};
  },[id,revision]);
  return failed ? <Text style={styles.error}>그림을 불러오지 못했어요. 기록을 새로고침해 주세요.</Text>
    : uri ? <Image source={{uri}} resizeMode="contain" style={{width:'100%',height:320}} accessibilityLabel="문제 원본 그림"/> : <ActivityIndicator/>;
}
export function DiagnosticScreen({ assessment, concept }: { assessment?: string; concept?: string }) {
  const flow=useDiagnostic(api, assessment); const s=flow.active;
  const focus = s?.remediation?.concepts.find(entry => entry.concept_id === concept);
  const current = s?.current;
  const fromAnotherConcept = focus && current && !(current.concept_ids?.includes(focus.concept_id)
    ?? focus.type_codes.includes(current.type_code));
  const button=(label:string,action:()=>void,disabled=false) => <Pressable accessibilityRole="button" disabled={flow.busy||disabled} onPress={action} style={[styles.button,(flow.busy||disabled)&&styles.disabled]}><Text style={styles.buttonText}>{label}</Text></Pressable>;
  return <ScrollView contentContainerStyle={styles.content} keyboardShouldPersistTaps="handled">
    <Text accessibilityRole="header" style={styles.heading}>{assessment ? '추천 문제 연습' : '진단평가 보충 학습'}</Text>
    <Text style={styles.text}>틀린 유형의 새 문제를 연습해요. 유형별로 3문제를 연속으로 맞히면 완료돼요.</Text>
    {!!flow.error&&<Text accessibilityRole="alert" style={styles.error}>{flow.error}</Text>}
    {flow.busy&&<ActivityIndicator color={colors.navy}/>}
    {button('기록 새로고침',()=>void flow.refresh())}
    {assessment && button('보충 학습 목록', () => router.setParams({ assessment: '', concept: '' }))}
    {!s && !assessment ? <>
      {!flow.busy&&!flow.error&&!flow.records.length&&<Text style={styles.text}>진단평가를 마치면 보충할 유형이 여기에 나타나요.</Text>}
      {flow.records.map(record=><View key={record.id} style={styles.card}>
        <Text style={styles.title}>{record.remediation ? '레벨테스트 · ' : ''}중{record.grade}-{record.semester}</Text>
        <Text style={styles.text}>{record.types.filter(t=>t.completed).length}/{record.types.length}개 유형 완료</Text>
        {button(record.phase==='completed'?'완료 기록 보기':'이어서 보충하기',()=>flow.select(record))}
      </View>)}
    </> : s && <>
      {assessment
        ? button('테스트 결과로 돌아가기', () => router.navigate({
          pathname: '/(tabs)/level-test', params: { round: assessment, from: 'learning' },
        }))
        : button('목록으로',()=>flow.select(null))}
      {focus && <Text style={styles.title}>{focus.title}</Text>}
      {s.types.filter(type => !focus || focus.type_codes.includes(type.code)).map(t=><View key={t.code} style={styles.card}><Text style={styles.title}>{t.name}</Text>
        <Text style={styles.text}>{t.completed?'보충 완료':`목표 수준 ${t.level} · 연속 정답 ${t.streak}/3`}</Text></View>)}
      {!!s.coverage.unsupported_types.length&&<Text style={styles.text}>자동 채점 미지원 유형은 보류 중이에요. 지원되는 유형의 완료와 구분해요.</Text>}
      {s.last_result&&<Text accessibilityLiveRegion="polite" style={styles.title}>
        {s.last_result.correct?'정답이에요.':'틀렸어요. 다음 문제에서 다시 연습해요.'}
        {!focus && ` 연속 정답 ${s.last_result.streak}/3`}
      </Text>}
      {s.last_result && s.remediation && button('내 학습에서 진도 보기', () => router.navigate({
        pathname: '/(tabs)/learning', params: { view: 'level-test' },
      }))}
      {s.phase==='completed'?<Text style={styles.title}>지원되는 유형의 보충 학습을 모두 마쳤어요.</Text>:s.current?<View key={s.current.id} style={styles.card}>
        {fromAnotherConcept && <Text style={styles.text}>이전에 열어 둔 문제를 먼저 풀 수 있어요.</Text>}
        <Text style={styles.title}>{s.current.type_name}</Text>
        <Text style={styles.text}>{s.current.diagnostic_difficulty?.effective_level==null?'같은 유형의 새 문제 · 난이도 등급 미확정':`연습 수준 ${s.current.diagnostic_difficulty.effective_level}`}</Text>
        <MathText text={s.current.question_text}/>
        {s.current.geometry_image&&<Figure key={`${s.id}:${s.revision}`} id={s.id} revision={s.revision}/>}
        <Text style={styles.text}>답</Text><TextInput accessibilityLabel="문제의 답" value={flow.answer} onChangeText={flow.setAnswer} editable={!flow.busy&&!flow.retrying} maxLength={1000} style={styles.input} autoCapitalize="none" autoCorrect={false}/>
        {button(flow.retrying?'같은 답 다시 전송':'답 제출',()=>void flow.submit(),!flow.answer.trim())}
      </View>:s.phase==='remediation'?<>
        {!!s.blocked_reason&&<Text style={styles.text}>{s.blocked_reason}</Text>}
        {focus?.status === 'practiced' && <Text style={styles.text}>이 개념의 추천 연습을 마쳤어요.</Text>}
        {button(s.blocked_reason ? '새 문항 다시 확인' : focus?.status === 'practiced' ? '다른 개념 연습' :
          s.last_result ? '다음 문제 풀기' : assessment ? '추천 문제 열기' : '다음 문제 풀기',
          () => void flow.next(focus && focus.status !== 'practiced' ? focus.concept_id : undefined))}
      </>:null}
    </>}
  </ScrollView>;
}
const styles=StyleSheet.create({
 content:{padding:22,gap:16,paddingBottom:45,backgroundColor:colors.white},heading:{fontFamily:fonts.bold,fontSize:24,color:colors.navy},
 title:{fontFamily:fonts.bold,fontSize:17,color:colors.navy},text:{fontFamily:fonts.regular,fontSize:14,lineHeight:24,color:colors.text},
 card:{borderWidth:1,borderColor:colors.border,borderRadius:20,padding:20,gap:16,backgroundColor:colors.background},
 button:{backgroundColor:colors.yellow,borderRadius:16,padding:15,alignItems:'center'},buttonText:{fontFamily:fonts.bold,color:colors.navy,fontSize:15},
 input:{borderWidth:1,borderColor:colors.border,borderRadius:12,padding:14,color:colors.navy,fontSize:17,backgroundColor:colors.white},
 error:{fontFamily:fonts.regular,color:colors.error,lineHeight:24},disabled:{opacity:.5},
});
