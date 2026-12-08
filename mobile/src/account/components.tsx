import { useState } from 'react';
import { ActivityIndicator, Modal, Pressable, ScrollView, StyleSheet, Text, TextInput, View, type TextInputProps } from 'react-native';
import { colors, fonts } from '../theme';
export function Field({ label, password, ...props }: TextInputProps & {
    label: string;
    password?: boolean;
}) {
    const [visible, setVisible] = useState(false);
    return <View style={{ gap: 8 }}><Text style={a.label}>{label}</Text><View style={[a.inputRow, props.multiline && { alignItems: 'flex-start' }]}><TextInput accessibilityLabel={label} placeholderTextColor="#8B92A1" style={[a.input, props.multiline && { minHeight: 130, textAlignVertical: 'top' }]} autoCapitalize="none" autoCorrect={false} {...props} secureTextEntry={password && !visible}/>{password && <Pressable accessibilityRole="button" accessibilityLabel={visible ? '비밀번호 숨기기' : '비밀번호 보기'} onPress={() => setVisible(v => !v)} style={a.visibility}><Text style={a.caption}>{visible ? '숨김' : '보기'}</Text></Pressable>}</View></View>;
}
export function Action({ title, onPress, busy, disabled, outline, danger }: {
    title: string;
    onPress(): void;
    busy?: boolean;
    disabled?: boolean;
    outline?: boolean;
    danger?: boolean;
}) { return <Pressable accessibilityRole="button" disabled={disabled || busy} onPress={onPress} style={[a.button, outline && a.outline, danger && { borderColor: colors.error }, (disabled || busy) && { opacity: .5 }]}>{busy ? <ActivityIndicator color={colors.navy}/> : <Text style={[a.buttonText, danger && { color: colors.error }]}>{title}</Text>}</Pressable>; }
export function ResultModal({ title, visible, children, action, close, closeLabel = '닫기', closeYellow = false, disabledClose = false }: {
    title: string;
    visible: boolean;
    children: React.ReactNode;
    closeLabel?: string;
    closeYellow?: boolean;
    disabledClose?: boolean;
    action?: {
        title: string;
        onPress(): void;
    };
    close(): void;
}) { return <Modal visible={visible} transparent animationType="fade" onRequestClose={close}><View style={a.overlay}><View accessibilityViewIsModal style={a.modal}><Text style={a.h3}>{title}</Text><ScrollView keyboardShouldPersistTaps="handled" style={{flexGrow:0}} contentContainerStyle={{ gap: 14 }}>{children}</ScrollView>{action && <Action title={action.title} onPress={action.onPress}/>}<Action title={closeLabel} outline={!closeYellow} disabled={disabledClose} onPress={close}/></View></View></Modal>; }
export const a = StyleSheet.create({ page: { flex: 1, backgroundColor: '#F6F8FC' }, recovery: { backgroundColor: '#DDE1F3' }, content: { padding: 20, paddingBottom: 36, gap: 20 }, card: { borderWidth: 1, borderColor: colors.border, borderRadius: 20, backgroundColor: colors.white, padding: 18, gap: 18 }, h2: { fontFamily: fonts.bold, fontSize: 23, lineHeight: 34, color: colors.navy }, h3: { fontFamily: fonts.bold, fontSize: 17, lineHeight: 27, color: colors.navy }, label: { fontFamily: fonts.medium, fontSize: 12, lineHeight: 22, color: colors.navy }, body: { fontFamily: fonts.regular, fontSize: 13, lineHeight: 24, color: colors.navy }, caption: { fontFamily: fonts.regular, fontSize: 11, lineHeight: 21, color: colors.muted }, inputRow: { flexDirection: 'row', alignItems: 'center', borderWidth: 1, borderColor: colors.border, borderRadius: 12, backgroundColor: colors.white }, input: { flex: 1, minWidth: 0, fontFamily: fonts.regular, fontSize: 13, lineHeight: 23, minHeight: 48, paddingHorizontal: 13, paddingVertical: 12, color: colors.navy }, visibility: { minHeight: 46, paddingHorizontal: 12, justifyContent: 'center' }, button: { minHeight: 46, backgroundColor: colors.yellow, borderColor: colors.yellow, borderWidth: 1, borderRadius: 13, paddingHorizontal: 16, paddingVertical: 11, justifyContent: 'center', alignItems: 'center' }, outline: { backgroundColor: colors.white, borderColor: colors.border }, buttonText: { fontFamily: fonts.bold, fontSize: 12, lineHeight: 22, color: colors.navy, textAlign: 'center' }, error: { fontFamily: fonts.regular, color: colors.error, fontSize: 12, lineHeight: 22 }, success: { fontFamily: fonts.medium, color: '#376B55', fontSize: 12, lineHeight: 22 }, line: { height: 1, backgroundColor: colors.border }, row: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', gap: 12 }, link: { fontFamily: fonts.medium, fontSize: 12, lineHeight: 24, color: '#315584' }, overlay: { flex: 1, backgroundColor: '#12254C77', padding: 24, alignItems: 'center', justifyContent: 'center' }, modal: { maxWidth: 420, width: '100%', maxHeight: '85%', backgroundColor: colors.white, borderRadius: 22, padding: 24, gap: 18 }, center: { padding: 36, alignItems: 'center', gap: 18 }, badge: { alignSelf: 'flex-start', backgroundColor: '#FFF8CD', color: colors.navy, paddingVertical: 4, paddingHorizontal: 8, borderRadius: 6, fontSize: 10, lineHeight: 18, fontFamily: fonts.medium }, math: { backgroundColor: '#EFF3FA', padding: 16, borderRadius: 13 } });
