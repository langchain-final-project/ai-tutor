import { useFocusEffect, useRouter } from 'expo-router';
import { useCallback, useRef, useState } from 'react';
import { BackHandler, KeyboardAvoidingView, Modal, Platform, Pressable, ScrollView, StyleSheet, Text, View } from 'react-native';
import { draftOrigin } from '../api';
import { useSession } from '../auth/SessionProvider';
import { StudyHeader } from '../components/StudyHeader';
import { PracticeReader, type PracticeReaderHandle } from '../practice/PracticeReader';
import { semesters, storageKey, type PracticeMode, type Semester } from '../practice/model';
import { colors, fonts } from '../theme';
export function PracticeScreen() {
  const router = useRouter(); const { profile } = useSession();
  const [mode, setMode] = useState<PracticeMode | null>(null); const [semester, setSemester] = useState<Semester>('m1-s1');
  const [choosing, setChoosing] = useState(false); const reader = useRef<PracticeReaderHandle>(null);
  const back = useCallback(() => { if (choosing) setChoosing(false); else if (mode) reader.current?.back(); else router.replace('/(tabs)'); }, [choosing, mode, router]);
  useFocusEffect(useCallback(() => { const listener = BackHandler.addEventListener('hardwareBackPress', () => { back(); return true; }); return () => listener.remove(); }, [back]));
  const menu = useCallback(() => setMode(null), []);
  if (!profile) return null;
  const title = mode === 'concepts' ? '개념과 예제 익히기' : mode === 'grades' ? '중간·기말고사 대비하기' : '단원 연습';
  return <KeyboardAvoidingView style={styles.page} behavior={Platform.OS === 'ios' ? 'padding' : undefined}>
    <StudyHeader title={title} back={back} />
    {!mode ? <ScrollView contentContainerStyle={styles.content}>
      <Text style={styles.eyebrow}>단원 연습</Text><Text style={styles.heading}>무엇을 연습할까요?</Text>
      <Pressable accessibilityRole="button" onPress={() => setMode('grades')} style={styles.card}>
        <Text style={styles.number}>01</Text><View style={styles.badge}><Text style={styles.badgeText}>학기별 시험</Text></View>
        <Text style={styles.cardTitle}>중간·기말고사 대비하기</Text><Text style={styles.link}>시험 선택하기 →</Text>
      </Pressable>
      <Pressable accessibilityRole="button" onPress={() => setMode('concepts')} style={[styles.card, styles.dark]}>
        <Text style={[styles.number, styles.darkNumber]}>02</Text><View style={[styles.badge, styles.lightBadge]}><Text style={styles.badgeText}>기본 개념</Text></View>
        <Text style={[styles.cardTitle, styles.white]}>개념과 예제 익히기</Text><Text style={[styles.link, styles.white]}>개념 찾아보기 →</Text>
      </Pressable>
    </ScrollView> : <>
      <View style={styles.semesterBar}>
        <Pressable accessibilityRole="button" accessibilityLabel={`학기 선택, ${semesters.find(s => s.id === semester)?.label}`}
          accessibilityHint="학기 선택 목록을 열어요" accessibilityState={{ expanded: choosing }}
          onPress={() => setChoosing(true)} style={({ pressed }) => [styles.dropdown, (pressed || choosing) && styles.dropdownActive]}>
          <Text style={styles.fieldLabel}>학기</Text>
          <Text style={styles.selectedSemester}>{semesters.find(s => s.id === semester)?.label}</Text>
          <View style={styles.changeBadge}><Text style={styles.changeText}>변경</Text></View>
        </Pressable>
      </View>
      <PracticeReader key={`${profile.user_id}:${mode}:${semester}`} ref={reader} mode={mode} semester={semester} accountKey={storageKey(draftOrigin, profile.user_id)} menu={menu} chooseSemester={() => setChoosing(true)} />
    </>}
    <Modal visible={choosing} transparent animationType="fade" onRequestClose={() => setChoosing(false)}>
      <View style={styles.overlay}><Pressable accessibilityLabel="학기 선택 닫기" accessibilityRole="button" style={StyleSheet.absoluteFill} onPress={() => setChoosing(false)} />
        <View accessibilityViewIsModal style={styles.dialog}><Text style={styles.dialogTitle}>학기를 선택해 주세요</Text>{semesters.map(item => <Pressable key={item.id} accessibilityRole="radio" accessibilityState={{ checked: item.id === semester }} style={[styles.option, item.id === semester && styles.selected]} onPress={() => { setSemester(item.id); setChoosing(false); }}><Text style={styles.semester}>{item.label}</Text></Pressable>)}<Pressable accessibilityRole="button" style={styles.close} onPress={() => setChoosing(false)}><Text style={styles.semester}>닫기</Text></Pressable></View>
      </View>
    </Modal>
  </KeyboardAvoidingView>;
}
const styles = StyleSheet.create({
  page: { flex: 1, backgroundColor: colors.white }, content: { padding: 20, paddingBottom: 40 }, eyebrow: { color: colors.navy, fontFamily: fonts.medium, fontSize: 12, marginBottom: 8 }, heading: { fontSize: 23, lineHeight: 34, fontFamily: fonts.bold, color: colors.navy, marginBottom: 28 },
  card: { borderRadius: 22, borderWidth: 1, borderColor: colors.border, padding: 23, minHeight: 172, marginBottom: 18, overflow: 'hidden', backgroundColor: colors.white }, dark: { backgroundColor: colors.navy, borderColor: colors.navy }, badge: { alignSelf: 'flex-start', paddingVertical: 6, paddingHorizontal: 10, backgroundColor: '#FFF7CB', borderRadius: 8, marginBottom: 14 }, lightBadge: { backgroundColor: '#EFF3FA' }, badgeText: { fontSize: 12, fontFamily: fonts.bold, color: colors.navy }, cardTitle: { fontFamily: fonts.bold, color: colors.navy, fontSize: 21, lineHeight: 32, marginBottom: 22 }, link: { fontFamily: fonts.bold, fontSize: 16, lineHeight: 25, color: colors.navy }, white: { color: colors.white }, number: { position: 'absolute', right: -5, bottom: -22, color: '#F0F2FA', fontSize: 110, fontFamily: fonts.regular }, darkNumber: { color: '#2A466F' },
  semesterBar: { paddingHorizontal: 20, paddingVertical: 12, borderBottomColor: colors.border, borderBottomWidth: 1 },
  dropdown: { width: '100%', flexDirection: 'row', alignItems: 'center', minHeight: 52, gap: 12, borderWidth: 1, borderColor: colors.border, borderRadius: 12, paddingLeft: 14, paddingRight: 8, paddingVertical: 7, backgroundColor: colors.background },
  dropdownActive: { backgroundColor: colors.lavender, borderColor: colors.navy },
  fieldLabel: { fontFamily: fonts.medium, fontSize: 12, color: colors.muted, borderRightWidth: 1, borderRightColor: colors.border, paddingRight: 12 },
  selectedSemester: { flex: 1, minWidth: 0, fontFamily: fonts.bold, fontSize: 14, lineHeight: 22, color: colors.navy },
  changeBadge: { backgroundColor: '#FFC247', borderRadius: 8, paddingHorizontal: 12, minHeight: 34, justifyContent: 'center' },
  changeText: { fontFamily: fonts.bold, fontSize: 12, color: colors.navy },
  semester: { fontFamily: fonts.medium, fontSize: 14, color: colors.navy },
  overlay: { flex: 1, backgroundColor: '#12254C77', alignItems: 'center', justifyContent: 'center', padding: 24 }, dialog: { backgroundColor: colors.white, padding: 20, borderRadius: 22, width: '100%', maxWidth: 420 }, dialogTitle: { fontFamily: fonts.bold, color: colors.navy, fontSize: 18, marginBottom: 18 }, option: { minHeight: 50, paddingHorizontal: 14, borderRadius: 10, flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', marginBottom: 5 }, selected: { backgroundColor: colors.lavender }, close: { minHeight: 46, backgroundColor: colors.yellow, alignItems: 'center', justifyContent: 'center', borderRadius: 12, marginTop: 12 },
});
