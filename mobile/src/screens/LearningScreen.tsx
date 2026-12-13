import { useCallback, useRef, useState } from 'react';
import { ActivityIndicator, Pressable, RefreshControl, ScrollView, StyleSheet, Text, View } from 'react-native';
import { router, useFocusEffect, useLocalSearchParams } from 'expo-router';
import { StudyHeader } from '../components/StudyHeader';
import { Button, EvidenceModal, Pill, ui } from '../learning/components';
import { readablePlainText } from '../question/math-html';
import { questionHistory, formatRecordDate, completedActivities, growthCards, independentSuccess, notes, recommendation, semesterOf, weekDays, type Evidence, type SemesterFilter } from '../learning/model';
import { useRecords } from '../learning/useRecords';
import { LearningActivityCarousel, type ActivitySlide } from '../learning/LearningActivityCarousel';
import { ReviewNotebook } from '../learning/ReviewNotebook';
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
  const [chosenDay,setDay]=useState<string|null>(null);const day=chosenDay;const [evidence,setEvidence]=useState<Evidence|null>(null);
  const [opening,setOpening]=useState(false);const [openError,setOpenError]=useState('');const openLock=useRef(false);const gate=useRef<AbortController|null>(null);
  useFocusEffect(useCallback(()=>{const c=new AbortController();gate.current=c;return()=>c.abort();},[]));
  const sessions=data?.sessions??[],paths=data?.paths??[];const slides: ActivitySlide[] = ([{id:'next',label:'오늘의 한 문제'},{id:'continue',label:'이어서 풀기'},{id:'today',label:'오늘 복습'}] as const).map(slide=>({...slide,recommendation:recommendation(sessions,paths,slide.id,now)}));
  const history=[...questionHistory(sessions).map(item=>({kind:'tutor' as const,at:item.session.created_at,item})),...(levelHistory.data?.results??[]).map(item=>({kind:'test' as const,at:item.submitted_at??item.created_at,item}))].sort((a,b)=>Date.parse(b.at)-Date.parse(a.at));
  const week=weekDays(now);const activities=completedActivities(sessions,paths);const selected=activities.filter(a=>dateKey(a.at)===day);
  const today=dateKey(now);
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
      <Text accessibilityRole="header" style={ui.h3}>레벨테스트 보충 학습</Text>
      <Text style={ui.body}>{suggestedConcepts[0].title}{suggestedConcepts.length > 1 ? ` 외 ${suggestedConcepts.length - 1}개 개념` : ''}</Text>
      <Button text="틀린 유형 확인하기" plain onPress={() => openLevelRound(latestTest.id)} />
    </View>}
    {!data&&!error?<View style={ui.center}><ActivityIndicator color={colors.navy}/><Text style={ui.body}>학습 기록을 불러오고 있어요…</Text></View>:data&&<>
      {data.limited&&<Text style={ui.caption}>서버가 제공하는 최근 100개 기록을 표시하고 있어요.</Text>}
      {notebook?<>
        <ReviewNotebook items={items} semester={filter} changeSemester={setFilter} hasRecords={!!sessions.length}
          open={id=>router.push({pathname:'/(tabs)/learning-record',params:{id:String(id)}})}
          newQuestion={()=>router.navigate({pathname:'/(tabs)/question',params:{fresh:'1',session:'',resume:'',origin:'learning'}})} />
      </>:<>
        <LearningActivityCarousel slides={slides} opening={opening} error={openError}
          open={item=>{void open(item);}} selectionChanged={()=>setOpenError('')} />
        <View style={[ui.card,styles.weekCard]}>
          <View style={ui.row}>
            <Text accessibilityRole="header" style={ui.h3}>이번 주 발자국</Text>
            <Text style={styles.weekCount}>이번 주 {week.filter(d => activeDays.has(d.date)).length}일 학습</Text>
          </View>
          <View style={styles.week}>{week.map(d=>{
            const done=activeDays.has(d.date);const isToday=d.date===today;const isSelected=day===d.date;
            return <Pressable key={d.date} accessibilityRole="button"
              accessibilityLabel={`${d.date} ${d.label}요일${isToday?', 오늘':''}, ${done?'학습 완료':'완료 기록 없음'}`}
              accessibilityState={{selected:isSelected}} onPress={()=>setDay(d.date)} style={styles.day}>
              <Text style={[styles.weekday,isToday&&styles.todayLabel]}>{d.label}</Text>
              <View style={[styles.dayOutline,isToday&&styles.todayOutline]}>
                <View style={[styles.dayCircle,done&&styles.completedDay]}>
                  <Text style={[styles.dayNumber,done&&styles.completedNumber]}>{Number(d.date.slice(-2))}</Text>
                </View>
              </View>
              <View style={[styles.selectedDot,isSelected&&styles.visibleDot]} />
            </Pressable>;
          })}</View>
          {day ? <View style={styles.weekDetails}>
            <Text style={styles.recordHeading}>{Number(day.slice(5,7))}월 {Number(day.slice(8,10))}일 학습 기록</Text>
            {!selected.length&&!selectedDiagnostics.length&&<Text style={ui.caption}>이날 완료한 학습이 없어요.</Text>}
            {selected.map(a=><View key={`${a.session.id}:${a.kind}`} style={styles.weekRecord}>
              <Text style={styles.recordKind}>{a.kind}</Text>
              <Text style={[ui.body,styles.recordTitle]}>{a.session.type_match?.selected_type?.source_topic_name||'수학 문제'}</Text>
            </View>)}
            {selectedDiagnostics.map(round => <Pressable accessibilityRole="button" key={round.id} onPress={() => openLevelRound(round.id)} style={styles.weekRecord}>
              <Text style={[ui.body,styles.recordTitle]}>레벨테스트 · {round.number}회차</Text><Text style={ui.link}>결과 보기 ›</Text>
            </Pressable>)}
          </View>:<Text style={styles.weekHint}>날짜를 눌러 완료한 학습을 확인해 보세요.</Text>}
        </View>
        {growth&&<View style={ui.card}><Pill text="성장 발자국"/><Text style={ui.h3}>{growth.title}</Text>{growth.evidence.map((e,i)=><Pressable accessibilityRole="button" accessibilityLabel={`${e.title}, 풀이 근거 보기`} key={`${e.sessionId}-${i}`} onPress={()=>setEvidence(e)} style={styles.growthRow}><Text style={styles.dot}>●</Text><Text style={ui.caption}>{formatStudyDate(e.at)}</Text><Text style={[ui.body,{flex:1}]}>{e.title}</Text><Text style={ui.link}>›</Text></Pressable>)}<Text style={ui.caption}>단계를 누르면 당시 쓴 식과 받은 안내를 확인할 수 있어요.</Text></View>}
        <Pressable accessibilityRole="button" onPress={()=>router.push('/(tabs)/learning-growth')} style={ui.card}><Text style={ui.h3}>이번 주 새 문제 무힌트 첫 제출 성공 {independent}개</Text><Text style={ui.link}>성장 기록 더 보기 →</Text></Pressable>
        {!growth&&!!sessions.length&&<View style={ui.card}><Text style={ui.h3}>성장 발자국을 쌓고 있어요</Text><Text style={ui.caption}>확인된 풀이와 복습 결과가 쌓이면 변화 과정을 보여드려요.</Text></View>}
      {!notebook&&<View style={ui.card}><Text accessibilityRole="header" style={ui.h3}>학습 기록 · {history.length}건</Text><Text style={ui.caption}>질문한 문제와 레벨테스트를 최신순으로 확인해요.</Text>{!history.length&&<Text style={ui.body}>문제를 질문하면 학습 기록이 여기에 모여요.</Text>}{history.map(entry=>entry.kind==='test'?<Pressable key={`test-${entry.item.id}`} accessibilityRole="button" onPress={()=>openLevelRound(entry.item.id)} style={ui.card}><Pill text="레벨테스트"/><Text style={ui.body}>{entry.item.number}회차 테스트 결과</Text><Text style={ui.caption}>{formatRecordDate(entry.at)} · 결과 보기 ›</Text></Pressable>:<Pressable key={`tutor-${entry.item.session.id}`} accessibilityRole="button" onPress={()=>router.navigate({pathname:'/(tabs)/question',params:{session:String(entry.item.session.id),origin:'learning',fresh:''}})} style={ui.card}><View style={ui.row}><Pill text={entry.item.status}/><Text style={ui.caption}>{formatRecordDate(entry.at)}</Text></View><Text numberOfLines={3} style={ui.body}>{readablePlainText(entry.item.session.target_text)}</Text><Text style={ui.caption}>{entry.item.explanation} · {entry.item.status==='완료'?'기록 보기':'이어서 풀기'} ›</Text></Pressable>)}</View>}
      </>}
    </>}
    </>}
  </ScrollView><EvidenceModal value={evidence} close={()=>setEvidence(null)}/></View>;
}
const styles=StyleSheet.create({tabs:{backgroundColor:colors.white,borderWidth:1,borderColor:colors.border,borderRadius:13,padding:4,flexDirection:'row',gap:4},tab:{flex:1,minHeight:42,alignItems:'center',justifyContent:'center',borderRadius:10},activeTab:{backgroundColor:'#2B4C78'},tabText:{fontFamily:fonts.medium,fontSize:12,color:colors.muted},activeText:{color:colors.white},weekCard:{gap:16},weekCount:{fontFamily:fonts.medium,fontSize:11,color:colors.muted},
  week:{flexDirection:'row',gap:3},day:{flex:1,minWidth:0,minHeight:82,alignItems:'center',justifyContent:'center',gap:8,paddingVertical:4},
  weekday:{fontFamily:fonts.medium,fontSize:11,color:colors.muted},todayLabel:{color:colors.navy,fontFamily:fonts.bold},
  dayCircle:{width:'100%',maxWidth:38,aspectRatio:1,borderRadius:24,borderWidth:1,borderColor:'transparent',alignItems:'center',justifyContent:'center'},
  dayOutline:{width:'100%',maxWidth:44,padding:2,borderRadius:26,borderWidth:1,borderColor:'transparent'},
  completedDay:{backgroundColor:colors.navy},todayOutline:{borderColor:colors.navy},
  dayNumber:{fontFamily:fonts.medium,fontSize:14,color:colors.navy},completedNumber:{color:colors.yellow,fontFamily:fonts.bold},
  selectedDot:{width:5,height:5,borderRadius:3,backgroundColor:'transparent'},visibleDot:{backgroundColor:colors.navy},
  weekDetails:{borderTopWidth:1,borderTopColor:colors.border,paddingTop:14,gap:8},
  recordHeading:{fontFamily:fonts.bold,fontSize:12,color:colors.navy},weekRecord:{flexDirection:'row',alignItems:'center',gap:10,minHeight:44},
  recordKind:{fontFamily:fonts.medium,fontSize:10,color:colors.navy,backgroundColor:colors.background,paddingHorizontal:8,paddingVertical:4,borderRadius:7},
  recordTitle:{flex:1,minWidth:0},weekHint:{fontFamily:fonts.regular,fontSize:11,lineHeight:20,color:colors.muted,textAlign:'center'},growthRow:{flexDirection:'row',gap:10,alignItems:'center',minHeight:44},dot:{fontSize:11,color:'#315584'}});
