import {Directory,File,Paths} from 'expo-file-system';
import {base64Bytes,type WebFilePart} from './protocol';
export async function nativeMultipart(parts:WebFilePart[]){
  const directory=new Directory(Paths.cache,`tutor-upload-${Date.now()}-${Math.random().toString(36).slice(2)}`);
  directory.create();const body=new FormData();
  try{
    for(const [index,part]of parts.entries()){
      if(part.text!==undefined){body.append(part.field,part.text);continue;}
      const bytes=base64Bytes(part.data??'');
      if(!bytes.length)throw new Error('전송할 파일을 준비하지 못했어요. 다시 시도해 주세요.');
      if(bytes.length>30*1024*1024)throw new Error('파일은 30MB 이하로 선택해 주세요.');
      const safeName=(part.name??'upload').replace(/[^\w.가-힣-]/g,'_').slice(-150);
      const file=new File(directory,`${index}-${safeName}`);file.create();
      await file.write(bytes);
      if(!file.exists||file.size!==bytes.length)throw new Error('전송할 파일을 완전히 저장하지 못했어요. 다시 시도해 주세요.');
      body.append(part.field,file);
    }
    return {body,dispose(){try{directory.delete();}catch{/* Cache cleanup can be retried by Android. */}}};
  }catch(error){try{directory.delete();}catch{}throw error;}
}
