import { readablePlainText } from '../question/math-html';
import { useState } from 'react';
import { Modal, Pressable, ScrollView, StyleSheet, Text, View } from 'react-native';
import { semesters } from '../practice/model';
import { colors, fonts } from '../theme';
import { Button, ui } from './components';
import { formatRecordDate, type notes, type SemesterFilter } from './model';

const filters = [
  { value: 'all', label: '전체' },
  { value: '복습할 차례', label: '복습할 차례' },
  { value: '복습 완료', label: '복습 완료' },
] as const;
type StatusFilter = typeof filters[number]['value'];
type Props = {
  items: ReturnType<typeof notes>;
  semester: SemesterFilter;
  changeSemester(value: SemesterFilter): void;
  hasRecords: boolean;
  open(id: number): void;
  newQuestion(): void;
};

export function ReviewNotebook({ items, semester, changeSemester, hasRecords, open, newQuestion }: Props) {
  const [status, setStatus] = useState<StatusFilter>('all');
  const [choosing, setChoosing] = useState(false);
  const options = [
    { value: 'all' as const, label: '전체 학기' },
    ...semesters.map(entry => ({ value: entry.id, label: entry.label })),
    { value: 'unknown' as const, label: '학기 확인 중' },
  ];
  // Consume the existing notes() status and schedule text without recalculating either.
  const visible = items.filter(item => status === 'all' || item.status === status);

  return <>
    <Pressable accessibilityRole="button" accessibilityLabel={`학기 선택, ${options.find(entry => entry.value === semester)?.label}`}
      accessibilityState={{ expanded: choosing }} accessibilityHint="학기 선택 목록을 열어요"
      onPress={() => setChoosing(true)} style={({ pressed }) => [styles.semester, (pressed || choosing) && styles.semesterActive]}>
      <Text style={styles.fieldLabel}>학기</Text>
      <Text style={styles.semesterValue}>{options.find(entry => entry.value === semester)?.label}</Text>
      <View style={styles.changeBadge}><Text style={styles.changeText}>변경</Text></View>
    </Pressable>
    <View accessibilityRole="tablist" style={styles.filters}>
      {filters.map(filter => {
        const count = filter.value === 'all' ? items.length : items.filter(item => item.status === filter.value).length;
        return <Pressable key={filter.value} accessibilityRole="tab" accessibilityLabel={`${filter.label}, ${count}문제`}
          accessibilityState={{ selected: status === filter.value }} onPress={() => setStatus(filter.value)}
          style={[styles.filter, status === filter.value && styles.activeFilter]}>
          <Text style={[styles.filterText, status === filter.value && styles.activeFilterText]}>{filter.label} {count}</Text>
        </Pressable>;
      })}
    </View>
    <View style={styles.listHeading}>
      <Text style={styles.listTitle}>{status === 'all' ? '저장한 문제' : status === '복습할 차례' ? '지금 복습할 문제' : '복습을 마친 문제'}</Text>
      <Text style={ui.caption}>{visible.length}문제</Text>
    </View>
    {!visible.length ? <View style={ui.card}>
      <Text style={ui.h3}>{items.length ? status === '복습할 차례' ? '지금 복습할 문제가 없어요' : '아직 복습을 완료한 문제가 없어요' : '저장된 문제가 없어요'}</Text>
      <Text style={ui.caption}>{items.length ? '전체 목록에서 저장한 문제를 확인할 수 있어요.'
        : hasRecords ? '다른 학기를 선택해 보세요.' : '문제를 질문하고 풀이를 시작하면 여기에 모아둘게요.'}</Text>
      {items.length ? <Button text="전체 문제 보기" plain onPress={() => setStatus('all')} /> : <Button text="새 문제 질문하기" onPress={newQuestion} />}
    </View> : visible.map(item => {
      const due = item.status === '복습할 차례';
      const finished = item.status === '복습 완료';
      const title = readablePlainText(item.session.type_match?.selected_type?.source_topic_name || '유형 확인 중');
      return <Pressable key={item.session.id} accessibilityRole="button" accessibilityLabel={`${item.scheduled?'복습 예정':item.status}, ${item.help||''} ${title}, 문제 상세`}
        onPress={() => open(item.session.id)} style={({ pressed }) => [styles.card, due && styles.dueCard, pressed && styles.pressedCard]}>
        <View style={styles.cardHeading}>
          <Text style={[styles.status, due && styles.dueStatus, finished && styles.finishedStatus]}>{item.scheduled ? '복습 예정' : item.status}</Text>
          {!!item.help&&<Text style={[styles.status,styles.dueStatus]}>{item.help}</Text>}
          <Text style={styles.savedDate}>저장 {formatRecordDate(item.session.created_at)}</Text>
        </View>
        <Text style={styles.problemTitle}>{title}</Text>
        <Text numberOfLines={2} style={styles.preview}>{readablePlainText(item.session.target_text)}</Text>
        <View style={styles.cardFooter}>
          <Text style={[styles.schedule, due && styles.dueSchedule]}>{item.description}</Text>
          <Text accessibilityElementsHidden importantForAccessibility="no" style={styles.arrow}>›</Text>
        </View>
      </Pressable>;
    })}
    <Modal visible={choosing} transparent animationType="fade" onRequestClose={() => setChoosing(false)}>
      <View style={ui.overlay}>
        <Pressable accessibilityRole="button" accessibilityLabel="학기 선택 닫기" style={StyleSheet.absoluteFill} onPress={() => setChoosing(false)} />
        <View accessibilityViewIsModal style={ui.dialog}>
          <Text style={ui.h3}>학기를 선택해 주세요</Text>
          <ScrollView>{options.map(option => <Pressable key={option.value} accessibilityRole="radio"
            accessibilityState={{ checked: semester === option.value }} style={[ui.option, semester === option.value && ui.optionSelected]}
            onPress={() => { changeSemester(option.value); setChoosing(false); }}>
            <Text style={ui.body}>{option.label}</Text>
          </Pressable>)}</ScrollView>
          <Button text="닫기" onPress={() => setChoosing(false)} />
        </View>
      </View>
    </Modal>
  </>;
}

const styles = StyleSheet.create({
  semester: { width: '100%', flexDirection: 'row', alignItems: 'center', minHeight: 52, gap: 12, borderWidth: 1, borderColor: colors.border, borderRadius: 12, paddingLeft: 14, paddingRight: 8, paddingVertical: 7, backgroundColor: colors.background },
  semesterActive: { backgroundColor: colors.lavender, borderColor: colors.navy },
  fieldLabel: { fontFamily: fonts.medium, fontSize: 12, color: colors.muted, borderRightWidth: 1, borderRightColor: colors.border, paddingRight: 12 },
  semesterValue: { flex: 1, minWidth: 0, fontFamily: fonts.bold, fontSize: 14, lineHeight: 22, color: colors.navy },
  changeBadge: { backgroundColor: '#FFC247', borderRadius: 8, paddingHorizontal: 12, minHeight: 34, justifyContent: 'center' },
  changeText: { fontFamily: fonts.bold, fontSize: 12, color: colors.navy },
  filters: { flexDirection: 'row', gap: 6 },
  filter: { flex: 1, minHeight: 44, borderRadius: 12, borderWidth: 1, borderColor: colors.border, alignItems: 'center', justifyContent: 'center', backgroundColor: colors.white, paddingHorizontal: 3 },
  activeFilter: { backgroundColor: colors.navy, borderColor: colors.navy },
  filterText: { fontFamily: fonts.medium, fontSize: 11, color: colors.muted },
  activeFilterText: { fontFamily: fonts.bold, color: colors.white },
  listHeading: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', gap: 10 },
  listTitle: { fontFamily: fonts.bold, fontSize: 14, color: colors.navy },
  card: { padding: 18, gap: 12, backgroundColor: colors.white, borderColor: colors.border, borderWidth: 1, borderRadius: 18 },
  dueCard: { backgroundColor: colors.paleYellow, borderColor: '#EDDC94' },
  pressedCard: { opacity: 0.75 },
  cardHeading: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', flexWrap: 'wrap', gap: 8 },
  status: { fontFamily: fonts.medium, fontSize: 10, lineHeight: 18, color: colors.muted, backgroundColor: colors.background, borderRadius: 6, paddingHorizontal: 8, paddingVertical: 3, overflow: 'hidden' },
  dueStatus: { color: colors.navy, backgroundColor: colors.yellow, fontFamily: fonts.bold },
  finishedStatus: { color: colors.muted, backgroundColor: '#F0F2F5' },
  savedDate: { fontFamily: fonts.regular, fontSize: 10, lineHeight: 18, color: colors.muted },
  problemTitle: { fontFamily: fonts.bold, fontSize: 16, lineHeight: 25, color: colors.navy },
  preview: { fontFamily: fonts.regular, fontSize: 13, lineHeight: 23, color: colors.text },
  cardFooter: { borderTopWidth: 1, borderTopColor: colors.border, paddingTop: 10, flexDirection: 'row', alignItems: 'center', gap: 12 },
  schedule: { flex: 1, fontFamily: fonts.medium, fontSize: 11, lineHeight: 20, color: colors.muted },
  dueSchedule: { color: colors.navy },
  arrow: { color: colors.navy, fontSize: 24, lineHeight: 28 },
});
