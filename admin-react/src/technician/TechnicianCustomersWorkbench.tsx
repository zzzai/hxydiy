import { useCallback, useEffect, useRef, useState } from 'react';
import { Alert, Button, Checkbox, Input, QRCode } from 'antd';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import { choicesByDimension, errorText, feedbackApi, localTime, requestKey,
  type Context, type DraftItem, type Excerpt, type Fields, type Grant, type Home } from './serviceFeedbackApi';
import './technician-service-feedback.css';

const empty: Fields = { customer_request: '', action: '', response: '', private_note: '' };
const inputs = [
  ['customer_request', '顾客当次要求', '今天想安静'],
  ['action', '我做的调整', '已经调轻力度'],
  ['response', '顾客当次反馈', '顾客说合适'],
] as const;

function NoteForm({ grant, options, onSaved, reviewId }: { reviewId?: number; grant: Grant | null; options: Record<string, string>; onSaved: () => void }) {
  const [fields, setFields] = useState<Fields>({ ...empty });
  const [proposed, setProposed] = useState<string[]>([]);
  const [source, setSource] = useState('');
  const [items, setItems] = useState<DraftItem[]>([]);
  const [error, setError] = useState('');
  const [draftStatus, setDraftStatus] = useState('');
  const [busy, setBusy] = useState(false);
  const [draftBusy, setDraftBusy] = useState(false);
  const saving = useRef(false);
  const key = useRef('');
  function change(field: keyof Fields, value: string) { key.current = ''; setFields(v => ({ ...v, [field]: value })); }
  async function save() {
    if (saving.current) return;
    saving.current = true; setBusy(true); setError(''); key.current ||= requestKey();
    try { await feedbackApi.save(grant?.id ?? null, key.current, fields, proposed, reviewId); onSaved(); }
    catch (e) { setError(errorText(e)); }
    finally { saving.current = false; setBusy(false); }
  }
  async function draft() {
    if (!grant || !source.trim() || draftBusy) return;
    setDraftBusy(true); setItems([]); setDraftStatus('');
    try {
      const result = await feedbackApi.draft(grant.id, source.trim());
      setItems(result.items);
      setDraftStatus(result.items.length ? '逐项核对原句后采用。' : '未取得可核对的草稿，可直接填写下方三项。');
    } catch { setDraftStatus('整理暂不可用，可直接填写下方三项。'); }
    finally { setDraftBusy(false); }
  }
  return <section className="tech-feedback-card"><h2>{grant ? '记本次服务反馈' : reviewId ? '记下次准备怎么改' : '本人私有随记'}</h2>
    {grant ? <>
      <details><summary>用 AI 整理本次短句</summary>
        <label>只填已脱敏的本次服务短句<Input.TextArea value={source} maxLength={200} placeholder="例如：今天想安静，已经调轻力度" onChange={e => { setSource(e.target.value); setItems([]); }} /></label>
        <Button loading={draftBusy} disabled={!source.trim()} onClick={() => void draft()}>整理短句</Button>
        {draftStatus && <p role="status">{draftStatus}</p>}
        {items.map(item => <Button key={item.field + item.source} onClick={() => change(item.field, item.source)}>采用原句「{item.source}」</Button>)}
      </details>
      {inputs.map(([field, label, sample]) => <label key={field}>{label}<Input.TextArea autoSize value={fields[field]} maxLength={200} onChange={e => change(field, e.target.value)} />
        <Button size="small" onClick={() => change(field, sample)}>{sample}</Button>
        {field === 'response' && <Button size="small" onClick={() => change(field, '没有得到回答')}>没有得到回答</Button>}</label>)}
      <details><summary>请顾客确认下次可以交接的要点</summary><p>顾客在自己手机上确认后，下次本店获准服务者才能看到。</p>
        {Object.entries(options).map(([code, label]) => <Checkbox key={code} checked={proposed.includes(code)} onChange={e => {
          key.current = ''; setProposed(prev => e.target.checked ? [...prev.filter(v => choicesByDimension[v] !== choicesByDimension[code]), code] : prev.filter(v => v !== code));
        }}>{label}</Checkbox>)}
      </details>
    </> : <p>这句话只供本人回看，始终不关联会员。请省略姓名和联系方式。</p>}
    <label>{grant ? '仅本人可见的补充（选填）' : '自用短句'}<Input.TextArea autoSize value={fields.private_note} maxLength={200} onChange={e => change('private_note', e.target.value)} /></label>
    {error && <Alert type="error" message={error} />}
    <Button type="primary" loading={busy} disabled={!Object.values(fields).some(v => v.trim()) && !proposed.length} onClick={() => void save()}>保存{grant ? '本次反馈' : '私有随记'}</Button>
  </section>;
}

function canArrangeFollowup(detail: Context | null) {
  if (!detail?.can_schedule_followup || !detail.followup_expires_at) return false;
  const expiry = detail.followup_expires_at;
  return Date.parse(/[zZ]|[+-]\d\d:\d\d$/.test(expiry) ? expiry : expiry + 'Z') > Date.now();
}

export default function TechnicianCustomersWorkbench({ followupsEnabled = false }: { followupsEnabled?: boolean } = {}) {
  const navigate = useNavigate();
  const [params, setParams] = useSearchParams();
  const compose = params.get('compose') === '1';
  const [home, setHome] = useState<Home | null>(null);
  const [sharedFailed, setSharedFailed] = useState(false);
  const [excerpts, setExcerpts] = useState<Excerpt[]>([]);
  const [selected, setSelected] = useState<Grant | null>(null);
  const [savedGrantId, setSavedGrantId] = useState<number>();
  const [checkingFollowup, setCheckingFollowup] = useState(false);
  const [detail, setDetail] = useState<Context | null>(null);
  const [improvement, setImprovement] = useState<number>();
  const [privateMode, setPrivateMode] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [busy, setBusy] = useState(false);
  const active = useRef(true);
  const request = useRef(0);
  const issuing = useRef(false);
  const issueKeys = useRef<Record<string, string>>({});

  const refresh = useCallback(async () => {
    const seq = ++request.current;
    try {
      const data = await feedbackApi.home();
      if (!active.current || seq !== request.current) return;
      setHome(data); setError('');
    } catch (e) {
      if (active.current && seq === request.current) { setHome(null); setExcerpts([]); setError(errorText(e)); }
      return;
    }
    try {
      const shared = await feedbackApi.excerpts();
      if (active.current && seq === request.current) { setExcerpts(shared); setSharedFailed(false); }
    } catch {
      if (active.current && seq === request.current) { setExcerpts([]); setSharedFailed(true); }
    }
  }, []);
  useEffect(() => {
    active.current = true; void refresh();
    const check = () => { if (!document.hidden) void refresh(); };
    window.addEventListener('focus', check); document.addEventListener('visibilitychange', check);
    return () => { active.current = false; ++request.current; window.removeEventListener('focus', check); document.removeEventListener('visibilitychange', check); };
  }, [refresh]);
  const id = selected?.id ?? savedGrantId;
  const currentGrant = useRef(id);
  currentGrant.current = id;
  useEffect(() => {
    setDetail(null);
    if (!id) return;
    let live = true; let sequence = 0;
    const check = async () => {
      if (document.hidden) return;
      const seq = ++sequence;
      try { const value = await feedbackApi.context(id); if (live && seq === sequence) setDetail(value); }
      catch (e) { if (live && seq === sequence) { setDetail(null); setError(errorText(e)); } }
    };
    void check();
    const timer = window.setInterval(() => void check(), 8000);
    window.addEventListener('focus', check);
    return () => { live = false; window.clearInterval(timer); window.removeEventListener('focus', check); };
  }, [id, savedGrantId]);

  function reset(write = false) { setSelected(null); setSavedGrantId(undefined); setDetail(null); setPrivateMode(false); setImprovement(undefined); setError(''); setParams(write ? { compose: '1' } : {}); }
  async function open(phase: 'before' | 'after', occupancy?: number) {
    if (issuing.current) return;
    issuing.current = true; setBusy(true); setNotice(''); setError('');
    const label = occupancy ? 'service-' + occupancy : 'offline-' + phase;
    issueKeys.current[label] ||= requestKey();
    try {
      const grant = await feedbackApi.issue(issueKeys.current[label], phase, occupancy);
      if (active.current) { setSavedGrantId(undefined); setSelected(grant); setPrivateMode(false); delete issueKeys.current[label]; setParams({ compose: '1' }); }
    } catch (e) { if (active.current) setError(errorText(e)); }
    finally { issuing.current = false; if (active.current) setBusy(false); }
  }
  function saved() {
    const grantId = selected?.id;
    reset();
    if (followupsEnabled && grantId) setSavedGrantId(grantId);
    setNotice('已保存，可在本人近期记录中查看。');
    void refresh();
  }
  async function arrangeFollowup() {
    if (!followupsEnabled || !id || checkingFollowup) return;
    setCheckingFollowup(true);
    try {
      const fresh = await feedbackApi.context(id);
      if (!active.current || currentGrant.current !== id) return;
      setDetail(fresh);
      if (canArrangeFollowup(fresh)) navigate('/followups?grant=' + id);
      else setError('本次联系授权已不可用。');
    } catch (e) {
      if (active.current && currentGrant.current === id) { setDetail(null); setError(errorText(e)); }
    } finally { if (active.current) setCheckingFollowup(false); }
  }
  const serviceList = home?.services.map(service => <Button key={service.occupancy_id} disabled={busy}
    onClick={() => void open(service.ended ? 'after' : 'before', service.occupancy_id)}>
    {service.nickname} · {localTime(service.at)} · {service.ended ? '已完成' : '服务中'}</Button>);
  const state = detail?.status ?? selected?.status;
  const qr = selected?.token && !detail?.confirmed && (state === 'pending' || state === 'authorized')
    ? new URL('/?view=service-confirm#' + selected.token, window.location.origin).href : null;
  return <section className="tech-feedback" aria-label="顾客与服务反馈"><header><h1>{compose ? '记服务反馈' : '顾客要点'}</h1>
    <Button type={compose ? 'text' : 'primary'} onClick={() => { reset(!compose); setNotice(''); }}>{compose ? '返回本人记录' : '记服务反馈'}</Button></header>
    {notice && <Alert type="success" message={notice} />}
    {followupsEnabled && detail?.id === id && canArrangeFollowup(detail) &&
      <Button loading={checkingFollowup} onClick={() => void arrangeFollowup()}>约定回访</Button>}
    {error && <Alert type="error" message={error} action={<Button onClick={() => void refresh()}>重试</Button>} />}
    {!home && !error && <p role="status">正在读取本人服务…</p>}
    {home && compose && !selected && !privateMode && <>
      {Boolean(serviceList?.length) && <section className="tech-feedback-card"><h2>本人已核验的服务</h2>{serviceList}</section>}
      <section className="tech-feedback-card feedback-in-person"><h2>本次线下服务</h2>
        <p>选好时机，给顾客本人扫码确认。顾客可以谢绝。</p>
        <Button disabled={busy} onClick={() => void open('before')}><strong>服务前</strong>出示确认码</Button>
        <Button disabled={busy} onClick={() => void open('after')}><strong>服务后</strong>扫码补记反馈</Button></section>
      <Button type="text" disabled={busy} onClick={() => setPrivateMode(true)}>未获授权，只记个人随记</Button></>}
    {home && privateMode && <NoteForm grant={null} reviewId={improvement} options={{}} onSaved={saved} />}
    {home && selected && <><section className="tech-feedback-card"><h2>{selected.source === 'formal' ? '本人正式服务' : '本次线下服务'}</h2>
      {qr && <><QRCode value={qr} size={176} /><p>给顾客本人扫码，确认码有效至 {localTime(selected.token_expires_at)}。</p></>}
      {state === 'expired' && <p>此码已过期，返回上一层可重新出示确认码。</p>}
      {state === 'pending' && <p role="status">等候顾客确认。顾客可以谢绝并照常接受服务。</p>}
      {(state === 'declined' || state === 'revoked') && <p>顾客已谢绝或撤回，本次仅可另记无身份私有随记。</p>}
      {detail?.handoffs.map((h, i) => <p key={i}>{h.label} <small>顾客确认于 {localTime(h.confirmed_at)}</small></p>)}
      {detail && state === 'authorized' && !detail.handoffs.length && <p>{detail.can_read_previous ? '暂无有效交接要点，可先询问顾客。' : '本次可补记反馈。'}</p>}
    </section>
      {state === 'authorized' && detail && (detail.note ? <section className="tech-feedback-card"><h2>本次已保存</h2><p>{[detail.note.customer_request, detail.note.action, detail.note.response].filter(Boolean).join(' · ')}</p>
        {!!detail.note.proposed.length && <p>{detail.note.reviewed ? '顾客已核对交接项。' : '待顾客在自己手机上确认交接项。'}</p>}</section>
        : <NoteForm key={selected.id} grant={selected} options={home.options} onSaved={saved} />)}
      <Button onClick={() => { setSelected(null); setDetail(null); }}>选择其他记录方式</Button></>}
    {home && !compose && <><Link to="/history">查看本人正式服务历史</Link>{Boolean(home.grants.some(g => g.status === 'authorized')) && <section className="tech-feedback-card"><h2>本人近期顾客</h2>
      {home.grants.filter(g => g.status === 'authorized').map(g => <Button key={g.id} onClick={() => { setSavedGrantId(undefined); setSelected(g); setParams({ compose: '1' }); }}>{g.nickname || '本次顾客'} · {g.source === 'formal' ? '正式服务' : '线下确认'} · {g.phase === 'before' ? '服务前' : '服务后'}</Button>)}</section>}
      {sharedFailed && <p role="status">店长分享的反馈暂未读取。<Button type="link" onClick={() => void refresh()}>重试</Button></p>}
      {!!excerpts.length && <section className="tech-feedback-card"><h2>店长确认分享的反馈</h2>{excerpts.map((entry, i) => <p key={i}>{entry.project} · {entry.action} <Button onClick={() => { reset(true); setImprovement(entry.review_id); setPrivateMode(true); }}>记下次准备怎么改</Button></p>)}</section>}
      <section className="tech-feedback-card"><h2>本人近期记录</h2>{home.notes.length ? home.notes.map(n => <article key={n.id}><strong>{n.grant_id ? '本次服务反馈' : '本人私有随记'}</strong><small>{localTime(n.created_at)}</small>
        <p>{[n.customer_request, n.action, n.response, n.private_note].filter(Boolean).join(' · ')}</p>{!!n.proposed.length && <small>{n.reviewed ? '顾客已核对交接项' : '待顾客确认交接项'}</small>}</article>) : <p>暂无本人反馈记录。</p>}</section></>}
  </section>;
}
