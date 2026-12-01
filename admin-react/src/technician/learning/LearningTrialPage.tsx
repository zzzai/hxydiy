import { useEffect, useMemo, useState } from 'react';
import { useParams, useSearchParams } from 'react-router-dom';
import { client, getStaff } from '../../api';
import { requestErrorMessage } from '../../requestError';
import { getSessionEpoch } from '../../wecomSession';
import DailyLearningPage from './DailyLearningPage';
import type { LearningActor, LearningAssignment, LearningCommand, LearningCourse, LearningGateway } from './learningModel';

type Trial = {
  participant: { staffId: number; storeId: number; name: string };
  course: LearningCourse;
  item: LearningAssignment;
};

function checkedTrial(data: Trial, id: string, epoch: number): Trial {
  const staff = getStaff();
  if (getSessionEpoch() !== epoch || !staff || !staff.technician_id || staff.role !== 'manager' ||
    data.participant.staffId !== staff.id || data.participant.storeId !== staff.store_id ||
    data.item.id !== id || data.item.staffId !== staff.id || data.item.storeId !== staff.store_id) {
    throw new Error('登录身份已变化，请重新打开企微里的试学消息');
  }
  return data;
}

export default function LearningTrialPage() {
  const { trialId = '' } = useParams();
  const [params, setParams] = useSearchParams();
  const [data, setData] = useState<Trial | null>(null);
  const [error, setError] = useState('');
  const [reload, setReload] = useState(0);
  const epoch = getSessionEpoch();
  const path = '/staff-learning/tryouts/' + encodeURIComponent(trialId);

  useEffect(() => {
    let active = true;
    setData(null);
    setError('');
    client.get<Trial>(path).then(({ data: value }) => {
      if (active) setData(checkedTrial(value, trialId, epoch));
    }).catch(failure => { if (active) setError(requestErrorMessage(failure)); });
    return () => { active = false; };
  }, [path, trialId, epoch, reload]);

  const gateway = useMemo<LearningGateway | null>(() => {
    if (!data) return null;
    const person = data.participant;
    const reader: LearningActor = { id: person.staffId, storeId: person.storeId, name: person.name, role: 'technician' };
    const currentActor = () => {
      const staff = getStaff();
      return getSessionEpoch() === epoch && staff?.id === reader.id && staff.store_id === reader.storeId &&
        staff.role === 'manager' && staff.technician_id ? reader : null;
    };
    const verify = (snapshot: Trial) => [checkedTrial(snapshot, trialId, epoch).item];
    return {
      currentActor,
      list: async () => verify((await client.get<Trial>(path)).data),
      execute: async (_actor, command: LearningCommand) => {
        if (!currentActor() || command.assignmentId !== trialId) throw new Error('请重新打开本人试学');
        const body = { kind: command.kind, request_id: command.requestId, expected_revision: command.expectedRevision,
          ...(command.sectionId ? { section_id: command.sectionId } : {}),
          ...(command.answers ? { answers: command.answers } : {}) };
        try {
          const response = await client.post<Trial>(path + '/actions', body);
          const items = verify(response.data);
          setData(response.data);
          return items;
        } catch (failure) {
          const code = (failure as { response?: { data?: { detail?: { code?: string } } } }).response?.data?.detail?.code;
          throw Object.assign(new Error(requestErrorMessage(failure)), { code });
        }
      },
    };
  }, [data?.participant.staffId, data?.participant.storeId, data?.participant.name, path, trialId, epoch]);

  if (error) return <section className="dl-page"><p role="alert">{error}</p>
    <button className="dl-secondary" onClick={() => setReload(n => n + 1)}>重新打开</button></section>;
  const reader = gateway?.currentActor();
  if (!data || !gateway || !reader) return <p className="dl-page" role="status">正在打开本人试学…</p>;
  if (params.get('lesson') === trialId) {
    return <DailyLearningPage key={trialId} actor={reader} courses={[data.course]} gateway={gateway}/>;
  }
  const { course, item } = data;
  return <section className="dl-page"><article className="dl-feature">
    <div className="dl-eyebrow">技师试学 · 个人练习</div>
    <h1>{course.title}</h1><p>{course.intro}</p>
    <p className="dl-meta">{course.sections.length} 张识图卡 · {course.questions.length} 道单选 · {course.minutes}</p>
    <button className="dl-primary" onClick={() => setParams({ lesson: trialId })}>
      {item.attempts.length ? '查看试学结果' : item.sectionsRead.length ? '继续试学' : '开始试学'}
    </button>
    <p className="dl-footnote">试学结果单独保存，不计入门店考核。</p>
  </article></section>;
}
