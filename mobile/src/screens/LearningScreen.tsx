import { useCallback, useRef, useState } from 'react';
import { ActivityIndicator, Pressable, RefreshControl, ScrollView, StyleSheet, Text, View } from 'react-native';
import { router, useFocusEffect, useLocalSearchParams } from 'expo-router';
import { StudyHeader } from '../components/StudyHeader';
import { Button, Dropdown, EvidenceModal, Pill, SemesterDropdown, ui } from '../learning/components';
import { completedActivities, formatRecordDate, growthCards, independentSuccess, notes, recommendation, semesterOf, weekDays, type Evidence, type SemesterFilter } from '../learning/model';
import { useRecords } from '../learning/useRecords';
import { LevelHistory, openLevelRound } from '../level-test/LevelHistory';
import { useLevelOverview } from '../level-test/useLevelOverview';
import { questionMessage } from '../question/api';
import { dateKey, formatStudyDate, type StudyItem } from '../study/model';
import { studyApi } from '../study/client';
import { colors, fonts } from '../theme';
export function LearningScreen(){
  const params=useLocalSearchParams<{view?:string}>();const notebook=params.view==='notes';
  const levelTab = params.view === 'level-test';
  const activeTab = levelTab ? 'level-test' : notebook ? 'notes' : 'analysis';
  const levelHistory = useLevelOverview();
  const {data,error,refreshing,refresh,now}=useRecords();const [filter,setFilter]=useState<SemesterFilter>('all');
  const [mode,setMode]=useState('next');const [chosenDay,setDay]=useState<string|null>(null);const day=chosenDay;const [evidence,setEvidence]=useState<Evidence|null>(null);
  const [opening,setOpening]=useState(false);const [openError,setOpenError]=useState('');const openLock=useRef(false);const gate=useRef<AbortController|null>(null);
  useFocusEffect(useCallback(()=>{const c=new AbortController();gate.current=c;return()=>c.abort();},[]));
  const sessions=data?.sessions??[],paths=data?.paths??[];const next=recommendation(sessions,paths,mode,now);
  const week=weekDays(now);const activities=completedActivities(sessions,paths);const selected=activities.filter(a=>dateKey(a.at)===day);
  const diagnostics = levelHistory.data?.results ?? [];
  const latestTest = diagnostics[0];
  const suggestedConcepts = latestTest?.remediation?.concepts.filter(concept => concept.status === 'needs_practice') ?? [];
  const selectedDiagnostics = diagnostics.filter(round => dateKey(round.submitted_at ?? round.created_at) === day);
  const activeDays = new Set([...activities.map(activity => dateKey(activity.at)), ...diagnostics.map(round => dateKey(round.submitted_at ?? round.created_at))]);
  const growth=growthCards(sessions,paths)[0];const items=notes(sessions,paths,now).filter(n=>filter==='all'||semesterOf(n.session)===filter);
  const independent=activities.filter(a=>independentSuccess(a.session,paths)&&week.some(d=>d.date===dateKey(a.at))).length;
  async function open(item?:StudyItem){if(openLock.current)return;openLock.current=true;setOpening(true);setOpenError('');const signal=gate.current?.signal;try{const id=item?.pathId?(await studyApi.openPath(item.pathId,signal)).sessionId:item?.sessionId;if(signal?.aborted)return;router.navigate({pathname:'/(tabs)/question',params:{session:id?String(id):'',fresh:id?'':'1',resume:'',origin:'learning'}});}catch(e){if(!signal?.aborted)setOpenError(questionMessage(e));}finally{openLock.current=false;setOpening(false);}}
  function refreshTab() {
    levelHistory.refresh();
    if (!levelTab) refresh();
  }
  return <View style={ui.page}><StudyHeader title="내 학습" back={()=>router.navigate('/(tabs)')}/><ScrollView contentContainerStyle={ui.content} refreshControl={<RefreshControl refreshing={levelTab ? levelHistory.loading : refreshing} onRefresh={refreshTab} tintColor={colors.navy}/>}>
    <View style={styles.tabs}>{[{value:'analysis',label:'학습 요약'},{value:'notes',label:'복습 노트'},{value:'level-test',label:'테스트 결과'}].map(tab=><Pressable accessibilityRole="tab" accessibilityState={{selected:activeTab===tab.value}} onPress={()=>router.setParams({view:tab.value})} key={tab.value} style={[styles.tab,activeTab===tab.value&&styles.activeTab]}><Text style={[styles.tabText,activeTab===tab.value&&styles.activeText]}>{tab.label}</Text></Pressable>)}</View>
    {levelTab ? <LevelHistory {...levelHistory} /> : <>
    {!!error&&<View style={ui.card}><Text accessibilityRole="alert" style={ui.error}>{error}</Text><Button text="다시 불러오기" onPress={refresh}/></View>}
    {!notebook && latestTest && !!suggestedConcepts.length && <View style={ui.card}>
      <Text accessibilityRole="header" style={ui.h3}>레벨테스트 추천 연습</Text>
      <Text style={ui.body}>{suggestedConcepts[0].title}{suggestedConcepts.length > 1 ? ` 외 ${suggestedConcepts.length - 1}개 개념` : ''}</Text>
      <Button text="추천 문제 확인하기" plain onPress={() => openLevelRound(latestTest.id)} />
    </View>}
    {!data&&!error?<View style={ui.center}><ActivityIndicator color={colors.navy}/><Text style={ui.body}>학습 기록을 불러오고 있어요…</Text></View>:data&&<>
      {data.limited&&<Text style={ui.caption}>서버가 제공하는 최근 100개 기록을 표시하고 있어요.</Text>}
      {notebook?<>
        <SemesterDropdown value={filter} onChange={setFilter}/>
        {!items.length?<View style={ui.card}><Text style={ui.h3}>저장된 문제가 없어요</Text><Text style={ui.caption}>{sessions.length?'다른 학기를 선택해 보세요.':'문제를 질문하고 풀이를 시작하면 여기에 모아둘게요.'}</Text><Button text="새 문제 질문하기" onPress={()=>router.navigate({pathname:'/(tabs)/question',params:{fresh:'1',session:'',resume:'',origin:'learning'}})}/></View>:items.map(n=><Pressable accessibilityRole="button" accessibilityLabel={`${n.status}, ${n.session.type_match?.selected_type?.source_topic_name||'유형 확인 중'}, 문제 상세`} key={n.session.id} onPress={()=>router.push({pathname:'/(tabs)/learning-record',params:{id:String(n.session.id)}})} style={ui.card}><View style={ui.row}><Pill text={n.status}/><Text style={ui.caption}>{formatRecordDate(n.session.created_at)}　›</Text></View><Text style={ui.h3}>{n.session.type_match?.selected_type?.source_topic_name||'유형 확인 중'}</Text><Text numberOfLines={2} style={ui.body}>{n.session.target_text}</Text><Text style={ui.caption}>{n.description}</Text></Pressable>)}
      </>:<>
        <Dropdown label="학습 안내 선택" value={mode} onChange={setMode} options={[{value:'next',label:'다음 학습 추천'},{value:'continue',label:'이어서 풀기'},{value:'today',label:'오늘 복습'}]}/>
        <View style={[ui.card,styles.goal]}>
          <Text style={ui.caption}>오늘의 한 문제</Text><Text style={ui.h2}>{next.title}</Text>
          {[['현재',next.current],['이번 목표',next.goal],['다음 학습',next.next]].map(([label,text])=><View key={label} style={styles.goalRow}><Text style={[ui.caption,styles.goalLabel]}>{label}</Text><Text style={[ui.body,styles.goalText]}>{text}</Text></View>)}
          {!!next.reason&&<Text style={ui.caption}>{next.reason}</Text>}
          <View style={styles.goalAction}><Button text={opening?'문제를 불러오고 있어요…':next.button} disabled={opening||next.item?.disabled} onPress={()=>{void open(next.item);}}/></View>
          {next.item?.disabled&&<Text style={ui.caption}>{next.item.reason||'다음 학습을 확인하고 있어요.'}</Text>}
          {!!openError&&<Text accessibilityRole="alert" style={ui.error}>{openError}</Text>}
        </View>
        <View style={ui.card}>
          <View style={ui.row}><Text style={ui.h3}>이번 주 발자국</Text><Text style={ui.body}>{week.filter(d => activeDays.has(d.date)).length}일 학습</Text></View>
          <View style={styles.week}>{week.map(d=>{const done=activeDays.has(d.date);return <Pressable key={d.date} accessibilityRole="button" accessibilityLabel={`${d.date} ${d.label}요일 ${done?'학습 완료':'완료 기록 없음'}`} accessibilityState={{selected:day===d.date}} onPress={()=>setDay(d.date)} style={[styles.day,done&&styles.done,day===d.date&&styles.selectedDay]}><Text style={ui.caption}>{d.label}</Text><Text style={ui.body}>{done?'✓':'·'}</Text></Pressable>;})}</View>
          {day && <Text style={ui.caption}>{day}{selected.length ? ` · ${selected.map(a=>`${a.kind} · ${a.session.type_match?.selected_type?.source_topic_name||'수학 문제'}`).join('\n')}`
            : selectedDiagnostics.length ? '' : ' · 완료한 학습 기록이 없어요.'}</Text>}
          {selectedDiagnostics.map(round => <Pressable accessibilityRole="button" key={round.id} onPress={() => openLevelRound(round.id)} style={styles.growthRow}>
            <Text style={[ui.body,{flex:1}]}>레벨테스트 · {round.number}회차</Text><Text style={ui.link}>결과 보기 ›</Text>
          </Pressable>)}
        </View>
        {growth&&<View style={ui.card}><Pill text="성장 발자국"/><Text style={ui.h3}>{growth.title}</Text>{growth.evidence.map((e,i)=><Pressable accessibilityRole="button" accessibilityLabel={`${e.title}, 풀이 근거 보기`} key={`${e.sessionId}-${i}`} onPress={()=>setEvidence(e)} style={styles.growthRow}><Text style={styles.dot}>●</Text><Text style={ui.caption}>{formatStudyDate(e.at)}</Text><Text style={[ui.body,{flex:1}]}>{e.title}</Text><Text style={ui.link}>›</Text></Pressable>)}<Text style={ui.caption}>단계를 누르면 당시 쓴 식과 받은 안내를 확인할 수 있어요.</Text></View>}
        <Pressable accessibilityRole="button" onPress={()=>router.push('/(tabs)/learning-growth')} style={ui.card}><Text style={ui.h3}>이번 주 새 문제 무힌트 첫 제출 성공 {independent}개</Text><Text style={ui.link}>성장 기록 더 보기 →</Text></Pressable>
        {!growth&&!!sessions.length&&<View style={ui.card}><Text style={ui.h3}>성장 발자국을 쌓고 있어요</Text><Text style={ui.caption}>확인된 풀이와 복습 결과가 쌓이면 변화 과정을 보여드려요.</Text></View>}
      </>}
    </>}
    </>}
  </ScrollView><EvidenceModal value={evidence} close={()=>setEvidence(null)}/></View>;
}
const styles=StyleSheet.create({tabs:{backgroundColor:colors.white,borderWidth:1,borderColor:colors.border,borderRadius:13,padding:4,flexDirection:'row',gap:4},tab:{flex:1,minHeight:42,alignItems:'center',justifyContent:'center',borderRadius:10},activeTab:{backgroundColor:'#2B4C78'},tabText:{fontFamily:fonts.medium,fontSize:12,color:colors.muted},activeText:{color:colors.white},goal:{backgroundColor:'#DDE1F3',borderColor:'#DDE1F3',gap:13},goalRow:{flexDirection:'row',gap:14},goalLabel:{width:57},goalText:{flex:1,fontFamily:fonts.bold},goalAction:{alignSelf:'flex-end',marginTop:5},week:{flexDirection:'row',gap:5},day:{flex:1,borderColor:colors.border,borderWidth:1,borderRadius:10,minHeight:60,alignItems:'center',justifyContent:'center',gap:6},done:{backgroundColor:'#EFF3FA'},selectedDay:{backgroundColor:'#FFF7CB',borderColor:'#E7D892'},growthRow:{flexDirection:'row',gap:10,alignItems:'center',minHeight:44},dot:{fontSize:11,color:'#315584'}});
