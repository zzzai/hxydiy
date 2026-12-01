import type { LearningIllustration, LearningQuestion } from './learningModel';
import sole from './figures/sole-landmarks-v1.svg?no-inline';
import ankle from './figures/ankle-medial-v1.svg?no-inline';
import toes from './figures/toe-regions-v1.svg?no-inline';

const assets: Record<string, string> = {
  'sole-landmarks-v1': sole,
  'ankle-medial-v1': ankle,
  'toe-regions-v1': toes,
};

export default function LearningFigure({ figure }: { figure?: LearningIllustration }) {
  if (!figure || !Object.prototype.hasOwnProperty.call(assets, figure.asset)) return null;
  return <img className="learning-figure" src={assets[figure.asset]} alt={figure.alt}
    width={360} height={252} decoding="async" />;
}

export function CorrectFigureAnswers({ questions, answers }: {
  questions: LearningQuestion[];
  answers: Record<string, number>;
}) {
  const correct = questions.filter(q =>
    q.figure && q.answer !== undefined && q.explanation && answers[q.id] === q.answer);
  if (!correct.length) return null;
  return <details className="dl-history">
    <summary>查看答对题目的图解（{correct.length}）</summary>
    {correct.map(q => <section key={q.id}>
      <h3>{q.prompt}</h3>
      <LearningFigure figure={q.figure}/>
      <p>{q.explanation}</p>
    </section>)}
  </details>;
}
