import React, { useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import { AdminOcrReviewDetail } from "../src/AdminOcrReviewDetail";
import type { OcrReview } from "../src/adminOcrApi";
import "../src/admin-ocr-review.css";

const raw = JSON.stringify({
  hybrid_transcription: { qwen: { transcription: {raw_text: "[본문과 선택지]\n함수 y=2x+1\n[표]\nx | 1 | 2\ny | 3 | 5\n[그림에 표시된 정보]\nAB=3, AC=4\n[판독 불가]\n없음"}}, omniedu:{transcription:{raw_text:"표의 y값 3, 5. 삼각형 ABC에서 ∠BAC=90°. 그래프의 축 눈금 1."}} },
  unknown_future_field: { label: "새 추가 필드도 보존", value: "<script>실행하지 않는 원문</script>" },
});
const base: OcrReview = {
  review_id: "42", created_at: "2026-12-04T01:00:00Z", original_filename: "개발검증.png", student_name: "테스트 학생",
  recognized_equation: "함수 \\(y=2x+1\\)의 그래프를 확인하시오.", confirmed_equation: "학생이 고친 본문: 함수 y=2x+2",
  version_number: 2, confirmed_at: "2026-12-04T01:05:00Z", is_modified: true, has_student_edit: true, status:"pending", failure_code:null,
  admin_corrected_text:null, admin_revision:0, admin_corrected_at:null, admin_corrected_by:null, admin_correction_stale:false,
  ocr_source_is_student_basis:true, ocr_source:{id:"8",model_name:"Qwen+OmniEdu",model_version:null,pipeline_version:"hybrid",status:"completed",ocr_text:"함수 y=2x+1",equation_latex:null,figure_text:null,raw_response_json:raw,error_message:null,created_at:"2026-12-04T01:00:00Z"},
  ocr_document:{schema_version:"ocr-document-v1",body:"함수 \\(y=2x+1\\)의 그래프를 확인하시오.",blocks:[
    {id:"f",kind:"formula",label:"본문의 수식",text:"y=2x+1",body_match:"\\(y=2x+1\\)",rows:[],conditions:[],formulas:[]},
    {id:"t",kind:"table",label:"인식한 표",text:"x\t1\t2\ny\t3\t5",rows:[["x","1","2"],["y","3","5"]],conditions:[],formulas:[]},
    {id:"shape",kind:"figure",label:"도형에서 읽은 조건",text:"AB=3, AC=4, ∠BAC=90°",rows:[],conditions:["AB=3","AC=4","∠BAC=90°"],formulas:[]},
    {id:"g",kind:"graph",label:"그래프 조건",text:"x축·y축 눈금 1",rows:[],conditions:["A(1,3)"],formulas:["y=2x+1"]},
  ]},admin_correction_history:[],
};
base.ocr_attempts=[base.ocr_source!];
const photo="data:image/svg+xml,"+encodeURIComponent('<svg xmlns="http://www.w3.org/2000/svg" width="640" height="480"><rect width="640" height="480" fill="white"/><text x="40" y="65" font-size="26">OCR review test photo</text><path d="M120 330L120 120L400 330Z" fill="none" stroke="#14274e" stroke-width="4"/><text x="90" y="360">A</text><text x="90" y="100">B</text><text x="410" y="350">C</text></svg>');
function Fixture(){
  const [review,setReview]=useState(base),[conflict,setConflict]=useState(false);
  useEffect(()=>{const original=window.fetch;window.fetch=async(input,options)=>{
    if(String(input)!=="/api/admin/ocr-reviews/42")throw new Error("Fixture blocked a non-test API call");
    if(options?.method!=="PATCH")return Response.json(review);
    if(conflict)return Response.json({detail:"fixture conflict"},{status:409});
    const body=JSON.parse(String(options.body));
    return Response.json({...review,admin_revision:review.admin_revision+1,admin_corrected_text:body.content_text,admin_correction_document:body.correction_document,admin_corrected_at:new Date().toISOString(),admin_corrected_by:"테스트 관리자",admin_correction_history:[{revision:review.admin_revision+1,content_text:body.content_text,corrected_at:new Date().toISOString(),corrected_by:"테스트 관리자",source_ocr_result_id:"8",document:body.correction_document},...(review.admin_correction_history??[])]});
  };return()=>{window.fetch=original;};},[review,conflict]);
  return <div className="admin-ocr"><label><input type="checkbox" checked={conflict} onChange={e=>setConflict(e.target.checked)}/>저장 충돌 응답 시험</label>
    <AdminOcrReviewDetail review={review} imageUrl={photo} photoError="" onRetryPhoto={()=>{}} onBack={()=>{}} onSaved={setReview}/></div>;
}
createRoot(document.getElementById("root")!).render(<React.StrictMode><Fixture/></React.StrictMode>);
