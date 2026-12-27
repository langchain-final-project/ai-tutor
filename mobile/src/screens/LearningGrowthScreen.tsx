import { learningCopy } from '../../../frontend/src/learning-copy';
import { readablePlainText } from '../question/math-html';
import { useState } from 'react';
import { ActivityIndicator, Pressable, RefreshControl, ScrollView, StyleSheet, Text, View } from 'react-native';
import { router } from 'expo-router';
import { StudyHeader } from '../components/StudyHeader';
import { Button, EvidenceModal, Pill, ui } from '../learning/components';
import { growthCards, independentSuccess, performance, questionedTypes, type Evidence } from '../learning/model';
import { useRecords } from '../learning/useRecords';
import { colors } from '../theme';
export function LearningGrowthScreen(){
  const {data,error,refreshing,refresh}=useRecords();const [evidence,setEvidence]=useState<Evidence|null>(null);const [type,setType]=useState<string|null>(null);
  const sessions=data?.sessions??[],paths=data?.paths??[];const frequency=questionedTypes(sessions);const total=frequency.reduce((n,t)=>n+t.count,0);const max=Math.max(1,...frequency.map(t=>t.count));
  const independent=sessions.filter(s=>independentSuccess(s,paths));const growth=growthCards(sessions,paths);
  const source=type?frequency.find(t=>t.code===type)?.sessions??[]:[];
  return <View style={ui.page}><StudyHeader title="성장 기록" back={()=>router.back()}/><ScrollView contentContainerStyle={ui.content} refreshControl={<RefreshControl refreshing={refreshing} onRefresh={refresh} tintColor={colors.navy}/>}>
    {!!error&&<View style={ui.card}><Text accessibilityRole="alert" style={ui.error}>{error}</Text><Button text="다시 불러오기" onPress={refresh}/></View>}
    {!data&&!error?<View style={ui.center}><ActivityIndicator color={colors.navy}/></View>:data&&<>
      {data.limited&&<Text style={ui.caption}>{learningCopy.limited}</Text>}
      <View style={ui.card}><Pill text="풀이 기록"/><View style={ui.row}><Text style={ui.h2}>질문한 유형</Text><Text style={ui.body}>총 {total}문제</Text></View><Text style={ui.caption}>직접 질문한 문제 수예요. 질문 횟수만으로 취약한 유형을 판단하지 않아요.</Text>{!frequency.length?<Text style={ui.body}>아직 질문한 문제 기록이 없어요.</Text>:frequency.map(t=><Pressable key={t.code} accessibilityRole="button" accessibilityLabel={`${readablePlainText(t.title)}, ${t.count}문제, 관련 문제 보기`} onPress={()=>setType(type===t.code?null:t.code)} style={[styles.barRow,type===t.code&&styles.selected]}><Text numberOfLines={2} style={[ui.caption,styles.barLabel]}>{readablePlainText(t.title)}</Text><View style={styles.track}><View style={[styles.bar,{width:`${t.count/max*100}%`}]}/></View><Text style={ui.body}>{t.count}</Text></Pressable>)}
        {type&&<View style={{gap:10}}><Text style={ui.h3}>관련 문제</Text>{source.map(s=><Pressable accessibilityRole="button" key={s.id} onPress={()=>router.push({pathname:'/(tabs)/learning-record',params:{id:String(s.id)}})} style={styles.problem}><Text numberOfLines={2} style={ui.body}>{readablePlainText(s.target_text)}</Text><Text style={ui.caption}>{performance(s)}　›</Text></Pressable>)}</View>}
      </View>
      <View style={ui.card}><Pill text={learningCopy.firstTry}/><Text style={ui.h2}>{independent.length}문제</Text><Text style={ui.caption}>{learningCopy.firstTryDetail}</Text>{!independent.length&&<Text style={ui.body}>새 문제 혼자 풀기를 마치면 여기에 기록돼요.</Text>}{independent.map(s=><Pressable key={s.id} accessibilityRole="button" onPress={()=>router.push({pathname:'/(tabs)/learning-record',params:{id:String(s.id)}})} style={styles.problem}><Text style={ui.body}>{readablePlainText(s.type_match?.selected_type?.source_topic_name||'수학 문제')}</Text><Text numberOfLines={2} style={ui.caption}>{readablePlainText(s.target_text)}　›</Text></Pressable>)}</View>
      {growth.map(g=><View key={g.path.id} style={ui.card}><Pill text="성장 발자국"/><Text style={ui.h3}>{readablePlainText(g.title)}</Text>{g.evidence.map((e,i)=><Pressable accessibilityRole="button" key={`${e.sessionId}-${i}`} onPress={()=>setEvidence(e)} style={styles.problem}><Text style={ui.body}>●　{e.title}</Text><Text style={ui.link}>{learningCopy.learningDetail} →</Text></Pressable>)}</View>)}
    </>}
  </ScrollView><EvidenceModal value={evidence} close={()=>setEvidence(null)}/></View>;
}
const styles=StyleSheet.create({barRow:{flexDirection:'row',alignItems:'center',gap:10,minHeight:48,padding:8,borderRadius:10},barLabel:{width:'42%',color:colors.navy},track:{flex:1,height:11,backgroundColor:'#E2E7F2',borderRadius:8,overflow:'hidden'},bar:{height:11,backgroundColor:'#315584',borderRadius:8},selected:{backgroundColor:'#EFF3FA'},problem:{gap:6,paddingTop:12,borderTopWidth:1,borderTopColor:colors.border}});
