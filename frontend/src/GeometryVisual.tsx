import { useId } from "react";
import { DiagramText, MathText } from "./MathText";
import { RegularSolid, SolidDiagram, VolumeComparison, solidShape } from "./SolidDiagram";

export type GeometryData = {
  type: string; caption: string; points: Record<string, number[]>; point_labels?: Record<string,string>; point_label_offsets?: Record<string,number[]>;
  lines?: {kind:string;through:string[];label?:string;label_offset?:number;tick_marks?:number;parallel_marks?:number}[];
  planes?: {corners:string[];label:string}[];
  angles?: {vertex:string;arms:string[];mark:string;degrees?:number;label?:string;label_radius?:number;arc_marks?:number}[];
  arcs?: {center:string;through:string;sweep_offsets_degrees:number[]}[];
};
type Context={title:string;index:number};

function RayComparison({caption,id}: {caption:string;id:string}) {
  return <figure className="concept-figure concept-geometry"><svg viewBox="0 0 360 220" role="img" aria-label={caption}>
    <defs><marker id={id} viewBox="0 0 10 10" refX="9" refY="5" markerWidth="5" markerHeight="5" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10z" fill="#263b55" /></marker></defs>
    <g stroke="#263b55" strokeWidth="1.7" fill="none"><path d="M45,65 H315" markerEnd={`url(#${id})`} /><path d="M185,155 H45" markerEnd={`url(#${id})`} /></g>
    {[[45,65,'O'],[165,65,'A'],[270,65,'B'],[185,155,'A'],[65,155,'O']].map(([x,y,t],i)=><g key={i}><circle cx={Number(x)} cy={Number(y)} r="2.5" fill="#263b55" /><text x={Number(x)} y={Number(y)+20} textAnchor="middle" fontSize="12" fill="#263b55">{t}</text></g>)}
    <text x="180" y="36" textAnchor="middle" fontSize="12" fill="#263b55">반직선 OA = 반직선 OB</text>
    <text x="265" y="160" textAnchor="middle" fontSize="12" fill="#263b55">반직선 AO</text>
  </svg><figcaption><MathText text={caption} /></figcaption></figure>;
}

export function GeometryVisual({visual:v,context}:{visual:GeometryData;context?:Context}) {
  const id=useId();
  if(v.caption.includes('부피를 왼쪽부터 비교'))return <VolumeComparison caption={v.caption} />;
  if(solidShape(v))return <SolidDiagram visual={v} />;
  if(/^정(?:사|육|팔|십이|이십)면체$/.test(v.caption))return <RegularSolid visual={v} />;
  if(v.caption.startsWith('반직선 OA와 OB는'))return <RayComparison caption={v.caption} id={id} />;
  const project=(p:number[])=>v.type==='geometry_3d'?[p[0]-.55*p[1],(p[2]??0)+.35*p[1]]:p;
  const points=Object.fromEntries(Object.entries(v.points).map(([key,p])=>[key,project(p)]));
  const values=Object.values(points).map(p=>[...p]);
  for(const item of v.arcs??[]){const c=points[item.center],p=points[item.through],r=Math.hypot(p[0]-c[0],p[1]-c[1]),base=Math.atan2(p[1]-c[1],p[0]-c[0]);for(let i=0;i<=64;i++){const a=base+(item.sweep_offsets_degrees[0]+(item.sweep_offsets_degrees[1]-item.sweep_offsets_degrees[0])*i/64)*Math.PI/180;values.push([c[0]+r*Math.cos(a),c[1]+r*Math.sin(a)]);}}
  const xs=values.map(p=>p[0]),ys=values.map(p=>p[1]);
  const minX=Math.min(...xs),maxX=Math.max(...xs),minY=Math.min(...ys),maxY=Math.max(...ys);
  const scale=Math.min(250/Math.max(maxX-minX,1),185/Math.max(maxY-minY,1));
  const xy=(key:string)=>{const p=points[key];return [180+(p[0]-(minX+maxX)/2)*scale,145-(p[1]-(minY+maxY)/2)*scale];};
  const arc=(cx:number,cy:number,r:number,a:number,b:number)=>{
    const start=`M${cx+r*Math.cos(a)},${cy-r*Math.sin(a)}`;
    if(Math.abs(b-a)>=2*Math.PI-1e-8)return `${start} A${r},${r} 0 0 ${b>a?0:1} ${cx-r*Math.cos(a)},${cy+r*Math.sin(a)} A${r},${r} 0 0 ${b>a?0:1} ${cx+r*Math.cos(a)},${cy-r*Math.sin(a)}`;
    return `${start} A${r},${r} 0 ${Math.abs(b-a)>Math.PI?1:0} ${b>a?0:1} ${cx+r*Math.cos(b)},${cy-r*Math.sin(b)}`;
  };
  const crossing=(v.angles?.length??0)>=4 && v.lines?.some(l=>['l','m','n'].includes(l.label??''));
  const unlabelledNet=context?.title==='정다면체의 전개도'||context?.title==='정다면체가 다섯 가지뿐인 이유'||context?.title==='정다면체의 면의 한가운데를 이어 만든 도형';
  const visibleLabels=Object.entries(points).flatMap(([key])=>{
    if(unlabelledNet||crossing)return [];
    if(context?.title==='맞꼭지각의 정의 및 성질')return [];
    const label=v.point_labels?(v.point_labels[key]??''):(/^[A-Z]$/.test(key)?key:'');
    if(!label)return [];
    const p=xy(key),vertex=v.angles?.some(a=>a.vertex===key);
    const baseline=vertex?p[1]+19:p[1]-13;
    const tx=Math.max(20,Math.min(320,p[0]+(vertex?-10:6)));
    const offset=v.point_label_offsets?.[key]??[0,0];
    return [{key,label,p,x:tx+offset[0],y:baseline+offset[1]}];
  });
  return <figure className="concept-figure concept-geometry"><svg viewBox="0 0 360 300" role="img" aria-label={v.caption}>
    <defs><marker id={id} viewBox="0 0 10 10" refX="9" refY="5" markerWidth="5" markerHeight="5" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10z" fill="#263b55"/></marker></defs>
    {v.planes?.map((plane,i)=>{const pts=plane.corners.map(xy);return <g key={i}><polygon points={pts.map(p=>p.join(',')).join(' ')} fill={i%2?'#c4d8f0':'#f9e7ae'} fillOpacity=".45" stroke="#71849c"/><DiagramText x={Math.min(pts[0][0]+14,305)} y={pts[0][1]+18} text={plane.label} anchor="start" size={11}/></g>;})}
    {v.lines?.map((line,i)=>{
      const a=xy(line.through[0]),b=xy(line.through[1]),dx=b[0]-a[0],dy=b[1]-a[1],len=Math.hypot(dx,dy)||1,ux=dx/len,uy=dy/len;
      const start=line.kind==='line'?[a[0]-ux*18,a[1]-uy*18]:a,end=line.kind==='segment'?b:[b[0]+ux*18,b[1]+uy*18];
      const offset=line.label_offset??15;
      const labelX=line.kind==='segment'?(a[0]+b[0])/2-uy*offset:Math.max(18,Math.min(325,end[0]+uy*13));
      const labelY=line.kind==='segment'?(a[1]+b[1])/2+ux*offset:Math.max(18,Math.min(270,end[1]-ux*13));
      return <g key={i} stroke="#263b55" fill="none" strokeWidth="1.6"><line x1={start[0]} y1={start[1]} x2={end[0]} y2={end[1]} markerStart={!crossing&&line.kind==='line'?`url(#${id})`:undefined} markerEnd={!crossing&&line.kind!=='segment'?`url(#${id})`:undefined}/>
        {Array.from({length:line.tick_marks??(crossing?0:line.parallel_marks)??0},(_,n)=>{const mx=(a[0]+b[0])/2+ux*(n-1)*5,my=(a[1]+b[1])/2+uy*(n-1)*5;return <path key={n} d={line.parallel_marks?`M${mx-ux*4-uy*4},${my-uy*4+ux*4} L${mx},${my} L${mx-ux*4+uy*4},${my-uy*4-ux*4}`:`M${mx-uy*5},${my+ux*5} L${mx+uy*5},${my-ux*5}`}/>;})}
        {line.label&&<DiagramText x={labelX} y={labelY} text={line.label} size={11} />}
      </g>;
    })}
    {v.arcs?.map((item,i)=>{const c=xy(item.center),p=xy(item.through),r=Math.hypot(p[0]-c[0],p[1]-c[1]),angle=Math.atan2(c[1]-p[1],p[0]-c[0]);return <path key={i} d={arc(c[0],c[1],r,angle+item.sweep_offsets_degrees[0]*Math.PI/180,angle+item.sweep_offsets_degrees[1]*Math.PI/180)} fill="none" stroke="#b46732" strokeWidth="1.5"/>;})}
    {v.angles?.map((item,i)=>{const c=xy(item.vertex),p=xy(item.arms[0]),q=xy(item.arms[1]),a=Math.atan2(c[1]-p[1],p[0]-c[0]);let delta=Math.atan2(c[1]-q[1],q[0]-c[0])-a;while(delta>Math.PI)delta-=2*Math.PI;while(delta< -Math.PI)delta+=2*Math.PI;const b=a+delta,r=16,right=item.mark.includes('right');return <g key={i} fill="none" stroke="#44678e" strokeWidth="1.2">
      {right?<path d={`M${c[0]+r*Math.cos(a)},${c[1]-r*Math.sin(a)} l${r*Math.cos(b)},${-r*Math.sin(b)} l${-r*Math.cos(a)},${r*Math.sin(a)}`}/>:Array.from({length:item.arc_marks??1},(_,j)=><path key={j} d={arc(c[0],c[1],r+j*4,a,b)}/>)}
      {(item.label||item.degrees!==undefined)&&<DiagramText x={c[0]+(item.label_radius??31)*Math.cos((a+b)/2)} y={c[1]-(item.label_radius??31)*Math.sin((a+b)/2)+3} text={item.label??`${item.degrees}°`} size={11} color="#244a78" />}
    </g>;})}
    {visibleLabels.map(({key,label,p,x,y})=><g key={key}><circle cx={p[0]} cy={p[1]} r="2" fill="#263b55"/><DiagramText x={x} y={y} text={label} size={11} anchor="start" /></g>)}
  </svg><figcaption><MathText text={v.caption} /></figcaption></figure>;
}
