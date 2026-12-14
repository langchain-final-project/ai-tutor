import { ApiError, ConnectionError, type createApi } from '../api/client.ts';
export type Preferences = {
    teacher_name: string;
};
export type Inquiry = {
    inquiry_id: string;
    title: string;
    status: 'pending' | 'answered';
    created_at: string;
};
export type InquiryDetail = {
    inquiry_id: string;
    title: string;
    body: string;
    status: 'pending' | 'answered';
    replies: {
        reply_id: string;
        body: string;
    }[];
};
type Transport = Pick<ReturnType<typeof createApi>, 'get' | 'post' | 'patch' | 'publicPost' | 'endSession'>;
export const cleanEmail = (value: string) => value.trim().toLowerCase();
export function passwordError(password: string, confirmation: string) { return password.length < 8 ? '비밀번호를 8자 이상 입력해 주세요.' : password !== confirmation ? '새 비밀번호가 서로 달라요.' : ''; }
export function accountMessage(error: unknown): string {
    if (error instanceof ConnectionError)
        return error.message;
    if (error instanceof ApiError) {
        const detail = typeof error.detail === 'string' ? error.detail : '';
        if (detail.includes('Incorrect current password'))
            return '현재 비밀번호가 올바르지 않아요.';
        if (detail === 'Account email not found')
            return '등록된 이메일을 찾지 못했어요. 가입한 이메일을 확인해 주세요.';
        if (detail.includes('verification code'))
            return '인증번호가 틀렸거나 만료되었어요. 다시 확인해 주세요.';
        if (detail.includes('reset token'))
            return '인증 시간이 만료되었어요. 이메일 인증부터 다시 진행해 주세요.';
        if (detail.includes('not configured'))
            return '인증 메일 발송 설정이 아직 준비되지 않았어요. 관리자에게 문의해 주세요.';
        if (detail.includes('send recovery email'))
            return '인증 메일을 보내지 못했어요. 잠시 후 다시 요청해 주세요.';
        if (error.status === 401)
            return '로그인이 만료되었어요. 다시 로그인해 주세요.';
        if (error.status === 429)
            return '요청이 많거나 재발송 대기 중이에요. 잠시 후 다시 시도해 주세요.';
        if (error.status === 422)
            return '입력 내용을 확인해 주세요. 비밀번호는 8자 이상이며 확인 값이 같아야 해요.';
        if (error.status === 404)
            return '기록을 찾을 수 없어요.';
        if (error.status === 409)
            return '처리 중 상태가 바뀌었어요. 다시 확인해 주세요.';
    }
    return '요청을 처리하지 못했어요. 잠시 후 다시 시도해 주세요.';
}
export function createAccountApi(api: Transport) {
    return {
        preferences: (signal?: AbortSignal) => api.get<Preferences>('/me/preferences', signal),
        saveTeacher: (teacher_name: string) => api.patch<Preferences>('/me/preferences', { teacher_name: teacher_name.trim() }),
        async changePassword(current_password: string, new_password: string, password_confirmation: string) { await api.patch('/me/password', { current_password, new_password, password_confirmation }); await api.endSession(); },
        async withdraw(password: string) {
            await api.post('/me/withdrawal', { password });
            // Server deletion already succeeded. A local vault error must not
            // trigger a second withdrawal or skip deletion of the notebooks.
            try { await api.endSession(); return { sessionCleared: true }; }
            catch { return { sessionCleared: false }; }
        },
        async listInquiries(signal?: AbortSignal) { const items: Inquiry[] = []; let cursor: string | null = null; const seen = new Set<string>(); do {
            const page: {
                items: Inquiry[];
                next_cursor: string | null;
            } = await api.get<{
                items: Inquiry[];
                next_cursor: string | null;
            }>('/me/inquiries' + (cursor ? '?cursor=' + encodeURIComponent(cursor) : ''), signal);
            if (!Array.isArray(page.items))
                throw new Error('Invalid inquiry list');
            items.push(...page.items);
            cursor = page.next_cursor;
            if (cursor) {
                if (seen.has(cursor))
                    throw new Error('Invalid inquiry cursor');
                seen.add(cursor);
            }
        } while (cursor); return items; },
        inquiry: (id: string, signal?: AbortSignal) => api.get<InquiryDetail>('/me/inquiries/' + encodeURIComponent(id), signal),
        sendInquiry: (category: string, title: string, body: string) => api.post<{
            inquiry_id: string;
            status: string;
        }>('/me/inquiries', { category, title: title.trim(), body: body.trim() }),
        findId: (email: string) => api.publicPost<{
            email: string;
        }>('/auth/account-id', { email: cleanEmail(email) }),
        requestReset: (email: string) => api.publicPost<{
            challenge_id: string;
            expires_in: number;
            resend_after: number;
            message: string;
        }>('/auth/password-reset/request', { email: cleanEmail(email) }),
        verify: (challenge_id: string, code: string) => api.publicPost<{
            reset_token: string;
            expires_in: number;
        }>('/auth/password-reset/verify', { challenge_id, code: code.trim() }),
        async reset(reset_token: string, new_password: string, password_confirmation: string) { await api.publicPost('/auth/password-reset/confirm', { reset_token, new_password, password_confirmation }); },
    };
}
