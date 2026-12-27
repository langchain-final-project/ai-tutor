import { ReadableContent } from './components/ReadableContent';

export function MathText({text}: {text: string}) {
  return <ReadableContent text={text} inline className="concept-inline-text" />;
}

export function DiagramText({text,x,y,size=12,anchor="middle",color="#263b55"}: {text:string;x:number;y:number;size?:number;anchor?:"start"|"middle"|"end";color?:string}) {
  if (!/√|\\[A-Za-z]|[_^]|[*/=]/.test(text)) return <text x={x} y={y} fontSize={size} textAnchor={anchor} fill={color} stroke="none">{text}</text>;
  const width=Math.max(46,text.length*size*.65),left=anchor==='middle'?x-width/2:anchor==='end'?x-width:x;
  return <foreignObject x={left} y={y-size*1.25} width={width} height={size*2.6}>
    <div className="concept-diagram-math" style={{fontSize:size,color,textAlign:anchor==='middle'?'center':anchor==='end'?'right':'left'}}><MathText text={text} /></div>
  </foreignObject>;
}
