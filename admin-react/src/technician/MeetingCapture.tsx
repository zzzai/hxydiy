import { useCallback, useEffect, useRef, useState } from 'react';
import { Button } from 'antd';
import { AudioOutlined, StopOutlined } from '@ant-design/icons';
import { client, getStaff, getToken } from '../api';
import { getSessionEpoch, subscribeSessionEpoch } from '../wecomSession';
import { captureExpiry, changeDraft, createDraft, expired, isLive, lease, partCount, readDraft, readPart, subscribeMeetingDrafts, type Draft } from './meetingDrafts';
import { RecordingScopeError, recordingBase, sendDraft, validateReceipt, type MeetingSession } from './meetingRecordingApi';
import { prepareMeetingAudio, SAMPLE_RATE, WavRecorder } from './wavRecorder';

export function duration(seconds: number) {
  const value = Math.floor(seconds);
  return [Math.floor(value / 60), value % 60].map(v => String(v).padStart(2, '0')).join(':');
}
type Run = { draft: Draft; recorder: WavRecorder; writes: Promise<void>; error: string; pending: number; closing: boolean };
type Phase = 'idle' | 'opening' | 'recording' | 'closing' | 'short' | 'uploading';
export default function MeetingCapture({ staffId, storeId, storeName, parent, saved, onBusy }: {
  staffId: number; storeId: number; storeName: string; parent: string | null; saved: () => void; onBusy: (value: boolean) => void;
}) {
  const scope = staffId + '/' + storeId;
  const [writerId] = useState(() => crypto.randomUUID());
  const writer = useRef(writerId);
  const epoch = useRef(getSessionEpoch());
  const mounted = useRef(true);
  const current = useCallback(() => {
    const staff = getStaff();
    return mounted.current && !!getToken() && epoch.current === getSessionEpoch() && staff?.id === staffId && staff.store_id === storeId && staff.role === 'manager';
  }, [staffId, storeId]);
  const [draft, setDraft] = useState<Draft>();
  const [ready, setReady] = useState(false);
  const [phase, setPhase] = useState<Phase>('idle');
  const [notice, setNotice] = useState('');
  const [seconds, setSeconds] = useState(0);
  const [level, setLevel] = useState(0);
  const [discard, setDiscard] = useState(false);
  const [play, setPlay] = useState('');
  const [selected, setSelected] = useState(0);
  const run = useRef<Run>();
  const operation = useRef(false);
  const generation = useRef(0);
  const opening = useRef(0);
  const lastAudio = useRef(0);
  const busy = ['opening','recording','closing','uploading'].includes(phase);
  const reload = useCallback(async () => {
    const version = ++generation.current;
    try {
      const row = await readDraft(scope);
      if (current() && version === generation.current) {
        setDraft(row); setReady(true);
        if (!row) { setPlay(''); setSelected(0); setDiscard(false); }
      }
    } catch { if (current()) { setReady(false); setNotice('无法读取本机录音存储，请检查可用空间和浏览器存储权限。'); } }
  }, [scope, current]);
  const saveCallback = useRef(saved); saveCallback.current = saved;
  const nextRetry = useRef(0);
  const lastManualRetry = useRef(0);
  const retryDelay = useRef(5000);
  const connectionVersion = useRef(0);
  const sync = useCallback(async (row: Draft) => {
    if (operation.current || !current() || !navigator.onLine || Date.now() < nextRetry.current) return;
    operation.current = true;
    const connectionAtStart = connectionVersion.current;
    let locked = false;
    try {
      locked = await lease('upload/' + row.id, writer.current);
      if (!locked) { nextRetry.current = Date.now() + 5000; return; }
      if (!current()) return;
      setPhase('uploading'); setNotice('正在核对服务器回执…');
      await sendDraft(row, () => { if (!current()) throw new Error('身份已切换'); if (expired(row)) throw new RecordingScopeError('原音已到保留期限'); }, (count, total) => {
        if (current()) setNotice('已取得片段回执 ' + count + ' / ' + total);
      });
      if (!current()) return;
      await changeDraft(row, 'remove', writer.current);
      if (current()) {
        setNotice('录音已保存'); setPlay(''); setSelected(0); setDiscard(false);
        nextRetry.current = 0; retryDelay.current = 5000; saveCallback.current();
      }
    } catch (error) {
      if (current()) {
        const status = (error as {response?: {status?:number}})?.response?.status;
        if (error instanceof RecordingScopeError || status === 403 || status === 404 || status === 410) {
          await changeDraft(row, 'blocked', writer.current).catch(() => undefined);
          if (current()) setNotice('无法确认原会议归属或访问权限，已暂停自动上传。');
          return;
        }
        nextRetry.current = connectionVersion.current === connectionAtStart ? Date.now() + retryDelay.current : 0;
        retryDelay.current = Math.min(120000, retryDelay.current * 2);
        const detail = (error as { response?: { data?: { detail?: {message?: string} | string } } })?.response?.data?.detail;
        const reason = typeof detail === 'string' ? detail : detail?.message;
        setNotice('待上传，本机保留原音。' + (reason || '尚未取得完整回执，联网后会重试。'));
      }
    } finally {
      if (locked) await lease('upload/' + row.id, writer.current, true).catch(() => undefined);
      operation.current = false;
      if (current()) { setPhase('idle'); void reload(); }
    }
  }, [current, reload]);

  function technicalIssue(row: Draft, code: 'microphone_unavailable' | 'local_storage' | 'interrupted') {
    if (current() && navigator.onLine) void client.post(recordingBase + '/' + row.id + '/technical-issue', {code}, {timeout: 8000}).catch(() => undefined);
  }
  async function end(interrupted: boolean) {
    const active = run.current;
    if (!active || active.closing) return;
    active.closing = true; operation.current = true;
    if (current()) setPhase('closing');
    active.recorder.stop();
    await active.writes;
    let final: Draft | undefined;
    let short = false;
    if (active.error || interrupted) technicalIssue(active.draft, active.error ? 'local_storage' : 'interrupted');
    try {
      final = await changeDraft(active.draft, 'paused', writer.current, interrupted || !!active.error);
      if (!current()) return;
      if (active.error) setNotice(active.error + (final.samples ? ' 可回听并保存已落盘片段。' : ' 尚未留下可播放片段。'));
      else if (!final.samples) {
        technicalIssue(final, 'microphone_unavailable');
        setNotice('没有采到可播放的音频，请检查麦克风后重新录制。');
      }
      else if (interrupted) setNotice('录音已中断，可回听已保留的片段，再继续或保存。');
      else if (final.samples < 30 * SAMPLE_RATE) short = true;
      else {
        await changeDraft(final, 'queued', writer.current);
        if (current()) setNotice('待上传，本机已保留原音。');
      }
    } catch { if (current()) setNotice('本机存储出现异常，请核对已保留片段后再保存。'); }
    finally {
      await lease('microphone', writer.current, true).catch(() => undefined);
      if (run.current === active) run.current = undefined;
      operation.current = false;
      if (current()) { setPhase(short ? 'short' : 'idle'); void reload(); }
    }
  }
  const interrupt = useRef(() => {}); interrupt.current = () => { void end(true); };
  useEffect(() => {
    mounted.current = true; void reload();
    const unsubscribe = subscribeMeetingDrafts(() => void reload());
    const leave = () => { ++opening.current; interrupt.current(); };
    const hidden = () => { if (document.hidden) leave(); else void reload(); };
    const identity = subscribeSessionEpoch(() => { if (!current()) leave(); });
    window.addEventListener('pagehide', leave); document.addEventListener('visibilitychange', hidden);
    const timer = window.setInterval(() => {
      if (document.hidden) return;
      void reload();
      if (run.current && !run.current.closing) {
        if (!current() || (lastAudio.current && Date.now() - lastAudio.current > 12000)) { leave(); return; }
        void lease('microphone', writer.current).then(ok => { if (!ok) leave(); }).catch(leave);
      }
    }, 5000);
    return () => {
      mounted.current = false; leave(); unsubscribe(); identity();
      window.clearInterval(timer); window.removeEventListener('pagehide', leave); document.removeEventListener('visibilitychange', hidden);
    };
  }, [reload, current]);
  useEffect(() => { onBusy(busy || phase === 'short'); return () => onBusy(false); }, [onBusy, busy, phase]);
  useEffect(() => {
    if (!draft || draft.state !== 'queued' || busy) return;
    const retry = () => { if (!document.hidden) void sync(draft); };
    const timer = window.setTimeout(retry, Math.max(80, nextRetry.current - Date.now()));
    return () => window.clearTimeout(timer);
  }, [draft, sync, busy]);
  useEffect(() => {
    const online = () => { connectionVersion.current++; nextRetry.current = 0; void reload(); };
    window.addEventListener('online', online);
    return () => window.removeEventListener('online', online);
  }, [reload]);
  useEffect(() => () => { if (play) URL.revokeObjectURL(play); }, [play]);
  const start = async (previous?: Draft) => {
    if (!current() || operation.current || run.current) return;
    operation.current = true; setPhase('opening'); setNotice(''); setLevel(0); setDiscard(false); setPlay('');
    const attempt = ++opening.current;
    let prepared: ReturnType<typeof prepareMeetingAudio> | undefined;
    const canOpen = () => current() && attempt === opening.current && !document.hidden;
    let locked = false;
    let row = previous;
    let active: Run | undefined;
    try {
      prepared = prepareMeetingAudio();
      locked = await lease('microphone', writer.current);
      if (!locked) throw new Error('另一页面正在使用麦克风，请先结束那里的录音。');
      if (!canOpen()) throw new Error('开录已中断，请重新开始。');
      if (!row) {
        if (await readDraft(scope)) throw new Error('本机还有草稿，请先处理。');
        if (!current()) return;
        const id = crypto.randomUUID();
        const receipt = validateReceipt((await client.post<MeetingSession>(recordingBase + '/start',
          { capture_id: id, ...(parent ? { parent_id: parent } : {}) }, { timeout: 15000 })).data, id, storeId);
        if (receipt.status !== 'open') throw new Error('开录回执异常');
        row = { scope, id, storeId, date: receipt.business_date, state: 'recording', chunks: 0, samples: 0, expiresAt: captureExpiry(receipt.retention_until),
          interrupted: false, writer: writer.current, lastWrite: Date.now() };
        if (!canOpen()) throw new Error('开录已中断，请重新开始。');
        await createDraft(row);
      } else await changeDraft(row, 'recording', writer.current);
      if (!canOpen()) throw new Error('开录已中断，请重新开始。');
      lastAudio.current = 0;
      const base = row.samples / SAMPLE_RATE;
      setSeconds(base);
      const recorder = new WavRecorder(blob => {
        if (!active || active.error) return;
        const capture = active;
        capture.pending++;
        capture.writes = capture.writes.then(async () => {
          if (!capture.error) capture.draft = await changeDraft(capture.draft, blob, writer.current);
        }).catch(() => { capture.error = '本机无法继续存储录音，请检查可用空间。'; })
          .finally(() => { capture.pending--; if (capture.error) interrupt.current(); });
        if (capture.pending > 12) queueMicrotask(() => interrupt.current());
      }, (peak, elapsed) => {
        lastAudio.current = Date.now();
        if (current()) { setSeconds(base + elapsed); setLevel(peak); } else interrupt.current();
      }, () => interrupt.current());
      active = { draft: row, recorder, writes: Promise.resolve(), error: '', pending: 0, closing: false };
      run.current = active;
      await recorder.start(prepared);
      if (!current() || document.hidden || active.closing) { void end(true); return; }
      lastAudio.current = Date.now(); setPhase('recording');
    } catch (error) {
      if (active) { active.recorder.stop(); run.current = undefined; }
      if (row && locked && (active || error instanceof DOMException)) {
        technicalIssue(row, active ? 'microphone_unavailable' : 'local_storage');
      }
      if (row && locked) await changeDraft(row, 'paused', writer.current, true).catch(() => undefined);
      if (current()) {
        setPhase('idle');
        const local = error instanceof Error && /[\u3400-\u9fff]/.test(error.message);
        setNotice(local ? (error as Error).message : row ? '无法使用麦克风，请检查权限和音频输入后重试。' : '未能确认本店营业日，请联网后开始录音。');
      }
    } finally {
      if (prepared && !active) void prepared.context.close().catch(() => undefined);
      if (locked && !run.current) await lease('microphone', writer.current, true).catch(() => undefined);
      if (!active?.closing) operation.current = false;
      if (current()) void reload();
    }
  };
  const queue = async () => {
    if (!draft?.samples || operation.current || !current()) return;
    operation.current = true;
    try { await changeDraft(draft, 'queued', writer.current, draft.state === 'recording'); if (current()) { setNotice('待上传，本机已保留原音。'); setPhase('idle'); } }
    catch { if (current()) setNotice('无法确认草稿，请重新查看本机记录。'); }
    finally { operation.current = false; void reload(); }
  };
  const remove = async () => {
    if (!draft || operation.current || !current() || draft.state === 'queued') return;
    operation.current = true;
    try { await changeDraft(draft, 'remove', writer.current); if (current()) { setNotice('本机草稿已放弃'); setPhase('idle'); setPlay(''); setSelected(0); } }
    catch { if (current()) setNotice('草稿状态已改变，请重新核对。'); }
    finally { operation.current = false; if (current()) setDiscard(false); void reload(); }
  };
  const listen = async () => {
    if (!draft) return;
    try { const blob = await readPart(draft, selected); if (current()) setPlay(URL.createObjectURL(blob)); }
    catch { if (current()) setNotice('未能读取该片段，请核对本机存储。'); }
  };
  const other = draft && isLive(draft) && draft.writer !== writer.current;
  return <section className="manager-p0-card meeting-capture" aria-label="录制每日会议">
    <div className="manager-p0-card-head"><h2>{storeName}</h2>{draft && <small>{draft.date}</small>}</div>
    {phase === 'recording' ? <>
      <div className="manager-p0-recording"><span className="manager-p0-recording-dot" />录音中 <strong>{duration(seconds)}</strong></div>
      <label>麦克风电平 <meter min={0} max={1} value={level} /></label>
      <Button danger size="large" icon={<StopOutlined />} onClick={() => void end(false)}>结束并保存</Button>
    </> : busy ? <p role="status">{phase === 'opening' ? '正在准备麦克风…' : phase === 'closing' ? '正在保存本机片段…' : '正在上传原音…'}</p>
    : other ? <p>另一页面正在录音，请返回原页面操作。</p>
    : draft ? <>
      <h3>{phase === 'short' ? '录音不足 30 秒，仍然保存吗？' : draft.state === 'blocked' ? '上传已暂停' : draft.state === 'queued' ? '待上传' : '本机录音草稿'}</h3>
      <p>{duration(draft.samples / SAMPLE_RATE)} · {draft.samples ? '原音已存到本机' : '尚无可播放片段'}</p>
      {phase === 'short' && <p>录音已暂停，短会也可以计入。</p>}
      {draft.samples > 0 && draft.state !== 'blocked' && <div className="meeting-controls">
        <select aria-label="本机片段" value={selected} onChange={e => { setSelected(+e.target.value); setPlay(''); }}>
          {Array.from({ length: partCount(draft) }, (_, i) => <option value={i} key={i}>第 {i + 1} 段</option>)}</select>
        <Button onClick={() => void listen()}>回听本机片段</Button>
        {play && <audio aria-label="本机原音" controls src={play} />}
      </div>}
      {draft.state === 'blocked' ? <><p>原会议暂时无法访问。可重新核对原会议，或清除本机草稿后开始新会议。</p>
        <div className="meeting-controls"><Button onClick={() => void queue()}>重新核对原会议</Button>
          <Button onClick={() => setDiscard(true)}>清除本机草稿</Button></div></> :
       draft.state === 'queued' ? <Button onClick={() => { if (Date.now() - lastManualRetry.current < 2000 || !navigator.onLine) return; lastManualRetry.current = Date.now(); nextRetry.current = 0; void sync(draft); }}>重试保存</Button> :
        <div className="meeting-controls"><Button onClick={() => void start(draft)}>继续录音</Button>
          {draft.samples > 0 && <Button type="primary" onClick={() => void queue()}>{phase === 'short' ? '仍然保存' : '保存已有片段'}</Button>}
          {!discard && <Button type="text" onClick={() => setDiscard(true)}>放弃草稿</Button>}</div>}
      {discard && <div role="alert"><p>放弃这份尚未保存的原音？删除后无法恢复。</p><Button onClick={() => setDiscard(false)}>保留草稿</Button> <Button danger onClick={() => void remove()}>确认放弃</Button></div>}
    </> : <><p>{parent ? '补录将关联原会议。' : ''}请先告知参会者即将录音。</p>
      <Button type="primary" size="large" disabled={!ready} icon={<AudioOutlined />} onClick={() => void start()}>开始录音</Button></>}
    {notice && <p role="status">{notice}</p>}
  </section>;
}
