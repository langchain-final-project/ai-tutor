import assert from "node:assert/strict";
import { existsSync, readFileSync, readdirSync } from "node:fs";
import { test } from "node:test";
import katex from "katex";
import { sampleRelation } from "./src/concept-graph.ts";
import { statisticsLayout } from "./src/statistics-chart.ts";
import { convexFaces, radicalParts } from "./src/concept-display.ts";

const read = (name) => JSON.parse(readFileSync(new URL(`./src/data/${name}`, import.meta.url), "utf8"));
const unit = read("m1_s1_u03_concepts.json");
const exerciseData = read("m1_s1_u03_exercises.json");
const concepts = unit.sections.flatMap((section) => section.subsections.flatMap((subsection) => subsection.concepts));

test('m3 statistics preserves all source concepts, box plots and scatter plots with source-only exercises',()=>{
  const document=read('m3_s2_u07_concepts.json'),data=read('m3_s2_u07_exercises.json');
  const parts=document.sections.flatMap(section=>section.subsections);
  assert.deepEqual(parts.map(part=>part.title),['산포도','상자그림과 산점도']);
  assert.deepEqual(parts.map(part=>part.concepts.length),[9,7]);
  const cards=parts.flatMap(part=>part.concepts),ids=cards.map(card=>card.concept_id);
  assert.deepEqual(ids,Array.from({length:16},(_,i)=>`m3.s2.u07.c${String(i+1).padStart(3,'0')}`));
  assert.deepEqual(ids.filter(id=>!data.by_concept_id[id]),['m3.s2.u07.c010','m3.s2.u07.c011','m3.s2.u07.c013','m3.s2.u07.c015']);
  assert.deepEqual(parts.map(part=>part.concepts.flatMap(card=>data.by_concept_id[card.concept_id]??[]).length),[11,3]);
  const images=new Set(),exampleIds=new Set();
  for(const [id,examples] of Object.entries(data.by_concept_id)){
    assert.ok(ids.includes(id));assert.ok(examples.length>=1&&examples.length<=2);
    for(const example of examples){
      assert.equal(example.source_id==='3-3',Number(id.slice(-3))>=12);
      assert.ok(data.sources.some(source=>source.id===example.source_id));
      assert.equal(example.source_kind,'numbered_example');
      assert.ok(example.question&&example.solution.length&&(example.answer_text||example.answer_latex));
      assert.ok(!exampleIds.has(example.id));exampleIds.add(example.id);
      for(const table of example.tables??[])assert.ok(table.rows.every(row=>row.length===table.headers.length));
      for(const image of [...(example.images??[]),...(example.solution_images??[])]){
        assert.ok(image.alt&&existsSync(new URL(`./public${image.src}`,import.meta.url)));images.add(image.src);
      }
    }
  }
  assert.equal(exampleIds.size,14);assert.equal(images.size,12);
  assert.equal(data.by_concept_id['m3.s2.u07.c014'][0].choices.length,4);
  assert.equal(data.by_concept_id['m3.s2.u07.c016'][0].choices.length,3);
  const visuals=cards.flatMap(card=>card.visuals??[]);
  assert.equal(visuals.filter(v=>v.type==='table').length,3);
  assert.equal(visuals.filter(v=>v.type==='coordinate_plane').length,10);
  assert.equal(visuals.filter(v=>v.type==='statistics_chart').length,1);
  const box=visuals.find(v=>v.type==='geometry_2d');assert.ok(box);
  for(const line of box.lines)assert.ok(line.through.every(key=>box.points[key]));
  assert.deepEqual(Object.values(box.point_labels),['20','27','36','47.5','50']);
  for(const plot of visuals.filter(v=>v.type==='coordinate_plane')){
    for(const point of plot.points)assert.ok(Number.isFinite(point.x)&&Number.isFinite(point.y)&&point.x>=plot.x_range[0]&&point.x<=plot.x_range[1]&&point.y>=plot.y_range[0]&&point.y<=plot.y_range[1]);
    for(const series of plot.series??[])assert.ok(sampleRelation(series,plot.x_range,plot.y_range).flat().every(point=>Number.isFinite(point.x)&&Number.isFinite(point.y)));
  }
  const visit=value=>{
    if(Array.isArray(value))value.forEach(visit);
    else if(value&&typeof value==='object')for(const [key,child] of Object.entries(value)){
      if(['latex','answer_latex'].includes(key))assert.doesNotThrow(()=>katex.renderToString(child,{throwOnError:true,trust:false}));
      else visit(child);
    }
  };
  visit(document);visit(data);
});

test('statistics example results agree with raw scores, frequencies and scatter boundary conditions',()=>{
  const data=read('m3_s2_u07_exercises.json').by_concept_id;
  const examples=c=>data[`m3.s2.u07.c${String(c).padStart(3,'0')}`];
  const mean=values=>values.reduce((sum,x)=>sum+x,0)/values.length;
  const variance=values=>mean(values.map(x=>(x-mean(values))**2));
  const med=values=>{const sorted=[...values].sort((a,b)=>a-b),i=Math.floor(sorted.length/2);return sorted.length%2?sorted[i]:(sorted[i-1]+sorted[i])/2;};
  const modes=values=>{const freq=new Map();values.forEach(x=>freq.set(x,(freq.get(x)??0)+1));const max=Math.max(...freq.values());return max===1?[]:[...freq].filter(([,count])=>count===max).map(([value])=>value).sort((a,b)=>a-b);};
  assert.equal(mean([17,18,21,18,18]),Number(examples(1)[0].answer_text.replace('점','')));
  assert.deepEqual(examples(2)[0].choices.map(choice=>med(choice.text.split(',').map(Number))),[3,7,7]);
  assert.deepEqual(examples(3)[0].choices.map(choice=>modes(choice.text.split(',').map(Number))),[[],[4],[3,6]]);
  const frequencyValues=examples(4)[0].question.match(/성적이 (.+)점이다/)[1].split(',').map(Number);
  assert.deepEqual([70,80,90,100].map(value=>frequencyValues.filter(x=>x===value).length),[2,4,3,1]);
  assert.equal(mean(frequencyValues),83);assert.match(examples(4)[0].answer_text,/83점/);
  const classScores=examples(5)[0].tables[0].rows.map(row=>row.slice(1,-1).map(Number));
  assert.deepEqual(classScores.map(mean),[70,70]);assert.deepEqual(classScores.map(variance),[40,280]);
  assert.match(examples(6)[0].answer_text,/은우 40, 연교 280/);
  assert.equal(variance([163,170,175,172]),19.5);assert.match(examples(7)[0].answer_text,/19.5 cm²/);
  const distributions=examples(7)[1].choices.map(choice=>choice.text.split(',').map(Number));
  assert.deepEqual(distributions.map(variance),[3.2,0.8,0.4]);
  assert.match(examples(7)[1].solution[0].latex,/=3\.2/);
  const original=[10-Math.sqrt(54),10,10+Math.sqrt(54)],transformed=original.map(x=>2*x-1);
  assert.ok(Math.abs(Math.sqrt(variance(original))-6)<1e-10);
  assert.equal(mean(transformed),19);assert.ok(Math.abs(Math.sqrt(variance(transformed))-12)<1e-10);
  assert.equal(examples(8)[0].answer_text,'평균 19, 표준편차 12');
  assert.equal(examples(9)[0].answer_text,String(12/3-(3/3)**2));
  const raw=examples(12)[0].tables[0],students=raw.headers.slice(1);
  const pairs=students.map((name,i)=>({name,x:Number(raw.rows[0][i+1]),y:Number(raw.rows[1][i+1])}));
  assert.deepEqual(pairs.filter(p=>p.x>p.y).map(p=>p.name),['A','E','G','I']);
  assert.deepEqual(pairs.filter(p=>p.y>=75&&p.y<=90).map(p=>p.name),['B','C','E','F','G']);
  assert.deepEqual(pairs.filter(p=>p.x>=70&&p.y>70).map(p=>p.name),['C','E','F','G','J']);
  assert.equal(pairs.sort((a,b)=>(b.x+b.y)-(a.x+a.y))[2].name,examples(14)[0].answer_text.match(/학생 ([A-J])/)[1]);
  assert.equal(examples(12)[0].images,undefined);assert.ok(examples(12)[0].solution_images.length);
  const document=read('m3_s2_u07_concepts.json');
  const cards=document.sections.flatMap(section=>section.subsections.flatMap(sub=>sub.concepts));
  const plot=cards[6].visuals[0],layout=statisticsLayout(plot);
  const samples=layout.series.map(series=>series.points.flatMap(point=>Array.from({length:point.y},()=>point.x)));
  assert.deepEqual(samples.map(sample=>sample.length),[20,20]);assert.deepEqual(samples.map(mean),[3.5,3.5]);
  assert.ok(variance(samples[0])<variance(samples[1]));
  const values=[20,26,28,32,40,46,49,50];
  assert.deepEqual([Math.min(...values),med(values.slice(0,4)),med(values),med(values.slice(4)),Math.max(...values)],[20,27,36,47.5,50]);
});

test('m3 circle properties preserve source subsections, 17 IDs and source-only exercise links',()=>{
  const document=read('m3_s2_u06_concepts.json'),data=read('m3_s2_u06_exercises.json');
  const parts=document.sections.flatMap(section=>section.subsections);
  assert.deepEqual(parts.map(sub=>sub.title),['원과 직선','원주각']);
  assert.deepEqual(parts.map(sub=>sub.concepts.length),[7,10]);
  const cards=parts.flatMap(sub=>sub.concepts),ids=cards.map(card=>card.concept_id);
  assert.deepEqual(ids,Array.from({length:17},(_,i)=>`m3.s2.u06.c${String(i+1).padStart(3,'0')}`));
  assert.deepEqual(ids.filter(id=>!data.by_concept_id[id]),['m3.s2.u06.c006','m3.s2.u06.c009','m3.s2.u06.c012','m3.s2.u06.c013']);
  assert.deepEqual(parts.map(part=>part.concepts.flatMap(card=>data.by_concept_id[card.concept_id]??[]).length),[7,10]);
  const all=Object.values(data.by_concept_id).flat(),images=new Set();
  assert.equal(all.length,17);assert.equal(new Set(all.map(ex=>ex.id)).size,17);
  for(const [id,examples] of Object.entries(data.by_concept_id)){
    assert.ok(ids.includes(id));assert.ok(examples.length>=1&&examples.length<=2);
    for(const ex of examples){
      assert.ok(data.sources.some(source=>source.id===ex.source_id));
      assert.equal(ex.source_kind,'numbered_example');
      assert.ok(ex.question&&ex.solution.length&&ex.answer_text);
      assert.equal(ex.source_id==='2-1',Number(id.slice(-3))<=7);
      for(const image of [...(ex.images??[]),...(ex.solution_images??[])]){
        assert.ok(image.alt&&existsSync(new URL(`./public${image.src}`,import.meta.url)));images.add(image.src);
      }
    }
  }
  assert.equal(images.size,18);
  assert.equal(data.by_concept_id['m3.s2.u06.c009'],undefined);
  assert.match(data.by_concept_id['m3.s2.u06.c014'][0].question,/∠BAD와 ∠BCD/);
  const figures=cards.flatMap(card=>card.visuals??[]);
  assert.equal(figures.length,20);
  for(const figure of figures){
    assert.equal(figure.type,'geometry_2d');
    for(const point of Object.values(figure.points))assert.ok(point.length===2&&point.every(Number.isFinite));
    for(const line of figure.lines??[])assert.ok(line.through.every(key=>figure.points[key]));
    for(const angle of figure.angles??[]){
      assert.ok([angle.vertex,...angle.arms].every(key=>figure.points[key]));
      if(angle.mark==='right_angle'){
        const c=figure.points[angle.vertex],p=figure.points[angle.arms[0]],q=figure.points[angle.arms[1]];
        const u=[p[0]-c[0],p[1]-c[1]],v=[q[0]-c[0],q[1]-c[1]];
        assert.ok(Math.abs(u[0]*v[0]+u[1]*v[1])/(Math.hypot(...u)*Math.hypot(...v))<1e-7);
      }
    }
    for(const arc of figure.arcs??[]){
      assert.ok(figure.points[arc.center]&&figure.points[arc.through]);
      assert.ok(arc.sweep_offsets_degrees.every(Number.isFinite));
    }
  }
  const visit=value=>{
    if(Array.isArray(value))value.forEach(visit);
    else if(value&&typeof value==='object')for(const [key,child] of Object.entries(value)){
      if(['latex','answer_latex'].includes(key))assert.doesNotThrow(()=>katex.renderToString(child,{throwOnError:true,trust:false}));
      else visit(child);
    }
  };
  visit(document);visit(data);
});

test('circle example answers satisfy chord, tangent, arc and cyclic quadrilateral relations',()=>{
  const data=read('m3_s2_u06_exercises.json').by_concept_id;
  const answer=(c,i=0)=>data[`m3.s2.u06.c${String(c).padStart(3,'0')}`][i].answer_text;
  const numeric=(c,i=0)=>Number(answer(c,i).replace('°',''));
  assert.equal((numeric(1)/2)**2+3**2,5**2);
  assert.equal(numeric(2),2*3);assert.equal(numeric(2,1),2*2);
  assert.equal(numeric(3)**2+5**2,(8+5)**2);
  assert.equal(2*numeric(4)+68,180);
  assert.equal(12+2*numeric(5),22);assert.equal(numeric(7),5+10);
  assert.deepEqual(answer(8).match(/\d+°/g),['40°','90°','50°']);
  const [bad,bcd]=[...answer(14).matchAll(/=(\d+)°/g)].map(m=>Number(m[1]));
  assert.equal(2*bad,210);assert.equal(bad+bcd,180);
  assert.equal(numeric(11),130/2);assert.equal(numeric(11,1),360*(5/12)/2);
  assert.equal(numeric(15),2*((180-(180-100))/2));
  assert.deepEqual(answer(16),'③ 마름모, ④ 평행사변형');
  assert.equal(numeric(17),70);assert.equal(numeric(17,1),70);
  // 원에 항상 내접한다는 주장의 반례로 정사각형이 아닌 마름모와 평행사변형 사용
  assert.notEqual(60+60,180);assert.equal(90+90,180);
});

test('m3 trigonometry partitions at the source subsections and links only existing source examples',()=>{
  const document=read('m3_s2_u05_concepts.json'),data=read('m3_s2_u05_exercises.json');
  const subs=document.sections.flatMap(section=>section.subsections);
  assert.deepEqual(subs.map(sub=>sub.title),['삼각비','삼각비의 활용']);
  assert.deepEqual(subs.map(sub=>sub.concepts.length),[10,8]);
  const cards=subs.flatMap(sub=>sub.concepts),ids=cards.map(card=>card.concept_id);
  assert.deepEqual(ids,Array.from({length:18},(_,i)=>`m3.s2.u05.c${String(i+1).padStart(3,'0')}`));
  assert.deepEqual(ids.filter(id=>!data.by_concept_id[id]),['m3.s2.u05.c018']);
  assert.deepEqual(subs.map(sub=>sub.concepts.flatMap(card=>data.by_concept_id[card.concept_id]??[]).length),[12,8]);
  const images=new Set(),exampleIds=new Set();
  for(const [id,examples] of Object.entries(data.by_concept_id)){
    assert.ok(ids.includes(id));assert.ok(examples.length>=1&&examples.length<=2);
    for(const example of examples){
      assert.equal(example.source_id,Number(id.slice(-3))<=10?'1-1':'1-2');
      assert.equal(example.source_kind,'numbered_example');
      assert.ok(data.sources.some(source=>source.id===example.source_id));
      assert.ok(!exampleIds.has(example.id));exampleIds.add(example.id);
      assert.ok(example.question&&example.solution.length&&(example.answer_text||example.answer_latex));
      for(const image of [...(example.images??[]),...(example.solution_images??[])]){
        assert.ok(image.alt&&existsSync(new URL(`./public${image.src}`,import.meta.url)));images.add(image.src);
      }
    }
  }
  assert.equal(exampleIds.size,20);assert.equal(images.size,15);
  // 참조 예제 14번과 16번은 한글 문서 원본에 문제 본문이 없는 사례
  assert.ok(!exampleIds.has('hwp-m3-s2-u05-1-1-14'));
  assert.ok(!exampleIds.has('hwp-m3-s2-u05-1-2-16'));
  let figures=0,tables=0;
  const visit=value=>{
    if(Array.isArray(value))value.forEach(visit);
    else if(value&&typeof value==='object'){
      if(value.type==='table'){tables++;assert.ok(value.rows.every(row=>row.length===value.headers.length));}
      if(value.type==='geometry_2d'){
        figures++;
        for(const point of Object.values(value.points))assert.ok(point.length===2&&point.every(Number.isFinite));
        for(const line of value.lines??[])assert.ok(line.through.every(key=>value.points[key]));
        for(const angle of value.angles??[]){
          assert.ok([angle.vertex,...angle.arms].every(key=>value.points[key]));
          if(angle.mark==='right_angle'){
            const c=value.points[angle.vertex],p=value.points[angle.arms[0]],q=value.points[angle.arms[1]];
            assert.ok(Math.abs((p[0]-c[0])*(q[0]-c[0])+(p[1]-c[1])*(q[1]-c[1]))<1e-9);
          }
        }
        for(const arc of value.arcs??[])assert.ok(value.points[arc.center]&&value.points[arc.through]);
      }
      for(const [key,child] of Object.entries(value)){
        if(['latex','answer_latex'].includes(key))assert.doesNotThrow(()=>katex.renderToString(child,{throwOnError:true,trust:false}));
        else visit(child);
      }
    }
  };
  visit(document);assert.equal(figures,17);assert.equal(tables,4);visit(data);
});

test('trigonometric approximations, heights and areas satisfy the original conditions',()=>{
  const data=read('m3_s2_u05_exercises.json').by_concept_id;
  const answer=(c,i=0)=>data[`m3.s2.u05.c${String(c).padStart(3,'0')}`][i].answer_text;
  const radians=x=>x*Math.PI/180;
  const near=(a,b)=>assert.ok(Math.abs(a-b)<1e-9,`${a} differs from ${b}`);
  // 생성 답안에 쓰인 정수와 근호의 합만 해석
  const radical=text=>{
    const normalized=text.replace(/−/g,'-'),terms=normalized.match(/[+-]?\d+(?:√\d+)?/g);
    assert.equal(terms.join(''),normalized);
    return terms.reduce((sum,term)=>sum+(term.includes('√')?Number(term.split('√')[0])*Math.sqrt(Number(term.split('√')[1])):Number(term)),0);
  };
  const table=data['m3.s2.u05.c008'][0].tables[0];
  for(const row of table.rows){
    const angle=radians(Number(row[0].replace('°','')));
    [Math.sin(angle),Math.cos(angle),Math.tan(angle)].forEach((value,i)=>assert.equal(value.toFixed(4),row[i+1]));
  }
  near(0.9659-0.2588-0.2867,Number(answer(8).replace('약 ','')));
  const quarter=read('m3_s2_u05_concepts.json').sections[0].subsections[0].concepts[3].visuals[0];
  const {A,C}=quarter.points;
  near(Math.hypot(...A),1);near(A[0],Math.cos(radians(37)));near(A[1],Math.sin(radians(37)));near(C[1],Math.tan(radians(37)));
  near(radical(answer(12))**2,10**2+12**2-2*10*12*Math.cos(radians(60)));
  const hAcute=radical(answer(14));near(hAcute/Math.tan(radians(60))+hAcute/Math.tan(radians(45)),12);
  const hObtuse=radical(answer(15));near(hObtuse/Math.tan(radians(45))-hObtuse/Math.tan(radians(60)),4);
  near(radical(answer(16)),4*9*Math.sin(radians(45))/2);
  near(radical(answer(16,1)),11*8*Math.sin(radians(30))/2);
  near(radical(answer(17)),4*7*Math.sin(radians(60)));
});

test('m3 quadratic functions retain 18 concepts and link 17 HWP examples without filling source gaps', () => {
  const document=read('m3_s1_u04_concepts.json'), data=read('m3_s1_u04_exercises.json');
  const cards=document.sections.flatMap(section=>section.subsections.flatMap(sub=>sub.concepts));
  const ids=cards.map(card=>card.concept_id);
  assert.deepEqual(ids,Array.from({length:18},(_,i)=>`m3.s1.u04.c${String(i+1).padStart(3,'0')}`));
  assert.deepEqual(document.sections.map(section=>section.title),['이차함수와 그 그래프','이차함수 y=ax²+bx+c의 그래프']);
  assert.deepEqual(ids.filter(id=>!data.by_concept_id[id]),['m3.s1.u04.c002','m3.s1.u04.c013','m3.s1.u04.c018']);
  const all=Object.values(data.by_concept_id).flat();
  assert.equal(all.length,17);assert.equal(new Set(all.map(example=>example.id)).size,17);
  const images=new Set();
  for(const [id,examples] of Object.entries(data.by_concept_id)){
    assert.ok(ids.includes(id));assert.ok(examples.length>=1&&examples.length<=2);
    for(const example of examples){
      assert.ok(data.sources.some(source=>source.id===example.source_id));
      assert.equal(example.source_kind,'numbered_example');
      assert.ok(example.question&&example.solution.length&&(example.answer_text||example.answer_latex));
      for(const image of [...(example.images??[]),...(example.solution_images??[])]){
        assert.ok(image.alt&&existsSync(new URL(`./public${image.src}`,import.meta.url)));
        images.add(image.src);
      }
    }
  }
  assert.equal(images.size,7);
  // 평행이동과 대칭이동의 완성 그림은 해설에만 표시
  for(const id of ['c006','c007']){
    const example=data.by_concept_id[`m3.s1.u04.${id}`][0];
    assert.equal(example.images,undefined);assert.equal(example.solution_images.length,1);
  }
  const visuals=cards.flatMap(card=>card.visuals??[]);
  assert.equal(visuals.filter(visual=>visual.type==='coordinate_plane').length,15);
  assert.equal(visuals.filter(visual=>visual.type==='table').length,2);
  for(const visual of visuals.filter(visual=>visual.type==='coordinate_plane')){
    for(const series of visual.series){
      assert.ok(['quadratic','vertical_line'].includes(series.relation));
      const branches=sampleRelation(series,visual.x_range,visual.y_range);
      assert.ok(branches.length>0);
      for(const point of branches.flat()){
        assert.ok(Number.isFinite(point.x)&&Number.isFinite(point.y));
        if(series.relation==='quadratic') assert.ok(Math.abs(point.y-(series.a*(point.x-series.p)**2+series.q))<1e-10);
      }
    }
  }
  const visit=value=>{
    if(Array.isArray(value))value.forEach(visit);
    else if(value&&typeof value==='object')for(const [key,child] of Object.entries(value)){
      if(['latex','answer_latex'].includes(key))assert.doesNotThrow(()=>katex.renderToString(child,{throwOnError:true,trust:false}));
      else visit(child);
    }
  };
  visit(document);visit(data);
});

test('quadratic plots preserve shifted vertices, reflection, width and axis crossings',()=>{
  const points=sampleRelation({relation:'quadratic',a:2,p:1,q:-3,label:''},[-2,4],[-10,20]).flat();
  assert.deepEqual(points.find(point=>point.x===1),{x:1,y:-3});
  for(const [x,y] of [[0,-1],[2,-1],[-1,5],[3,5]]) assert.deepEqual(points.find(point=>point.x===x),{x,y});
  const reflected=sampleRelation({relation:'quadratic',a:-2,p:1,q:3,label:''},[-2,4],[-20,10]).flat();
  assert.equal(reflected.length,points.length);
  points.forEach((point,i)=>assert.ok(Math.abs(point.y+reflected[i].y)<1e-10));
  const unshifted=sampleRelation({relation:'quadratic',a:1,label:''},[-2,2],[-1,4]).flat();
  assert.deepEqual(unshifted.find(point=>point.x===0),{x:0,y:0});
  assert.deepEqual(unshifted.find(point=>point.x===1),{x:1,y:1});
  const intercepts=sampleRelation({relation:'quadratic',a:1,p:1.5,q:-0.25,label:''},[-1,3],[-2,5]).flat();
  for(const [x,y] of [[0,2],[1,0],[2,0]])assert.deepEqual(intercepts.find(point=>point.x===x),{x,y});
  const axis=sampleRelation({relation:'vertical_line',x:1.5,label:''},[-1,3],[-2,5]);
  assert.deepEqual(axis,[[{x:1.5,y:-2},{x:1.5,y:5}]]);
  // 화면이 포물선의 꼭짓점 아래에 있을 때 실제로 없는 곡선의 표시 방지
  assert.deepEqual(sampleRelation({relation:'quadratic',a:1,p:0,q:3,label:''},[-2,2],[-2,2]),[]);
});

test("u08 links source examples to all seven unchanged concept IDs and validates statistical data", () => {
  const document = read("m1_s2_u08_concepts.json");
  const data = read("m1_s2_u08_exercises.json");
  const cards = document.sections.flatMap(section => section.subsections.flatMap(sub => sub.concepts));
  const ids = cards.map(card => card.concept_id);
  assert.deepEqual(ids, Array.from({length:7},(_,i)=>`m1.s2.u08.c${String(i+1).padStart(3,"0")}`));
  assert.deepEqual(new Set(Object.keys(data.by_concept_id)),new Set(ids));
  const exercises = Object.values(data.by_concept_id).flat();
  assert.equal(exercises.length,11);
  assert.equal(new Set(exercises.map(example=>example.id)).size,11);
  for(const examples of Object.values(data.by_concept_id)){
    assert.ok(examples.length>=1 && examples.length<=2);
    for(const example of examples){
      assert.ok(data.sources.some(source=>source.id===example.source_id));
      assert.equal(example.source_kind,"numbered_example");
      assert.ok(example.question && example.solution.length && (example.answer_text||example.answer_latex));
      for(const image of [...(example.images??[]),...(example.solution_images??[])])
        assert.ok(existsSync(new URL(`./public${image.src}`,import.meta.url)));
    }
  }
  const visuals=cards.flatMap(card=>card.visuals??[]);
  assert.equal(visuals.filter(visual=>visual.type==='statistics_chart').length,7);
  assert.equal(visuals.filter(visual=>visual.type==='table').length,3);
  const stem=visuals.find(visual=>visual.type==='stem_and_leaf');
  assert.deepEqual(stem.rows.flatMap(row=>row.leaves.map(leaf=>row.stem*stem.stem_place+leaf*stem.leaf_place)),[...stem.raw_values].sort((a,b)=>a-b));
  for(const chart of visuals.filter(visual=>visual.type==='statistics_chart')){
    assert.ok(chart.class_boundaries.every((value,i,edges)=>Number.isFinite(value)&&(i===0||value>edges[i-1])));
    for(const series of chart.series){
      assert.equal(series.values.length,chart.class_boundaries.length-1);
      assert.ok(series.values.every(value=>Number.isFinite(value)&&value>=0));
      if(chart.y_label==='상대도수') assert.ok(Math.abs(series.values.reduce((a,b)=>a+b,0)-1)<1e-10);
    }
  }
  const visit=value=>{
    if(Array.isArray(value)) value.forEach(visit);
    else if(value&&typeof value==='object') for(const [key,child] of Object.entries(value)){
      if(['latex','answer_latex'].includes(key)) assert.doesNotThrow(()=>katex.renderToString(child,{throwOnError:true,trust:false}));
      else visit(child);
    }
  };
  visit(document);visit(data);
});

test("statistics plots use true bin widths, midpoints, zero endpoints and decimal frequency scales",()=>{
  const document=read('m1_s2_u08_concepts.json');
  const cards=document.sections.flatMap(section=>section.subsections.flatMap(sub=>sub.concepts));
  const polygon=cards.find(card=>card.concept_id==='m1.s2.u08.c005').visuals[0];
  const layout=statisticsLayout(polygon);
  assert.deepEqual(layout.series[0].points,[{x:5,y:0},{x:15,y:3},{x:25,y:12},{x:35,y:8},{x:45,y:5},{x:55,y:2},{x:65,y:0}]);
  assert.equal(layout.xMin,5);assert.equal(layout.xMax,65);
  const bars=layout.series[0].bars;
  assert.equal(bars.reduce((sum,bar)=>sum+(bar.right-bar.left)*bar.value,0),300);
  const relative=cards.find(card=>card.concept_id==='m1.s2.u08.c007').visuals[0];
  const relativeLayout=statisticsLayout(relative);
  assert.ok(relativeLayout.step>0 && relativeLayout.step<1);
  assert.ok(relativeLayout.yMax>=0.3 && relativeLayout.yMax<=1);
  assert.equal(relativeLayout.series[0].bars.reduce((sum,bar)=>sum+(bar.right-bar.left)*bar.value,0),10);
});

test("28 concepts retain stable IDs and source order rather than numeric ID order", () => {
  assert.equal(concepts.length, 28);
  assert.equal(new Set(concepts.map((concept) => concept.concept_id)).size, 28);
  assert.deepEqual(concepts.slice(0, 4).map((concept) => concept.concept_id), [
    "m1.s1.u03.c001", "m1.s1.u03.c002", "m1.s1.u03.c025", "m1.s1.u03.c003",
  ]);
  assert.ok(concepts.every((concept) => concept.title && concept.definition));
});

test("HWP exercises link only to existing concepts, with one or two per concept", () => {
  const ids = new Set(concepts.map((concept) => concept.concept_id));
  const sourceIds = new Set(exerciseData.sources.map((source) => source.id));
  const exerciseIds = new Set();
  for (const [conceptId, exercises] of Object.entries(exerciseData.by_concept_id)) {
    assert.ok(ids.has(conceptId), `Unknown concept: ${conceptId}`);
    assert.ok(exercises.length >= 1 && exercises.length <= 2);
    for (const exercise of exercises) {
      assert.ok(!exerciseIds.has(exercise.id), `Duplicate exercise: ${exercise.id}`);
      exerciseIds.add(exercise.id);
      assert.ok(sourceIds.has(exercise.source_id), `Unknown source: ${exercise.source_id}`);
      assert.ok(["numbered_example", "explanation_example"].includes(exercise.source_kind));
      assert.match(exercise.source_label, exercise.source_kind === "numbered_example" ? /^원문 예제 / : /^원문 설명 예시 /);
      assert.ok(exercise.question && exercise.solution.length && (exercise.answer_latex || exercise.answer_text));
      if (exercise.choices) {
        assert.ok(exercise.choices.length >= 2);
        assert.equal(new Set(exercise.choices.map((choice) => choice.label)).size, exercise.choices.length);
        assert.ok(exercise.choices.every((choice) => choice.label && (choice.text || choice.latex)));
      }
    }
  }
  assert.equal(exerciseIds.size, 28);
  assert.equal(Object.keys(exerciseData.by_concept_id).length, 21);
  assert.deepEqual([...ids].filter(id=>!exerciseData.by_concept_id[id]).map(id=>id.slice(-4)), ['c001','c003','c004','c010','c011','c014','c017']);
  assert.equal(sourceIds.size, 4);
});

test("all original concept formulas, reference formulas, and HWP solutions render", () => {
  const formulas = [];
  const collect = (value) => {
    if (Array.isArray(value)) value.forEach(collect);
    else if (value && typeof value === "object") {
      for (const [key, child] of Object.entries(value)) {
        if ((key === "latex" || key === "answer_latex") && typeof child === "string") formulas.push(child);
        else collect(child);
      }
    }
  };
  for (const code of ["u01", "u02", "u03", "u04"]) {
    collect(read(`m1_s1_${code}_concepts.json`));
    collect(read(`m1_s1_${code}_exercises.json`));
  }
  assert.ok(formulas.length > 50);
  for (const latex of formulas) {
    assert.doesNotThrow(() => katex.renderToString(latex.replace(/\u000crac/g, "\\frac"), {
      displayMode: true, throwOnError: true, trust: false,
    }), latex);
  }
});

test("문제은행과 웹에서 같은 단원별 개념과 예시를 사용한다", () => {
  const bank = new URL("../data/concept_bank/", import.meta.url);
  const conceptFiles = dir => readdirSync(dir).filter(name => name.endsWith("_concepts.json"));
  const files = ["m1", "m2", "m3"].flatMap(grade => conceptFiles(new URL(grade + "/", bank)));
  assert.deepEqual(files.sort(), conceptFiles(new URL("./src/data/", import.meta.url)).sort());
  for (const name of files) {
    const grade = name.split("_")[0];
    const source = JSON.parse(readFileSync(new URL(`${grade}/${name}`, bank), "utf8"));
    assert.deepEqual(read(name), source, name);
  }
});

test("음수가 한 개, 두 개, 세 개인 단위분수의 곱은 각각 -1/24, +1/24, -1/24", () => {
  const lesson = read("m1_s1_u02_concepts.json");
  const cards = lesson.sections.flatMap(section => section.subsections.flatMap(part => part.concepts));
  const card = cards.find(item => item.concept_id === "m1.s1.u02.c017");
  const example = card.examples.find(item => item.latex?.includes("\\frac12"));
  const products = example.latex.split(",\\quad ").map(equation => equation.split("=")[1]);
  assert.deepEqual(products, ["-\\frac1{24}", "+\\frac1{24}", "-\\frac1{24}"]);
});

for (const [code, conceptCount, exerciseCount, withoutExamples] of [
  ["u01", 21, 21, ["c001", "c003", "c007", "c011"]],
  ["u02", 24, 28, ["c001", "c005", "c009"]],
]) {
  test(`${code}: all concepts are present, exercises use stable IDs, and missing examples stay absent`, () => {
    const document = read(`m1_s1_${code}_concepts.json`);
    const data = read(`m1_s1_${code}_exercises.json`);
    const cards = document.sections.flatMap((section) => section.subsections.flatMap((subsection) => subsection.concepts));
    const ids = cards.map((card) => card.concept_id);
    assert.equal(cards.length, conceptCount);
    assert.deepEqual(ids, Array.from({ length: conceptCount }, (_, i) => `m1.s1.${code}.c${String(i + 1).padStart(3, "0")}`));
    const sources = new Set(data.sources.map((source) => source.id));
    const exampleIds = new Set();
    for (const [conceptId, examples] of Object.entries(data.by_concept_id)) {
      assert.ok(ids.includes(conceptId), `Unknown concept ${conceptId}`);
      assert.ok(examples.length >= 1 && examples.length <= 2);
      for (const example of examples) {
        assert.ok(!exampleIds.has(example.id), `Duplicate exercise ${example.id}`);
        assert.doesNotMatch(example.id, /\s/);
        exampleIds.add(example.id);
        assert.ok(sources.has(example.source_id));
        assert.ok(example.question && example.solution.length && (example.answer_latex || example.answer_text));
        assert.ok(["numbered_example", "explanation_example"].includes(example.source_kind));
        assert.match(example.source_label, example.source_kind === "numbered_example" ? /^원문 예제 / : /^원문 설명 예시 /);
      }
    }
    assert.equal(exampleIds.size, exerciseCount);
    assert.deepEqual(ids.filter((id) => !data.by_concept_id[id]), withoutExamples.map((suffix) => `m1.s1.${code}.${suffix}`));
  });
}

test("exercise IDs remain unique across all units", () => {
  const ids = ["m1_s1_u01", "m1_s1_u02", "m1_s1_u03", "m1_s1_u04", "m1_s2_u05", "m1_s2_u06", "m1_s2_u07", "m1_s2_u08", "m2_s1_u01", "m2_s1_u02", "m2_s1_u03", "m2_s1_u04", "m2_s1_u05", "m2_s2_u06", "m2_s2_u07", "m2_s2_u08", "m2_s2_u09", "m3_s1_u01", "m3_s1_u02", "m3_s1_u03", "m3_s1_u04", "m3_s2_u05", "m3_s2_u06", "m3_s2_u07"].flatMap((code) =>
    Object.values(read(`${code}_exercises.json`).by_concept_id).flat().map((exercise) => exercise.id));
  assert.equal(ids.length, new Set(ids).size);
});

for(const [code,count,exampleCount,tableCount,titles] of [
  ['02',24,32,8,['다항식의 곱셈','인수분해']],
  ['03',14,17,1,['이차방정식']],
]){
  test(`m3 u${code}: all source sections, IDs, tables and HWP examples remain linked`,()=>{
    const document=read(`m3_s1_u${code}_concepts.json`),data=read(`m3_s1_u${code}_exercises.json`);
    assert.equal(document.grade,3);assert.equal(document.semester,1);
    assert.deepEqual(document.sections.map(s=>s.title),titles);
    const cards=document.sections.flatMap(s=>s.subsections.flatMap(sub=>sub.concepts));
    const ids=cards.map(c=>c.concept_id);
    assert.deepEqual(ids,Array.from({length:count},(_,i)=>`m3.s1.u${code}.c${String(i+1).padStart(3,'0')}`));
    assert.deepEqual(new Set(Object.keys(data.by_concept_id)),new Set(ids.filter(id=>!id.endsWith(code==='02'?'c002':'c011'))));
    assert.equal(Object.values(data.by_concept_id).flat().length,exampleCount);
    for(const [id,examples] of Object.entries(data.by_concept_id)){
      assert.ok(examples.length>=1&&examples.length<=2);
      for(const example of examples){
        assert.equal(example.source_kind,'numbered_example');assert.match(example.source_label,/^원문 예제 /);
        assert.equal(example.source_id,code==='03'?'2-3':Number(id.slice(-3))<=12?'2-1':'2-2');
        assert.ok(example.question&&example.solution.length&&(example.answer_text||example.answer_latex));
        assert.ok(data.sources.some(s=>s.id===example.source_id));
      }
    }
    let tables=0;
    const visit=value=>{
      if(Array.isArray(value))value.forEach(visit);
      else if(value&&typeof value==='object'){
        if(value.type==='table'){tables++;assert.ok(value.rows.every(row=>row.length===value.headers.length));}
        for(const [key,child] of Object.entries(value)){
          if(['latex','answer_latex'].includes(key))assert.doesNotThrow(()=>katex.renderToString(child,{throwOnError:true,trust:false}));
          else visit(child);
        }
      }
    };
    visit(document);assert.equal(tables,tableCount);visit(data);
    if(code==='02'){
      assert.equal(data.by_concept_id['m3.s1.u02.c003'][0].choices.length,3);
    }else{
      assert.equal(data.by_concept_id['m3.s1.u03.c014'][0].choices.length,3);
    }
  });
}

test('factorization identities and quadratic formula answers satisfy the original expressions',()=>{
  const factors=read('m3_s1_u02_exercises.json').by_concept_id;
  const equations=read('m3_s1_u03_exercises.json').by_concept_id;
  const answer=(c,i=0)=>factors[`m3.s1.u02.c${String(c).padStart(3,'0')}`][i].answer_text;
  // 생성된 다항식 답안에 쓰인 산술 문법만 계산
  const polynomial=text=>{
    const expression=text.replace(/−/g,'-').replace(/[²³⁴]/g,c=>`**${'²³⁴'.indexOf(c)+2}`)
      .replace(/([xy])\*\*(\d+)/g,'($1**$2)').replace(/([0-9xy)])(?=[xy(])/g,'$1*');
    assert.match(expression,/^[0-9xy()+*/. -]+$/);
    return Function('x','y',`return (${expression});`);
  };
  for(const [c,i,original] of [
    [6,0,(x,y)=>(x+y+1)*(x-y+1)],
    [6,1,x=>(x-1)*(x+2)*(x+4)*(x+7)],
    [20,0,(x,y)=>x**3*y-x*x*y*y-2*x*y**3],
    [21,0,(x,y)=>(x-y)*(x-y+2)-15],
    [21,1,(x,y)=>2*(x+y)**2-5*x-5*y+3],
    [22,0,(x,y)=>x*x-y*y+2*x+2*y],
    [22,1,(x,y)=>x*x+y*y-2*x*y-1],
    [23,0,x=>(x+1)*(x+2)*(x-3)*(x-4)+6],
    [23,1,(x,y)=>x*x-y*y+6*x+2*y+8],
  ]){
    const result=polynomial(answer(c,i));
    for(const x of [-3,-1,0,1,2,5])for(const y of [-2,0,3])assert.ok(result(x,y)===original(x,y),answer(c,i));
  }
  for(const [c,a,b,constant] of [[6,2,-8,-3],[7,2,1,-5],[8,3,-8,1]]){
    const text=equations[`m3.s1.u03.c${String(c).padStart(3,'0')}`][0].answer_text;
    const match=/^x=\(([−\d]+)±√(\d+)\)\/(\d+)$/.exec(text);assert.ok(match,text);
    const [p,q,r]=match.slice(1).map(s=>Number(s.replace('−','-')));
    assert.equal(a*(p*p+q)+b*p*r+constant*r*r,0,text);
    assert.equal(2*a*p+b*r,0,text);
  }
  const applied=equations['m3.s1.u03.c013'][0];
  assert.ok(applied.solution.some(s=>s.latex==='x^2=2(x+1)+1'));
  const natural=Array.from({length:20},(_,i)=>i+1).filter(x=>x*x===2*(x+1)+1);
  assert.deepEqual(natural,[3]);assert.match(applied.answer_text,/\(4\) 7$/);
});

test('m3 real numbers split along source sections and retain all IDs, figures, tables and exercise ranges',()=>{
  const document=read('m3_s1_u01_concepts.json'),data=read('m3_s1_u01_exercises.json');
  assert.equal(document.grade,3);assert.equal(document.semester,1);
  assert.deepEqual(document.sections.map(s=>s.title),['제곱근과 실수','근호를 포함한 식의 계산']);
  const parts=document.sections.map(s=>s.subsections.flatMap(sub=>sub.concepts));
  assert.deepEqual(parts.map(p=>p.length),[12,11]);
  const cards=parts.flat(),ids=cards.map(c=>c.concept_id);
  assert.deepEqual(ids,Array.from({length:23},(_,i)=>`m3.s1.u01.c${String(i+1).padStart(3,'0')}`));
  assert.deepEqual(new Set(Object.keys(data.by_concept_id)),new Set(ids.filter(id=>!['c007','c015'].includes(id.slice(-4)))));
  assert.deepEqual(parts.map(p=>p.flatMap(c=>(data.by_concept_id[c.concept_id]??[])).length),[17,12]);
  for(const [id,examples] of Object.entries(data.by_concept_id)){
    assert.ok(examples.length>=1&&examples.length<=2);
    for(const example of examples){
      assert.equal(example.source_id,Number(id.slice(-3))<=12?'1-1':'1-2');
      assert.equal(example.source_kind,'numbered_example');assert.match(example.source_label,/^원문 예제 /);
      assert.ok(example.question&&example.solution.length&&(example.answer_text||example.answer_latex));
      for(const image of [...(example.images??[]),...(example.solution_images??[])])assert.ok(existsSync(new URL(`./public${image.src}`,import.meta.url)),image.src);
      for(const table of example.tables??[])assert.ok(table.rows.every(row=>row.length===table.headers.length));
    }
  }
  assert.equal(data.by_concept_id['m3.s1.u01.c008'][0].choices.length,6);
  assert.equal(data.by_concept_id['m3.s1.u01.c016'][0].choices.length,3);
  let figures=0,tables=0,numberLines=0;
  const visit=value=>{
    if(Array.isArray(value))value.forEach(visit);
    else if(value&&typeof value==='object'){
      if(value.type==='table'){tables++;assert.ok(value.rows.every(row=>row.length===value.headers.length));}
      if(value.type==='number_line'){
        numberLines++;assert.ok(value.x_range[0]<value.x_range[1]);
        for(const point of value.points)assert.ok(Number.isFinite(point.position)&&point.coordinate_label);
      }
      if(value.type?.startsWith('geometry_')){
        figures++;
        for(const point of Object.values(value.points))assert.ok(point.every(Number.isFinite));
        for(const line of value.lines??[])assert.ok(line.through.every(key=>value.points[key]));
        for(const angle of value.angles??[])assert.ok([angle.vertex,...angle.arms].every(key=>value.points[key]));
        for(const arc of value.arcs??[])assert.ok(value.points[arc.center]&&value.points[arc.through]&&arc.sweep_offsets_degrees.every(Number.isFinite));
      }
      for(const [key,child] of Object.entries(value)){
        if(['latex','answer_latex'].includes(key))assert.doesNotThrow(()=>katex.renderToString(child,{throwOnError:true,trust:false}));
        else visit(child);
      }
    }
  };
  visit(document);assert.equal(figures,8);assert.equal(tables,6);assert.equal(numberLines,1);visit(data);
});

test('square root exercises include zero, respect absolute values and preserve rationalized values',()=>{
  const by=read('m3_s1_u01_exercises.json').by_concept_id;
  const answer=(c,i=0)=>by[`m3.s1.u01.c${String(c).padStart(3,'0')}`][i].answer_text;
  const integers=Array.from({length:14},(_,i)=>i+1).filter(x=>Number.isInteger(Math.sqrt(2*(14-x))));
  assert.deepEqual(answer(4,1).split(', ').map(Number),integers);
  const count=Array.from({length:20},(_,i)=>i+1).filter(x=>1.1<=Math.sqrt(x-3)&&Math.sqrt(x-3)<=2.5).length;
  assert.equal(Number.parseInt(answer(5,1)),count);
  for(const a of [0.5,1,2,4])for(const b of [-5,-10]){
    if(a>=Math.abs(b))continue;
    const original=Math.sqrt(a*a)-Math.sqrt(b*b)+Math.sqrt((a*b)**2)-Math.sqrt((a+b)**2);
    assert.ok(Math.abs(original-(2*a+2*b-a*b))<1e-10);
  }
  const original=Math.sqrt(1/3)*2/Math.sqrt(5)*Math.sqrt(3)/Math.sqrt(2)*3/(7*Math.sqrt(2));
  assert.equal(answer(17),'3√5/35');assert.ok(Math.abs(original-3*Math.sqrt(5)/35)<1e-12);
  const fractionSum=[2,4,8,16].reduce((sum,n)=>sum+Math.sqrt(3/n),0);
  assert.equal(answer(20,1),'3(√6+√3)/4');assert.ok(Math.abs(fractionSum-3*(Math.sqrt(6)+Math.sqrt(3))/4)<1e-12);
  assert.equal(answer(6),'5');assert.equal(Math.hypot(Math.sqrt(8),Math.sqrt(8),3),5);
  assert.equal(answer(23,1),'√11−3');assert.ok(Math.abs((3+Math.sqrt(11))%1-(Math.sqrt(11)-3))<1e-12);
});

test('m2 s2 probability preserves both source sections, IDs, tables and split exercise ranges',()=>{
  const document=read('m2_s2_u09_concepts.json'),data=read('m2_s2_u09_exercises.json');
  assert.equal(document.grade,2);assert.equal(document.semester,2);
  assert.deepEqual(document.sections.map(s=>s.title),['경우의 수','확률']);
  const parts=document.sections.map(s=>s.subsections.flatMap(sub=>sub.concepts));
  assert.deepEqual(parts.map(p=>p.length),[11,9]);
  const cards=parts.flat(),ids=cards.map(c=>c.concept_id);
  assert.deepEqual(ids,Array.from({length:20},(_,i)=>`m2.s2.u09.c${String(i+1).padStart(3,'0')}`));
  assert.deepEqual(new Set(Object.keys(data.by_concept_id)),new Set(ids.filter(id=>!['c012','c018'].includes(id.slice(-4)))));
  assert.deepEqual(parts.map(p=>p.flatMap(c=>(data.by_concept_id[c.concept_id]??[])).length),[17,8]);
  for(const [id,examples] of Object.entries(data.by_concept_id)){
    assert.ok(examples.length>=1&&examples.length<=2);
    for(const example of examples){
      assert.equal(example.source_id,Number(id.slice(-3))<=11?'3-1':'3-2');
      assert.equal(example.source_kind,'numbered_example');assert.match(example.source_label,/^원문 예제 /);
      assert.ok(example.question&&example.solution.length&&(example.answer_text||example.answer_latex));
      for(const image of [...(example.images??[]),...(example.solution_images??[])])assert.ok(existsSync(new URL(`./public${image.src}`,import.meta.url)),image.src);
    }
  }
  assert.equal(data.by_concept_id['m2.s2.u09.c014'][0].choices.length,3);
  assert.equal(data.by_concept_id['m2.s2.u09.c019'][0].choices.length,2);
  let figures=0,tables=0;
  const visit=value=>{
    if(Array.isArray(value))value.forEach(visit);
    else if(value&&typeof value==='object'){
      if(value.type==='table'){tables++;assert.ok(value.rows.every(row=>row.length===value.headers.length));}
      if(value.type?.startsWith('geometry_')){
        figures++;
        for(const point of Object.values(value.points))assert.ok(point.length===2&&point.every(Number.isFinite));
        for(const line of value.lines??[])assert.ok(line.through.every(key=>value.points[key]));
        for(const arc of value.arcs??[])assert.ok(value.points[arc.center]&&value.points[arc.through]);
      }
      for(const [key,child] of Object.entries(value)){
        if(['latex','answer_latex'].includes(key))assert.doesNotThrow(()=>katex.renderToString(child,{throwOnError:true,trust:false}));
        else visit(child);
      }
    }
  };
  visit(document);visit(data);assert.equal(figures,3);assert.equal(tables,2);
});

test('probability source exercise answers agree with enumeration of cards, points and draws',()=>{
  const by=read('m2_s2_u09_exercises.json').by_concept_id;
  const answer=(c,i=0)=>by[`m2.s2.u09.c${String(c).padStart(3,'0')}`][i].answer_text;
  const numberAnswer=(c,i=0)=>Number.parseInt(answer(c,i),10);
  const arrangements=(values,size)=>size===0?[[]]:values.flatMap((value,i)=>arrangements(values.filter((_,j)=>j!==i),size-1).map(rest=>[value,...rest]));
  const even=arrangements([0,1,2,3,4],4).filter(a=>a[0]!==0&&a[3]%2===0);
  assert.equal(numberAnswer(9),even.length);
  const inRange=arrangements([1,2,3,4,5],3).map(a=>100*a[0]+10*a[1]+a[2]).filter(n=>250<n&&n<450);
  assert.equal(numberAnswer(9,1),inRange.length);
  const points=[[0,0],[2,0],[2,2],[0,2],[1,0],[2,1],[1,2],[0,1]];
  let triangles=0;
  for(let i=0;i<8;i++)for(let j=i+1;j<8;j++)for(let k=j+1;k<8;k++){
    const [a,b,c]=[points[i],points[j],points[k]];
    if((b[0]-a[0])*(c[1]-a[1])!==(b[1]-a[1])*(c[0]-a[0]))triangles++;
  }
  assert.equal(numberAnswer(10),triangles);
  const fraction=text=>{const [a,b]=text.split('/').map(Number);return a/b;};
  const balls=['R','R','R','B','B','B'];let restored=0,unrestored=0;
  balls.forEach((a,i)=>balls.forEach((b,j)=>{if(a==='R'&&b==='R'){restored++;if(i!==j)unrestored++;}}));
  const whole=answer(19).split(' / ');
  assert.equal(fraction(whole[0].replace('(1) ','')),restored/36);
  assert.equal(fraction(whole[1].replace('(2) ','')),unrestored/30);
  assert.equal(fraction(answer(15)),Array.from({length:16},(_,n)=>n).filter(n=>n!==0).length/16);
});

for (const [code,order,exerciseCount,missing,figureCount] of [
  ['07',Array.from({length:19},(_,i)=>i+1),22,[4],36],
  ['08',[1,2,3,4,12,13,5,6,7,8,9,10,11],11,[2,4,12,13],17],
]) {
  test(`m2 s2 u${code}: preserves source ID order, figures and source-only exercise links`,()=>{
    const document=read(`m2_s2_u${code}_concepts.json`);
    const data=read(`m2_s2_u${code}_exercises.json`);
    assert.equal(document.grade,2);assert.equal(document.semester,2);
    const cards=document.sections.flatMap(section=>section.subsections.flatMap(sub=>sub.concepts));
    const prefix=`m2.s2.u${code}.c`;
    const ids=cards.map(card=>card.concept_id);
    assert.deepEqual(ids,order.map(n=>`${prefix}${String(n).padStart(3,'0')}`));
    assert.deepEqual(new Set(ids.filter(id=>!data.by_concept_id[id])),new Set(missing.map(n=>`${prefix}${String(n).padStart(3,'0')}`)));
    const examples=Object.values(data.by_concept_id).flat();
    assert.equal(examples.length,exerciseCount);
    for(const [id,linked] of Object.entries(data.by_concept_id)){
      assert.ok(ids.includes(id));assert.ok(linked.length>=1&&linked.length<=2);
      for(const example of linked){
        assert.equal(example.source_id,code==='07'?'2-1':'2-2');
        assert.equal(example.source_kind,'numbered_example');
        assert.ok(example.question&&example.solution.length&&(example.answer_text||example.answer_latex));
        for(const image of [...(example.images??[]),...(example.solution_images??[])])
          assert.ok(existsSync(new URL(`./public${image.src}`,import.meta.url)),image.src);
      }
    }
    let figures=0;
    const visit=value=>{
      if(Array.isArray(value))value.forEach(visit);
      else if(value&&typeof value==='object'){
        if(value.type?.startsWith('geometry_')){
          figures++;
          for(const point of Object.values(value.points))assert.ok(point.length===2&&point.every(Number.isFinite));
          for(const line of value.lines??[])assert.ok(line.through.length===2&&line.through.every(key=>value.points[key]));
          for(const angle of value.angles??[])assert.ok([angle.vertex,...angle.arms].every(key=>value.points[key]));
          for(const arc of value.arcs??[])assert.ok(value.points[arc.center]&&value.points[arc.through]&&arc.sweep_offsets_degrees.every(Number.isFinite));
          for(const plane of value.planes??[])assert.ok(plane.corners.every(key=>value.points[key]));
        }
        for(const [key,child] of Object.entries(value)){
          if(['latex','answer_latex'].includes(key))assert.doesNotThrow(()=>katex.renderToString(child,{throwOnError:true,trust:false}));
          else visit(child);
        }
      }
    };
    visit(document);assert.equal(figures,figureCount);visit(data);
    if(code==='08')assert.equal(document.sections[0].subsections[0].references[0].title,'곱셈공식으로 피타고라스의 방법 확인하기');
  });
}

test('m2 s2 u06 splits existing triangle and quadrilateral sections without losing IDs, figures or source links',()=>{
  const document=read('m2_s2_u06_concepts.json');
  const data=read('m2_s2_u06_exercises.json');
  assert.equal(document.grade,2);assert.equal(document.semester,2);
  assert.deepEqual(document.sections.map(section=>section.title),['삼각형의 성질','사각형의 성질']);
  const parts=document.sections.map(section=>section.subsections.flatMap(sub=>sub.concepts));
  assert.deepEqual(parts.map(cards=>cards.length),[13,12]);
  const cards=parts.flat();
  const ids=cards.map(card=>card.concept_id);
  assert.deepEqual(ids,Array.from({length:25},(_,i)=>`m2.s2.u06.c${String(i+1).padStart(3,'0')}`));
  assert.deepEqual(new Set(Object.keys(data.by_concept_id)),new Set(ids.filter(id=>id!=='m2.s2.u06.c014')));
  assert.equal(document.sections[0].subsections[1].references[0].title,'선분의 수직이등분선');
  assert.deepEqual(parts.map(cards=>cards.flatMap(card=>data.by_concept_id[card.concept_id]??[]).length),[18,13]);
  const figures=cards.flatMap(card=>card.visuals??[]);
  assert.equal(figures.length,27);
  for(const figure of figures){
    assert.equal(figure.type,'geometry_2d');
    for(const point of Object.values(figure.points)) assert.ok(point.length===2 && point.every(Number.isFinite));
    for(const line of figure.lines??[]) assert.ok(line.through.length===2&&line.through.every(key=>figure.points[key]));
    for(const angle of figure.angles??[]) assert.ok(typeof angle.mark==='string'&&[angle.vertex,...angle.arms].every(key=>figure.points[key]));
    for(const arc of figure.arcs??[]) assert.ok(figure.points[arc.center]&&figure.points[arc.through]&&arc.sweep_offsets_degrees.every(Number.isFinite));
  }
  for(const [id,examples] of Object.entries(data.by_concept_id)){
    assert.ok(examples.length>=1&&examples.length<=2);
    for(const example of examples){
      assert.equal(example.source_id,parts[0].some(card=>card.concept_id===id)?'1-1':'1-2');
      assert.ok(example.question&&example.solution.length&&(example.answer_text||example.answer_latex));
      assert.equal(example.source_kind,'numbered_example');
      for(const image of [...(example.images??[]),...(example.solution_images??[])]) assert.ok(existsSync(new URL(`./public${image.src}`,import.meta.url)));
    }
  }
  const visit=value=>{
    if(Array.isArray(value)) value.forEach(visit);
    else if(value&&typeof value==='object') for(const [key,child] of Object.entries(value)){
      if(['latex','answer_latex'].includes(key)) assert.doesNotThrow(()=>katex.renderToString(child,{throwOnError:true,trust:false}));
      else visit(child);
    }
  };
  visit(document);visit(data);
});

for(const [code,count,exerciseCount] of [["01",7,11],["02",12,21],["03",12,16],["04",20,24],["05",14,22]]){
  test(`m2 u${code}: source concepts, references and HWP examples remain complete and correctly linked`,()=>{
    const document=read(`m2_s1_u${code}_concepts.json`);
    const data=read(`m2_s1_u${code}_exercises.json`);
    assert.equal(document.grade,2);assert.equal(document.semester,1);
    const cards=document.sections.flatMap(section=>section.subsections.flatMap(sub=>sub.concepts));
    const ids=cards.map(card=>card.concept_id);
    assert.deepEqual(ids,Array.from({length:count},(_,i)=>`m2.s1.u${code}.c${String(i+1).padStart(3,"0")}`));
    assert.deepEqual(new Set(Object.keys(data.by_concept_id)),new Set(ids.filter(id=>id!=="m2.s1.u03.c006")));
    const examples=Object.values(data.by_concept_id).flat();
    assert.equal(examples.length,exerciseCount);
    for(const linked of Object.values(data.by_concept_id)){
      assert.ok(linked.length>=1 && linked.length<=2);
      for(const example of linked){
        assert.ok(data.sources.some(source=>source.id===example.source_id));
        assert.equal(example.source_kind,"numbered_example");
        assert.match(example.source_label,/^원문 예제 /);
        assert.ok(example.question && example.solution.length && (example.answer_text||example.answer_latex));
        if(example.choices) assert.equal(new Set(example.choices.map(choice=>choice.label)).size,example.choices.length);
        for(const image of [...(example.images??[]),...(example.solution_images??[])])
          assert.ok(existsSync(new URL(`./public${image.src}`,import.meta.url)));
      }
    }
    if(code==='02'){
      assert.equal(document.sections[0].subsections[0].references.length,2);
      assert.ok(examples.every(example=>!example.source_label.includes('식의 값과 대입')));
    }
    if(code==='03'){
      const rays=cards.find(card=>card.concept_id==='m2.s1.u03.c006').visuals;
      assert.equal(rays.length,4);
      assert.deepEqual(rays.map(visual=>[visual.solution_ray.direction,visual.solution_ray.include_endpoint]),
        [['positive',true],['positive',false],['negative',true],['negative',false]]);
      assert.ok(rays.every(visual=>visual.solution_ray.from===0 && visual.x_range[0]<0 && visual.x_range[1]>0));
      assert.equal(data.by_concept_id['m2.s1.u03.c006'],undefined);
    }
    if(code==='04') assert.equal(document.sections[0].subsections[1].references.length,1);
    if(code==='05'){
      assert.deepEqual(document.sections.map(section=>section.title),['일차함수와 그 그래프','일차함수와 일차방정식의 관계']);
      assert.equal(document.sections[0].subsections[1].references.length,1);
      assert.equal(cards.flatMap(card=>card.visuals??[]).length,12);
    }
    const visit=value=>{
      if(Array.isArray(value)) value.forEach(visit);
      else if(value&&typeof value==='object') for(const [key,child] of Object.entries(value)){
        if(['latex','answer_latex'].includes(key)) assert.doesNotThrow(()=>katex.renderToString(child,{throwOnError:true,trust:false}));
        else visit(child);
      }
    };
    visit(document);visit(data);
  });
}

test('linear function graphs preserve intercepts, vertical lines and common solutions',()=>{
  const document=read('m2_s1_u05_concepts.json');
  const cards=document.sections.flatMap(section=>section.subsections.flatMap(sub=>sub.concepts));
  for(const visual of cards.flatMap(card=>card.visuals??[])){
    for(const series of visual.series){
      const branches=sampleRelation(series,visual.x_range,visual.y_range);
      assert.ok(branches.length>0);
      for(const point of branches.flat()){
        assert.ok(Number.isFinite(point.x)&&Number.isFinite(point.y));
        if(series.relation==='vertical_line') assert.equal(point.x,series.x);
        else assert.ok(Math.abs(point.y-(series.a*point.x+series.b))<1e-10);
      }
    }
  }
  const intercept=sampleRelation({relation:'linear',a:2,b:-1,label:''},[-4,4],[-5,5]).flat();
  assert.ok(intercept.some(point=>point.x===0&&point.y===-1));
  assert.deepEqual(sampleRelation({relation:'vertical_line',x:1,label:''},[-4,4],[-5,5]),[[{x:1,y:-5},{x:1,y:5}]]);
  assert.deepEqual(sampleRelation({relation:'vertical_line',x:9,label:''},[-4,4],[-5,5]),[]);
  const intersection=cards.find(card=>card.concept_id==='m2.s1.u05.c013').visuals[0];
  const point=intersection.points[0];
  assert.ok(intersection.series.every(series=>series.a*point.x+series.b===point.y));
});

test("u04 splits at the existing proportion section without adding, dropping, or renumbering concepts", () => {
  const document = read("m1_s1_u04_concepts.json");
  assert.deepEqual(document.sections.map((section) => section.title), ["좌표와 그래프", "정비례와 반비례"]);
  const partitions = document.sections.map((section) => section.subsections.flatMap((subsection) => subsection.concepts));
  assert.deepEqual(partitions.map((partition) => partition.length), [5, 8]);
  const ids = partitions.flat().map((concept) => concept.concept_id);
  assert.deepEqual(ids, Array.from({ length: 13 }, (_, i) => `m1.s1.u04.c${String(i + 1).padStart(3, "0")}`));
  assert.equal(document.sections[0].subsections[0].references[0].title, "대칭점의 좌표");

  const data = read("m1_s1_u04_exercises.json");
  const sources = new Set(data.sources.map((source) => source.id));
  const images = new Set();
  for (const [conceptId, examples] of Object.entries(data.by_concept_id)) {
    assert.ok(ids.includes(conceptId), `Unknown concept ${conceptId}`);
    assert.ok(examples.length >= 1 && examples.length <= 2);
    for (const example of examples) {
      assert.ok(sources.has(example.source_id));
      assert.equal(example.source_id, partitions[0].some((card) => card.concept_id === conceptId) ? "3-1" : "3-2");
      assert.equal(example.source_kind, "numbered_example");
      assert.match(example.source_label, /^원문 예제 /);
      assert.ok(example.question && example.solution.length && (example.answer_latex || example.answer_text));
      for (const picture of [...(example.images ?? []), ...(example.solution_images ?? [])]) {
        assert.ok(picture.alt);
        assert.ok(existsSync(new URL(`./public${picture.src}`, import.meta.url)), `Missing source picture: ${picture.src}`);
        images.add(picture.src);
      }
      for (const table of example.tables ?? []) {
        assert.ok(table.caption && table.headers.length);
        assert.ok(table.rows.every((row) => row.length === table.headers.length));
      }
    }
  }
  assert.equal(Object.values(data.by_concept_id).flat().length, 13);
  assert.deepEqual(ids.filter((id) => !data.by_concept_id[id]), ["m1.s1.u04.c004","m1.s1.u04.c006","m1.s1.u04.c010"]);
  assert.equal(images.size, 8);
  const visuals = partitions.flat().flatMap((card) => card.visuals ?? []);
  assert.equal(visuals.length, 9);
  assert.ok(visuals.every((visual) => ["number_line", "coordinate_plane"].includes(visual.type)));
  assert.ok(visuals.flatMap((visual) => visual.series ?? []).every((series) =>
    ["direct_proportion", "inverse_proportion"].includes(series.relation) && series.a !== 0));
});

test("inverse graphs keep their branches separated and preserve their equations", () => {
  for (const a of [1, -1, 2, 3]) {
    const branches = sampleRelation({ relation: "inverse_proportion", a, label: "" }, [-5, 5], [-5, 5]);
    assert.equal(branches.length, 2);
    for (const branch of branches) {
      assert.ok(branch.every((point) => Math.sign(point.x) === Math.sign(branch[0].x)));
      assert.ok(branch.every((point) => Number.isFinite(point.y) && Math.abs(point.x * point.y - a) < 1e-10));
      assert.ok(branch.every((point) => point.y >= -5 && point.y <= 5));
    }
  }
  const direct = sampleRelation({ relation: "direct_proportion", a: -2, label: "" }, [-4, 4], [-8, 8]);
  assert.equal(direct.length, 1);
  assert.ok(direct[0].every((point) => point.y === -2 * point.x));
});

test("u05 preserves all 46 IDs and validates geometry references and linked examples", () => {
  const document = read("m1_s2_u05_concepts.json");
  const data = read("m1_s2_u05_exercises.json");
  const parts = document.sections.map(section => section.subsections.flatMap(sub => sub.concepts));
  assert.deepEqual(parts.map(cards => cards.length), [25, 21]);
  const cards = parts.flat();
  const ids = new Set(cards.map(card => card.concept_id));
  assert.equal(ids.size, 46);
  assert.equal(cards[8].concept_id, "m1.s2.u05.c034");
  const visit = value => {
    if (Array.isArray(value)) value.forEach(visit);
    else if (value && typeof value === "object") {
      if (value.type?.startsWith("geometry_")) {
        for (const point of Object.values(value.points)) assert.ok(point.every(Number.isFinite));
        for (const line of value.lines ?? []) {
          assert.ok(["line", "ray", "segment"].includes(line.kind));
          assert.ok(line.through.every(key => value.points[key]));
        }
        for (const angle of value.angles ?? []) assert.ok([angle.vertex, ...angle.arms].every(key => value.points[key]));
        for (const arc of value.arcs ?? []) assert.ok(value.points[arc.center] && value.points[arc.through]);
        for (const plane of value.planes ?? []) assert.ok(plane.corners.every(key => value.points[key]));
      }
      for (const [key,child] of Object.entries(value)) {
        if (["latex", "answer_latex"].includes(key)) assert.doesNotThrow(() => katex.renderToString(child, {throwOnError:true,trust:false}));
        else visit(child);
      }
    }
  };
  visit(document); visit(data);
  const exerciseIds = new Set();
  for (const [id, examples] of Object.entries(data.by_concept_id)) {
    assert.ok(ids.has(id)); assert.ok(examples.length > 0 && examples.length <= 2);
    for (const example of examples) {
      assert.ok(!exerciseIds.has(example.id)); exerciseIds.add(example.id);
      assert.ok(example.question && example.solution.length && (example.answer_text||example.answer_latex));
      for (const image of example.images ?? []) assert.ok(existsSync(new URL(`./public${image.src}`,import.meta.url)));
    }
  }
  assert.equal(exerciseIds.size,26);
});

test("u06 preserves source sections and all 16 IDs with at most two source exercises per concept", () => {
  const document = read("m1_s2_u06_concepts.json");
  const data = read("m1_s2_u06_exercises.json");
  const parts = document.sections.map(section => section.subsections.flatMap(sub => sub.concepts));
  assert.deepEqual(document.sections.map(section => section.title),["다각형","원과 부채꼴"]);
  assert.deepEqual(parts.map(cards=>cards.length),[9,7]);
  const ids=parts.flat().map(card=>card.concept_id);
  assert.deepEqual(ids,Array.from({length:16},(_,i)=>`m1.s2.u06.c${String(i+1).padStart(3,"0")}`));
  assert.deepEqual(new Set(Object.keys(data.by_concept_id)),new Set(ids.filter(id=>!['c007','c010'].includes(id.slice(-4)))));
  const all=[];
  for(const [id,examples] of Object.entries(data.by_concept_id)){
    assert.ok(examples.length>=1 && examples.length<=2);
    for(const example of examples){
      assert.equal(example.source_id,parts[0].some(card=>card.concept_id===id)?"2-1":"2-2");
      assert.ok(example.question&&example.solution.length&&(example.answer_text||example.answer_latex));
      for(const image of example.images??[]) assert.ok(existsSync(new URL(`./public${image.src}`,import.meta.url)));
      all.push(example.id);
    }
  }
  assert.equal(all.length,17);assert.equal(new Set(all).size,17);
  const visit=value=>{
    if(Array.isArray(value)) value.forEach(visit);
    else if(value&&typeof value==='object'){
      if(value.type?.startsWith('geometry_')){
        for(const point of Object.values(value.points)) assert.ok(point.every(Number.isFinite));
        for(const line of value.lines??[]) assert.ok(line.through.every(key=>value.points[key]));
        for(const arc of value.arcs??[]) assert.ok(value.points[arc.center]&&value.points[arc.through]);
      }
      for(const [key,child] of Object.entries(value)){
        if(['latex','answer_latex'].includes(key)) assert.doesNotThrow(()=>katex.renderToString(child,{throwOnError:true,trust:false}));
        else visit(child);
      }
    }
  };
  visit(document);visit(data);
});

test("u07 retains source order including c021, geometry, tables and source exercise links", () => {
  const document=read('m1_s2_u07_concepts.json');
  const data=read('m1_s2_u07_exercises.json');
  const partitions=document.sections.map(section=>section.subsections.flatMap(sub=>sub.concepts));
  assert.deepEqual(partitions.map(cards=>cards.length),[9,12]);
  const cards=partitions.flat(),ids=cards.map(card=>card.concept_id);
  assert.equal(new Set(ids).size,21);
  assert.equal(ids[4],'m1.s2.u07.c021');
  const exerciseIds=[];
  for(const [id,examples] of Object.entries(data.by_concept_id)){
    assert.ok(ids.includes(id));assert.ok(examples.length>=1&&examples.length<=2);
    for(const example of examples){
      assert.equal(example.source_id,partitions[0].some(card=>card.concept_id===id)?'3-1':'3-2');
      assert.ok(example.question&&example.solution.length&&(example.answer_text||example.answer_latex));
      for(const image of example.images??[]) assert.ok(existsSync(new URL(`./public${image.src}`,import.meta.url)));
      exerciseIds.push(example.id);
    }
  }
  assert.equal(exerciseIds.length,20);assert.equal(new Set(exerciseIds).size,20);
  assert.deepEqual(ids.filter(id=>!data.by_concept_id[id]),['m1.s2.u07.c014','m1.s2.u07.c015','m1.s2.u07.c019']);
  let tables=0;
  const visit=value=>{
    if(Array.isArray(value))value.forEach(visit);
    else if(value&&typeof value==='object'){
      if(value.type==='table'){tables++;assert.ok(value.rows.every(row=>row.length===value.headers.length));}
      if(value.type?.startsWith('geometry_')){
        for(const point of Object.values(value.points))assert.ok(point.every(Number.isFinite));
        for(const line of value.lines??[])assert.ok(line.through.every(key=>value.points[key]));
        for(const arc of value.arcs??[])assert.ok(value.points[arc.center]&&value.points[arc.through]);
        for(const plane of value.planes??[])assert.ok(plane.corners.every(key=>value.points[key]));
      }
      for(const [key,child] of Object.entries(value)){
        if(['latex','answer_latex'].includes(key))assert.doesNotThrow(()=>katex.renderToString(child.replace(/\u000crac/g,'\\frac'),{throwOnError:true,trust:false}));
        else visit(child);
      }
    }
  };
  visit(document);visit(data);assert.equal(tables,2);
});

test('whole HWP exercises retain ordered subquestions and the last relevant concept',()=>{
  const merged=(file,id)=>read(file+'_exercises.json').by_concept_id[id][0];
  const equations=merged('m1_s1_u03','m1.s1.u03.c015');
  assert.equal(equations.choices.length,4);
  assert.deepEqual(equations.choices.map(x=>x.latex),['4x+1=9','2x-5x=-3x','x-3=-(3-x)','6x-2x=3x']);
  assert.match(equations.answer_latex,/x=2/);assert.match(equations.answer_latex,/x=0/);
  assert.deepEqual(merged('m1_s1_u03','m1.s1.u03.c016').choices.map(x=>x.label),['(1)','(2)','(3)']);
  const proportional=read('m1_s1_u04_exercises.json').by_concept_id['m1.s1.u04.c011'];
  assert.equal(proportional[0].choices.length,3);
  assert.deepEqual(proportional[1].choices.map(x=>x.label),Array.from({length:8},(_,i)=>`(${i+1})`));
  const square=merged('m1_s1_u01','m1.s1.u01.c010');
  assert.equal(square.choices.length,4);assert.match(square.answer_text,/1125/);
  const triangle=merged('m2_s2_u06','m2.s2.u06.c004');
  assert.equal(triangle.images.length,6);
  assert.equal(triangle.answer_text,'(1) RHS / (2) SAS / (3) RHA / (4) SSS / (5) ASA');
  assert.equal(merged('m3_s1_u01','m3.s1.u01.c016').choices[1].latex,'\\frac6{\\sqrt7}\\div\\sqrt{\\frac3{49}}');
  assert.ok(Math.abs((6/Math.sqrt(7))/Math.sqrt(3/49)-2*Math.sqrt(21))<1e-12);
});

test('whole source exercise keys cannot appear twice and every formula and image is usable',()=>{
  const filenames=readdirSync(new URL('./src/data/',import.meta.url)).filter(f=>f.endsWith('_exercises.json'));
  let whole=0,count=0;
  for(const filename of filenames){
    const data=read(filename),keys=new Set(),members=new Set();
    for(const examples of Object.values(data.by_concept_id))for(const e of examples){
      count++;
      assert.ok(e.question&&e.solution.length&&(e.answer_text||e.answer_latex),e.id);
      if(e.source_exercise_key){
        whole++;assert.ok(!keys.has(e.source_exercise_key));keys.add(e.source_exercise_key);
        for(const id of e.merged_from){assert.ok(!members.has(id),id);members.add(id);}
      }
      for(const im of [...(e.images??[]),...(e.solution_images??[])])assert.ok(existsSync(new URL('./public'+im.src,import.meta.url)),im.src);
      const visit=value=>{
        if(Array.isArray(value))value.forEach(visit);
        else if(value&&typeof value==='object')for(const [key,child] of Object.entries(value)){
          if(['latex','answer_latex'].includes(key))assert.doesNotThrow(()=>katex.renderToString(child,{throwOnError:true,trust:false}),e.id);
          else visit(child);
        }
      };visit(e);
    }
  }
  assert.equal(whole,27);assert.equal(count,493);
});

test('the five regular solids have correct polygonal faces and edges for hidden-edge projection',()=>{
  const doc=read('m1_s2_u07_concepts.json');
  const card=doc.sections.flatMap(s=>s.subsections.flatMap(sub=>sub.concepts)).find(c=>c.concept_id==='m1.s2.u07.c004');
  for(const [caption,vertices,faceCount,faceSides,edgeCount] of [['정사면체',4,4,3,6],['정육면체',8,6,4,12],['정팔면체',6,8,3,12],['정십이면체',20,12,5,30],['정이십면체',12,20,3,30]]){
    const visual=card.visuals.find(v=>v.caption===caption),points=Object.values(visual.points),faces=convexFaces(points),edges=new Set();
    assert.equal(points.length,vertices);assert.equal(faces.length,faceCount,caption);
    for(const face of faces){
      assert.equal(face.indices.length,faceSides,caption);
      face.indices.forEach((a,i)=>edges.add([a,face.indices[(i+1)%faceSides]].sort((a,b)=>a-b).join(',')));
    }
    assert.equal(edges.size,edgeCount,caption);assert.equal(vertices-edges.size+faces.length,2);
  }
});

test('radicals in prose and SVG labels enclose the whole radicand',()=>{
  for(const [text,expected] of [['−2√3+√19.5',['\\sqrt{3}','\\sqrt{19.5}']],['√(3/49)',['\\sqrt{\\frac{3}{49}}']],['√π와 √b',['\\sqrt{\\pi}','\\sqrt{b}']]]){
    const parts=radicalParts(text);assert.equal(parts.map(p=>p.text).join(''),text);
    assert.deepEqual(parts.filter(p=>p.latex).map(p=>p.latex),expected);
    for(const part of parts.filter(p=>p.latex))assert.doesNotThrow(()=>katex.renderToString(part.latex,{throwOnError:true}));
  }
});
