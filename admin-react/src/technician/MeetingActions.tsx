import { useCallback, useEffect, useState } from 'react';
import { useLocation, useNavigate } from 'react-router-dom';
import { client, getStaff } from '../api';
import { useTechnicianSession } from './useTechnicianSession';
import { recordingBase, validateReceipt, type MeetingSession } from './meetingRecordingApi';
import { actionLabels, lessonPath, mentions, type MeetingChoice, type MeetingWork, type WorkResponse } from './meetingWork';

export default function MeetingActions({ row, refresh, recording }: {
  row: MeetingSession; refresh: () => Promise<void>; recording: boolean;
}) {
  const current = useTechnicianSession();
  const location = useLocation();
  const navigate = useNavigate();
  const [data, setData] = useState<WorkResponse>();
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [query, search] = useState('');
  const path = recordingBase + '/' + row.capture_id + '/actions';
  const staffId = getStaff()?.id;
  const read = useCallback(async (signal?: AbortSignal) => {
    try {
      const result = (await client.get<WorkResponse>(path, {signal})).data;
      if (result.store_id !== row.store_id || result.staff_id !== staffId || result.items.some(item => item.capture_id !== row.capture_id)) throw Error();
      if (!signal?.aborted && current()) { setData(result); setError(''); }
    } catch {
      if (!signal?.aborted && current()) setError('进度未更新');
    }
  }, [path, current, row.capture_id, row.store_id, staffId]);
  useEffect(() => {
    const ctrl = new AbortController();
    void read(ctrl.signal);
    return () => ctrl.abort();
  }, [read, row]);
  async function link(item: MeetingChoice) {
    if (!current() || busy) return;
    setBusy(true);
    try {
      const result = await client.post<MeetingSession>(path, {kind: item.kind, ref: item.ref});
      if (!current()) return;
      validateReceipt(result.data, row.capture_id, row.store_id, row.business_date);
      search(''); await read(); await refresh();
    } catch { if (current()) setError('关联未确认，请刷新后再试'); }
    finally { if (current()) setBusy(false); }
  }
  function open(item: MeetingWork) {
    if (!current() || recording || busy) return;
    const origin = {managerScope: staffId + '/' + row.store_id, meetingDay: row.business_date, capture: row.capture_id};
    navigate(location.pathname + location.search, {replace: true, state:{...location.state, ...origin}});
    if (item.kind === 'cycle') navigate(lessonPath(item.ref), {state:{fromWorkbench:true, managerOrigin:origin}});
    else navigate('/store', {state: {...origin, tab:'store', section:item.kind === 'stock' ? 'shelf' : 'overview',
      workTarget: {kind:item.kind, ref:item.ref}}});
  }
  const transcript = row.parts.map(p => p.transcript).join('\n');
  const options = (data?.choices || []).filter(v => (v.title + v.detail).includes(query.trim()))
    .sort((a, b) => Number(mentions(b, transcript)) - Number(mentions(a, transcript)));
  const matching = options.filter(v => mentions(v, transcript)).length;
  return <section className="meeting-actions" aria-label="会议事项">
    <div className="jade-section-head"><h3>会议事项</h3>{data && <small>{data.items.length ? '已完成 ' + data.items.filter(v => v.done).length + ' / ' + data.items.length : '尚未关联'}</small>}</div>
    {error && <p role="alert">{error} <button className="jade-link" onClick={() => void read()}>刷新</button></p>}
    {data?.items.map(item => <button className="jade-row" key={item.kind + item.ref} disabled={recording || busy || item.state === 'unavailable' || (item.done && item.kind === 'stock')} onClick={() => open(item)}>
      <span><strong>{item.title}</strong>{item.detail && <small>{item.detail}</small>}</span>
      <span className="jade-row-end">{actionLabels[item.state]}</span></button>)}
    {data && <details><summary>{matching ? '转写提到 ' + matching + ' 项，选择关联' : '关联本店事项'}</summary>
      <input type="search" aria-label="查找本店事项" placeholder="搜区域、技师或货品" value={query} onChange={e => search(e.target.value)}/>
      <div className="meeting-choices">{options.map(item => <button key={item.kind + item.ref} className="jade-row" disabled={busy || recording} onClick={() => void link(item)}>
        <span><strong>{item.title}</strong><small>{mentions(item, transcript) && '转写提及 · '}{actionLabels[item.state]} · {item.detail}</small></span>
        <span className="jade-row-end">关联</span></button>)}
      {!options.length && <p>没有匹配的本店事项。</p>}</div>
    </details>}
  </section>;
}
