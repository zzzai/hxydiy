import { useEffect, useRef, useState } from 'react';
import { Button } from 'antd';
import { client } from '../api';
import MeetingActions from './MeetingActions';
import { useTechnicianSession } from './useTechnicianSession';
import { duration } from './MeetingCapture';
import { recordingBase, validateReceipt, type MeetingSession, type Part } from './meetingRecordingApi';

const labels: Record<string, string> = { pending: '等待核验', valid: '已计入', invalid: '未计入', review: '待回听' };
export function OriginalPlayback({ part, onListen, offset = 0 }: { part: Part; onListen?: () => void; offset?: number }) {
  const current = useTechnicianSession();
  const [url, setUrl] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const audio = useRef<HTMLAudioElement>(null);
  useEffect(() => () => { if (url) URL.revokeObjectURL(url); }, [url]);
  useEffect(() => { if (audio.current && audio.current.readyState) audio.current.currentTime = offset; }, [offset]);
  if (!part.url || part.url !== '/api/v1/admin/media/' + part.media_id + '/content') return <p>原音已不可用</p>;
  const load = async () => {
    setBusy(true); setError('');
    try {
      const result = await client.get<Blob>('/admin/media/' + part.media_id + '/content', {responseType: 'blob'});
      if (current()) setUrl(URL.createObjectURL(result.data));
    } catch { if (current()) setError('未能载入原音，请重试。'); }
    finally { if (current()) setBusy(false); }
  };
  return <div>{url ? <audio ref={audio} controls aria-label="会议原音" src={url}
    onLoadedMetadata={() => { if (audio.current) audio.current.currentTime = offset; }}
    onPlaying={onListen} onError={() => setError('设备无法播放该片段，请重试。')} /> :
    <Button loading={busy} onClick={() => void load()}>载入原音</Button>}{error && <p role="alert">{error}</p>}</div>;
}

export default function MeetingReview({ row, refresh, recording, replace }: {
  row: MeetingSession; recording: boolean; refresh: () => Promise<void>; replace: () => void;
}) {
  const current = useTechnicianSession();
  const [index, setIndex] = useState(0);
  const [offset, setOffset] = useState(0);
  const [heard, setHeard] = useState<number[]>([]);
  const [purpose, setPurpose] = useState<'review'|'appeal'|'decision'|null>(null);
  const [note, setNote] = useState('');
  const [owner, setOwner] = useState('');
  const [due, setDue] = useState('');
  const [start, setStart] = useState('0');
  const [end, setEnd] = useState('');
  const [busy, setBusy] = useState(false);
  const lock = useRef(false);
  const [message, setMessage] = useState('');
  const part = row.parts.find(p => p.index === index);
  const path = recordingBase + '/' + row.capture_id;
  const receipt = async (name: string, body?: object) => {
    if (!current() || lock.current) return;
    lock.current = true; setBusy(true); setMessage('');
    try {
      const result = await client.post<MeetingSession>(path + '/' + name, body);
      if (!current()) return;
      validateReceipt(result.data, row.capture_id, row.store_id, row.business_date);
      setPurpose(null); setNote(''); setMessage(name === 'retry-transcribe' ? '已申请重新转写' : '已登记');
      await refresh();
    } catch (error) {
      const detail = (error as {response?: {data?: {detail?: {message?: string}}}}).response?.data?.detail;
      if (current()) setMessage(detail?.message || '未取得回执，请重新核对并重试。');
    } finally { lock.current = false; if (current()) setBusy(false); }
  };
  const selectPart = (i: number, position = 0) => { setIndex(i); setOffset(position); setStart(String(position)); setEnd(''); };
  const begin = (action: typeof purpose) => {
    setPurpose(action); setMessage(''); setNote(action === 'decision' ? row.decision?.note || '' : '');
    setOwner(row.decision?.owner || ''); setDue(row.decision?.due || '');
  };
  const reviewable = !row.hard_failure && (row.quality === 'review' || (row.appeal && !row.appeal.resolved_at));
  const from = Number(start), to = Number(end);
  const range = start !== '' && end !== '' && part && Number.isFinite(from) && Number.isFinite(to) && from >= 0 && to > from && to <= part.duration_seconds;
  return <article id={row.capture_id} className="manager-recording-item meeting-review">
    <div className="manager-p0-card-head"><h3>{row.created_at ? new Date(row.created_at).toLocaleTimeString('zh-CN', {hour:'2-digit', minute:'2-digit', timeZone:'Asia/Shanghai'}) + ' ' : ''}每日会议</h3><strong>{labels[row.quality]}</strong></div>
    <p>原音已保存 · {duration(row.duration_seconds)} · {row.parts.length} 段{row.parent_id ? ' · 补录' : ''}</p>
    {row.reason && <p>{row.reason}</p>}
    {row.supports_actions && row.quality === 'valid' && (!row.appeal || row.appeal.resolved_at) &&
      <MeetingActions row={row} refresh={refresh} recording={recording} />}
    {row.evidence.map((e,i) => <div key={i} className="meeting-evidence">
      {e.quote && <q>{e.quote}</q>}<Button type="link" onClick={() => selectPart(e.part_index, e.start_seconds)}>原声第 {e.part_index + 1} 段 {duration(e.start_seconds)}–{duration(e.end_seconds)}</Button></div>)}
    {row.parts.length > 0 && <label>原声片段 <select value={index} onChange={e => selectPart(+e.target.value)}>{row.parts.map(p => <option key={p.index} value={p.index}>第 {p.index + 1} 段 · {duration(p.duration_seconds)}</option>)}</select></label>}
    {part && <OriginalPlayback key={part.media_id} part={part} offset={offset} onListen={() => setHeard(old => old.includes(part.index) ? old : [...old, part.index])} />}
    {part?.transcript && <details><summary>查看本段文字稿</summary><p>{part.transcript}</p></details>}
    {!!row.reviews?.length && <details><summary>查看判定记录</summary>
      {row.original_result && <p>首次判定 · {labels[row.original_result.verdict]} · {row.original_result.reason}</p>}
      {row.reviews.map((r,i) => <p key={i}>{r.at && new Date(r.at).toLocaleString('zh-CN', {timeZone:'Asia/Shanghai'})} · {r.staff_id ? '复核人 #' + r.staff_id : '系统核验'} · {labels[r.decision || r.verdict || '']} · {r.note || r.reason}
        {r.part_index != null && ' · 第 ' + (r.part_index + 1) + ' 段 ' + (r.start_seconds ?? 0) + '–' + r.end_seconds + ' 秒'}</p>)}</details>}
    {row.appeal && <p>{row.appeal.resolved_at ? '已处理的复核申请' : '已申请复核'} · {row.appeal.note}</p>}
    {row.decision && <p>会议约定 · {row.decision.note} · {row.decision.owner} · {row.decision.due}</p>}
    <div className="meeting-controls">
      {reviewable && <Button onClick={() => begin('review')}>回听复核</Button>}
      {!reviewable && !row.hard_failure && ['valid','invalid'].includes(row.quality) && <Button onClick={() => begin('appeal')}>申请复核</Button>}
      {row.quality === 'review' && row.parts.some(p => p.asr_status === 'failed' || p.asr_status === 'pending') && <Button loading={busy} onClick={() => void receipt('retry-transcribe')}>重新转写</Button>}
      {row.quality === 'invalid' && <Button onClick={replace}>另行补录</Button>}
      {row.supports_actions && row.quality === 'valid' && <Button onClick={() => begin('decision')}>{row.decision ? '编辑约定' : '添加文字约定'}</Button>}
    </div>
    {purpose && <div className="meeting-form">
      {purpose === 'review' && <><p>先回听选中的原声片段，再填写片内秒数。</p>
        <label>开始秒数<input type="number" min="0" step="any" value={start} onChange={e => setStart(e.target.value)} /></label>
        <label>结束秒数<input type="number" min="0" step="any" max={part?.duration_seconds} value={end} onChange={e => setEnd(e.target.value)} /></label></>}
      <label>{purpose === 'decision' ? '会议约定' : purpose === 'appeal' ? '原声位置和复核理由' : '判定理由'}<textarea maxLength={500} value={note} onChange={e => setNote(e.target.value)} /></label>
      {purpose === 'decision' && <><label>负责人<input maxLength={80} value={owner} onChange={e => setOwner(e.target.value)} /></label>
        <label>跟进日期<input type="date" value={due} onChange={e => setDue(e.target.value)} /></label></>}
      <div className="meeting-controls">{purpose === 'review' ? (['valid','invalid'] as const).map(d => <Button key={d} disabled={busy || !heard.includes(index) || !range || !note.trim()}
        onClick={() => void receipt('review', {decision:d, part_index:index, start_seconds:from, end_seconds:to, note:note.trim()})}>{d === 'valid' ? '确认计入' : '确认不计入'}</Button>)
        : <Button disabled={busy || !note.trim() || (purpose === 'decision' && (!owner.trim() || !due))} onClick={() => void receipt(purpose,
          purpose === 'decision' ? {note: note.trim(), owner: owner.trim(), due} : {note: note.trim()})}>提交{purpose === 'decision' ? '约定' : '申请'}</Button>}
        <Button onClick={() => begin(null)}>取消</Button></div>
    </div>}
    {message && <p role="status">{message}</p>}
  </article>;
}
