type Storage={getItem(key:string):Promise<string|null>;setItem(key:string,value:string):Promise<void>;removeItem(key:string):Promise<void>};
export type TutorValues=Record<string,string>;
const chunkSize=200000;
export function createTutorStorage(storage:Storage,scope:string){
  let queue=Promise.resolve();
  const indexKey=`didgo.web-tutor.v1:${scope}:index`;
  let index:Record<string,{token:string;count:number}>={};
  return {
    async read():Promise<TutorValues>{
      await queue.catch(()=>{});
      const raw=await storage.getItem(indexKey);index=raw?JSON.parse(raw):{};
      const values:TutorValues={};
      for(const [key,item]of Object.entries(index)){
        if(!Number.isInteger(item.count)||item.count<1||item.count>Math.ceil(50*1024*1024/chunkSize))throw new Error('Invalid saved notebook');
        let value='';for(let i=0;i<item.count;i++){const chunk=await storage.getItem(`${indexKey}:${item.token}:${i}`);if(chunk===null)throw new Error('Missing saved notebook');value+=chunk;}
        values[key]=value;
      }return values;
    },
    write(key:string,value:string|null){
      const task=queue.catch(()=>{}).then(async()=>{
        const previous=index[key],next={...index};
        if(value===null)delete next[key];
        else {
          const token=`${Date.now().toString(36)}-${Math.random().toString(36).slice(2)}`,count=Math.max(1,Math.ceil(value.length/chunkSize));
          for(let i=0;i<count;i++)await storage.setItem(`${indexKey}:${token}:${i}`,value.slice(i*chunkSize,(i+1)*chunkSize));
          next[key]={token,count};
        }
        // Publish the index only after every new chunk is durable.
        await storage.setItem(indexKey,JSON.stringify(next));index=next;
        if(previous)for(let i=0;i<previous.count;i++)await storage.removeItem(`${indexKey}:${previous.token}:${i}`).catch(()=>{});
      });queue=task;return task;
    },
    flush:()=>queue,
  };
}
