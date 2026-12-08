import { useCallback, useRef, useState } from 'react';
import { ActivityIndicator, KeyboardAvoidingView, Platform, Pressable, RefreshControl, ScrollView, Text, View } from 'react-native';
import { router, useFocusEffect, useLocalSearchParams } from 'expo-router';
import { StudyHeader } from '../components/StudyHeader';
import { Dropdown } from '../learning/components';
import { Action, Field, ResultModal, a } from '../account/components';
import { accountApi } from '../account/client';
import { accountMessage, type Inquiry, type InquiryDetail } from '../account/api';
import { formatRecordDate } from '../learning/model';
export function InquiryScreen() { const { id } = useLocalSearchParams<{
    id?: string;
}>(); return id ? <InquiryView key={id} id={id}/> : <InquiryForm />; }
function InquiryView({ id }: {
    id: string;
}) {
    const [data, setData] = useState<InquiryDetail | null>(null), [error, setError] = useState('');
    const load = useCallback((signal: AbortSignal) => { void accountApi.inquiry(id, signal).then(v => { if (!signal.aborted) {
        setData(v);
        setError('');
    } }).catch(e => { if (!signal.aborted)
        setError(accountMessage(e)); }); }, [id]);
    useFocusEffect(useCallback(() => { const c = new AbortController(); load(c.signal); return () => c.abort(); }, [load]));
    return <View style={a.page}><StudyHeader title="내 문의" back={() => router.replace('/(tabs)/account-inquiry')}/><ScrollView contentContainerStyle={a.content}>{!!error && <Text accessibilityRole="alert" style={a.error}>{error}</Text>}{data ? <><View style={a.card}><Text style={a.badge}>{data.status === 'answered' ? '답변 완료' : '답변 대기'}</Text><Text style={a.h2}>{data.title}</Text><Text selectable style={a.body}>{data.body}</Text></View><View style={a.card}><Text style={a.h3}>답변</Text>{data.replies.length ? data.replies.map(reply => <Text selectable style={a.body} key={reply.reply_id}>{reply.body}</Text>) : <Text style={a.caption}>작성하신 내용을 확인 중이에요.</Text>}</View></> : !error && <ActivityIndicator />}</ScrollView></View>;
}
function InquiryForm() {
    const [category, setCategory] = useState('learning'), [title, setTitle] = useState(''), [body, setBody] = useState(''), [busy, setBusy] = useState(false), [error, setError] = useState(''), [listError, setListError] = useState(''), [items, setItems] = useState<Inquiry[]>([]), [loading, setLoading] = useState(true), [sent, setSent] = useState(false);
    const lock = useRef(false), controller = useRef<AbortController | null>(null);
    const load = useCallback(async (signal?: AbortSignal) => { try {
        const v = await accountApi.listInquiries(signal);
        if (!signal?.aborted) {
            setItems(v);
            setListError('');
        }
    }
    catch (e) {
        if (!signal?.aborted)
            setListError(accountMessage(e));
    }
    finally {
        if (!signal?.aborted)
            setLoading(false);
    } }, []);
    useFocusEffect(useCallback(() => { const c = new AbortController(); controller.current = c; void load(c.signal); return () => c.abort(); }, [load]));
    async function submit() { if (lock.current)
        return; if (!title.trim() || !body.trim()) {
        setError('제목과 내용을 입력해 주세요.');
        return;
    } lock.current = true; setBusy(true); setError(''); try {
        await accountApi.sendInquiry(category, title, body);
        setTitle('');
        setBody('');
        setSent(true);
        await load(controller.current?.signal);
    }
    catch (e) {
        setError(accountMessage(e));
        void load(controller.current?.signal);
    }
    finally {
        lock.current = false;
        setBusy(false);
    } }
    return <KeyboardAvoidingView style={a.page} behavior={Platform.OS === 'ios' ? 'padding' : undefined}><StudyHeader title="문의하기" back={() => router.replace('/(tabs)/settings')}/><ScrollView keyboardShouldPersistTaps="handled" contentContainerStyle={a.content} refreshControl={<RefreshControl refreshing={loading} onRefresh={() => { setLoading(true); void load(controller.current?.signal); }}/>}><Text style={a.caption}>고객지원</Text><Text style={a.h2}>문의하기</Text><View style={a.card}><Text style={a.label}>문의 유형</Text><Dropdown value={category} label="문의 유형" options={[{ value: 'learning', label: '학습' }, { value: 'account', label: '계정' }, { value: 'other', label: '기타' }]} onChange={setCategory}/><Field label="제목" value={title} onChangeText={setTitle} editable={!busy} maxLength={200} placeholder="문의 제목을 입력해 주세요"/><Field label="내용" value={body} onChangeText={setBody} editable={!busy} multiline maxLength={10000} placeholder="문의 내용을 자세히 적어 주세요"/>{!!error && <Text accessibilityRole="alert" style={a.error}>{error}</Text>}<Action title="문의 보내기" busy={busy} onPress={() => { void submit(); }}/><Action title="취소" outline disabled={busy} onPress={() => router.replace('/(tabs)/settings')}/></View><View style={a.card}><Text style={a.badge}>답변 대기 · 답변 완료</Text><Text style={a.h3}>내 문의</Text>{!!listError && <><Text style={a.error}>{listError}</Text><Action outline title="내 문의 다시 불러오기" onPress={() => { void load(controller.current?.signal); }}/></>}{!items.length && !loading && !listError && <Text style={a.caption}>아직 작성한 문의가 없어요.</Text>}{items.map(item => <Pressable accessibilityRole="button" onPress={() => router.push({ pathname: '/(tabs)/account-inquiry-detail', params: { id: item.inquiry_id } })} key={item.inquiry_id} style={{ gap: 7, paddingVertical: 12, borderTopWidth: 1, borderTopColor: '#E2E7F2' }}><Text style={a.label}>{item.title}　›</Text><Text style={a.caption}>{formatRecordDate(item.created_at)} · {item.status === 'answered' ? '답변 완료' : '답변 대기'}</Text></Pressable>)}</View></ScrollView><ResultModal title="문의를 보냈어요" visible={sent} close={() => setSent(false)}><Text style={a.body}>아래 내 문의에서 접수 상태와 답변을 확인할 수 있어요.</Text></ResultModal></KeyboardAvoidingView>;
}
