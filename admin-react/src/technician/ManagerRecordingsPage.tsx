import { useCallback, useEffect, useRef, useState, useSyncExternalStore } from 'react';
import { Button, Spin } from 'antd';
import { ArrowLeftOutlined } from '@ant-design/icons';
import { useLocation, useNavigate } from 'react-router-dom';
import { client, retryManagerMeetingTranscription, getStaff } from '../api';
import { getSessionEpoch, subscribeSessionEpoch } from '../wecomSession';
import { useTechnicianSession } from './useTechnicianSession';
import MeetingCapture, { duration } from './MeetingCapture';
import MeetingReview, { OriginalPlayback } from './MeetingReview';
import { recordingBase, type MeetingSession } from './meetingRecordingApi';
import './meeting-recordings.css';
import './manager-p0.css';

type Media = { id: number; url: string };
type Meeting = { id: number; title: string; duration_seconds: number; created_at: string; media: Media | null;
  transcript_status: string; transcript_text: string; error_message: string };
function Playback({ media }: { media: Media }) {
  const current = useTechnicianSession();
  const [url, setUrl] = useState('');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(false);
  useEffect(() => () => { if (url) URL.revokeObjectURL(url); }, [url]);
  if (media.url !== `/api/v1/admin/media/${media.id}/content` || url) {
    return <audio aria-label="录音回放" className="manager-p0-audio" controls preload="none" src={url || media.url} />;
  }
  const load = async () => {
    setLoading(true); setError(false);
    try {
      const response = await client.get<Blob>(`/admin/media/${media.id}/content`, { responseType: 'blob' });
      if (current()) setUrl(URL.createObjectURL(response.data));
    } catch { if (current()) setError(true); }
    finally { if (current()) setLoading(false); }
  };
  return <div><Button loading={loading} onClick={() => void load()}>载入录音</Button>{error && <p role="alert">未能载入录音，请重试。</p>}</div>;
}

function SavedMeeting({ meeting, refresh }: { meeting: Meeting; refresh: () => Promise<void> }) {
  const current = useTechnicianSession();
  const [retrying, setRetrying] = useState(false);
  const [error, setError] = useState('');
  const retry = async () => {
    setRetrying(true); setError('');
    try {
      await retryManagerMeetingTranscription(meeting.id);
      if (current()) await refresh();
    } catch { if (current()) setError('重新转写失败，请稍后重试。'); }
    finally { if (current()) setRetrying(false); }
  };
  return <article className="manager-recording-item">
    <h3>{meeting.title || '晨会'}</h3>
    <small>{new Date(meeting.created_at).toLocaleTimeString('zh-CN', { timeZone: 'Asia/Shanghai', hour: '2-digit', minute: '2-digit', hour12: false })} · {duration(meeting.duration_seconds)}</small>
    {meeting.media ? <Playback key={meeting.media.id} media={meeting.media} /> : <p>音频已不可用</p>}
    {meeting.transcript_status === 'transcribed' && meeting.transcript_text && <details className="manager-p0-transcript"><summary>查看文字稿</summary><p>{meeting.transcript_text}</p></details>}
    {meeting.transcript_status === 'transcribing' && <p role="status">正在转写</p>}
    {meeting.transcript_status === 'not_configured' && <p className="manager-p0-muted">录音已保存，门店暂未启用转写。</p>}
    {meeting.transcript_status === 'failed' && <div><span>转写失败 </span><Button size="small" loading={retrying} onClick={() => void retry()}>重新转写</Button></div>}
    {error && <p role="alert">{error}</p>}
  </article>;
}

function subscribeIdentity(listener: () => void) {
  const stop = subscribeSessionEpoch(listener);
  window.addEventListener('storage', listener);
  return () => { stop(); window.removeEventListener('storage', listener); };
}
function identity() {
  const staff = getStaff();
  return [getSessionEpoch(), staff?.role, staff?.id, staff?.store_id].join('/');
}
export default function ManagerRecordingsPage() {
  const key = useSyncExternalStore(subscribeIdentity, identity);
  const staff = getStaff();
  if (staff?.role !== 'manager' || !staff.id || !staff.store_id) return <p role="alert">请以本店店长身份重新进入。</p>;
  return <RecordingsRoom key={key} />;
}
function RecordingsRoom() {
  const navigate = useNavigate();
  const location = useLocation();
  const current = useTechnicianSession();
  const staff = getStaff();
  const store = staff?.store_id;
  const resume = location.state?.managerScope === staff?.id + '/' + store ? location.state : null;
  const [date, setDate] = useState<string>(resume?.meetingDay || '');
  const focus = useRef<string | undefined>(resume?.capture);
  const [today, setToday] = useState('');
  const [day, setDay] = useState<{business_date: string; meetings: Meeting[]; sessions: MeetingSession[]; complete: boolean} | null>(null);
  const [readError, setReadError] = useState(false);
  const [parent, setParent] = useState<string|null>(null);
  const [busy, setBusy] = useState(false);
  const version = useRef(0);
  const refresh = useCallback(async () => {
    const sequence = ++version.current;
    const valid = () => current() && sequence === version.current && getStaff()?.store_id === store && getStaff()?.id === staff?.id;
    try {
      const {data} = await client.get<{business_date:string; store_id:number; items: MeetingSession[]; legacy_count:number; legacy_recordings:Meeting[]; day_complete:boolean}>(
        recordingBase, { params: date ? {date} : undefined });
      if (!valid()) return;
      if (data.store_id !== store || (date && data.business_date !== date) || !Array.isArray(data.items) ||
          data.items.some(row => row.store_id !== store || row.business_date !== data.business_date)) throw new Error('会议归属不符');
      const meetings = data.legacy_recordings ?? [];
      if (!Array.isArray(meetings) || meetings.length !== data.legacy_count) throw new Error('历史会议清单不完整');
      if (!date) setToday(data.business_date);
      setDay({business_date:data.business_date, meetings, sessions:data.items, complete:data.day_complete}); setReadError(false);
    } catch { if (valid()) setReadError(true); }
  }, [date, store, staff?.id, current]);
  useEffect(() => { void refresh(); return () => { ++version.current; }; }, [refresh]);
  const pending = day?.sessions.some(row => row.status === 'saved' && row.quality === 'pending') || day?.meetings.some(m => m.transcript_status === 'transcribing');
  useEffect(() => {
    const focus = () => { if (!document.hidden) void refresh(); };
    window.addEventListener('focus', focus); document.addEventListener('visibilitychange', focus);
    const timer = pending ? window.setInterval(focus, 20000) : undefined;
    return () => { window.clearInterval(timer); window.removeEventListener('focus', focus); document.removeEventListener('visibilitychange', focus); };
  }, [pending, refresh]);
  const switchDate = (value: string) => {
    const next = value === today ? '' : value;
    if (next !== date) { ++version.current; setReadError(false); setDay(null); setDate(next); }
  };
  const goBack = () => {
    if (new URLSearchParams(location.search).get('legacy') === '1') navigate('/store?legacy=1', { replace: true });
    else if (location.state?.fromWorkbench) navigate(-1);
    else navigate('/store', { replace: true });
  };
  const records = day?.sessions.filter(row => row.status === 'saved');
  useEffect(() => {
    if (!day || !focus.current) return;
    document.getElementById(focus.current)?.scrollIntoView({block:'center'});
    focus.current = undefined;
  }, [day]);
  const partials = day?.sessions.filter(row => row.status === 'open' && row.parts.length);
  return <section className="manager-p0-page manager-recordings">
    <header className="manager-p0-head"><div><button type="button" className="manager-p0-back" aria-label="返回" onClick={goBack}><ArrowLeftOutlined /> 返回</button><h1>每日会议录音</h1></div></header>
    <div className="manager-p0-stack">
      {!date && staff?.id && store && <MeetingCapture key={staff.id + '/' + store} staffId={staff.id} storeId={store}
        parent={parent} storeName={staff.store_name || '本店'} onBusy={setBusy} saved={() => { setParent(null); void refresh(); }} />}
      <section className="manager-p0-card" aria-label="录音记录">
        <div className="manager-p0-card-head"><h2>录音记录</h2>{today && <input aria-label="录音日期" type="date" max={today} disabled={busy} value={date || today} onChange={e => switchDate(e.target.value)} />}</div>
        {date && <Button size="small" onClick={() => switchDate('')}>回到今天</Button>}
        {readError && <p role="alert">无法读取录音。<Button size="small" onClick={() => void refresh()}>重新加载</Button></p>}
        {!day && !readError && <Spin aria-label="正在读取录音" />}
        {day && <><p>{day.complete ? '当日例会已计入' : '当日例会尚未计入'}</p>
          {records?.map(row => <MeetingReview recording={busy} key={row.capture_id} row={row} refresh={refresh} replace={() => {
            if (busy) return;
            setParent(row.capture_id); switchDate(''); window.scrollTo({top:0, behavior:'smooth'});
          }} />)}
          {partials?.map(row => <details key={row.capture_id}><summary>已上传 {row.parts.length} 段，尚未签收完整会议</summary>
            <p>请在开录设备核对本机草稿，再保存整场。</p>{row.parts.map(p => <div key={p.index}><p>第 {p.index + 1} 段</p><OriginalPlayback part={p} /></div>)}</details>)}
          {day.meetings.map(meeting => <SavedMeeting key={meeting.id} meeting={meeting} refresh={refresh} />)}
          {!records?.length && !partials?.length && !day.meetings.length && <p className="manager-p0-muted">{date ? '当天没有录音' : '今天还没有录音'}</p>}
          <small className="manager-p0-fine">音频和文字稿保留 90 天</small></>}
      </section>
    </div>
  </section>;
}
