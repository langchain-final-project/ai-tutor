import React, { useEffect, useState } from 'react';
import {createRoot} from 'react-dom/client';
import {TutorWorkspace} from '../../frontend/src/TutorWorkspace';
import 'katex/dist/katex.min.css';
import {installBridge} from './bridge';
import './mobile.css';
const config=window.__DIDGO_TUTOR_CONFIG;
const bridge=installBridge(config);
location.replace(config.hash);
class Boundary extends React.Component {
  state={error:false};
  static getDerivedStateFromError(){return {error:true};}
  componentDidCatch(error){bridge.post({type:'ui-error',message:error.message});}
  render(){return this.state.error?<div role="alert"><p>화면을 표시하지 못했어요. 작성한 내용은 보관돼 있어요.</p><button onClick={()=>bridge.post({type:'reload'})}>다시 열기</button></div>:this.props.children;}
}
function App(){
  const [hash,setHash]=useState(location.hash);
  useEffect(()=>{
    let current=location.hash;
    const change=()=>{
      const href=location.href;
      if(location.hash.startsWith('#tutor/')){
        current=location.hash;
        setHash(current);
      }else{
        // Native destinations are not WebView routes. Retain the active
        // workspace when a redirect (rather than an anchor click) opens one.
        history.replaceState(history.state,'',current);
      }
      bridge.post({type:'navigation',href});
    };
    window.addEventListener('hashchange',change);
    bridge.post({type:'ready'});
    change();
    return()=>window.removeEventListener('hashchange',change);
  },[]);
  const [path,query='']=hash.slice(1).split('?');const params=new URLSearchParams(query);
  const session=/^tutor\/(\d+)$/.exec(path)?.[1]??null;
  const submission=/^tutor\/from-submission\/(\d+)$/.exec(path)?.[1]??null;
  if(!path.startsWith('tutor/'))return <p>화면을 이동하고 있어요…</p>;
  return <Boundary key={hash}><TutorWorkspace key={hash} sessionId={session} sourceSubmissionId={submission} userId={config.userId} loginUrl="/login" origin={params.get('origin')??undefined} freshStart={params.get('fresh')==='1'}/></Boundary>;
}
createRoot(document.getElementById('root')).render(<App/>);
