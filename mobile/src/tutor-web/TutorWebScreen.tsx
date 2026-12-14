import AsyncStorage from '@react-native-async-storage/async-storage';
import {getRecordingPermissionsAsync,requestRecordingPermissionsAsync} from 'expo-audio';
import {File} from 'expo-file-system';
import * as ImagePicker from 'expo-image-picker';
import {router,useFocusEffect,useLocalSearchParams} from 'expo-router';
import {setStatusBarStyle} from 'expo-status-bar';
import {useCallback,useEffect,useMemo,useRef,useState} from 'react';
import {Modal,ActivityIndicator,AppState,BackHandler,Pressable,StyleSheet,Text,View} from 'react-native';
import {useSafeAreaInsets} from 'react-native-safe-area-context';
import {WebView,type WebViewMessageEvent,type WebViewProps} from 'react-native-webview';
import {api,draftOrigin} from '../api';
import {useSession} from '../auth/SessionProvider';
import {useQuestionDraft} from '../question/QuestionProvider';
import {PracticeReader} from '../practice/PracticeReader';
import {storageKey, type Semester} from '../practice/model';
import {StudyHeader} from '../components/StudyHeader';
import {CameraCaptureModal} from '../question/CameraCaptureModal';
import {emptyDraft} from '../question/state';
import type {PhotoAsset} from '../question/api';
import {colors,fonts} from '../theme';
import {tutorJs,tutorCss} from './generated/bundle';
import {tutorHtml} from './html';
import {nativeMultipart} from './files';
import {migrateTutorDraft,nativeTutorHash,newQuestionMetadata} from './model';
import {bytesBase64,tutorWebOrigin,tutorWebRoute,webFetchRequest} from './protocol';
import {createTutorStorage,type TutorValues} from './storage';
import {createTutorTransport} from './transport';

export function TutorWebScreen(){
  const {profile}=useSession();if(!profile)return null;
  return <ScopedTutor key={`${draftOrigin}:${profile.user_id}`} userId={profile.user_id}/>;
}
function ScopedTutor({userId}:{userId:string}){
  const drafts=useQuestionDraft(),params=useLocalSearchParams<{session?:string;origin?:string;fresh?:string;resume?:string}>();
  const latest=useRef(drafts);
  useEffect(()=>{latest.current=drafts;},[drafts]);
  const insets=useSafeAreaInsets();
  const [lesson,setLesson]=useState<{semester:Semester;hash:string}|null>(null);
  const closeLesson=useCallback(()=>setLesson(null),[]);
  const web=useRef<WebView<WebViewProps>>(null),alive=useRef(true);
  const [initial,setInitial]=useState<{hash:string;storage:TutorValues}|null>(null);
  const [error,setError]=useState(''),[saveError,setSaveError]=useState(''),[ready,setReady]=useState(false),[reload,setReload]=useState(0);
  const [camera,setCamera]=useState<string|null>(null);const picker=useRef<string|null>(null);
  const [damaged,setDamaged]=useState(false);
  const storage=useMemo(()=>createTutorStorage(AsyncStorage,`${draftOrigin}:${userId}`,()=>setDamaged(true)),[userId]);
  const send=useCallback((message:unknown)=>{if(alive.current)web.current?.injectJavaScript(`window.didgoTutorReceive?.(${JSON.stringify(message).replace(/</g,'\\u003c')});true;`);},[]);
  const [listeners]=useState(()=>new Set<(message:unknown)=>void>());
  const transport=useMemo(()=>createTutorTransport({response:api.webResponse,multipart:nativeMultipart,send:message=>listeners.forEach(receive=>receive(message))}),[listeners]);
  useEffect(()=>{listeners.add(send);return()=>{listeners.delete(send);};},[listeners,send]);
  useEffect(()=>{alive.current=true;return()=>{alive.current=false;transport.dispose();};},[transport]);
  useEffect(()=>{
    if(!drafts.hydrated)return;let active=true;
    storage.read().then(async values=>{
      const draft=latest.current.read(),migrated=migrateTutorDraft(values,draft,userId);
      for(const [key,value]of Object.entries(migrated))if(value!==values[key])await storage.write(key,value);
      if(active)setInitial({hash:nativeTutorHash(draft),storage:migrated});
    }).catch(()=>{if(active)setError('작성 중인 노트를 불러오지 못했어요. 다시 열어 주세요.');});
    return()=>{active=false;};
  },[drafts.hydrated,storage,userId,reload]);
  const source=useMemo(()=>initial?{html:tutorHtml({userId,...initial},tutorJs,tutorCss),baseUrl:tutorWebOrigin+'/'}:null,[initial,userId]);
  useEffect(()=>{
    if(!ready)return;
    if(params.fresh==='1'){
      const origin = ['today','continue','learning'].includes(params.origin??'') ? params.origin : '';
      web.current?.injectJavaScript(`window.didgoTutorFresh?.(${JSON.stringify(origin)});true;`);
      router.setParams({fresh:'',resume:'',session:'',origin:''});return;
    }
    if(params.resume==='1'&&!params.session){
      const draft=latest.current.read();
      const origin=params.origin;
      const hash=nativeTutorHash(origin==='today'||origin==='continue'||origin==='learning'?{...draft,origin}:draft);
      web.current?.injectJavaScript(`window.didgoTutorNavigate?.(${JSON.stringify(hash)});true;`);
      router.setParams({resume:'',origin:''});return;
    }
    const session=Number(params.session),origin=['today','continue','learning'].includes(params.origin??'')?params.origin:undefined;
    if(Number.isSafeInteger(session)&&session>0){
      let active=true;
      void (async()=>{
        const previous=await latest.current.restoreSession(session);
        if(previous){
          const values=await storage.read(),migrated=migrateTutorDraft(values,previous,userId);
          if(active)web.current?.injectJavaScript(`window.didgoTutorImport?.(${JSON.stringify(migrated).replace(/</g,'\\u003c')});true;`);
        }
        if(!active)return;
        const hash=`#tutor/${session}${origin?`?origin=${origin}`:''}`;
        web.current?.injectJavaScript(`window.didgoTutorNavigate?.(${JSON.stringify(hash)});true;`);
        router.setParams({session:'',origin:'',resume:''});
      })().catch(()=>setSaveError('이전 풀이를 불러오지 못했어요. 다시 선택해 주세요.'));
      return()=>{active=false;};
    }
  },[ready,params.session,params.origin,params.fresh,params.resume,storage,userId]);
  useFocusEffect(useCallback(()=>{
    setStatusBarStyle('dark');
    const visible=(active:boolean)=>web.current?.injectJavaScript(`window.dispatchEvent(new CustomEvent('didgo-native-visibility',{detail:${active}}));true;`);
    visible(true);const state=AppState.addEventListener('change',value=>visible(value==='active'));
    const subscription=BackHandler.addEventListener('hardwareBackPress',()=>{web.current?.injectJavaScript("window.dispatchEvent(new Event('didgo-native-back'));true;");return true;});
    return()=>{visible(false);setStatusBarStyle('light');state.remove();subscription.remove();};
  },[]));
  async function deliverPhoto(id:string,photo:PhotoAsset){
    const file=new File(photo.uri);if(!file.exists||file.size>30*1024*1024)throw new Error('사진 파일을 확인해 주세요. 사진은 30MB 이하로 선택해 주세요.');
    const data=bytesBase64(await file.bytes());
    send({type:'rpc-result',id,value:{name:photo.fileName??'problem.jpg',mime:photo.mimeType??'image/jpeg',data}});picker.current=null;
  }
  async function pick(id:string,capture:boolean){
    if(picker.current){send({type:'rpc-result',id,error:'사진 선택을 먼저 마쳐 주세요.'});return;}picker.current=id;
    if(capture){setCamera(id);return;}
    try{
      const permission=await ImagePicker.requestMediaLibraryPermissionsAsync();if(!permission.granted)throw new Error('사진 선택 권한을 허용해 주세요.');
      const result=await ImagePicker.launchImageLibraryAsync({mediaTypes:['images'],allowsEditing:false,quality:1});
      if(result.canceled){send({type:'rpc-result',id,value:null});picker.current=null;}else await deliverPhoto(id,result.assets[0]);
    }catch(failure){send({type:'rpc-result',id,error:failure instanceof Error?failure.message:'사진을 선택하지 못했어요.'});picker.current=null;}
  }
  function navigate(href:string){
    const route=tutorWebRoute(href);if(!route)return;
    // Keep the original WebView (and its ink, photos, scroll and in-flight state) mounted.
    if(route.kind==='concept'){setLesson(route);return;}
    if(route.kind==='tutor'){
      const previous=latest.current.read();
      const origin=route.origin??'question';
      if(route.session&&(route.session!==previous.sessionId||origin!==previous.origin)){
        const draft=route.session===previous.sessionId?previous:emptyDraft();
        void latest.current.commit({...draft,stage:'solve',sessionId:route.session,origin}).catch(()=>setSaveError('이어서 풀기 위치를 저장하지 못했어요.'));
      }else if(route.submission&&(previous.stage!=='review'||route.submission!==previous.submissionId)){
        void latest.current.commit({...emptyDraft(),stage:'review',submissionId:route.submission,origin}).catch(()=>setSaveError('문제 사진 위치를 저장하지 못했어요.'));
      }else if(route.fresh&&previous.stage!=='input'){
        void latest.current.commit(emptyDraft()).catch(()=>setSaveError('이어서 풀기 위치를 저장하지 못했어요.'));
      }
      return;
    }
    const path=route.path==='/'?'/(tabs)':`/(tabs)/${route.path}`;
    router.navigate(path as '/(tabs)');
  }
  function reopen(){transport.dispose();setReady(false);setInitial(null);setError('');setReload(x=>x+1);}
  function message(event:WebViewMessageEvent){
    if(event.nativeEvent.data.length>65*1024*1024)return;
    try{
      const value=JSON.parse(event.nativeEvent.data);
      if(value.type==='fetch'){
        const request=webFetchRequest(value);
        if(request)void transport.fetch(request);else if(typeof value.id==='string')send({type:'response-error',id:value.id,message:'이 요청은 앱에서 지원하지 않아요.'});
      }else if(value.type==='abort'&&typeof value.id==='string')transport.abort(value.id);
      else if(value.type==='ready')setReady(true);
      else if(value.type==='navigation'&&typeof value.href==='string')navigate(value.href);
      else if(value.type==='pick'&&typeof value.id==='string')void pick(value.id,value.camera===true);
      else if(value.type==='microphone'&&typeof value.id==='string')void getRecordingPermissionsAsync()
        .then(permission=>permission.granted?permission:requestRecordingPermissionsAsync())
        .then(result=>send({type:'rpc-result',id:value.id,value:result.granted}))
        .catch(()=>send({type:'rpc-result',id:value.id,value:false}));
      else if(value.type==='storage'&&typeof value.key==='string'&&value.key.startsWith(`didgo:`)&&value.key.length<300&&(value.value===null||typeof value.value==='string'&&value.value.length<=50*1024*1024)){
        const metadata=newQuestionMetadata(latest.current.read(),userId,value.key,value.value);
        void Promise.all([storage.write(value.key,value.value),metadata&&latest.current.commit(metadata)])
          .then(()=>setSaveError('')).catch(()=>setSaveError('노트를 기기에 저장하지 못했어요. 저장 공간을 확인해 주세요.'));
      }else if(value.type==='reload')reopen();
    }catch{/* Ignore malformed bridge messages. */}
  }
  return <View style={[styles.fill,{paddingTop:insets.top}]}>
    {damaged&&<Pressable accessibilityRole="button" accessibilityLabel="저장 오류 안내 닫기" onPress={()=>setDamaged(false)}>
      <Text accessibilityRole="alert" style={styles.error}>일부 기기 기록을 읽지 못했어요. 복원한 풀이를 확인해 주세요.　닫기</Text>
    </Pressable>}
    {!!saveError&&<Text accessibilityRole="alert" style={styles.error}>{saveError}</Text>}
    {error?<View style={styles.center}><Text style={styles.text}>{error}</Text><Pressable onPress={reopen}><Text style={styles.text}>다시 열기</Text></Pressable></View>:source?<WebView<WebViewProps> ref={web} source={source} style={styles.fill} javaScriptEnabled domStorageEnabled={false} originWhitelist={['*']}
      allowFileAccess={false} allowFileAccessFromFileURLs={false} allowUniversalAccessFromFileURLs={false} mixedContentMode="never"
      setSupportMultipleWindows={false} javaScriptCanOpenWindowsAutomatically={false} allowsFullscreenVideo mediaPlaybackRequiresUserAction
      nestedScrollEnabled textZoom={100} onMessage={message}
      onShouldStartLoadWithRequest={request=>{if(request.url==='about:blank'||request.url.startsWith(tutorWebOrigin+'/'))return true;navigate(request.url);return false;}}
      onError={()=>setError('튜터 화면을 열지 못했어요. 다시 열어 주세요.')} onContentProcessDidTerminate={()=>setError('튜터 화면을 다시 열어 주세요. 작성한 노트는 기기에 보관돼 있어요.')}/>:<View style={styles.center}><ActivityIndicator color={colors.navy}/><Text style={styles.text}>튜터를 준비하고 있어요…</Text></View>}
    {lesson&&<Modal visible animationType="slide" onRequestClose={closeLesson}>
      <View style={[styles.fill,{paddingBottom:insets.bottom}]}>
        <StudyHeader title="풀던 문제로 돌아가기" back={closeLesson}/>
        <PracticeReader mode="concepts" semester={lesson.semester} initialHash={lesson.hash}
          accountKey={storageKey(draftOrigin,userId)} menu={closeLesson} chooseSemester={closeLesson}/>
      </View>
    </Modal>}
    {camera&&<CameraCaptureModal select={photo=>deliverPhoto(camera,photo)} close={()=>{if(picker.current){send({type:'rpc-result',id:picker.current,value:null});picker.current=null;}setCamera(null);}}/>}
  </View>;
}
const styles=StyleSheet.create({fill:{flex:1,backgroundColor:colors.white},center:{flex:1,justifyContent:'center',alignItems:'center',gap:20,padding:24},text:{fontFamily:fonts.medium,color:colors.navy,fontSize:15,lineHeight:24},error:{color:colors.error,padding:12,fontFamily:fonts.medium}});
