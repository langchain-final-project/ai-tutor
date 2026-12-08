import { useEffect, useRef, useState, type FormEvent } from 'react';
import { PasswordField } from './PasswordField';
import { AccountModal } from './AccountModal';
import { accountPasswordError, emailError, webAccountApi, webAccountMessage } from './web-account-api';
import logo from './assets/didgo.svg';
import './web-account.css';
export type RecoveryStep='email'|'verify'|'reset'|'done';
export function recoveryTitle(passwordMode:boolean,step:RecoveryStep) {
  return step==='done'?'비밀번호를 변경했어요':!passwordMode?'아이디를 확인해요':step==='reset'?'새 비밀번호를 입력해 주세요':step==='verify'?'이메일 인증':'비밀번호 재설정';
}
export function recoverySeconds(deadline:number,now=Date.now()) {return Math.max(0,Math.ceil((deadline-now)/1000));}
export function AccountRecovery({passwordMode,loginUrl}:{passwordMode:boolean;loginUrl:string}) {
  const [email,setEmail]=useState(''),[code,setCode]=useState(''),[password,setPassword]=useState(''),[confirmation,setConfirmation]=useState('');
  const [step,setStep]=useState<RecoveryStep>('email'),[result,setResult]=useState(''),[error,setError]=useState(''),[busy,setBusy]=useState(false);
  const [challenge,setChallenge]=useState(''),[grant,setGrant]=useState(''),[resendAt,setResendAt]=useState(0),[expiresAt,setExpiresAt]=useState(0),[grantExpiresAt,setGrantExpiresAt]=useState(0),[clock,setClock]=useState(Date.now);
  const lock=useRef(false),controller=useRef<AbortController|null>(null);
  useEffect(()=>()=>controller.current?.abort(),[]);
  useEffect(()=>{if(step!=='verify'&&step!=='reset')return;const timer=window.setInterval(()=>setClock(Date.now()),1000);return()=>window.clearInterval(timer);},[step]);
  const wait=recoverySeconds(resendAt,clock),left=recoverySeconds(step==='reset'?grantExpiresAt:expiresAt,clock);
  async function perform(task:(signal:AbortSignal)=>Promise<void>){
    if(lock.current)return;lock.current=true;setBusy(true);setError('');const c=new AbortController();controller.current=c;
    try{await task(c.signal);}catch(e){if(!c.signal.aborted)setError(webAccountMessage(e));}
    finally{lock.current=false;if(!c.signal.aborted)setBusy(false);}
  }
  function restart(){if(busy)return;setCode('');setGrant('');setChallenge('');setPassword('');setConfirmation('');setError('');setResendAt(0);setExpiresAt(0);setGrantExpiresAt(0);setStep('email');}
  function send(){
    const invalid=emailError(email);if(invalid){setError(invalid);return;}if(step==='verify'&&Date.now()<resendAt)return;
    void perform(async signal=>{const response=await webAccountApi.requestReset(email,signal);if(signal.aborted)return;const now=Date.now();setChallenge(response.challenge_id);setCode('');setGrant('');setClock(now);setResendAt(now+response.resend_after*1000);setExpiresAt(now+response.expires_in*1000);setStep('verify');});
  }
  function lookup(){
    const invalid=emailError(email);if(invalid){setError(invalid);return;}
    void perform(async signal=>{const response=await webAccountApi.findId(email,signal);if(!signal.aborted)setResult(response.email);});
  }
  function verify(){
    if(! /^\d{6}$/.test(code)){setError('이메일로 받은 인증번호 6자리를 입력해 주세요.');return;}
    if(!challenge||Date.now()>=expiresAt){setError('인증번호가 만료되었어요. 다시 받아 주세요.');return;}
    void perform(async signal=>{const value=await webAccountApi.verify(challenge,code,signal);if(signal.aborted)return;const now=Date.now();setGrant(value.reset_token);setGrantExpiresAt(now+value.expires_in*1000);setClock(now);setCode('');setStep('reset');});
  }
  function reset(){
    const invalid=accountPasswordError(password,confirmation);if(invalid){setError(invalid);return;}
    if(!grant||Date.now()>=grantExpiresAt){setError('인증 시간이 만료되었어요. 이메일 인증부터 다시 진행해 주세요.');return;}
    void perform(async signal=>{await webAccountApi.reset(grant,password,confirmation,signal);if(signal.aborted)return;setGrant('');setPassword('');setConfirmation('');setChallenge('');setStep('done');});
  }
  function submit(e:FormEvent){e.preventDefault();if(busy)return;if(step==='email'){if(passwordMode)send();else lookup();}else if(step==='verify')verify();else if(step==='reset')reset();}
  return <div className="web-account-recovery">
    <header className="web-recovery-header"><a href={loginUrl} aria-label="딛고 로그인"><img src={logo} alt="딛고"/></a><span>{passwordMode?'비밀번호 찾기':'아이디 찾기'}</span></header>
    <main className="web-recovery-content">
      <a className="web-account-back" href={loginUrl} aria-disabled={busy} onClick={e=>{if(busy)e.preventDefault();}}>← 로그인으로</a>
      <div className="web-recovery-intro"><h1>{recoveryTitle(passwordMode,step)}</h1><p>{step==='done'?'새 비밀번호로 다시 로그인해 주세요.':!passwordMode?'회원가입할 때 입력한 이메일을 알려 주세요. 로그인에 사용하는 아이디를 안내해 드려요.':step==='reset'?'앞으로 로그인할 때 사용할 비밀번호예요.':'가입한 이메일을 확인하고 인증번호로 비밀번호를 재설정할 수 있어요.'}</p></div>
      <section className="web-account-card">
        <form className="web-account-stack" onSubmit={submit} noValidate aria-busy={busy}>
          {step==='email'&&<><label className="field"><span>{passwordMode?'가입 아이디(이메일)':'가입 이메일'}</span><input name="email" type="email" value={email} onChange={e=>setEmail(e.target.value)} autoComplete="email" maxLength={254} disabled={busy} required placeholder="이메일 주소를 입력해 주세요"/></label><p className="web-account-caption">회원가입할 때 사용한 이메일을 입력해 주세요.</p><button className="web-account-button" type="submit" disabled={busy}>{busy?'확인 중…':passwordMode?'인증번호 받기':'아이디 확인'}</button>{passwordMode&&<p className="web-account-caption">등록된 이메일인 경우 인증번호를 보내드려요.</p>}</>}
          {step==='verify'&&<><p>등록된 이메일이라면 인증번호가 발송되었어요.</p><strong className="web-recovery-email">{email.trim()}</strong><label className="field"><span>인증번호</span><input name="verification_code" value={code} onChange={e=>setCode(e.target.value.replace(/\D/g,'').slice(0,6))} inputMode="numeric" autoComplete="one-time-code" maxLength={6} disabled={busy} placeholder="6자리 인증번호" required/></label><p className="web-account-caption" role="timer">{left?`남은 시간 ${Math.floor(left/60)}:${String(left%60).padStart(2,'0')}`:'인증번호가 만료되었어요. 다시 받아 주세요.'}</p><button className="web-account-button" type="submit" disabled={busy||!left}>인증번호 확인</button><button className="web-account-button is-plain" type="button" disabled={busy||!!wait} onClick={send}>{wait?`${wait}초 후 다시 받기`:'인증번호 다시 받기'}</button><p className="web-account-caption">다시 발송하면 이전 인증번호는 사용할 수 없어요.</p></>}
          {step==='reset'&&<><PasswordField label="새 비밀번호" name="new_password" value={password} onChange={e=>setPassword(e.target.value)} required disabled={busy} maxLength={1024} autoComplete="new-password" textToggle/><p className="web-account-caption">8자 이상으로 입력해 주세요.</p><PasswordField label="새 비밀번호 확인" name="password_confirmation" value={confirmation} onChange={e=>setConfirmation(e.target.value)} required disabled={busy} maxLength={1024} autoComplete="new-password" textToggle/>{!left&&<p className="web-account-error">인증 시간이 만료되었어요. 이메일 인증부터 다시 진행해 주세요.</p>}<button className="web-account-button" type="submit" disabled={busy||!left}>{busy?'변경 중…':'비밀번호 재설정'}</button></>}
          {step==='done'&&<><p role="status">비밀번호 재설정이 완료되었어요.</p><a className="web-account-button" href={`${loginUrl}?account=password-changed`}>로그인하기</a></>}
          {!!error&&<p className="web-account-error" role="alert">{error}</p>}
          {(step==='verify'||step==='reset')&&<button className="web-account-button is-plain" type="button" disabled={busy} onClick={restart}>이메일부터 다시 입력하기</button>}
        </form>
      </section>
      {step!=='done'&&<div className="web-recovery-links">{!passwordMode&&<a href="/account-recovery?kind=password">비밀번호 찾기</a>}<p className="web-account-caption">가입 이메일이 기억나지 않으면 관리자에게 가입 정보를 확인해 주세요.</p></div>}
    </main>
    <AccountModal open={!!result} title="아이디를 확인했어요" close={()=>setResult('')}><p>아래 이메일로 로그인해 주세요.</p><div className="web-account-result"><p className="web-account-caption">아이디(이메일)</p><strong>{result}</strong></div><a className="web-account-button" href={loginUrl}>로그인하기</a><button className="web-account-button is-plain" type="button" onClick={()=>setResult('')}>닫기</button></AccountModal>
  </div>;
}
