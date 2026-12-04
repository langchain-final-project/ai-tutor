// Typeset radicals embedded in prose as mathematics instead of a detached √ glyph.
export function radicalParts(text: string) {
  const parts: {text: string; latex?: string}[] = [];
  const pattern = /√\s*(\([^()]+\)|\d+(?:\.\d+)?|[a-zA-Zα-ωπ])/g;
  let from = 0;
  for (const match of text.matchAll(pattern)) {
    if (match.index! > from) parts.push({text: text.slice(from, match.index)});
    let value = match[1].replace(/^\(|\)$/g, "").replace(/π/g, "\\pi").replace(/²/g, "^2").replace(/³/g, "^3");
    if (/^\d+\/\d+$/.test(value)) {const [a,b]=value.split('/');value=`\\frac{${a}}{${b}}`;}
    parts.push({text: match[0], latex: `\\sqrt{${value}}`});
    from = match.index! + match[0].length;
  }
  if (from < text.length) parts.push({text: text.slice(from)});
  return parts;
}


type Vec=number[];
const sub=(a:Vec,b:Vec)=>a.map((x,i)=>x-b[i]);
const dot=(a:Vec,b:Vec)=>a.reduce((s,x,i)=>s+x*b[i],0);
const cross=(a:Vec,b:Vec)=>[a[1]*b[2]-a[2]*b[1],a[2]*b[0]-a[0]*b[2],a[0]*b[1]-a[1]*b[0]];
const unit=(a:Vec)=>a.map(x=>x/Math.hypot(...a));

// Recover polygonal faces, so back edges can be dashed without changing the solid.
export function convexFaces(points:Vec[]) {
  const found=new Map<string,{indices:number[];normal:Vec}>();
  for(let i=0;i<points.length;i++)for(let j=i+1;j<points.length;j++)for(let k=j+1;k<points.length;k++){
    let n=cross(sub(points[j],points[i]),sub(points[k],points[i]));if(Math.hypot(...n)<1e-7)continue;n=unit(n);
    const distances=points.map(p=>dot(n,sub(p,points[i])));
    if(distances.some(x=>x>1e-6)&&distances.some(x=>x< -1e-6))continue;
    if(distances.some(x=>x>1e-6))n=n.map(x=>-x);
    const indices=distances.flatMap((d,t)=>Math.abs(d)<1e-6?[t]:[]),key=indices.join(',');
    if(found.has(key))continue;
    const center=points[0].map((_,axis)=>indices.reduce((sum,t)=>sum+points[t][axis],0)/indices.length);
    const u=unit(sub(points[indices[0]],center)),v=cross(n,u);
    indices.sort((a,b)=>Math.atan2(dot(sub(points[a],center),v),dot(sub(points[a],center),u))-Math.atan2(dot(sub(points[b],center),v),dot(sub(points[b],center),u)));
    found.set(key,{indices,normal:n});
  }
  return [...found.values()];
}
