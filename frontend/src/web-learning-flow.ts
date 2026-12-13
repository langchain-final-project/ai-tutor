import { ApiError } from "./auth";
import { learningPathApi } from "./api/learningPath";
import type { LearningPath } from "./api/learningPath";
import { homeApi } from "./student-home-api";
type Port = Pick<typeof learningPathApi,"get"|"start"|"adopt"|"complete"|"next"> & {openPath(id:number,signal?:AbortSignal):Promise<number>};
export function createWebLearningFlow(port:Port={...learningPathApi,openPath:homeApi.openPath}) {
  return {
    async advance(sourceId:number,previous:LearningPath|null,remediationOnly:boolean,signal?:AbortSignal) {
      let path=previous?await port.get(previous.id,signal):await port.start(sourceId,signal);
      let legacy=false;
      if(!path.mobile_review) {
        try {path=await port.adopt(path.id,signal);}
        catch(error) {if(error instanceof ApiError && error.status===404 && error.detail==="Not Found")legacy=true;else throw error;}
      }
      if(!previous&&remediationOnly)return {path,sessionId:null,legacy};
      return {path,sessionId:await port.openPath(path.id,signal),legacy};
    },
    async replaceAssessment(path: LearningPath, sessionId: number, signal?: AbortSignal) {
      if (!path.next_action.alternative_practice || !path.next_action.available || path.active_session_id !== sessionId)
        throw new Error("학습 상태를 다시 확인해 주세요.");
      return port.next(path.id, path.revision, signal);
    },
    async complete(path:LearningPath,sessionId:number,signal?:AbortSignal) {
      try {return await port.complete(path.id,path.revision,sessionId,signal);}
      catch(error) {
        if(signal?.aborted || error instanceof ApiError && error.status===401)throw error;
        try {const fresh=await port.get(path.id,signal);if(fresh.mobile_review?.last_completed_session_id===sessionId)return fresh;} catch { /* Keep the original failure; never automatically POST twice. */ }
        throw error;
      }
    },
  };
}
export const webLearningFlow=createWebLearningFlow();
