import { useState, type FormEvent } from 'react';
import type { CycleInput, Drill, RetestQuestion } from './learningCycleModel';

const pictures = new Set(['foot-view-01-v1', 'foot-view-02-v1', 'foot-view-03-v1', 'foot-view-04-v1']);

export function CycleQuiz({ kind, questions, busy, submit }: {
  kind: 'practice' | 'retest'; questions: Array<Drill | RetestQuestion>; busy: boolean;
  submit: (body: CycleInput) => Promise<void>;
}) {
  const [index, setIndex] = useState(0);
  const [answers, setAnswers] = useState<Record<string, number>>({});
  const [notice, setNotice] = useState('');
  const question = questions[index];
  if (!question || !question.choices.length) return <p role="alert">这组练习暂未读取完整，请重新读取进度。</p>;
  const picture = 'asset' in question;
  async function choose(event: FormEvent) {
    event.preventDefault();
    if (busy) return;
    if (answers[question.id] === undefined) { setNotice('请先选择一个答案。'); return; }
    setNotice('');
    if (index < questions.length - 1) { setIndex(index + 1); return; }
    const missing = questions.findIndex(item => answers[item.id] === undefined);
    if (missing >= 0) { setIndex(missing); setNotice('请补全这道题。'); return; }
    await submit({ kind, answers });
    setIndex(0);
  }
  return <form onSubmit={choose} data-learning-study>
    <div className="dl-step"><span>{kind === 'retest' ? '变式图题' : '针对性练习'} {index + 1}/{questions.length}</span>
      <progress max={questions.length} value={index + 1}/></div>
    {'instruction' in question && <div className="dl-scene"><strong>{question.title}</strong><p>{question.instruction}</p></div>}
    <fieldset className="dl-question" disabled={busy}><legend>{question.prompt}</legend>
      {picture && (pictures.has(question.asset)
        ? <img className="learning-figure" src={import.meta.env.BASE_URL + 'technician/learning-figures/' + question.asset + '.svg'}
            alt={question.alt} width={360} height={252} decoding="async"/>
        : <p role="alert">这张图暂时无法显示，请重新读取进度。</p>)}
      {question.choices.map((choice, option) => <label key={option} className={answers[question.id] === option ? 'is-selected' : ''}>
        <input type="radio" name={question.id} checked={answers[question.id] === option}
          onChange={() => { setAnswers(previous => ({ ...previous, [question.id]: option })); setNotice(''); }}/><span>{choice}</span>
      </label>)}
    </fieldset>
    {notice && <p role="alert">{notice}</p>}
    <div className="dl-actions">{index > 0 && <button type="button" className="dl-secondary" disabled={busy}
      onClick={() => { setIndex(index - 1); setNotice(''); }}>上一题</button>}
      <button className="dl-primary" disabled={busy || picture && !pictures.has(question.asset)}>
        {busy ? '正在保存…' : index < questions.length - 1 ? '下一题' : kind === 'retest' ? '提交变式复测' : '提交针对性练习'}
      </button></div>
  </form>;
}

export function OnsiteObservation({ busy, submit }: {
  busy: boolean; submit: (body: CycleInput) => Promise<void>;
}) {
  const [result, setResult] = useState('');
  const [note, setNote] = useState('');
  const [showValidation, setShowValidation] = useState(false);
  const valid = result !== '' && note.trim().length >= 4;
  return <form className="dl-coach dl-observation" onSubmit={event => {
    event.preventDefault();
    if (busy) return;
    if (!valid) { setShowValidation(true); return; }
    setShowValidation(false);
    void submit({ kind: 'onsite', passed: result === 'passed', note: note.trim() });
  }}>
    <fieldset disabled={busy}><legend>本次现场观察结果</legend>
      {[['passed', '已能独立完成'], ['practice', '还需再练']].map(([value, label]) =>
        <label key={value}><input type="radio" name="onsite-result" checked={result === value} onChange={() => setResult(value)}/>{label}</label>)}
    </fieldset>
    <label htmlFor="dl-observation-note">现场看到的动作</label>
    <textarea id="dl-observation-note" maxLength={300} value={note} disabled={busy} onChange={event => setNote(event.target.value)}
      placeholder="写下技师怎样识图、指出位置，以及哪些地方还需要练习。"/>
    {showValidation && !valid && <p role="alert">请选择本次复评结果，并用至少四个字写下现场看到的动作。</p>}
    <button className="dl-primary" disabled={busy}>{busy ? '正在保存…' : '保存现场复评'}</button>
  </form>;
}
