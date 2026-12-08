import { useEffect, useRef, useState, type FormEvent } from 'react';
import { ApiError } from './auth';
import { AccountInquiry } from './AccountInquiry';
import { AccountInquiryHistory } from './AccountInquiryHistory';
import { PasswordField } from './PasswordField';
import { StudentIcon } from './StudentIcon';
import { AccountModal } from './AccountModal';
import { accountPasswordError, clearWithdrawnDrafts, teacherNameError, webAccountApi, webAccountMessage } from './web-account-api';
import './account-settings.css';
import './web-account.css';

type SettingsView='overview'|'password'|'inquiry'|'inquiry-history';
export function readSettingsView(hash:string):SettingsView {
  const view=hash.split('?')[0].split('/')[1];
  return view==='password'||view==='inquiry'||view==='inquiry-history'?view:'overview';
}
export function SettingsOverview({email,teacher,loading,loadError,busy,refresh,save,onLogout,onWithdraw}:{
  email:string;teacher:string|null;loading:boolean;loadError:string;busy:boolean;refresh():void;save(name:string):Promise<void>;onLogout():void;onWithdraw():void;
}) {
  return <section className="web-account-card web-settings-overview">
    <div className="web-account-email"><p className="web-account-caption">가입한 이메일</p><strong>{email}</strong></div>
    <div className="web-account-line"/>
    {loadError?<div className="web-account-stack"><p className="web-account-error" role="alert">{loadError}</p><button type="button" className="web-account-button is-plain" onClick={refresh} disabled={busy||loading}>이름 설정 다시 불러오기</button></div>:<TeacherEditor value={teacher??''} disabled={busy||loading||teacher===null} save={save}/>}
    <div className="web-account-line"/>
    <nav aria-label="계정 설정 메뉴" className="web-account-menu">
      <a href="#settings/password" aria-disabled={busy} onClick={e=>{if(busy)e.preventDefault();}}>비밀번호 변경<StudentIcon name="arrow"/></a>
      <a href="#settings/inquiry" aria-disabled={busy} onClick={e=>{if(busy)e.preventDefault();}}>문의하기<StudentIcon name="arrow"/></a>
      <button type="button" disabled={busy} onClick={onLogout}>로그아웃<StudentIcon name="arrow"/></button>
      <button type="button" className="is-danger" disabled={busy} onClick={onWithdraw}>회원 탈퇴<StudentIcon name="arrow"/></button>
    </nav>
  </section>;
}
function TeacherEditor({value,disabled,save}:{value:string;disabled:boolean;save(name:string):Promise<void>}) {
  const [name,setName]=useState(value),[error,setError]=useState(''),[saved,setSaved]=useState(false),[busy,setBusy]=useState(false);
  const lock=useRef(false);
  useEffect(()=>{setName(value);},[value]);
  async function submit(e:FormEvent){
    e.preventDefault();if(lock.current||disabled||name.trim()===value)return;
    const invalid=teacherNameError(name);if(invalid){setError(invalid);return;}
    lock.current=true;setBusy(true);setError('');
    try{await save(name.trim());setSaved(true);}catch(e){setError(webAccountMessage(e));}
    finally{lock.current=false;setBusy(false);}
  }
  return <form className="web-account-stack" onSubmit={e=>{void submit(e);}}>
    <label className="field"><span>나의 AI 선생님 이름</span><input name="teacher_name" value={name} disabled={disabled||busy} maxLength={20} placeholder={disabled?'이름을 불러오고 있어요…':'선생님 이름을 입력해 주세요'} onChange={e=>{setName(e.target.value);setSaved(false);setError('');}}/></label>
    <p className="web-account-caption">변경하면 질문과 풀이 화면에 적용돼요.</p>
    {(name.trim()!==value||busy)&&<button type="submit" className="web-account-button" disabled={disabled||busy}>{busy?'저장 중…':'이름 저장'}</button>}
    {saved&&<p className="web-account-success" role="status">저장했어요.</p>}{!!error&&<p className="web-account-error" role="alert">{error}</p>}
  </form>;
}
export function AccountSettings({loginUrl,email,userId}:{loginUrl:string;email:string;userId:string}) {
  const [view,setView]=useState(()=>readSettingsView(location.hash)),[teacher,setTeacher]=useState<string|null>(null),[loading,setLoading]=useState(true),[loadError,setLoadError]=useState('');
  const [pending,setPending]=useState(''),[error,setError]=useState(''),[withdrawing,setWithdrawing]=useState(false),[password,setPassword]=useState(''),[inquiryRevision,setInquiryRevision]=useState(0);
  const lock=useRef(false),reader=useRef<AbortController|null>(null),mutation=useRef<AbortController|null>(null),alive=useRef(true);
  function load(){
    reader.current?.abort();const c=new AbortController();reader.current=c;setLoading(true);setLoadError('');
    webAccountApi.preferences(c.signal).then(value=>{if(!c.signal.aborted)setTeacher(value.teacher_name);}).catch(e=>{if(!c.signal.aborted){if(e instanceof ApiError&&e.status===401)location.replace(loginUrl);else setLoadError(webAccountMessage(e));}}).finally(()=>{if(!c.signal.aborted)setLoading(false);});
  }
  useEffect(()=>{alive.current=true;load();const sync=()=>{setView(readSettingsView(location.hash));setError('');setWithdrawing(false);setPassword('');};window.addEventListener('hashchange',sync);return()=>{alive.current=false;reader.current?.abort();mutation.current?.abort();window.removeEventListener('hashchange',sync);};},[userId,loginUrl]);
  async function saveTeacher(name:string){
    if(lock.current)return;lock.current=true;setPending('teacher');const c=new AbortController();mutation.current=c;
    try{const value=await webAccountApi.saveTeacher(name,c.signal);if(!c.signal.aborted){setTeacher(value.teacher_name);window.dispatchEvent(new Event('didgo-preferences-changed'));}}
    catch(e){if(e instanceof ApiError&&e.status===401)location.replace(loginUrl);throw e;}
    finally{lock.current=false;if(alive.current)setPending('');}
  }
  async function submit(action:'logout'|'withdrawal'){
    if(lock.current||action==='withdrawal'&&!password)return;lock.current=true;setPending(action);setError('');const c=new AbortController();mutation.current=c;
    try{
      if(action==='logout'){await webAccountApi.logout(c.signal);if(!c.signal.aborted)location.replace(loginUrl);}
      else{await webAccountApi.withdraw(password,c.signal);if(c.signal.aborted)return;setPassword('');let cleared=false;try{cleared=clearWithdrawnDrafts(sessionStorage,userId);}catch{/* Withdrawal has already succeeded on the server. */}location.replace(`${loginUrl}?account=${cleared?'withdrawn':'withdrawn-storage'}`);}
    }catch(e){if(!c.signal.aborted){if(e instanceof ApiError&&e.status===401)location.replace(loginUrl);else setError(webAccountMessage(e));}}
    finally{lock.current=false;if(alive.current)setPending('');}
  }
  const busy=!!pending;
  function closeWithdrawal(){if(busy)return;setWithdrawing(false);setPassword('');setError('');}
  return <div className="web-account">
    {view==='overview'?<>
      <SettingsOverview email={email} teacher={teacher} loading={loading} loadError={loadError} busy={busy} refresh={load} save={saveTeacher} onLogout={()=>{void submit('logout');}} onWithdraw={()=>{setPassword('');setError('');setWithdrawing(true);}}/>
      {!!error&&!withdrawing&&<p role="alert" className="web-account-error">{error}</p>}{pending==='logout'&&<p role="status" className="web-account-caption">로그아웃 중…</p>}
    </>:<><a className="web-account-back" href="#settings">← 설정</a>{view==='password'?<PasswordSettings loginUrl={loginUrl}/>:view==='inquiry'?<div className="web-account-inquiries"><div className="web-account-card"><AccountInquiry loginUrl={loginUrl} onClose={()=>{location.hash='settings';}} onHistoryRefresh={()=>setInquiryRevision(value=>value+1)}/></div><div className="web-account-card"><AccountInquiryHistory key={inquiryRevision} embedded loginUrl={loginUrl} onClose={()=>{location.hash='settings';}}/></div></div>:<div className="web-account-card"><AccountInquiryHistory loginUrl={loginUrl} onClose={()=>{location.hash='settings';}}/></div>}</>}
    <AccountModal open={withdrawing} title="정말 탈퇴하시겠어요?" busy={busy} close={closeWithdrawal}>
      <p>탈퇴하면 이 계정으로 더 이상 로그인할 수 없어요.</p><p className="web-account-caption">계정을 확인하기 위해 현재 비밀번호를 입력해 주세요.</p>
      <form className="web-account-stack" onSubmit={e=>{e.preventDefault();void submit('withdrawal');}}>
        <PasswordField label="현재 비밀번호" name="withdrawal_password" value={password} onChange={e=>setPassword(e.target.value)} autoComplete="current-password" maxLength={1024} required disabled={busy} textToggle/>
        {!!error&&<p role="alert" className="web-account-error">{error}</p>}
        <div className="web-account-actions"><button type="button" className="web-account-button" disabled={busy} onClick={closeWithdrawal}>취소</button><button type="submit" className="web-account-button is-plain is-danger" disabled={busy||!password}>{pending==='withdrawal'?'처리 중…':'탈퇴하기'}</button></div>
      </form>
    </AccountModal>
  </div>;
}
export function PasswordSettings({loginUrl}:{loginUrl:string}) {
  const [current,setCurrent]=useState(''),[password,setPassword]=useState(''),[confirmation,setConfirmation]=useState(''),[busy,setBusy]=useState(false),[error,setError]=useState('');
  const lock=useRef(false),controller=useRef<AbortController|null>(null);
  useEffect(()=>()=>controller.current?.abort(),[]);
  async function submit(e:FormEvent){
    e.preventDefault();if(lock.current)return;const invalid=accountPasswordError(password,confirmation);if(!current||invalid){setError(invalid||'현재 비밀번호를 입력해 주세요.');return;}
    lock.current=true;setBusy(true);setError('');const c=new AbortController();controller.current=c;
    try{await webAccountApi.changePassword(current,password,confirmation,c.signal);if(!c.signal.aborted){setCurrent('');setPassword('');setConfirmation('');location.replace(`${loginUrl}?account=password-changed`);}}
    catch(e){if(!c.signal.aborted){if(e instanceof ApiError&&e.status===401)location.replace(loginUrl);else setError(webAccountMessage(e));}}
    finally{lock.current=false;if(!c.signal.aborted)setBusy(false);}
  }
  return <section className="web-account-card"><h2>비밀번호 변경</h2><form className="web-account-stack" onSubmit={e=>{void submit(e);}} noValidate>
    <PasswordField label="현재 비밀번호" name="current_password" value={current} onChange={e=>setCurrent(e.target.value)} autoComplete="current-password" maxLength={1024} required disabled={busy} textToggle/>
    <PasswordField label="새 비밀번호" name="new_password" value={password} onChange={e=>setPassword(e.target.value)} autoComplete="new-password" maxLength={1024} required disabled={busy} textToggle/>
    <p className="web-account-caption">8자 이상으로 입력해 주세요.</p><PasswordField label="새 비밀번호 확인" name="password_confirmation" value={confirmation} onChange={e=>setConfirmation(e.target.value)} autoComplete="new-password" maxLength={1024} required disabled={busy} textToggle/>
    {!!error&&<p className="web-account-error" role="alert">{error}</p>}<button type="submit" className="web-account-button" disabled={busy}>{busy?'변경 중…':'비밀번호 변경'}</button><a className="web-account-button is-plain" href="#settings" aria-disabled={busy} onClick={e=>{if(busy)e.preventDefault();}}>취소</a><p className="web-account-caption">변경하면 모든 기기에서 로그아웃돼요. 새 비밀번호로 다시 로그인해 주세요.</p>
  </form></section>;
}
