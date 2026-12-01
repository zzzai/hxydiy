import { useEffect, useRef, useState } from 'react';
import { client, getStaff } from '../../api';
import { requestErrorMessage } from '../../requestError';
import type { LearningActor } from './learningModel';

type Policy = {
  storeId: number;
  revision: number;
  enabled: boolean;
  roster: {id: number; name: string}[];
  selected: number[];
  unavailableCount: number;
  managerAvailable: boolean;
};
const endpoint = '/staff-learning/daily-automation';

export default function DailyAutomationControl({actor}: {actor: LearningActor}) {
  const [open, setOpen] = useState(false);
  return <section className="dl-arrange">
    <button type="button" className="dl-secondary" aria-expanded={open} onClick={() => setOpen(!open)}>每日自动排课</button>
    {open && <RosterForm key={actor.storeId + '/' + actor.id} actor={actor}/>}
  </section>;
}

function RosterForm({actor}: {actor: LearningActor}) {
  const [policy, setPolicy] = useState<Policy>();
  const [selected, setSelected] = useState<number[]>([]);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [reload, setReload] = useState(0);
  const [busy, setBusy] = useState(false);
  const saving = useRef(false);
  const mounted = useRef(false);

  function sameManager() {
    const staff = getStaff();
    return staff?.id === actor.id && staff.store_id === actor.storeId && staff.role === 'manager';
  }
  function accept(data: Policy) {
    if (!sameManager() || data.storeId !== actor.storeId) throw new Error('门店身份已变化，请重新进入学习');
    setPolicy(data);
    setSelected(data.selected);
  }

  useEffect(() => {
    let active = true;
    mounted.current = true;
    setPolicy(undefined);
    setError('');
    if (sameManager()) {
      client.get<Policy>(endpoint).then(({data}) => { if (active) accept(data); })
        .catch(failure => { if (active) setError(requestErrorMessage(failure)); });
    }
    return () => { active = false; mounted.current = false; };
  }, [actor.id, actor.storeId, reload]);

  async function save(enabled: boolean) {
    if (!policy || !sameManager() || saving.current) return;
    saving.current = true;
    setBusy(true);
    setError('');
    setNotice('');
    try {
      const {data} = await client.put<Policy>(endpoint, {
        enabled, staff_ids: enabled ? selected : [], expected_revision: policy.revision,
      });
      if (mounted.current && sameManager()) {
        accept(data);
        setNotice(enabled ? '名单已保存，系统将在五分钟内检查今日学习。' : '已暂停每日自动排课。');
      }
    } catch (failure) {
      if (mounted.current && sameManager()) {
        const detail = (failure as {response?: {data?: {detail?: {message?: string}}}})?.response?.data?.detail;
        setError(detail?.message ?? requestErrorMessage(failure));
      }
    } finally {
      saving.current = false;
      if (mounted.current) setBusy(false);
    }
  }
  return <div className="dl-auto-roster" aria-busy={busy}>
    {policy && <>
      <p><strong>{policy.enabled ? '自动排课已开启' : '自动排课已暂停'}</strong></p>
      <p className="dl-muted">选入名单的技师每天在「今天」学习。有到期复测或店长已安排课程时，系统优先保留当天任务。</p>
      {!policy.managerAvailable && <p role="alert">原确认人已不在本店店长岗位，请重新确认名单。</p>}
      {policy.unavailableCount > 0 && <p role="status">原名单中有 {policy.unavailableCount} 人目前不可排课。</p>}
      {policy.roster.length ? <fieldset disabled={busy}>
        <legend>本店正式在岗技师</legend>
        {policy.roster.map(person => <label key={person.id}><input type="checkbox"
          checked={selected.includes(person.id)}
          onChange={e => { setNotice(''); setSelected(e.target.checked ? [...selected, person.id] : selected.filter(id => id !== person.id)); }}/>
          {person.name}</label>)}
      </fieldset> : <p>本店还没有可排课的正式技师。</p>}
      <div className="dl-auto-actions">
        <button type="button" className="dl-primary" disabled={busy || !selected.length} onClick={() => void save(true)}>
          {policy.enabled ? '保存名单' : '按此名单开启'}</button>
        {policy.enabled && <button type="button" className="dl-secondary" disabled={busy} onClick={() => void save(false)}>暂停排课</button>}
      </div>
    </>}
    {!policy && !error && <p role="status">正在读取本店名单…</p>}
    {error && <div role="alert"><p>{error}</p><button type="button" className="dl-secondary" disabled={busy}
      onClick={() => { setNotice(''); setReload(n => n + 1); }}>重新读取名单</button></div>}
    {notice && <p role="status">{notice}</p>}
  </div>;
}
