import { useState } from 'react';
import { Pressable, StyleSheet, Text, TextInput, View } from 'react-native';
import { colors, fonts } from '../theme';
import { MathText } from './MathText';
import { reviewEditParts, reviewCellText, replaceReviewText, replaceOcrTableCell, type ReviewEditPart } from './review-edit';

type Props = { value: string; label: string; disabled?: boolean; change(value: string): void };
type Selection = { part: Exclude<ReviewEditPart,{kind:'table'}>; value: string; original: string }
  | { part: Extract<ReviewEditPart,{kind:'table'}>; row: number; column: number; value: string; original: string };

export function ReadableEditor({ value, label, disabled = false, change }: Props) {
  const [editing, setEditing] = useState(false);
  const [selected, setSelected] = useState<Selection | null>(null);
  const [error, setError] = useState('');
  function apply() {
    if (!selected || disabled) return;
    try {
      if (selected.original !== value) throw new Error('내용이 바뀌었어요. 수정할 부분을 다시 선택해 주세요.');
      const part = selected.part;
      if (part.kind === 'table' && 'row' in selected) {
        const original = reviewCellText(part.table.rows[selected.row][selected.column].text);
        if (selected.value !== original) change(replaceOcrTableCell(value,part.tableIndex,selected.row,selected.column,selected.value));
      } else if (part.kind !== 'table') change(replaceReviewText(value,part,selected.value));
      setSelected(null); setError('');
    } catch (failure) { setError(failure instanceof Error ? failure.message : '수정 내용을 다시 확인해 주세요.'); }
  }
  return <View style={styles.content}>
    {!editing ? <MathText text={value} /> : reviewEditParts(value).map((part,index) => <View key={index} style={styles.part}>
      {part.kind === 'label' ? <Text style={styles.label}>{part.text}</Text>
        : part.kind === 'table' ? <><Text style={styles.label}>바꿀 표의 칸을 눌러 주세요</Text><MathText text={part.raw} onCellPress={(row,column) => {
          const cell = part.table.rows[row]?.[column];
          if (cell && !disabled) { setSelected({ part, row, column, original: value, value: reviewCellText(cell.text) }); setError(''); }
        }} /></>
        : <View style={styles.fragment}><View style={{ flex: 1 }}><MathText text={part.raw} /></View><Pressable accessibilityRole="button" disabled={disabled}
          onPress={() => { setSelected({ part, value: part.kind === 'formula' ? '' : part.text, original: value }); setError(''); }} style={styles.button}>
          <Text style={styles.label}>{part.kind === 'formula' ? '수식 수정' : '문장 수정'}</Text></Pressable></View>}
    </View>)}
    {selected && <View style={styles.editBox}>
      <Text style={styles.label}>{selected.part.kind === 'formula' ? '바꿀 수식' : selected.part.kind === 'table' && 'row' in selected ? `${selected.row+1}행 ${selected.column+1}번째 칸` : '바꿀 문장'}</Text>
      <TextInput accessibilityLabel={selected.part.kind === 'formula' ? '바꿀 수식' : selected.part.kind === 'table' ? '표의 칸 수정' : '문장 수정'}
        value={selected.value} onChangeText={text => setSelected(previous => previous && { ...previous, value: text })} editable={!disabled} multiline maxLength={24000}
        placeholder={selected.part.kind === 'formula' ? '예: (sqrt(3))/2 또는 x^2 + 1' : ''} placeholderTextColor={colors.muted} style={styles.input} />
      {!!selected.value.trim() && <MathText text={selected.value} />}
      {!!error && <Text accessibilityRole="alert" style={styles.error}>{error}</Text>}
      <View style={styles.row}><Pressable accessibilityRole="button" disabled={disabled} onPress={apply} style={styles.button}><Text style={styles.label}>수정 적용</Text></Pressable>
        <Pressable accessibilityRole="button" disabled={disabled} onPress={() => { setSelected(null); setError(''); }} style={styles.button}><Text style={styles.label}>취소</Text></Pressable></View>
    </View>}
    <Pressable accessibilityRole="button" disabled={disabled} onPress={() => { setEditing(!editing); setSelected(null); setError(''); }} style={styles.button}>
      <Text style={styles.label}>{editing ? '수정 화면 닫기' : label}</Text>
    </Pressable>
  </View>;
}
const styles = StyleSheet.create({
  content: { gap: 12 }, part: { gap: 5 }, fragment: { flexDirection: 'row', alignItems: 'center', gap: 8 },
  row: { flexDirection: 'row', gap: 10 }, button: { minHeight: 44, justifyContent: 'center', alignSelf: 'flex-start', paddingHorizontal: 12, paddingVertical: 8, borderRadius: 10, backgroundColor: '#EFF3F9' },
  label: { fontFamily: fonts.medium, color: colors.navy, fontSize: 12, lineHeight: 22 },
  editBox: { padding: 12, borderWidth: 1, borderColor: colors.border, borderRadius: 12, gap: 10 },
  input: { minHeight: 50, borderWidth: 1, borderColor: colors.border, borderRadius: 10, padding: 12, fontFamily: fonts.regular, fontSize: 14, color: colors.text, textAlignVertical: 'top' },
  error: { fontFamily: fonts.regular, color: colors.error, fontSize: 12 },
});
