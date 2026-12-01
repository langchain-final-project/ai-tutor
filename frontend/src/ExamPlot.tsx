import { useId } from "react";
import { sampleRelation } from "./concept-graph";
import type { GraphSeries } from "./concept-graph";
import { MathText } from "./MathText";
export type ExamPlotData={caption:string;show_grid?:boolean;show_ticks?:boolean;x_range:number[];y_range:number[];x_step:number;y_step:number;x_label:string;y_label:string;points:{x:number;y:number;label:string}[];segments:number[][][];polygons:number[][][];series:GraphSeries[]};
export function ExamPlot({plot:p}:{plot:ExamPlotData}){
 const id=useId();const w=500,h=380;
 const unit=Math.min(390/(p.x_range[1]-p.x_range[0]),285/(p.y_range[1]-p.y_range[0]));
 const coordinate=p.x_label==='x'&&p.y_label==='y';
 const pw=coordinate?(p.x_range[1]-p.x_range[0])*unit:390;
 const ph=coordinate?(p.y_range[1]-p.y_range[0])*unit:285;
 const left=55+(390-pw)/2,top=28+(285-ph)/2;
 const x=(n:number)=>left+(n-p.x_range[0])/(p.x_range[1]-p.x_range[0])*pw;
 const y=(n:number)=>top+ph-(n-p.y_range[0])/(p.y_range[1]-p.y_range[0])*ph;
 const xt=Array.from({length:Math.floor((p.x_range[1]-p.x_range[0])/p.x_step)+1},(_,i)=>p.x_range[0]+i*p.x_step);
 const yt=Array.from({length:Math.floor((p.y_range[1]-p.y_range[0])/p.y_step)+1},(_,i)=>p.y_range[0]+i*p.y_step);
 const xy=(pts:number[][])=>pts.map(v=>`${x(v[0])},${y(v[1])}`).join(' ');
 return <figure className="concept-figure"><svg viewBox={`0 0 ${w} ${h}`} role="img" aria-label={p.caption}>
 <defs><marker id={id} viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" orient="auto"><path d="M0 0 L10 5 L0 10Z" fill="#263b55"/></marker><clipPath id={`${id}-clip`}><rect x={left} y={top} width={pw} height={ph}/></clipPath></defs>
 {xt.map(v=><g key={v}>{p.show_grid!==false&&<path d={`M${x(v)},${top} V${top+ph}`} stroke="#e4eaf3"/>}<text x={x(v)} y={y(0)+17} fontSize="10" fill="#66778c" textAnchor="middle">{p.show_ticks===false||v===0?'':v}</text></g>)}
 {yt.map(v=><g key={v}>{p.show_grid!==false&&<path d={`M${left},${y(v)} H${left+pw}`} stroke="#e4eaf3"/>}<text x={x(0)-10} y={y(v)+3} fontSize="10" fill="#66778c" textAnchor="end">{p.show_ticks===false||v===0?'':v}</text></g>)}
 <path d={`M${left},${y(0)} H${left+pw+12} M${x(0)},${top+ph} V${top-9}`} fill="none" stroke="#263b55" strokeWidth="1.5"/>
 <path d={`M${left+pw},${y(0)} h12`} stroke="#263b55" markerEnd={`url(#${id})`}/><path d={`M${x(0)},${top} v-9`} stroke="#263b55" markerEnd={`url(#${id})`}/>
 <text x={x(0)-12} y={y(0)+17} fontSize="11" fill="#263b55">O</text>
 <text x={left+pw+12} y={y(0)+35} textAnchor="end" fontSize="11" fill="#263b55">{p.x_label}</text><text x={x(0)} y={Math.max(12,top-16)} textAnchor="middle" fontSize="11" fill="#263b55">{p.y_label}</text>
 <g clipPath={`url(#${id}-clip)`}>
 {p.polygons.map((v,i)=><polygon key={i} points={xy(v)} fill={i%2?'#f6d277':'#7da9df'} fillOpacity=".25" stroke="#476f9f" strokeWidth="1.7"/>)}
 {p.series.map((s,i)=>sampleRelation(s,p.x_range,p.y_range).map((branch,j)=><polyline key={`${i}-${j}`} points={branch.map(v=>`${x(v.x)},${y(v.y)}`).join(' ')} fill="none" stroke={i%2?'#b66b2d':'#2159a7'} strokeWidth="1.7"/>))}
 {p.segments.map((v,i)=><polyline key={i} points={xy(v)} fill="none" stroke="#2159a7" strokeWidth="2"/>)}
 </g>
 {p.points.map((v,i)=><g key={i}><circle cx={x(v.x)} cy={y(v.y)} r="3" fill="#263b55"/><text x={x(v.x)+7} y={y(v.y)-8} fontSize="12" fill="#263b55">{v.label}</text></g>)}
 </svg>{p.series.some(s=>s.label)&&<div className="concept-graph-legend">{p.series.map((s,i)=><span key={i}><i style={{background:i%2?'#b66b2d':'#2159a7'}}/>{s.label}</span>)}</div>}<figcaption><MathText text={p.caption}/></figcaption></figure>;
}
