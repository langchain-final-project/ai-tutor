import { exhaustedPractice, practiceDifficulty, practiceUnavailable, unsupportedPractice } from '../../../frontend/src/level-remediation';
import { router, useFocusEffect } from 'expo-router';
import { useCallback, useEffect, useState } from 'react';
import { ActivityIndicator, BackHandler, Image, KeyboardAvoidingView, Platform, Pressable, ScrollView, StyleSheet, Text, TextInput, View } from 'react-native';
import { api } from '../api';
import { useDiagnostic } from './client';
import { readablePlainText } from '../question/math-html';
import { MathText } from '../question/MathText';
import { colors, fonts } from '../theme';
import { StudyHeader } from '../components/StudyHeader';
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
export function DiagnosticScreen({ assessment, concept, typeCode }: { assessment?: string; concept?: string; typeCode?: string }) {
  const flow=useDiagnostic(api, assessment, concept, typeCode); const s=flow.active;
  const focus = s?.remediation?.concepts.find(entry => entry.concept_id === concept);
  const selectedType = s?.types.find(type => type.code === typeCode);
  const wrongType = Boolean(typeCode && s?.current && s.current.type_code !== typeCode);
  const current = s?.current;
  const unavailable = practiceUnavailable(s?.remediation, s?.blocked_reason, concept, typeCode);
  const fromAnotherConcept = focus && current && !(current.concept_ids?.includes(focus.concept_id)
    ?? focus.type_codes.includes(current.type_code));
  const back = useCallback(() => {
    if (assessment) router.navigate({pathname:'/(tabs)/level-test',params:{round:assessment,from:'learning'}});
    else router.navigate({pathname:'/(tabs)/learning',params:{view:'level-test'}});
  }, [assessment]);
  useFocusEffect(useCallback(() => {
    const listener=BackHandler.addEventListener('hardwareBackPress',()=>{back();return true;});
    return () => listener.remove();
  },[back]));
  const button=(label:string,action:()=>void,disabled=false,secondary=false) => <Pressable accessibilityRole="button" disabled={flow.busy||disabled} onPress={action} style={[styles.button,secondary&&styles.secondary,(flow.busy||disabled)&&styles.disabled]}><Text style={styles.buttonText}>{label}</Text></Pressable>;
  return <KeyboardAvoidingView style={styles.page} behavior={Platform.OS==='ios'?'padding':undefined}>
    <StudyHeader title="틀린 유형 연습하기" back={back}/>
    <ScrollView contentContainerStyle={styles.content} keyboardShouldPersistTaps="handled">
    <View style={styles.headingRow}><Text accessibilityRole="header" style={styles.heading}>{selectedType ? readablePlainText(selectedType.name) : '틀린 유형 연습하기'}</Text>
      {button('새로고침',()=>void flow.refresh(),false,true)}</View>
    <Text style={styles.text}>같은 유형의 새 문제 3개를 연속으로 맞히면 완료돼요.</Text>
    {!!flow.error&&<Text accessibilityRole="alert" style={styles.error}>{flow.error}</Text>}
    {!!flow.previousAnswer && <View style={styles.card}><Text style={styles.title}>다른 기기에서 문항이 바뀌었어요.</Text><Text selectable style={styles.text}>새 문제에 제출하지 않은 이전 답　{flow.previousAnswer}</Text></View>}
    {flow.busy&&<ActivityIndicator color={colors.navy}/>}
    {!s && !assessment ? <>
      {!flow.busy&&!flow.error&&!flow.records.length&&<Text style={styles.text}>진단평가를 마치면 보충할 유형이 여기에 나타나요.</Text>}
      {flow.records.map(record=><View key={record.id} style={styles.card}>
        <Text style={styles.title}>{record.remediation ? '레벨테스트 · ' : ''}중{record.grade}-{record.semester}</Text>
        <Text style={styles.text}>{record.types.filter(t=>t.completed).length}/{record.types.length}개 유형 완료</Text>
        {button(record.phase==='completed'?'완료 기록 보기':record.phase==='unsupported'?'연습 문제 준비 중':'이어서 보충하기',()=>flow.select(record))}
      </View>)}
    </> : s && <>
      {focus && <Text style={styles.title}>{readablePlainText(focus.title)}</Text>}
      {s.types.filter(type => (!focus || focus.type_codes.includes(type.code)) && (!typeCode || type.code === typeCode)).map(t=><View key={t.code} style={styles.card}>{!selectedType && <Text style={styles.title}>{readablePlainText(t.name)}</Text>}
        <Text style={styles.text}>{t.completed?'보충 완료':`목표 수준 ${t.level} · 연속 정답 ${t.streak}/3`}</Text></View>)}
      {!!s.coverage.unsupported_types.length&&<Text style={styles.text}>{unsupportedPractice}</Text>}
      {s.last_result&&(!typeCode||s.last_result.type_code===typeCode)&&<Text accessibilityLiveRegion="polite" style={styles.title}>
        {s.last_result.correct?'정답이에요.':'틀렸어요. 다음 문제에서 다시 연습해요.'}
        {!focus && ` 연속 정답 ${s.last_result.streak}/3`}
      </Text>}
      {(s.phase==='completed'||selectedType?.completed)?<Text style={styles.title}>{selectedType?'이 유형의 보충 학습을 마쳤어요.':'보충 학습을 모두 마쳤어요.'}</Text>:s.current&&!wrongType?<View key={s.current.id} style={styles.card}>
        {fromAnotherConcept && <Text style={styles.text}>이전에 열어 둔 문제를 먼저 풀 수 있어요.</Text>}
        {!selectedType && <Text style={styles.title}>{readablePlainText(s.current.type_name)}</Text>}
        <Text style={styles.text}>{practiceDifficulty(s.current.diagnostic_difficulty?.effective_level)}</Text>
        <MathText text={s.current.question_text}/>
        {s.current.geometry_image&&<Figure key={`${s.id}:${s.revision}`} id={s.id} revision={s.revision}/>}
        <Text style={styles.text}>답</Text><TextInput accessibilityLabel="문제의 답" value={flow.answer} onChangeText={flow.setAnswer} editable={!flow.busy&&!flow.retrying&&!flow.stale} maxLength={1000} style={styles.input} autoCapitalize="none" autoCorrect={false}/>
        {button(flow.retrying?'같은 답 다시 전송':'답 제출',()=>void flow.submit(),flow.stale||!flow.answer.trim())}
      </View>:s.phase==='remediation'?<>
        {unavailable && <View style={styles.card}><Text style={styles.title}>지금 풀 수 있는 새 문제가 없어요</Text><Text style={styles.text}>{exhaustedPractice}</Text>{button('테스트 결과로 돌아가기',back,false,true)}</View>}
        {focus?.status === 'practiced' && <Text style={styles.text}>이 개념의 추천 연습을 마쳤어요.</Text>}
        {button(unavailable ? '새 문항 다시 확인' : focus?.status === 'practiced' ? '다른 개념 연습' :
          s.last_result ? '다음 문제 풀기' : assessment ? '추천 문제 열기' : '다음 문제 풀기',
          () => void flow.next(focus && focus.status !== 'practiced' ? focus.concept_id : undefined),flow.stale)}
      </>:null}
    </>}
  </ScrollView></KeyboardAvoidingView>;
}
const styles=StyleSheet.create({
 page:{flex:1,backgroundColor:colors.white},content:{padding:20,gap:14,paddingBottom:32},headingRow:{flexDirection:'row',alignItems:'center',gap:12},heading:{flex:1,fontFamily:fonts.bold,fontSize:21,lineHeight:30,color:colors.navy},
 title:{fontFamily:fonts.bold,fontSize:17,color:colors.navy},text:{fontFamily:fonts.regular,fontSize:14,lineHeight:24,color:colors.text},
 card:{borderWidth:1,borderColor:colors.border,borderRadius:16,padding:16,gap:12,backgroundColor:colors.background},
 button:{backgroundColor:colors.yellow,borderRadius:12,paddingHorizontal:18,paddingVertical:10,minHeight:44,alignItems:'center',justifyContent:'center',alignSelf:'flex-start'},secondary:{backgroundColor:colors.white,borderWidth:1,borderColor:colors.border},buttonText:{fontFamily:fonts.bold,color:colors.navy,fontSize:14,lineHeight:22},
 input:{borderWidth:1,borderColor:colors.border,borderRadius:12,padding:14,color:colors.navy,fontSize:17,backgroundColor:colors.white},
 error:{fontFamily:fonts.regular,color:colors.error,lineHeight:24},disabled:{opacity:.5},
});
