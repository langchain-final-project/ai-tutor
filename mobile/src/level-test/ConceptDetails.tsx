import { useState } from 'react';
import { Image, Modal, Pressable, ScrollView, Text, View } from 'react-native';
import { Button, ui } from '../learning/components';
import { loadContent } from '../practice/content';
import type { Semester } from '../practice/model';
import { readablePlainText } from '../question/math-html';
import { MathText } from '../question/MathText';
import type { LevelConcept } from './api';

type ConceptExample = { description: string; latex?: string };
type Definition = LevelConcept & { examples?: ConceptExample[] };
type ExerciseImage = { src: string; alt?: string; caption?: string };
type Exercise = {
  id: string;
  question: string;
  latex?: string;
  choices?: { label: string; text?: string; latex?: string }[];
  tables?: { caption?: string; headers: string[]; rows: (string | number)[][] }[];
  images?: ExerciseImage[];
  solution_images?: ExerciseImage[];
  solution?: { text?: string; latex?: string }[];
  answer_text?: string;
  answer_latex?: string;
};
type ConceptUnit = { sections: { subsections: { concepts: Definition[] }[] }[] };

function existingExamples(conceptId: string) {
  const match = /^(m[1-3])\.(s[12])\.(u\d+)\.c\d+$/.exec(conceptId);
  if (!match) return { explanations: [], exercises: [], assets: {} as Record<string, string> };
  const [, grade, term, unit] = match;
  const content = loadContent(`${grade}-${term}` as Semester);
  const unitKey = `${grade}_${term}_${unit}`;
  const document = content.data[`${unitKey}_concepts.json`] as ConceptUnit | undefined;
  const definition = document?.sections.flatMap(section => section.subsections.flatMap(subsection => subsection.concepts))
    .find(concept => concept.concept_id === conceptId);
  const examples = content.data[`${unitKey}_exercises.json`] as { by_concept_id: Record<string, Exercise[]> } | undefined;
  return { explanations: definition?.examples ?? [], exercises: examples?.by_concept_id[conceptId] ?? [], assets: content.assets };
}

const formula = (latex?: string) => latex ? `\n\\(${latex}\\)` : '';

function ExampleImages({ images, assets }: { images?: ExerciseImage[]; assets: Record<string, string> }) {
  const [selected, setSelected] = useState<ExerciseImage | null>(null);
  return <>{images?.map((image, index) => assets[image.src] && <View key={`${image.src}:${index}`}>
    <Pressable accessibilityRole="button" accessibilityLabel="그림 크게 보기" onPress={() => setSelected(image)}>
    <Image accessibilityLabel={readablePlainText(image.alt ?? '예제 문제 그림')} source={{ uri: assets[image.src] }}
      resizeMode="contain" style={{ width: '100%', height: 150 }} />
    <Text style={ui.caption}>그림 크게 보기</Text>
    </Pressable>
    {!!image.caption && <Text style={ui.caption}>{readablePlainText(image.caption)}</Text>}
  </View>)}{selected && <Modal visible transparent animationType="fade" onRequestClose={() => setSelected(null)}>
    <View style={ui.overlay}><View accessibilityViewIsModal style={[ui.dialog,{width:'96%',maxWidth:1100,height:'86%'}]}>
      <Image source={{uri:assets[selected.src]}} accessibilityLabel={readablePlainText(selected.alt ?? '예제 문제 그림')} style={{flex:1,width:'100%'}} resizeMode="contain"/>
      <Button text="그림 닫기" onPress={() => setSelected(null)} />
    </View></View>
  </Modal>}</>;
}

export function ConceptDetails({ concept, close }: { concept: LevelConcept | null; close(): void }) {
  if (!concept) return null;
  const { explanations, exercises, assets } = existingExamples(concept.concept_id);
  const conceptText = [concept.definition, ...concept.rules].filter(Boolean).join('\n\n');
  const exercise = exercises[0];
  return <Modal visible animationType="slide" transparent onRequestClose={close}>
    <View style={ui.overlay}>
      <View accessibilityViewIsModal style={ui.dialog}>
        <Text accessibilityRole="header" style={ui.h2}>{readablePlainText(concept.title)}</Text>
        <ScrollView contentContainerStyle={{ gap: 12 }}>
          <MathText text={conceptText} />
          {!!explanations.length && <>
            <Text accessibilityRole="header" style={ui.h3}>개념 예시</Text>
            <MathText text={explanations.slice(0, 4).map(example => example.description + formula(example.latex)).join('\n\n')} />
          </>}
          {exercise && <View style={ui.card}>
            <Text accessibilityRole="header" style={ui.h3}>예제 문제</Text>
            <MathText text={exercise.question + formula(exercise.latex)} />
            <ExampleImages images={exercise.images} assets={assets} />
            {exercise.tables?.map((table, index) => <MathText key={index} text={[table.caption, table.headers.join(' · '),
              ...table.rows.map(row => row.join(' · '))].filter(Boolean).join('\n')} />)}
            {!!exercise.choices?.length && <MathText text={exercise.choices.map(choice =>
              `${choice.label} ${choice.text ?? ''}${formula(choice.latex)}`).join('\n')} />}
            {!!exercise.solution?.length && <MathText text={exercise.solution.map(step => (step.text ?? '') + formula(step.latex)).join('\n\n')} />}
            <ExampleImages images={exercise.solution_images} assets={assets} />
            {(exercise.answer_text || exercise.answer_latex) && <MathText text={'정답: ' + (exercise.answer_text || formula(exercise.answer_latex))} />}
          </View>}
        </ScrollView>
        <Button text="테스트 결과로 돌아가기" onPress={close} />
      </View>
    </View>
  </Modal>;
}
