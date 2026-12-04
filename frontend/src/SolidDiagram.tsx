import { convexFaces } from "./concept-display";
import type { GeometryData } from "./GeometryVisual";

type Shape = "cylinder" | "cone" | "sphere" | "frustum";
const ink="#263b55",hidden="#8391a3",section="#edc65e";

function Solid({shape,cut,axis,generator,height,radii=[]}: {shape:Shape;cut?:"horizontal"|"axial"|"oblique";axis?:boolean;generator?:string;height?:boolean;radii?:string[]}) {
  const sphere=shape==='sphere',cone=shape==='cone',frustum=shape==='frustum';
  const top=74,bottom=226,rx=76,topR=frustum?36:rx;
  return <g stroke={ink} strokeWidth="1.7" fill="none" strokeLinejoin="round" strokeLinecap="round">
    {(cut==='horizontal'||cut==='oblique')&&<polygon points="48,149 242,125 310,171 116,196" fill={section} fillOpacity=".2" stroke="#b6a570" strokeWidth="1" />}
    {cut==='axial'&&<path d={sphere?'M180,74 A76,76 0 0 1 180,226 A76,76 0 0 1 180,74Z':cone?'M180,74 L104,226 L256,226Z':frustum?'M144,74 L216,74 L256,226 L104,226Z':'M104,74 H256 V226 H104Z'} fill={section} fillOpacity=".28" stroke="#b6a570" strokeWidth="1" />}
    {sphere?<>
      <circle cx="180" cy="150" r="76" />
      <path d="M104,150 A76,23 0 0 0 256,150" stroke={hidden} strokeDasharray="4 4" />
      <path d="M104,150 A76,23 0 0 0 256,150" transform="rotate(180 180 150)" />
      <ellipse cx="180" cy="150" rx="27" ry="76" stroke={hidden} strokeDasharray="4 4" />
    </>:<>
      {!cone&&<ellipse cx="180" cy={top} rx={topR} ry={frustum?12:22} />}
      <path d={`M${180-rx},${bottom} A${rx},22 0 0 1 ${180+rx},${bottom}`} stroke={hidden} strokeDasharray="4 4" />
      <path d={`M${180-rx},${bottom} A${rx},22 0 0 0 ${180+rx},${bottom}`} />
      <path d={cone?`M104,226 L180,74 L256,226`:`M${180-topR},${top} L104,226 M${180+topR},${top} L256,226`} />
    </>}
    {cut==='horizontal'&&<ellipse cx="180" cy="151" rx={sphere?76:cone?38:frustum?56:76} ry="20" fill={section} fillOpacity=".5" stroke="#987726" />}
    {cut==='oblique'&&<ellipse cx="180" cy="161" rx="67" ry="22" transform="rotate(-18 180 161)" fill={section} fillOpacity=".5" stroke="#987726" />}
    {axis&&<><path d="M180,36 V258" stroke={hidden} strokeDasharray="5 4" /><text x="191" y="137" fontSize="12" fill={ink} stroke="none">회전축</text></>}
    {generator&&<text x={cone?241:265} y="155" fontSize="12" fill={ink} stroke="none">{generator}</text>}
    {height&&<text x="271" y="154" fontSize="13" fill={ink} stroke="none">h</text>}
    {radii.map(label=>{const small=frustum&&label==='r',y=sphere?150:small?top:bottom,r=small?topR:rx;return <g key={label}><path d={`M180,${y} h${r}`} strokeDasharray="3 3" stroke={hidden}/><text x={180+r/2} y={y-8} fontSize="12" fill={ink} stroke="none">{label}</text></g>;})}
    {cut&&<text x={cut==='axial'?145:230} y={cut==='axial'?193:180} fontSize="12" fill="#765b1e" stroke="none">단면</text>}
  </g>;
}

export function solidShape(visual:GeometryData):Shape|undefined {
  const c=visual.caption;
  if(visual.type!=='geometry_3d'||Object.keys(visual.points).length<25)return;
  if(c.includes('원뿔대'))return 'frustum';
  if(c.includes('원기둥'))return 'cylinder';
  if(c.includes('원뿔'))return 'cone';
  if(/구[를의가]/.test(c))return 'sphere';
}

export function SolidDiagram({visual:v}: {visual:GeometryData}) {
  const shape=solidShape(v)!;
  const cut=v.caption.includes('비스듬히')?'oblique':v.caption.includes('수직인 평면')||v.caption.includes('교선은 원')?'horizontal':v.caption.includes('포함하는 평면')?'axial':undefined;
  const axis=v.lines?.some(l=>l.label==='회전축');
  const generator=v.lines?.find(l=>l.label?.includes('모선'))?.label;
  const radii=v.lines?.flatMap(l=>l.label==='r'||l.label==='R'?[l.label]:[]);
  return <figure className="concept-figure concept-geometry"><svg viewBox="0 0 360 300" role="img" aria-label={v.caption}>
    <Solid shape={shape} cut={cut} axis={axis} generator={generator} height={v.lines?.some(l=>l.label==='h')} radii={radii} />
    {v.caption.startsWith('평면 P')&&<text x="252" y="125" fontSize="12" fill={ink}>평면 P</text>}
  </svg><figcaption>{v.caption}</figcaption></figure>;
}

export function VolumeComparison({caption}: {caption:string}) {
  return <figure className="concept-figure"><svg viewBox="0 0 620 285" role="img" aria-label={caption}>
    {(['cone','sphere','cylinder'] as const).map((shape,i)=><g key={shape} transform={`translate(${i*205-25},0) scale(.68)`}>
      <Solid shape={shape} radii={['r']} /><path d="M277,74 h8 M281,74 V226 M277,226 h8" fill="none" stroke={hidden}/><text x="292" y="155" fontSize="16" fill={ink}>2r</text>
      <text x="180" y="280" textAnchor="middle" fontSize="17" fill={ink}>{['원뿔','구','원기둥'][i]}</text>
      <text x="180" y="310" textAnchor="middle" fontSize="17" fill="#2159a7">{i+1}</text>
    </g>)}
  </svg><figcaption>{caption}</figcaption></figure>;
}

export function RegularSolid({visual:v}: {visual:GeometryData}) {
  const vertices=Object.values(v.points),faces=convexFaces(vertices);
  const rotate=(p:number[])=>{const y=.54,x=.34,a=p[0]*Math.cos(y)+p[2]*Math.sin(y),b=-p[0]*Math.sin(y)+p[2]*Math.cos(y);return[a,p[1]*Math.cos(x)-b*Math.sin(x),p[1]*Math.sin(x)+b*Math.cos(x)];};
  const projected=vertices.map(rotate),extent=Math.max(...projected.flatMap(p=>p.slice(0,2).map(Math.abs))),scale=100/extent;
  const xy=(i:number)=>[180+projected[i][0]*scale,142-projected[i][1]*scale];
  const edges=new Map<string,{a:number;b:number;visible:boolean}>();
  for(const face of faces)for(let i=0;i<face.indices.length;i++){
    const a=face.indices[i],b=face.indices[(i+1)%face.indices.length],key=[a,b].sort((a,b)=>a-b).join(',');
    edges.set(key,{a,b,visible:(edges.get(key)?.visible??false)||rotate(face.normal)[2]>1e-8});
  }
  return <figure className="concept-figure concept-geometry"><svg viewBox="0 0 360 285" role="img" aria-label={v.caption}>
    {faces.filter(f=>rotate(f.normal)[2]>0).map((f,i)=><polygon key={i} points={f.indices.map(k=>xy(k).join(',')).join(' ')} fill="#f7faff" />)}
    {[...edges.values()].sort((a,b)=>Number(a.visible)-Number(b.visible)).map((e,i)=>{const a=xy(e.a),b=xy(e.b);return <line key={i} x1={a[0]} y1={a[1]} x2={b[0]} y2={b[1]} stroke={e.visible?ink:hidden} strokeWidth={e.visible?1.8:1.2} strokeDasharray={e.visible?undefined:'4 4'} />;})}
  </svg><figcaption>{v.caption}</figcaption></figure>;
}
