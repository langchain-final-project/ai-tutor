import { ApiError, send } from './auth';
type Transport = (path:string,options:RequestInit)=>Promise<Response>;
export type TeacherPreferences = {teacher_name:string};
export type ResetChallenge = {challenge_id:string;expires_in:number;resend_after:number};
export const cleanAccountEmail = (email:string) => email.trim().toLowerCase();
export const emailError = (email:string) => email.trim().length>254||! /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email.trim())?'올바른 이메일을 입력해 주세요.':'';
export function accountPasswordError(password:string,confirmation:string) {
  return password.length<8?'비밀번호를 8자 이상 입력해 주세요.':password.length>1024?'비밀번호를 1,024자 이내로 입력해 주세요.':password!==confirmation?'새 비밀번호와 비밀번호 확인이 일치하지 않아요.':'';
}
export const teacherNameError = (name:string) => !name.trim()||name.trim().length>20||/[\x00-\x1F\x7F]/.test(name)?'선생님 이름을 1~20자로 입력해 주세요.':'';
export function webAccountMessage(error:unknown) {
  if (!(error instanceof ApiError)) return '서버에 연결할 수 없어요. 잠시 후 다시 시도해 주세요.';
  const detail=typeof error.detail==='string'?error.detail:'';
  if(detail.includes('Incorrect current password'))return '현재 비밀번호가 일치하지 않아요.';
  if(detail==='Account email not found')return '등록된 이메일을 찾지 못했어요. 가입한 이메일을 확인해 주세요.';
  if(detail.includes('verification code'))return '인증번호가 틀렸거나 만료되었어요. 다시 확인해 주세요.';
  if(detail.includes('reset token'))return '인증 시간이 만료되었어요. 이메일 인증부터 다시 진행해 주세요.';
  if(detail.includes('not configured')||detail.includes('recovery email configuration'))return '인증 메일 발송 설정이 아직 준비되지 않았어요. 관리자에게 문의해 주세요.';
  if(detail.includes('send recovery email'))return '인증 메일을 보내지 못했어요. 잠시 후 다시 요청해 주세요.';
  if(error.status===401)return '로그인이 만료되었어요. 다시 로그인해 주세요.';
  if(error.status===403)return '현재 비밀번호와 계정 정보를 확인해 주세요.';
  if(error.status===429)return '요청이 많거나 재발송 대기 중이에요. 잠시 후 다시 시도해 주세요.';
  if(error.status===422)return '입력한 정보를 확인해 주세요.';
  if(error.status===404)return '요청한 정보를 찾을 수 없어요.';
  if(error.status===409)return '처리 중 상태가 바뀌었어요. 다시 확인해 주세요.';
  return '요청을 처리하지 못했어요. 잠시 후 다시 시도해 주세요.';
}
export function createWebAccountApi(transport:Transport=send) {
  async function request<T>(path:string,method='GET',body?:unknown,signal?:AbortSignal):Promise<T> {
    const response=await transport(path,{method,signal,...(body!==undefined?{headers:{'Content-Type':'application/json'},body:JSON.stringify(body)}:{})});
    if(response.ok&&response.status===204)return undefined as T;
    const payload=await response.json().catch(()=>null);
    if(!response.ok)throw new ApiError(response.status,payload?.detail);
    if(payload===null)throw new Error('Invalid account response');
    return payload as T;
  }
  return {
    async preferences(signal?:AbortSignal) {
      const value=await request<TeacherPreferences>('/me/preferences','GET',undefined,signal);
      if(typeof value.teacher_name!=='string'||teacherNameError(value.teacher_name))throw new Error('Invalid teacher preferences');
      return value;
    },
    async saveTeacher(name:string,signal?:AbortSignal) {
      const value=await request<TeacherPreferences>('/me/preferences','PATCH',{teacher_name:name.trim()},signal);
      if(typeof value.teacher_name!=='string'||teacherNameError(value.teacher_name))throw new Error('Invalid teacher preferences');
      return value;
    },
    changePassword:(current_password:string,new_password:string,password_confirmation:string,signal?:AbortSignal)=>request<void>('/me/password','PATCH',{current_password,new_password,password_confirmation},signal),
    withdraw:(password:string,signal?:AbortSignal)=>request<void>('/me/withdrawal','POST',{password},signal),
    logout:(signal?:AbortSignal)=>request<void>('/auth/logout','POST',undefined,signal),
    async inquiry(category:string,title:string,body:string,signal?:AbortSignal) {
      const value=await request<{inquiry_id:string;status:string}>('/me/inquiries','POST',{category,title:title.trim(),body:body.trim()},signal);
      if(typeof value.inquiry_id!=='string'||!value.inquiry_id||value.status!=='pending')throw new Error('Invalid inquiry response');
      return value;
    },
    async findId(email:string,signal?:AbortSignal) {
      const value=await request<{email:string}>('/auth/account-id','POST',{email:cleanAccountEmail(email)},signal);
      if(typeof value.email!=='string'||emailError(value.email))throw new Error('Invalid account ID');
      return value;
    },
    async requestReset(email:string,signal?:AbortSignal) {
      const value=await request<ResetChallenge>('/auth/password-reset/request','POST',{email:cleanAccountEmail(email)},signal);
      if(typeof value.challenge_id!=='string'||! /^[a-f0-9]{32,64}$/.test(value.challenge_id)||!Number.isFinite(value.expires_in)||value.expires_in<=0||!Number.isFinite(value.resend_after)||value.resend_after<0)throw new Error('Invalid reset challenge');
      return value;
    },
    async verify(challenge_id:string,code:string,signal?:AbortSignal) {
      const value=await request<{reset_token:string;expires_in:number}>('/auth/password-reset/verify','POST',{challenge_id,code:code.trim()},signal);
      if(typeof value.reset_token!=='string'||!value.reset_token||!Number.isFinite(value.expires_in)||value.expires_in<=0)throw new Error('Invalid reset grant');
      return value;
    },
    reset:(reset_token:string,new_password:string,password_confirmation:string,signal?:AbortSignal)=>request<void>('/auth/password-reset/confirm','POST',{reset_token,new_password,password_confirmation},signal),
  };
}
export const webAccountApi=createWebAccountApi();
export function currentAccountStorageKeys(keys:readonly string[],userId:string) {
  return keys.filter(key=>key.startsWith(`didgo:tutor:${userId}:`)||key===`didgo.practice.semester.v1:${userId}`||key.startsWith(`didgo.learning.answer.v1:${userId}:`)||key.startsWith(`didgo-exam-v1-account:${encodeURIComponent(userId)}:`)||key.startsWith(`didgo-exam-graded-v1-account:${encodeURIComponent(userId)}:`));
}
type DraftStorage = Pick<Storage,'length'|'key'|'removeItem'>;
export function clearWithdrawnDrafts(storage: DraftStorage, userId: string) {
  let cleared = true;
  try {
    const keys = Array.from({ length: storage.length }, (_, i) => storage.key(i)).filter((key): key is string => key !== null);
    for (const key of currentAccountStorageKeys(keys, userId)) {
      try { storage.removeItem(key); } catch {
        try { storage.removeItem(key); } catch { cleared = false; }
      }
    }
  } catch { cleared = false; }
  return cleared;
}
export function clearWithdrawnDeviceData(userId: string, stores: readonly (() => DraftStorage)[] = [() => sessionStorage, () => localStorage]) {
  let cleared = true;
  for (const open of stores) {
    // Browsers can deny access to either store independently.
    try { if (!clearWithdrawnDrafts(open(), userId)) cleared = false; } catch { cleared = false; }
  }
  return cleared;
}
