import assert from 'node:assert/strict';
import {test} from 'node:test';
import {readFileSync} from 'node:fs';
import katex from 'katex';
import {radicalParts} from './src/concept-display.ts';
const exams=JSON.parse(readFileSync(new URL('./src/data/m1_s1_exams.json',import.meta.url),'utf8'));
const secondSemester=JSON.parse(readFileSync(new URL('./src/data/m1_s2_exams.json',import.meta.url),'utf8'));
const gradeTwo=JSON.parse(readFileSync(new URL('./src/data/m2_s1_exams.json',import.meta.url),'utf8'));
const gradeTwoSecond=JSON.parse(readFileSync(new URL('./src/data/m2_s2_exams.json',import.meta.url),'utf8'));
const gradeThree=JSON.parse(readFileSync(new URL('./src/data/m3_s1_exams.json',import.meta.url),'utf8'));
const gradeThreeSecond=JSON.parse(readFileSync(new URL('./src/data/m3_s2_exams.json',import.meta.url),'utf8'));
const answer=q=>q.choices.length?q.choices[q.answer]:q.answer;
test('twelve exams contain 25 unique, in-scope questions with complete solutions',()=>{
 const ids=new Set();
 for(const exam of [...exams,...secondSemester,...gradeTwo,...gradeTwoSecond,...gradeThree,...gradeThreeSecond]){
  assert.equal(exam.questions.length,25);assert.equal(exam.questions.reduce((s,q)=>s+q.points,0),100);
  assert.equal(exam.questions.filter(q=>q.choices.length).length,20);
  const frequency=Array(5).fill(0);
  const concepts=new Set();
  for(const u of ({'m1-s1':{midterm:['01','02','03'],final:['04']},'m1-s2':{midterm:['05'],final:['06','07','08']},'m2-s1':{midterm:['01','02','03'],final:['04','05']},'m2-s2':{midterm:['06'],final:['07','08','09']},'m3-s1':{midterm:['01','02'],final:['02','03','04']},'m3-s2':{midterm:['05'],final:['06','07']}})[exam.semester][exam.kind]){
   const doc=JSON.parse(readFileSync(new URL(`./src/data/${exam.semester.replaceAll('-','_')}_u${u}_concepts.json`,import.meta.url),'utf8'));
   doc.sections.forEach(s=>s.subsections.forEach(sub=>sub.concepts.forEach(c=>concepts.add(c.concept_id))));
  }
  exam.questions.forEach((q,i)=>{
   assert.equal(q.number,i+1);assert.ok(!ids.has(q.id));ids.add(q.id);
   assert.ok(q.question&&q.solution.length);assert.ok(q.solution.every(s=>s.text.length>5),q.id);assert.ok(q.concept_ids.length>0&&q.concept_ids.every(c=>concepts.has(c)));
   if(q.choices.length){assert.equal(q.choices.length,5);assert.equal(new Set(q.choices).size,5);assert.ok(Number.isInteger(q.answer)&&q.answer>=0&&q.answer<5);frequency[q.answer]++;}
   const formulas=[q.latex,...q.solution.map(s=>s.latex)].filter(Boolean);
   for(const f of formulas)assert.doesNotThrow(()=>katex.renderToString(f,{throwOnError:true,trust:false}),q.id);
  });
  assert.deepEqual(frequency,[4,4,4,4,4]);
 }
 assert.equal(ids.size,300);
});
test('calibrated m1-s1 midterm answers satisfy factor, sign, rational and equation conditions',()=>{
 const q=exams[0].questions;
 const expected=['18','b<a<c','3a+2','18','ㄱ, ㄴ, ㄹ','−4x','10개','1/12','−7/3','11','−7','−9','120','−16/3','−25','6개','정가 a원을 20% 할인한 판매가는 a−20원이다.','5','1079','20그루','20','4','20','38','150'];
 q.forEach((v,i)=>assert.equal(answer(v),expected[i],v.id));
 const gcd=(a,b)=>b?gcd(b,a%b):a,lcm=(a,b)=>a*b/gcd(a,b),divisors=n=>Array.from({length:n},(_,i)=>i+1).filter(x=>n%x===0);
 let factorial=1n;for(let i=1n;i<=40n;i++)factorial*=i;
 assert.equal(factorial%(3n**18n),0n);assert.notEqual(factorial%(3n**19n),0n);
 assert.deepEqual([15,18,21,33,39].filter(x=>divisors(24*x).length!==24),[18]);
 assert.equal(Array.from({length:31},(_,i)=>20+i).filter(n=>gcd(n,18)===1).length,10);
 const A=4*3**5*5,B=2*9*7;assert.equal(gcd(A,B),18);assert.equal(lcm(A,B),4*3**5*5*7);
 assert.deepEqual([12,36,60,120,180].filter(x=>gcd(gcd(36,60),x)!==12||lcm(lcm(36,60),x)!==180),[120]);
 assert.equal(Array.from({length:144},(_,i)=>i+1).filter(n=>n>5&&101%n===5&&144%n===0).length,6);
 assert.equal(Array.from({length:9000},(_,i)=>1000+i).find(n=>n%5===4&&n%6===5&&n%8===7),1079);
 assert.equal(2*(42+30)/gcd(42,30)-4,20);
 const nums=[-3/4,2/3,-1/2,1/3],products=nums.map((_,i)=>nums.filter((_,j)=>i!==j).reduce((a,b)=>a*b));
 assert.ok(Math.abs(Math.max(...products)+Math.min(...products)-1/12)<1e-12);
 assert.equal(-4-3,-7);assert.ok(Math.abs((-2)**3-(3/4)/(-9/8)+2-(-16/3))<1e-12);
 for(const x of [-3,-1,2,5]){
  assert.equal(3*(2*x-3)-2*(-x+4),8*x-17);
  assert.ok(Math.abs((3*x-2)/4-(x+4)/6-(7*x/12-7/6))<1e-12);
  for(const y of [-4,1,3])assert.ok(Math.abs(2*x/(-3*y)*6*y-(-4*x))<1e-12);
 }
 assert.equal(-7/6-2*7/12,-7/3);assert.equal(3*(7-2),7+8);assert.equal(4*7-25,3);
 assert.equal(Array.from({length:100},(_,i)=>i+1).find(n=>Number.isInteger(Math.sqrt(180*n))&&180*n%72===0),20);
 const r=3*(2/3-((-5/6)**2)/(5/12)-1)/(4/3);
 assert.equal(r,-4.5);assert.equal([-10,-9,-8,-7,-6,-5,-4,-3,-2,-1].filter(n=>n>r).length,4);
 const x=20/3;assert.ok(Math.abs((2*x-1)/3-(x+2)/4-(x+5)/6)<1e-12);
 assert.equal(6*6+2,7*(6-1)+3);assert.equal(6*6+2,38);
 assert.equal(.9*(300-150)+1.2*150,315);
});

test('calibrated m1-s1 final answers satisfy coordinate, area and motion constraints',()=>{
 const q=exams[1].questions;
 const expected=['3개','제3사분면','34','18','2개','ㄴ, ㅁ','4','제2사분면','−9','5/8','32','16','15','8 km/h','3개','8','6','−6','3개','52 cm','-3','5','60000','36','17'];
 q.forEach((v,i)=>assert.equal(answer(v),expected[i],v.id));
 for(const a of [1,2,5])for(const b of [-10,-8,-6])if(a<Math.abs(b)){assert.ok(a*b<0&&a-b>0);assert.ok(-a<0&&a+b<0);}
 assert.equal(2*((5+2)+(6+4)),34);assert.equal(48-4*3/2-4*6/2-8*3/2,18);
 assert.equal((36/4)-(36/-6),15);assert.equal(36/9,4);assert.equal((-3)*6/2,-9);
 assert.equal(.5*8*(8*5/8),20);assert.equal(3*4,12);assert.equal(4+12+8+8,32);
 assert.equal(36-2*6/2-4*4/2-6*2/2,16);assert.equal(4*3,2*(3+3));assert.equal(3+12,15);
 const motion=[[0,0],[2,12],[3,12],[5,24],[6,24],[8,0]];
 let distance=0,moving=0;for(let i=1;i<motion.length;i++){distance+=Math.abs(motion[i][1]-motion[i-1][1]);if(motion[i][1]!==motion[i-1][1])moving+=motion[i][0]-motion[i-1][0];}
 assert.equal(distance/moving,8);assert.equal(20/4*6,30);assert.equal([2,6,10,14,18].length,5);
 assert.equal(-12/3*(-2),8);assert.equal(36/3-36/9,8);assert.equal(36/6,6);
 assert.equal(2*6-12,0);assert.equal(3*6-12-6,0);
 assert.equal(Array.from({length:12},(_,i)=>i+1).filter(x=>12%x===0&&x<12/x).length,3);
 assert.deepEqual(Array.from({length:120},(_,i)=>i+1).filter(x=>120%x===0&&(x+4)*(120/x-8)===120&&120/x>8),[6]);
 assert.equal(2*(6+20),52);assert.equal(-18+9+6,-3);assert.equal(.5*10*(2*5-4),30);
 assert.equal(60000/10-60000/15,2000);assert.equal(24+24-4*3,36);
 assert.equal((12+8)*6/2,60);assert.equal(12*5/2,30);assert.equal(5+12,17);
});

test('medium graph figures preserve exact coordinates, polygon areas and motion vertices',()=>{
 const area=pts=>Math.abs(pts.reduce((s,p,i)=>{const n=pts[(i+1)%pts.length];return s+p[0]*n[1]-p[1]*n[0];},0))/2;
 const qs=exams[1].questions;
 assert.equal(area(qs[3].plot.polygons[0]),18);assert.equal(area(qs[10].plot.polygons[0]),16);
 assert.equal(area(qs[11].plot.polygons[0]),16);assert.equal(area(qs[24].plot.polygons[0]),60);
 for(const q of qs.filter(q=>q.plot)){
  const p=q.plot;assert.ok(p.x_step>0&&p.y_step>0);
  const all=[...p.points.map(v=>[v.x,v.y]),...p.segments.flat(),...p.polygons.flat()];
  assert.ok(all.every(([x,y])=>Number.isFinite(x)&&Number.isFinite(y)&&x>=p.x_range[0]&&x<=p.x_range[1]&&y>=p.y_range[0]&&y<=p.y_range[1]),q.id);
 }
 assert.equal(exams[0].version,2);assert.equal(exams[1].version,2);
});


test('calibrated m1-s2 midterm solves mixed position, construction, ratio and congruence problems',()=>{
 const qs=secondSemester[0].questions;
 const expected=['10개','130','ㄱ, ㄷ','ㄱ, ㄴ, ㄹ','6 cm','5개','70°','15','4','ㄴ, ㄷ','160°','34 cm','ㄱ, ㄹ','3단계','40°','56°','17','10 cm','10개','∠A=∠D','54','120','7','8','50'];
 qs.forEach((q,i)=>assert.equal(answer(q),expected[i],q.id));
 const gcd=(a,b)=>b?gcd(b,a%b):Math.abs(a);
 const pts=[[0,0],[1,0],[2,0],[4,0],[0,2],[3,3]],lines=new Set();
 for(let i=0;i<pts.length;i++)for(let j=i+1;j<pts.length;j++){
  let a=pts[i][1]-pts[j][1],b=pts[j][0]-pts[i][0],c=pts[i][0]*pts[j][1]-pts[j][0]*pts[i][1];
  const d=gcd(gcd(a,b),c);a/=d;b/=d;c/=d;if(a<0||(a===0&&b<0)){a=-a;b=-b;c=-c;}
  lines.add([a||0,b||0,c||0].join(','));
 }
 assert.equal(lines.size,10);
 const x=20,y=110;assert.equal(3*x-10,x+30);assert.equal(y+20+3*x-10,180);assert.equal(x+y,130);
 const t=6;assert.equal(4*t+5*t/2-3*t,21);assert.equal(4*t-3*t,6);
 const sticks=[3,4,5,7,10],valid=[];
 for(let i=0;i<5;i++)for(let j=i+1;j<5;j++)for(let k=j+1;k<5;k++)if(sticks[i]+sticks[j]>sticks[k])valid.push([sticks[i],sticks[j],sticks[k]]);
 assert.equal(valid.length,5);assert.equal(110-40,70);assert.equal(2*4+1,3*4-3);assert.equal(5+(3*4-2),15);
 assert.equal(6*40-(2*30+.5*40),160);assert.equal(3*4+1,5*4-7);assert.equal(2*(3*4+1)+8,34);
 assert.equal(2*30+10,3*30-20);assert.equal(180-(2*30+10)-70,40);assert.equal(118-(180-118),56);
 assert.equal(5*4/2+2*(5-1)-1,17);
 assert.equal(Array.from({length:14},(_,i)=>i+1).filter(r=>Math.abs(6-r)<10&&10<6+r).length,10);
 assert.equal(84/2+84/2*2/7,54);assert.equal(180/9*(2/2+3+4/2),120);
 const xs=Array.from({length:30},(_,i)=>i+1).filter(x=>x+2+2*x-1>8&&x+2+8>2*x-1&&2*x-1+8>x+2&&3*x+9<24);
 assert.deepEqual(xs,[3,4]);assert.equal(xs.reduce((a,b)=>a+b),7);assert.equal(64/2-(64/2+64/4)/2,8);
});

test('calibrated m1-s2 final answers agree with grouped data and composite surface and volume calculations',()=>{
 const qs=secondSemester[1].questions;
 const expected=['13','50%','128π cm²','54개','31','50','75°','2','ㄱ, ㄴ, ㄹ','60°','30점 이상 40점 미만','126π cm²','96°','57%','36개','ㄱ, ㄴ','104π cm³','216 cm²','ㄱ, ㄷ','112','35','30','54','17','108'];
 qs.forEach((q,i)=>assert.equal(answer(q),expected[i],q.id));
 assert.equal(13*(13-3)/2,5*13);assert.equal((6+9)/30*100,50);
 assert.equal(2*5*6+2*3*6+2*(5**2-3**2),128);
 assert.equal(360/(180/6),12);assert.equal(12*(12-3)/2,54);
 const counts=[2,8,6,4],midpoints=[15,25,35,45];
 assert.equal(counts.reduce((s,v,i)=>s+v*midpoints[i],0)/20,31);
 assert.equal(12*5/2,30);assert.equal(12*5/3,20);assert.equal(12*5/2+12*5/3,50);
 const r=2*30/5;assert.equal(r,12);assert.equal(360*5/(2*r),75);
 const values=[3,5,5,7,8,10,11];assert.equal(values.reduce((a,b)=>a+b)/7,7);assert.equal(values[3]-5,2);
 assert.equal(180-360*5/(1+2+3+4+5),60);
 const chart=qs[10].statistics,frequency=chart.series[0].values;
 assert.equal(frequency.reduce((a,b)=>a+b),40);assert.equal(.25*40,10);
 assert.ok(frequency[4]<10&&frequency[4]+frequency[3]>=10);assert.deepEqual(chart.class_boundaries.slice(3,5),[30,40]);
 assert.equal(15*144/360,6);assert.equal(15**2*144/360+6**2,126);
 assert.equal(360-180*(6-2)/6-180*(10-2)/10,96);
 assert.equal(40*(.4+.2)+60*(.35+.2),57);assert.equal(((4/3)*3**3)/(1**2*3/3),36);
 assert.equal(135/45,3);assert.notEqual(Math.sin(135*Math.PI/360)/Math.sin(45*Math.PI/360),3);
 assert.equal(6**2*9/3-2**2*3/3,104);assert.equal(2*(6*8/2)+(6+8+10)*7,216);
 assert.equal(3+7+8+2,20);assert.equal((3+7)/20,.5);
 assert.equal(10**2-4**2+2*10+2*4,112);
 const n=360/(180/5);assert.equal(n*(n-3)/2,35);assert.equal(12+12/.15*.225,30);
 assert.equal(3**2*8-(4/3)*3**3/2,54);assert.equal(2*(8-4)+2*(8+4)*135/360,17);
 const h=(84-4*3**2)/(2*3);assert.equal(h,8);assert.equal(3**2*h+(4/3)*3**3,108);
});

test('m1-s2 figures and tables retain exact angles, equal sides and spatial incidences',()=>{
 const sub=(a,b)=>a.map((v,i)=>v-b[i]),dot=(a,b)=>a.reduce((s,v,i)=>s+v*b[i],0);
 const norm=a=>Math.hypot(...a),cross=(a,b)=>[a[1]*b[2]-a[2]*b[1],a[2]*b[0]-a[0]*b[2],a[0]*b[1]-a[1]*b[0]];
 const length=(v,a,b)=>norm(sub(v.points[a],v.points[b]));
 const degrees=(v,o,a,b)=>{const u=sub(v.points[a],v.points[o]),w=sub(v.points[b],v.points[o]);return Math.acos(Math.max(-1,Math.min(1,dot(u,w)/(norm(u)*norm(w)))))*180/Math.PI;};
 const near=(a,b)=>assert.ok(Math.abs(a-b)<1e-8,`${a} != ${b}`);
 for(const q of [...secondSemester[0].questions,...secondSemester[1].questions]){
  if(q.table)assert.ok(q.table.rows.every(row=>row.length===q.table.headers.length));
  if(!q.geometry)continue;const v=q.geometry;
  for(const l of v.lines)assert.ok(l.through.every(k=>k in v.points));
  for(const a of v.angles)if(/^\d+°$/.test(a.label))near(degrees(v,a.vertex,...a.arms),parseFloat(a.label));
  for(const a of v.arcs)near(a.sweep_offsets_degrees[1]>=a.sweep_offsets_degrees[0]?1:0,1);
 }
 const qs=secondSemester[0].questions;
 near(degrees(qs[1].geometry,'O','B','C'),50);near(degrees(qs[6].geometry,'B','T','V'),70);
 const cube=qs[8].geometry,dir=sub(cube.points.E,cube.points.A);
 const skew=cube.lines.filter(l=>!l.through.some(p=>p==='A'||p==='E')&&norm(cross(dir,sub(cube.points[l.through[1]],cube.points[l.through[0]])))>1e-8);
 assert.equal(skew.length,4);
 const faces=['ABCD','EFGH','ABFE','BCGF','CDHG','DAEH'];let meets=0,parallel=0;
 for(const face of faces){const a=cube.points[face[0]],b=cube.points[face[1]],c=cube.points[face[2]],normal=cross(sub(b,a),sub(c,a));if(Math.abs(dot(normal,dir))>1e-8)meets++;else if(Math.abs(dot(normal,sub(cube.points.A,a)))>1e-8)parallel++;}
 assert.equal(meets,2);assert.equal(parallel,2);
 const equilateral=qs[17].geometry;near(length(equilateral,'A','B'),4);near(length(equilateral,'A','C'),4);near(length(equilateral,'A','D'),length(equilateral,'A','E'));near(length(equilateral,'C','E'),10);
 const sq=qs[24].geometry;
 for(const [cycle,side] of [['ABCD',10],['EFBG',13]])for(let i=0;i<4;i++){const a=sq.points[cycle[i]],b=sq.points[cycle[(i+1)%4]],c=sq.points[cycle[(i+2)%4]];near(norm(sub(a,b)),side);near(dot(sub(a,b),sub(c,b)),0);}
 const [a,b,c]=['A','F','B'].map(k=>sq.points[k]);near(Math.abs((b[0]-a[0])*(c[1]-a[1])-(c[0]-a[0])*(b[1]-a[1]))/2,50);
 const composite=secondSemester[1].questions[12].geometry;near(degrees(composite,'H0','H5','D9'),96);
 const polygon=secondSemester[1].questions[18].statistics;
 assert.deepEqual(polygon.class_boundaries,[10,20,30,40,50]);assert.deepEqual(polygon.series[0].values,[3,7,8,2]);assert.deepEqual(polygon.zero_endpoints,[5,55]);
 assert.ok(secondSemester.every(e=>e.version>=2));
});


test('calibrated m2-s1 midterm satisfies recurring decimal, exponent, polynomial and strict inequality conditions',()=>{
 const qs=gradeTwo[0].questions;
 const expected=['3개','a⁴','x<2','11','−9b³','2','10','6','11회','ㄱ, ㄷ','8자리','9','24','2x²y','14 km','1','C<A<B','6a⁵b²','19','12','157','7x²−5x+1','120','15800','21'];
 qs.forEach((q,i)=>assert.equal(answer(q),expected[i],q.id));
 const gcd=(a,b)=>b?gcd(b,a%b):Math.abs(a);
 const finite=(n,d)=>{d/=gcd(n,d);while(d%2===0)d/=2;while(d%5===0)d/=5;return d===1;};
 assert.deepEqual(Array.from({length:30},(_,i)=>i+1).filter(n=>finite(n,180)),[9,18,27]);
 assert.equal((236-2)/990,13/55);assert.equal(Array.from({length:20},(_,i)=>i+1).find(n=>finite(13*n,55)),11);
 for(const a of [-4,-2,1,3])for(const b of [-3,-1,2,4]){
  assert.equal(((a**2)**3*a**4)/(a**3)**2,a**4);
  const divisor=3*b/(2*a),original=-4*a*a*b*divisor;assert.equal(original*divisor,-9*b**3);
  assert.equal((-2*a*a*b)**3/(4*a*b*b)*(-3*b),6*a**5*b**2);
  const expr=(6*a*a-3*a*b)/(3*a)-(4*a*b-8*b*b)/(4*b);assert.ok(Math.abs(expr-(a+b))<1e-10);
 }
 for(const a of [-10,0,2])for(const x of [-4,1,2,3,7])assert.equal((a-3)*x+6>2*a,x<2);
 const solutions=Array.from({length:30},(_,i)=>i-15).filter(x=>(2*x-1)/3-(x+2)/4<=(x-1)/6);assert.equal(Math.max(...solutions),2);
 assert.equal('142857'[(2026-2)%6]+ '142857'[(2027-2)%6],'28');
 const A=x=>3*x*x-2*x+5,B=x=>-x*x+4*x-1;assert.equal(2*A(1)-3*B(1),6);
 assert.equal(Array.from({length:20},(_,i)=>i+1).find(n=>5000+900*n<2000+1200*n),11);
 assert.equal(String(2**8*5**6*3**2).length,8);
 assert.deepEqual(Array.from({length:30},(_,i)=>i-10).filter(a=>6+a<11&&9+a>=11),[2,3,4]);
 assert.equal((216-21)/90,13/6);assert.equal(27/99,3/11);assert.equal(13+11,24);
 assert.equal(18*2**4*3**5/(3*2*3**2)**2,2*2**2*3);
 assert.equal(6/3+8/4,4);assert.equal(2*6+2,14);assert.equal(-2+3,1);
 assert.ok(5/19<3/11&&3/11<5/18);
 const odds=[];for(let x=1;x<25;x+=2)if(x+(x+2)+(x+4)>45&&x+4<21)odds.push(x+4);assert.deepEqual(odds,[19]);
 const possible=[];
 for(let k=1;k<=7;k++){
  const rest=Array.from({length:7},(_,i)=>i+1).filter(x=>x!==k),total=rest.reduce((a,b)=>a+b);
  let ok=false;for(let i=0;i<rest.length;i++)for(let j=i+1;j<rest.length;j++)if(rest[i]+rest[j]===total/2)ok=true;
  if(ok)possible.push(k);
 }
 assert.deepEqual(possible,[2,4,6]);assert.equal(possible.reduce((a,b)=>a+b),12);
 assert.equal((427-4)/990,47/110);assert.equal(47+110,157);
 // Verify all eight lines of the polynomial magic square, including its reconstructed entry.
 const coefficients=value=>{
  const c=[0,0,0];
  for(const term of value.replaceAll('−','-').match(/[+-]?[^+-]+/g)){
   const position=term.includes('x²')?0:term.includes('x')?1:2;
   const n=term.replace(/x²|x/,'');c[position]+=n===''||n==='+'?1:n==='-'?-1:Number(n);
  }return c;
 };
 const polys=qs[21].table.rows.map(row=>row.map(cell=>coefficients(cell==='A'?answer(qs[21]):cell)));
 const lines=[...polys,...[0,1,2].map(c=>polys.map(row=>row[c])),[polys[0][0],polys[1][1],polys[2][2]],[polys[0][2],polys[1][1],polys[2][0]]];
 lines.forEach(line=>assert.deepEqual([0,1,2].map(k=>line.reduce((s,p)=>s+p[k],0)),[15,-9,3]));
 assert.ok(16/(200+120)<=.05&&16/(200+119)>.05);
 assert.equal(Array.from({length:250},(_,i)=>(i+1)*100).find(p=>.8*p>=10500*1.2),15800);
 assert.deepEqual(Array.from({length:30},(_,i)=>i+1).filter(n=>(n-2)/3<(n+5)/4&&finite(n,84)),[21]);
});

test('calibrated m2-s1 final satisfies systems, parameter degeneracy, applications and linear graphs',()=>{
 const qs=gradeTwo[1].questions;
 const expected=['−1','a<0, b>0','45','4','−8','−9','600 m','−3','−48','ㄱ, ㄷ, ㄹ','92000원','−10','−50','−8','180명','4','200 g','56 L','18','6','7','-1','4','24','21'];
 qs.forEach((q,i)=>assert.equal(answer(q),expected[i],q.id));
 const solve=(a,b,c,d,e,f)=>{const det=a*e-b*d;assert.notEqual(det,0);return[(c*e-b*f)/det,(a*f-c*d)/det];};
 assert.equal(2*2+(-3)*(-1),7);assert.equal((-1)*2-3*(-1),1);assert.equal(-3-2*(-1),-1);
 const common=solve(2,1,11,1,-1,1);assert.deepEqual(common,[4,3]);assert.equal((3*common[0]-2*common[1])**2+((15-common[1])/common[0])**2,45);
 assert.equal(-2*4+3+4,-1);assert.equal(3*6+3-8,2*6-3+4);assert.equal(2*6-3+4,6+2*3+1);
 assert.equal(3/2*(-6),-9);
 const [length,speed]=solve(1,-40,-200,.4,-18,-120);assert.equal(length,600);assert.equal(speed,20);assert.equal((length+200)/speed,40);assert.equal((.4*length+120)/(.6*speed),30);
 assert.equal(-2*(-3)+2,8);
 assert.equal(4-2*2,0);assert.notEqual(15-2*6,0);assert.equal(2*4*(-6),-48);
 assert.equal(2*1+6,8);assert.equal(3*6/2,9);
 const [adult,student]=solve(1,1,20,7000,4000,110000);assert.deepEqual([adult,student],[10,10]);assert.equal(adult*5600+student*3600,92000);
 assert.equal((-8)/4,-2);assert.equal(-2-8,-10);
 assert.equal(.5*4+(1/3)*12,6);assert.equal(3*((4-2*12)/3-(2*4+12)/2),-50);
 const [a,b]=solve(-2,1,7,1,1,-2);assert.equal(3*a+b,-8);
 const population=solve(1,1,400,1.05,.9,390);assert.ok(Math.abs(population[1]*.9-180)<1e-8);
 assert.equal((7+2)/3+1,4);
 const salt=solve(1,1,500,.04,.10,32);assert.ok(Math.abs(salt[1]-200)<1e-8);assert.ok(Math.abs((salt[0]*.04+salt[1]*.1)/400-.08)<1e-12);
 const time=(80-20)/(3+2);assert.equal(time,12);assert.equal(20+3*time,56);
 assert.equal(18-3*6,0);assert.notEqual(-4-3*2,0);
 assert.deepEqual(solve(2,-1,-1,1,1,7),[2,5]);assert.equal(6*2/2,6);
 const gcd=(a,b)=>b?gcd(b,a%b):a,allowed=[];
 for(let x=1;x<6;x++)for(let y=1;y<9;y++)if(3*x+2*y===18&&x*y/gcd(x,y)===12)allowed.push([x,y]);assert.deepEqual(allowed,[[4,3]]);
 assert.deepEqual(solve(3,-2,6,2,3,30),[6,6]);assert.equal((3-6)/6*2,-1);
 assert.equal(.5*4-2,0);assert.equal(4*.5-(-2),4);
 const rates=solve(1,1,1/6,4,3,5/8);assert.ok(Math.abs(1/rates[1]-24)<1e-8);
 assert.equal(8*12/2-6*9/2,21);
});

test('m2-s1 calibrated plot coordinates, areas, tables and hidden numeric labels are consistent',()=>{
 const qs=gradeTwo[1].questions;
 const area=points=>Math.abs(points.reduce((s,p,i)=>{const q=points[(i+1)%points.length];return s+p[0]*q[1]-p[1]*q[0];},0))/2;
 assert.equal(area(qs[19].plot.polygons[0]),6);assert.equal(area(qs[24].plot.polygons[0]),21);
 assert.equal(qs[1].plot.show_ticks,false);assert.equal(qs[11].plot.show_ticks,false);
 const reference=qs[5].plot;assert.deepEqual(reference.points.map(p=>[p.x,p.y]),[[-2,0],[0,3]]);
 for(const plot of qs.filter(q=>q.plot).map(q=>q.plot)){
  assert.ok(plot.x_range[0]<=0&&plot.x_range[1]>0&&plot.y_range[0]<=0&&plot.y_range[1]>0);
  assert.ok(plot.x_step>0&&plot.y_step>0);
  plot.points.forEach(p=>assert.ok(p.x>=plot.x_range[0]&&p.x<=plot.x_range[1]&&p.y>=plot.y_range[0]&&p.y<=plot.y_range[1]));
 }
 const triangle=qs[19].plot;triangle.points.slice(0,2).forEach((p,i)=>assert.equal(p.y,triangle.series[i].b));
 const band=qs[24].plot;assert.equal(band.series[0].a,band.series[1].a);assert.equal(band.series[1].b-band.series[0].b,-3);
 for(const e of gradeTwo)for(const q of e.questions)if(q.table)assert.ok(q.table.rows.every(row=>row.length===q.table.headers.length));
 for(const e of gradeTwo)for(const q of e.questions)for(const f of [q.latex,...q.solution.map(s=>s.latex)])assert.ok(!/[가-힣]/.test(f),q.id+' prose in formula field');
 const cards=gradeTwo[0].questions[19].table;assert.equal(cards.layout,'cross');assert.equal(cards.rows.flat().filter(Boolean).length,7);assert.equal(cards.rows[1].filter(Boolean).length,5);assert.equal(cards.rows.filter(row=>row[2]).length,3);
 assert.ok(gradeTwo.every(e=>e.version===2));
});


test('calibrated m2-s2 midterm answers follow triangle, center, congruence and quadrilateral properties',()=>{
 const qs=gradeTwoSecond[0].questions;
 const expected=['27°','ㄱ, ㄴ, ㄹ','18 cm','3 cm','129°','56°','48°','58°','28°','두 대각선이 서로를 이등분한다.','14 cm','80 cm²','50°','80 cm²','8 cm','70°','144°','12 cm²','ㄱ, ㄴ, ㄹ','32 cm','110','13','120','14','72'];
 qs.forEach((q,i)=>assert.equal(answer(q),expected[i],q.id));
 assert.equal((180-(180-(180-(180-36)/2)/2))/2,27);
 assert.equal(15-9+12,18);assert.equal(7+7-11,3);
 const A=2*(126-90),B=180-A-30;assert.equal(90+B/2,129);
 assert.equal(180-90-(180-112)/2,56);
 assert.equal((180-(18+24)*2)/2,48);
 assert.equal(90-(180-116)/2,58);assert.equal((180-2*24)/2-38,28);
 const x=(8+1)/(5-2);assert.equal(x,3);assert.equal(2*(2*x+1),14);
 assert.equal(8*5/2*4,80);assert.equal(3*7+4,5*7-10);assert.equal(2*(3*7+4),50);
 assert.equal(16*10-4*(8*5/2),80);assert.equal((15+13+14)/2-13,8);
 assert.equal((180-30)/5,30);assert.equal(2*30+10,70);
 assert.equal(360-1.5*(180-36),144);assert.equal(7+11-6,12);
 assert.equal(3*5+1,5*5-9);assert.equal(2*(3*5+1),32);
 assert.equal(180-(180-40)/2,110);
 const r=(5*12/2)/((5+12+13)/2);assert.equal(r,2);assert.equal(13*r/2,13);
 assert.equal(12*5/2*4,120);assert.equal(26/2-3+(10*24/2)/30,14);
 const b=18,atD=2*b,atE=180-2*atD,bea=b+atE,eca=180-bea;assert.equal(180-2*eca,72);
 assert.ok(qs.every(q=>q.concept_ids.every(id=>id.startsWith('m2.s2.u06.'))));
});

test('calibrated m2-s2 final answers agree with similarity, Pythagoras and exhaustive probability counts',()=>{
 const qs=gradeTwoSecond[1].questions;
 const expected=['24 cm','1/3','42 cm','24/5 cm','7가지','60 cm²','8/15','3개','20개','625배','100π cm²','11/12','35 cm','1/10','70개','8 cm²','4/7','5π cm','4/25','5/9','15','330','37','250','17'];
 qs.forEach((q,i)=>assert.equal(answer(q),expected[i],q.id));
 assert.equal(10+2*7,24);assert.equal(Math.hypot(9,12),15);assert.equal(2*(9+12),42);assert.ok(Math.abs(1/(1/8+1/12)-24/5)<1e-12);
 const coins=new Set();for(let a=0;a<=2;a++)for(let b=0;b<=3;b++)if(a||b)coins.add(100*a+50*b);assert.equal(coins.size,7);
 assert.equal(20*3,60);
 const choose=(list,k)=>{if(!k)return [[]];return list.flatMap((v,i)=>choose(list.slice(i+1),k-1).map(rest=>[v,...rest]));};
 const permutations=list=>list.length?list.flatMap((v,i)=>permutations(list.filter((_,j)=>i!==j)).map(rest=>[v,...rest])):[[]];
 const pairs=choose([0,1,2,3,4,5],2);assert.equal(pairs.length,15);assert.equal(pairs.filter(pair=>pair.includes(0)!==pair.includes(1)).length,8);
 const obtuse=Array.from({length:12},(_,i)=>i+1).filter(x=>5+x>13&&x<13&&5*5+x*x<13*13);assert.deepEqual(obtuse,[9,10,11]);
 const triples=[];for(let a=0;a<5;a++)for(let b=0;b<5;b++)for(let c=0;c<5;c++)if(a!==b&&a!==c&&b!==c&&a!==0&&(100*a+10*b+c)%3===0)triples.push([a,b,c]);assert.equal(triples.length,20);
 assert.equal((300/12)**2,625);assert.equal((12**2+16**2+20**2)/8,100);assert.equal(1-(1-3/4)*(1-2/3),11/12);
 const height=Math.sqrt(9*16);assert.equal(Math.hypot(9,height)+Math.hypot(16,height),35);
 const orders=permutations(['parent1','parent2','c1','c2','c3']);assert.equal(orders.length,120);assert.equal(orders.filter(row=>row[0].startsWith('parent')&&row[4].startsWith('parent')).length,12);
 assert.equal(choose([0,1,2,3],2).length*5+choose([0,1,2,3,4],2).length*4,70);
 assert.equal(48/2/3,8);
 const withoutReplacement=colors=>{const all=[];colors.forEach((a,i)=>colors.forEach((b,j)=>{if(i!==j)all.push([a,b]);}));return all;};
 const urn1=withoutReplacement(['R','R','R','R','B','B','B']);assert.equal(urn1.length,42);assert.equal(urn1.filter(([a,b])=>a!==b).length,24);
 assert.equal(Math.hypot(4,3),5);assert.equal(4/(4+6),2/5);assert.ok(Math.abs((2/5)**2-4/25)<1e-12);
 assert.ok(Math.abs(1-(2/3)**2-5/9)<1e-12);assert.equal(4*(2*5-1),6*(5+1));assert.equal((5+1)+(2*5-1),15);
 const trapHeight=Math.sqrt(17**2-((30-14)/2)**2);assert.equal(trapHeight,15);assert.equal((14+30)*trapHeight/2,330);
 const urn2=withoutReplacement(['R','R','B','B','B','G','G']);assert.equal(urn2.length,42);assert.equal(urn2.filter(([a,b])=>a!==b).length,32);assert.equal(16+21,37);
 assert.ok(Math.abs(54*(Math.sqrt(100/36))**3-250)<1e-10);
 const dice=[];for(let a=1;a<=6;a++)for(let b=1;b<=6;b++)dice.push([a,b]);assert.equal(dice.length,36);
 assert.equal(dice.filter(([a,b])=>(a+b)%2===0&&a!==b).length,12);assert.equal(dice.filter(([a,b])=>a*b%6===0).length,15);assert.equal(5+12,17);
});

test('m2-s2 calibrated figures preserve exact incidences, lengths, angles, area partitions and arcs',()=>{
 const mid=gradeTwoSecond[0].questions,fin=gradeTwoSecond[1].questions;
 const near=(a,b)=>assert.ok(Math.abs(a-b)<1e-7,`${a} != ${b}`);
 const sub=(a,b)=>a.map((v,i)=>v-b[i]),dot=(a,b)=>a.reduce((s,v,i)=>s+v*b[i],0);
 const length=(v,a,b)=>Math.hypot(...sub(v.points[a],v.points[b]));
 const degrees=(v,o,a,b)=>{const u=sub(v.points[a],v.points[o]),w=sub(v.points[b],v.points[o]);return Math.acos(Math.max(-1,Math.min(1,dot(u,w)/(Math.hypot(...u)*Math.hypot(...w)))))*180/Math.PI;};
 const area=(v,names)=>Math.abs(names.reduce((s,k,i)=>{const p=v.points[k],q=v.points[names[(i+1)%names.length]];return s+p[0]*q[1]-p[1]*q[0];},0))/2;
 for(const e of gradeTwoSecond)for(const q of e.questions){
  for(const f of [q.latex,...q.solution.map(s=>s.latex)])assert.ok(!/[가-힣]/.test(f),q.id);
  if(!q.geometry)continue;const v=q.geometry;
  assert.ok(Object.values(v.points).every(p=>p.every(Number.isFinite)),q.id);
  for(const l of v.lines)assert.ok(l.through.every(p=>p in v.points),q.id);
  for(const a of v.angles){assert.ok([a.vertex,...a.arms].every(p=>p in v.points));if(a.mark==='right_angle')near(degrees(v,a.vertex,...a.arms),90);if(/^\d+°$/.test(a.label))near(degrees(v,a.vertex,...a.arms),parseFloat(a.label));}
  for(const arc of v.arcs){assert.ok(arc.center in v.points&&arc.through in v.points);assert.ok(length(v,arc.center,arc.through)>0);}
 }
 const iso=mid[0].geometry;near(length(iso,'A','B'),length(iso,'A','C'));near(length(iso,'B','C'),length(iso,'C','D'));near(degrees(iso,'D','B','C'),27);
 const right=mid[2].geometry;near(length(right,'A','B'),9);near(length(right,'B','C'),12);near(length(right,'A','C'),15);near(length(right,'C','D')+length(right,'D','E')+length(right,'E','C'),18);
 const bis=mid[3].geometry;near(length(bis,'A','B'),7);near(length(bis,'B','C'),11);near(length(bis,'E','F'),3);near(degrees(bis,'B','A','E'),degrees(bis,'B','E','C'));near(degrees(bis,'C','B','F'),degrees(bis,'C','F','D'));
 const rhombus=mid[5].geometry;near(degrees(rhombus,'P','A','B'),56);
 const circ=mid[6].geometry;near(length(circ,'O','A'),length(circ,'O','B'));near(length(circ,'O','B'),length(circ,'O','C'));near(degrees(circ,'A','B','O'),48);
 near(degrees(mid[7].geometry,'B','O','C'),58);near(degrees(mid[8].geometry,'B','A','P'),28);
 near(area(mid[11].geometry,['A','E','O']),8);near(area(mid[11].geometry,['A','B','C','D']),80);
 near(area(mid[13].geometry,['E','F','G','H']),80);near(degrees(mid[15].geometry,'D','A','C'),70);
 const ext=mid[16].geometry;near(degrees(ext,'D','B','C')+degrees(ext,'E','B','C'),144);
 const opposite=mid[17].geometry;near(area(opposite,['P','A','B']),7);near(area(opposite,['P','C','D']),11);near(area(opposite,['P','B','C']),6);near(area(opposite,['P','D','A']),12);
 const subquad=mid[19].geometry;near(length(subquad,'A','E'),length(subquad,'C','F'));near(length(subquad,'A','F'),16);near(length(subquad,'C','E'),16);
 near(area(mid[21].geometry,['B','I','C']),13);near(area(mid[22].geometry,['A','O','P']),12);near(area(mid[22].geometry,['A','B','C','D']),120);
 const chain=mid[24].geometry;['DB','DE','AE','AC'].forEach(e=>near(length(chain,...e),1));near(degrees(chain,'A','C','E'),72);
 const diagonal=fin[0].geometry;near(length(diagonal,'A','D'),10);near(length(diagonal,'B','C'),24);near(length(diagonal,'M','N'),7);
 const crossing=fin[3].geometry;near(length(crossing,'A','B'),8);near(length(crossing,'C','D'),12);near(length(crossing,'P','Q'),24/5);
 near(area(fin[5].geometry,['A','D','G','E']),20);near(area(fin[5].geometry,['A','B','C']),60);
 const semicircles=fin[10].geometry;near(length(semicircles,'N','B'),10);
 const altitude=fin[12].geometry;near(length(altitude,'A','B')+length(altitude,'A','C'),35);
 near(area(fin[15].geometry,['A','B','P']),8);near(area(fin[15].geometry,['A','B','C','D']),48);
 const random=fin[19].geometry;near(area(random,['D','B','C','E'])/area(random,['A','B','C']),5/9);
 const parallels=fin[20].geometry;near(length(parallels,'A','B'),4);near(length(parallels,'B','C'),6);near(length(parallels,'D','E'),6);near(length(parallels,'E','F'),9);
 near(area(fin[21].geometry,['A','B','C','D']),330);
 assert.ok(gradeTwoSecond.every(e=>e.version===2));
});



test('m3-s1 midterm radical conditions and polynomial values are verified independently',()=>{
 const qs=gradeThree[0].questions, near=(a,b)=>assert.ok(Math.abs(a-b)<1e-9,`${a} != ${b}`);
 const expected=['ㄱ, ㄷ','13','3개','5','A<C<B','32','5−2a','45 cm²','b/a','18','26.7246','10','11−2√13','4','6개','2√3','8000','10','10배','5x²+x−3','290','8','194','4','42'];
 qs.forEach((q,i)=>assert.equal(answer(q),expected[i],q.id));
 assert.deepEqual(Array.from({length:50},(_,i)=>i+1).filter(n=>Number.isInteger(Math.sqrt(180*n))),[5,20,45]);
 near((Math.sqrt(75)-Math.sqrt(12))/Math.sqrt(3)+Math.sqrt(8/9)*3/Math.sqrt(2),5);
 assert.ok(3*Math.sqrt(2)-1<Math.sqrt(19)-1&&Math.sqrt(19)-1<2*Math.sqrt(5)-1);
 const x=(5+Math.sqrt(13))/2,y=(5-Math.sqrt(13))/2;
 near(x+y,5);near(x*y,3);near(x*x+y*y+(x-y)**2,32);
 for(const a of [2.01,2.2,2.5,2.99])near(Math.sqrt((a-3)**2)-Math.sqrt((a-2)**2),5-2*a);
 near((Math.sqrt(27)+Math.sqrt(12))*(Math.sqrt(48)-Math.sqrt(3)),45);
 const u=Math.sqrt(5)+2,v=Math.sqrt(5)-2;near(u*v,1);near(u/v+v/u,18);
 near(10*2.646+2.646/10,26.7246);
 const value=7-Math.sqrt(13),a=Math.floor(value),b=value-a;assert.equal(a,3);near(a+2*b,11-2*Math.sqrt(13));
 assert.deepEqual(Array.from({length:50},(_,i)=>i+1).filter(n=>Math.sqrt(n+5)<4&&Math.sqrt(2*n-1)>=3),[5,6,7,8,9,10]);
 near(1/(Math.sqrt(3)-Math.sqrt(2))+1/(Math.sqrt(3)+Math.sqrt(2)),2*Math.sqrt(3));
 assert.equal(1002**2-998**2,8000);const t=Math.sqrt(3)+Math.sqrt(2);near(t*t+1/(t*t),10);
 near((3*Math.sqrt(5)-(-2*Math.sqrt(5)))/Math.abs((-2*Math.sqrt(5)+3*Math.sqrt(5))/2),10);
 const ns=Array.from({length:99},(_,i)=>101+i).filter(n=>Number.isInteger(Math.sqrt(72*n))&&Number.isInteger(Math.sqrt(50*n)));
 assert.deepEqual(ns,[128,162]);assert.equal(ns.reduce((a,b)=>a+b,0),290);
 near((Math.sqrt(3-2*Math.sqrt(2))+Math.sqrt(3+2*Math.sqrt(2)))**2,8);
 for(const z of [2+Math.sqrt(3),2-Math.sqrt(3)]){near(z+1/z,4);near(z**4+z**-4,194);}
 near(2/(Math.sqrt(5)-1)+3/(Math.sqrt(5)+1),(5*Math.sqrt(5)-1)/4);
 for(const x of [-4,-1,0,2,7]){
  near((3*x-2)*(2*x+5)-(x-1)**2,5*x*x+13*x-11);
  near((2*x-5)*(x-3),2*x*x-11*x+15);
  for(const y of [-3,0,2])near((x+2*y-1)*(x-2*y+1),x*x-4*y*y+4*y-1);
  near((2*x+1)*(3*x-2)-(x-1)**2,5*x*x+x-3);
  near((2*x+3)*(x+4)-x*x,x*x+11*x+12);
 }
 const z=(-11+Math.sqrt(241))/2;near(z*z+11*z,30);near((2*z+3)*(z+4)-z*z,42);
});

test('m3-s1 final factoring, real roots, parameter cases and function extrema are consistent',()=>{
 const qs=gradeThree[1].questions,near=(a,b)=>assert.ok(Math.abs(a-b)<1e-8,`${a} != ${b}`);
 const expected=['(3x−2)(2x−3)','3','3','x+4','3','a>0, b<0, c<0','12','5','−3','x+1','10','−10','5','5','8','2','2 m','−2','−3','6','18','9','8','25','9'];
 qs.forEach((q,i)=>assert.equal(answer(q),expected[i],q.id));
 for(const x of [-5,-2,-1,0,1,2,3,6]){
  near(6*x*x-13*x+6,(3*x-2)*(2*x-3));
  near(x**4-5*x*x+4,(x-1)*(x+1)*(x-2)*(x+2));
  near((x*x-x)**2-5*(x*x-x)+6,(x-2)*(x+1)*(x*x-x-3));
  near(x**3-2*x*x-9*x+18,(x-2)*(x-3)*(x+3));
  near(-2*x*x+8*x-5,-2*(x-2)**2+3);
  near(-2*x*x+12*x-22,-2*(x-3)**2-4);
 }
 const roots=(a,b,c)=>{const d=b*b-4*a*c;return d<0?[]:[(-b-Math.sqrt(d))/(2*a),(-b+Math.sqrt(d))/(2*a)];};
 assert.deepEqual(roots(1,-3,-18),[-3,6]);assert.equal(-3+6,3);
 assert.deepEqual(roots(1,-1,-6),[-2,3]);
 assert.deepEqual(Array.from({length:30},(_,i)=>i+1).filter(m=>m*m===12*m),[12]);
 // Independently enumerate rational candidate coefficients, then verify their actual roots.
 const ratio=[];for(let i=-200;i<=500;i++){const m=i/20,r=roots(1,-m-2,2*m).sort((a,b)=>a-b);if(r.length===2&&r[0]>0&&Math.abs(r[1]/r[0]-2)<1e-9)ratio.push(m);}
 assert.deepEqual(ratio,[1,4]);assert.equal(ratio.reduce((a,b)=>a+b),5);
 assert.equal(2*((1-3)+1)**2-3-2,-3);
 assert.deepEqual(Array.from({length:12},(_,i)=>i+1).filter(m=>16-4*(m-1)>0),[1,2,3,4]);
 const rational=Array.from({length:10},(_,i)=>i+1).filter(a=>{const d=36-12*(a-1);return d>=0&&Number.isInteger(Math.sqrt(d));});assert.deepEqual(rational,[1,4]);
 assert.equal(3**2+3-12,0);assert.equal(2*3**2-5*3-3,0);assert.equal(2*1-(-3),5);
 for(const p of roots(1,-2,-2))for(const q of roots(3,6,-1))near((3*p*p-6*p)*(q*q+2*q),2);
 const path=roots(1,-17,30).filter(x=>x>0&&x<7);assert.deepEqual(path,[2]);assert.equal((20-2*2)*(14-2*2),160);
 const poly=x=>x*x-4*x+1;assert.deepEqual([-1,0,2].map(poly),[6,1,-3]);assert.equal(poly(3),-2);
 for(const r of [2-Math.sqrt(3),2+Math.sqrt(3)])near(r*r-4*r+1,0);
 assert.equal(roots(1,-2,-8)[1]-roots(1,-2,-8)[0],6);
 const triples=[];for(let n=1;n<30;n+=2)if(n*n+(n+2)**2+(n+4)**2===371)triples.push(n);assert.deepEqual(triples,[9]);
 assert.deepEqual(roots(1,-7,12),[3,4]);assert.equal(3**2+4**2,25);
 const fn=x=>-x*x+6*x-5;assert.deepEqual([fn(0),fn(3),fn(4)],[-5,4,3]);assert.equal(Math.max(fn(0),fn(3),fn(4))-Math.min(fn(0),fn(3),fn(4)),9);
});

test('m3-s1 questions respect the shared multiplication/factoring unit boundary and exact plots',()=>{
 const [mid,final]=gradeThree;
 for(const q of mid.questions)for(const id of q.concept_ids){const [,u,c]=id.match(/u(\d+)\.c(\d+)$/);assert.ok(u==='01'||(u==='02'&&Number(c)<=12),q.id);}
 for(const q of final.questions)for(const id of q.concept_ids){const [,u,c]=id.match(/u(\d+)\.c(\d+)$/);assert.ok((u==='02'&&Number(c)>=13)||u==='03'||u==='04',q.id);}
 const evalSeries=(s,x)=>s.relation==='quadratic'?s.a*(x-s.p)**2+s.q:s.a*x+s.b;
 const near=(a,b)=>assert.ok(Math.abs(a-b)<1e-8);
 for(const q of final.questions.filter(q=>q.plot)){
  const p=q.plot;assert.equal(p.show_ticks,false);assert.equal(p.show_grid,false);
  for(const s of p.series)assert.ok(['quadratic','linear','vertical_line'].includes(s.relation));
  for(const t of p.points){assert.ok(t.x>=p.x_range[0]&&t.x<=p.x_range[1]&&t.y>=p.y_range[0]&&t.y<=p.y_range[1]);assert.ok(p.series.some(s=>s.relation==='vertical_line'?t.x===s.x:Math.abs(evalSeries(s,t.x)-t.y)<1e-8),q.id);}
  for(const s of p.series.filter(s=>s.relation==='quadratic'))assert.ok(p.y_range[0]<=s.q&&s.q<=p.y_range[1]);
 }
 const sign=final.questions[5].plot.series[0];assert.ok(sign.a>0);assert.ok(-2*sign.a*sign.p<0);assert.ok(evalSeries(sign,0)<0);
 const root=final.questions[14].plot;near(evalSeries(root.series[0],-1),0);near(evalSeries(root.series[0],5),0);near(evalSeries(root.series[0],2),evalSeries(root.series[1],2));near(evalSeries(root.series[0],1),8);
 const cross=final.questions[19].plot;near(evalSeries(cross.series[0],-2),5);near(evalSeries(cross.series[0],4),5);assert.deepEqual(cross.points.slice(0,2).map(t=>t.label),['A','B']);
 const tri=final.questions[22].plot;assert.equal(tri.series[2].relation,'vertical_line');assert.equal(tri.series[2].x,tri.series[1].p);
 assert.deepEqual(tri.polygons,[[[0,0],[2,4],[2,-4]]]);near(Math.abs(2*(-4)-2*4)/2,8);
});


test('m3-s2 midterm answers follow trigonometric definitions, geometry and measurement conditions',()=>{
 const qs=gradeThreeSecond[0].questions,near=(a,b)=>assert.ok(Math.abs(a-b)<1e-8,`${a} != ${b}`),sin=d=>Math.sin(d*Math.PI/180),cos=d=>Math.cos(d*Math.PI/180),tan=d=>Math.tan(d*Math.PI/180);
 const expected=['30/17','3/2','4√3−4 m','1','8 cm','19.6 m','ㄱ, ㄷ','10√3 cm²','100√3 m','12−6√3 cm','7 cm','20√3 cm²','20√3 m','12 cm','3/4','29/5','40√3 cm²','30√3 m','2','10√3 cm','24','18','100','39','150'];
 qs.forEach((q,i)=>assert.equal(answer(q),expected[i],q.id));
 near(15/17+15/17,30/17);near(sin(30)**2+cos(60)**2+tan(45),1.5);
 near(8*sin(60)-8*sin(30),4*Math.sqrt(3)-4);near(5*(4/5)-4*(3/4),1);
 near(8/tan(30)+8/tan(45),8*(1+Math.sqrt(3)));near(24*.75+1.6,19.6);
 for(const d of [30.001,33,37,44.999]){assert.ok(sin(d)>.5);assert.ok(cos(d)>Math.SQRT1_2);assert.ok(tan(d)<1);assert.ok(sin(d)<cos(d));}
 near(.5*5*8*sin(120),10*Math.sqrt(3));near(150/cos(30),100*Math.sqrt(3));near(12-12*cos(30),12-6*Math.sqrt(3));
 near(Math.hypot(8-5*cos(60),5*sin(60)),7);near(.5*8*10*sin(60),20*Math.sqrt(3));
 const h=20*Math.sqrt(3);near(h/20,tan(60));near(h/60,tan(30));
 near(.5*6*12*sin(60),18*Math.sqrt(3));near(9/12,.75);near(5*.8+3*.6,29/5);
 near((6+14)/2*4*tan(60),40*Math.sqrt(3));near(30/tan(30),30*Math.sqrt(3));near(sin(63)/cos(27)+tan(63)*tan(27),2);
 const side=Math.sqrt(50*Math.sqrt(3)/sin(60));near(side,10);near(2*side*cos(30),10*Math.sqrt(3));
 near(24/tan(30)-24/tan(45),24*(Math.sqrt(3)-1));near(8*12*sin(30)*3/8,18);
 near(.5*26*20*Math.sqrt(1-(12/13)**2),100);near(.5*12*(5*sin(30)+8*sin(30)),39);near(.5*15*20,150);
 assert.equal(15+20+25,60);near(15/25,.6);
});

test('m3-s2 final circle and statistical answers satisfy their original conditions',()=>{
 const qs=gradeThreeSecond[1].questions,near=(a,b)=>assert.ok(Math.abs(a-b)<1e-8,`${a} != ${b}`);
 const expected=['10 cm','8, 8, 6과 10','165°','√10','34 cm','25','7π cm','13','126°','4명','55°','45','14 cm','2','140°','음의 상관관계가 있지만 이것만으로 인과관계를 단정할 수 없다.','54 cm²','2','24 cm','3/4','6','85','65','24','4'];
 qs.forEach((q,i)=>assert.equal(answer(q),expected[i],q.id));
 const mean=a=>a.reduce((x,y)=>x+y,0)/a.length,variance=a=>mean(a.map(x=>(x-mean(a))**2)),median=a=>{const s=[...a].sort((a,b)=>a-b),m=Math.floor(s.length/2);return s.length%2?s[m]:(s[m-1]+s[m])/2;};
 near(10**2,8**2+(10-4)**2);const values=[4,6,6,7,9,10,10,12];assert.equal(mean(values),8);assert.equal(median(values),8);
 const counts=new Map();values.forEach(v=>counts.set(v,(counts.get(v)||0)+1));assert.deepEqual([...counts].filter(([v,c])=>c===Math.max(...counts.values())).map(([v])=>v),[6,10]);
 const x=30;assert.equal(3*x+5+2*x+25,180);assert.equal(3*x+5+180-110,165);
 assert.equal(mean([2,4,5,8,11]),6);assert.equal(variance([2,4,5,8,11]),10);
 assert.equal(Math.sqrt(13**2-5**2),12);assert.equal(2*(12+5),34);
 const v=[9,9,15,15];assert.equal(mean(v),12);assert.equal(variance(v),9);const w=v.map(x=>2*x-5);assert.equal(mean(w)+Math.sqrt(variance(w)),25);
 near(2*Math.PI*9*(180-2*20)/360,7*Math.PI);
 const both=[8,8,12,12,12,12,12,18,18,18];assert.equal(mean(both),13);assert.equal(variance(both),13);
 assert.equal(360*(3+4)/(1+2+3+4)/2,126);
 assert.equal(qs[9].plot.points.filter(p=>p.x>=2&&p.x<4&&p.y>=70).length,4);
 assert.equal(180-(180-105)-50,55);
 const [a,b]=qs[11].boxplot.rows.map(r=>r.summary);assert.equal((a[3]-a[1])+(b[3]-b[1])+Math.abs(a[2]-b[2]),45);
 assert.equal(Math.sqrt(100-64)+Math.sqrt(100-36),14);assert.equal(Math.sqrt(variance([7,9,11,13,10])),2);
 assert.equal(360-104-116,140);
 const pts=qs[15].plot.points,mx=mean(pts.map(p=>p.x)),my=mean(pts.map(p=>p.y));assert.ok(pts.reduce((s,p)=>s+(p.x-mx)*(p.y-my),0)<0);assert.ok(pts.some((p,i)=>i&&p.y>pts[i-1].y));
 const half=(9+12+15)/2;assert.equal((half-12)*(half-9),54);assert.equal(mean([3,5,7,9,11]),7);assert.equal(variance([3,5,7,9,11]),8);assert.equal(Math.abs(9-11),2);
 assert.equal(Math.sqrt(26**2-(3+7)**2),24);assert.equal(variance([1,2,2,2,3,3,3,4]),.75);
 near(6**2,(6/2)**2+(3*Math.sqrt(3))**2);
 const selected=qs[21].plot.points.filter(p=>p.x<2);assert.equal(selected.length,4);assert.equal(mean(selected.map(p=>p.y)),85);
 assert.equal(2*35+10+3*35-5,180);assert.equal(180-(2*35+10)-35,65);
 const original=[2,4,5,7,8,10,12,13,15,18],transformed=original.map(x=>3*x+2);assert.equal(median(transformed.slice(5))-median(transformed.slice(0,5)),24);
 const actual=[-5,-1,1,3,7].map(x=>70+x);assert.equal(mean(actual),71);assert.equal(variance(actual),16);assert.equal(Math.sqrt(variance(actual)),4);
});

test('m3-s2 figures preserve actual lengths, incidence, tangent angles, areas and chart coordinates',()=>{
 const near=(a,b)=>assert.ok(Math.abs(a-b)<1e-7,`${a} != ${b}`),sub=(a,b)=>a.map((v,i)=>v-b[i]),dot=(a,b)=>a.reduce((s,v,i)=>s+v*b[i],0),length=(p,a,b)=>Math.hypot(...sub(p[a],p[b]));
 const angle=(p,o,a,b)=>{const u=sub(p[a],p[o]),v=sub(p[b],p[o]);return Math.acos(Math.max(-1,Math.min(1,dot(u,v)/Math.hypot(...u)/Math.hypot(...v))))*180/Math.PI;};
 const area=(p,keys)=>Math.abs(keys.reduce((s,k,i)=>{const a=p[k],b=p[keys[(i+1)%keys.length]];return s+a[0]*b[1]-a[1]*b[0];},0))/2;
 const [mid,final]=gradeThreeSecond.map(e=>e.questions);
 for(const q of [...mid,...final]){
  if(q.geometry){const g=q.geometry,p=g.points;for(const l of g.lines)assert.ok(l.through.every(k=>k in p));for(const a of g.angles){assert.ok([a.vertex,...a.arms].every(k=>k in p));if(a.mark==='right_angle')near(angle(p,a.vertex,...a.arms),90);if(/^\d+°$/.test(a.label))near(angle(p,a.vertex,...a.arms),parseFloat(a.label));}for(const a of g.arcs){assert.ok(a.center in p&&a.through in p);assert.ok(length(p,a.center,a.through)>0);}}
  if(q.plot){const p=q.plot;assert.equal(p.series.length,0);assert.equal(new Set(p.points.map(t=>`${t.x},${t.y}`)).size,p.points.length);assert.ok(p.points.every(t=>t.x>=p.x_range[0]&&t.x<=p.x_range[1]&&t.y>=p.y_range[0]&&t.y<=p.y_range[1]));}
 }
 near(length(mid[0].geometry.points,'A','C'),8);near(length(mid[0].geometry.points,'B','C'),15);near(length(mid[0].geometry.points,'A','B'),17);
 near(length(mid[4].geometry.points,'B','C'),8*(1+Math.sqrt(3)));near(length(mid[4].geometry.points,'A','D'),8);
 near(area(mid[7].geometry.points,['A','B','C']),10*Math.sqrt(3));near(length(mid[10].geometry.points,'B','C'),7);
 near(length(mid[11].geometry.points,'A','C'),8);near(length(mid[11].geometry.points,'B','D'),10);near(area(mid[11].geometry.points,['A','B','C','D']),20*Math.sqrt(3));
 near(length(mid[12].geometry.points,'B','C'),40);near(length(mid[14].geometry.points,'A','C'),9);near(length(mid[14].geometry.points,'B','C'),12);
 near(area(mid[16].geometry.points,['A','B','C','D']),40*Math.sqrt(3));near(area(mid[21].geometry.points,['A','E','F']),18);near(area(mid[23].geometry.points,['A','B','C','D']),39);
 near(length(final[0].geometry.points,'A','B'),16);near(length(final[0].geometry.points,'H','P'),4);
 for(const [i,keys] of [[2,'ABCD'],[6,'ABCD'],[8,'ABCD'],[10,'ABCD'],[14,'ABCDEF'],[22,'ABCD']]){const p=final[i].geometry.points,r=length(p,'O','A');for(const k of keys)near(length(p,'O',k),r);}
 const c=final[2].geometry.points;near(angle(c,'A','D','B'),95);near(angle(c,'B','A','C'),70);near(angle(c,'C','B','D'),85);near(angle(c,'D','C','A'),110);
 const hex=final[14].geometry.points;near(angle(hex,'A','F','B'),104);near(angle(hex,'C','B','D'),116);near(angle(hex,'E','D','F'),140);
 const inc=final[16].geometry.points;near(length(inc,'A','D'),6);near(length(inc,'B','D'),9);near(length(inc,'I','D'),3);
 const comm=final[18].geometry.points;near(length(comm,'O','A'),3);near(length(comm,'J','B'),7);near(length(comm,'O','J'),26);near(length(comm,'A','B'),24);
 const last=final[22].geometry.points;near(angle(last,'A','D','B'),80);near(angle(last,'C','B','D'),100);near(angle(last,'B','A','D'),35);near(angle(last,'D','A','B'),65);
 const box=final[11].boxplot;assert.ok(box.minimum<box.maximum&&box.step>0);for(const row of box.rows){assert.equal(row.summary.length,5);assert.ok(row.summary.every((v,i)=>v>=box.minimum&&v<=box.maximum&&(i===0||v>=row.summary[i-1])));}
 assert.equal(final[9].plot.points.length,12);assert.equal(final[21].plot.points.length,10);
});


test('all 300 exam prose radicals, geometry references, right angles and equal-side marks are valid',()=>{
 const near=(a,b,id)=>assert.ok(Math.abs(a-b)<1e-7,`${id}: ${a} != ${b}`),sub=(a,b)=>a.map((v,i)=>v-b[i]),dot=(a,b)=>a.reduce((s,v,i)=>s+v*b[i],0),norm=a=>Math.hypot(...a);
 const strings=value=>typeof value==='string'?[value]:Array.isArray(value)?value.flatMap(strings):value&&typeof value==='object'?Object.values(value).flatMap(strings):[];
 for(const e of [...exams,...secondSemester,...gradeTwo,...gradeTwoSecond,...gradeThree,...gradeThreeSecond])for(const q of e.questions){
  for(const text of strings(q).filter(t=>t.includes('√'))){const parts=radicalParts(text);assert.equal(parts.map(p=>p.text).join(''),text,q.id);for(const p of parts){assert.ok(p.latex||!p.text.includes('√'),q.id+': '+text);if(p.latex)assert.doesNotThrow(()=>katex.renderToString(p.latex,{throwOnError:true}),q.id);}}
  const g=q.geometry;if(!g)continue;const points=g.points,groups=new Map();
  for(const l of g.lines??[]){assert.equal(l.through.length,2,q.id);assert.ok(l.through.every(k=>k in points),q.id);assert.ok(norm(sub(points[l.through[0]],points[l.through[1]]))>0,q.id);if(l.tick_marks){const len=norm(sub(points[l.through[0]],points[l.through[1]]));if(groups.has(l.tick_marks))near(len,groups.get(l.tick_marks),q.id);else groups.set(l.tick_marks,len);}}
  for(const a of g.angles??[]){assert.ok([a.vertex,...a.arms].every(k=>k in points),q.id);const u=sub(points[a.arms[0]],points[a.vertex]),v=sub(points[a.arms[1]],points[a.vertex]);const degrees=Math.acos(Math.max(-1,Math.min(1,dot(u,v)/norm(u)/norm(v))))*180/Math.PI;
   if(a.mark.includes('right'))near(degrees,90,q.id);if(/^\d+(?:\.\d+)?°$/.test(a.label))near(degrees,parseFloat(a.label),q.id);
  }
  for(const a of g.arcs??[]){assert.ok(a.center in points&&a.through in points,q.id);assert.ok(norm(sub(points[a.center],points[a.through]))>0,q.id);assert.ok(a.sweep_offsets_degrees.every(Number.isFinite),q.id);}
  for(const [k,v] of Object.entries(g.point_label_offsets??{})){assert.ok(k in points,q.id);assert.equal(v.length,2,q.id);assert.ok(v.every(Number.isFinite),q.id);}
 }
});

test('m1-s2 construction and side-length reasoning stay unambiguous within the given scope',()=>{
 const q=secondSemester[0].questions;
 assert.ok(q[13].question.includes('∠XOY=40°'));
 assert.ok(Math.abs(2*Math.sin(20*Math.PI/180)-1)>.1);
 assert.equal(answer(q[13]),'3단계');assert.equal(answer(q[22]),'7');
 assert.ok(!q[22].solution.some(s=>s.text.includes('7/3<x')||s.latex.includes('7/3')));
 assert.deepEqual(q[15].concept_ids,['m1.s2.u05.c006','m1.s2.u05.c045']);
 assert.deepEqual(gradeThree[0].questions[24].concept_ids,['m3.s1.u02.c001','m3.s1.u02.c010']);
});
