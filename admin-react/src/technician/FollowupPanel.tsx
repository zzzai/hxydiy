import { useCallback, useEffect, useRef, useState, type FormEvent, type ReactNode } from 'react';
import { appointment, channels, displayTime, fetchFollowup, FollowupRequestError, historyLabels, statuses } from './memberFollowups';
import type { Detail, FollowupPanelProps, FollowupRole, GrantEntry, List, OpeningDraft, Options } from './memberFollowups';
import { useTechnicianSession } from './useTechnicianSession';
import './member-followups.css';

type Props = FollowupPanelProps & {role: FollowupRole};
type Read<T> = {value?: T; error?: string; code?: string; readKey?: string; reload: () => void};
type Operation = {path: string; body: object; key: string; listAfter: boolean};

function useRead<T>(role: FollowupRole, token: string, path: string | null, revision: number, enabled: boolean): Read<T> {
  const [state, setState] = useState<Omit<Read<T>, 'reload'>>({});
  const [attempt, setAttempt] = useState(0);
  const current = useTechnicianSession();
  const readKey = JSON.stringify([path, revision, attempt]);
  useEffect(() => {
    if (path === null || !enabled) {setState({}); return;}
    const controller = new AbortController();
    setState({readKey});
    void fetchFollowup<T>(role, token, path, {signal: controller.signal}).then(value => {
      if (!controller.signal.aborted && current()) setState({readKey, value});
    }).catch(error => {
      if (!controller.signal.aborted && current()) setState({readKey, error: error.message || '连接失败，请重试', code: error.code});
    });
    return () => controller.abort();
  }, [role, token, path, readKey, enabled, current]);
  return {...(enabled && state.readKey === readKey ? state : {}), reload: () => setAttempt(a => a + 1)};
}

function ReadState({read, loading = '正在加载回访…'}: {read: Read<unknown>; loading?: string}) {
  if (read.error) return <p role="alert">{read.error} <button type="button" onClick={read.reload}>重试</button></p>;
  return <p role="status">{loading}</p>;
}

function CreateForm({options, search, submit, disabled, fixed}: {
  options: Read<Options>; search: (word: string) => void; submit: (body: object) => void; disabled: boolean; fixed?: Options['grants'][number];
}) {
  const [word, setWord] = useState('');
  const [grantId, setGrantId] = useState(fixed ? String(fixed.id) : '');
  const [topic, setTopic] = useState('');
  const [reason, setReason] = useState('');
  const [when, setWhen] = useState('');
  const selected = fixed || options.value?.grants.find(g => g.id === Number(grantId));
  function save(event: FormEvent) {
    event.preventDefault();
    if (selected && reason.trim() && when) submit({grant_id: selected.id, reason: reason.trim(), due_at: appointment(when), ...(topic ? {reason_topic:topic} : {})});
  }
  return <section><h3>建立回访约定</h3>
    {!fixed && <form onSubmit={e => {e.preventDefault(); setGrantId(''); search(word.trim());}} className="fu-search">
      <label>查找已授权的服务<input value={word} onChange={e => setWord(e.target.value)} placeholder="顾客昵称或完整手机号" maxLength={64}/></label>
      <button type="submit" disabled={disabled}>查找</button>
    </form>}
    <form onSubmit={save}><fieldset disabled={disabled}>
      {fixed ? <p><strong>{fixed.label}</strong> · {displayTime(fixed.confirmed_at)} 确认的服务</p> : options.value ? options.value.grants.length ? <label>本次服务
        <select value={grantId} onChange={e => setGrantId(e.target.value)} required>
          <option value="">选择顾客本次授权的服务</option>
          {options.value.grants.map(g => <option key={g.id} value={g.id}>{g.label} · {displayTime(g.confirmed_at)} · {channels[g.channel]}</option>)}
        </select></label> : <p>没有找到可用于新约定的服务授权。</p> : <ReadState read={options} loading="正在查找服务授权…"/>}
      {selected && <p className="fu-meta">可通过{channels[selected.channel]}联系，有效至 {displayTime(selected.expires_at)}。</p>}
      <label>回访主题（选填）<select value={topic} onChange={e => setTopic(e.target.value)}>
        <option value="">其他或未约定主题</option><option value="pressure">力度</option><option value="temperature">温度</option>
        <option value="communication">沟通方式</option></select></label>
      <label>约定什么事<textarea value={reason} onChange={e => setReason(e.target.value)} maxLength={200} required/></label>
      <label>约定时间（北京时间）<input type="datetime-local" value={when} onChange={e => setWhen(e.target.value)} required/></label>
      <button className="fu-primary" disabled={!selected || !reason.trim() || !when}>建立约定</button>
    </fieldset></form></section>;
}

function TaskDetail({item, role, token, submit, disabled}: {
  item: Detail; role: FollowupRole; token: string; disabled: boolean;
  submit: (path: string, body: object, listAfter?: boolean) => void;
}) {
  const [opening, setOpening] = useState(item.opening || '');
  const [draft, setDraft] = useState<OpeningDraft | null>(null);
  const [draftError, setDraftError] = useState('');
  const [draftBusy, setDraftBusy] = useState(false);
  const draftRequest = useRef<AbortController | null>(null);
  const current = useTechnicianSession();
  useEffect(() => () => {draftRequest.current?.abort();}, []);
  async function prepareDraft() {
    if (draftRequest.current || !current()) return;
    const controller = new AbortController();
    draftRequest.current = controller;
    setDraftBusy(true); setDraftError(''); setDraft(null);
    try {
      const next = await fetchFollowup<OpeningDraft>(role, token, '/' + item.id + '/draft',
        {body: {version: item.version}, signal: controller.signal});
      if (!controller.signal.aborted && current()) setDraft(next);
    } catch (e) {
      if (!controller.signal.aborted && current()) setDraftError((e as Error).message || '暂时无法准备开场，请重试');
    } finally {
      draftRequest.current = null;
      if (!controller.signal.aborted && current()) setDraftBusy(false);
    }
  }
  const [outcome, setOutcome] = useState('');
  const [note, setNote] = useState('');
  const [next, setNext] = useState('');
  const [transfer, setTransfer] = useState(false);
  const [target, setTarget] = useState('');
  const [why, setWhy] = useState('');
  const options = useRead<Options>(role, token, role === 'manager' && transfer ? '/assignees' : null, item.version, true);
  const active = item.available && (item.status === 'pending' || item.status === 'awaiting_reply');
  const canSchedule = outcome === 'not_reached' || outcome === 'awaiting_reply' || outcome === 'replied';
  const path = '/' + item.id;
  return <section>
    <h3>{item.member_label}</h3><p className="fu-reason">{item.reason}</p>
    <p>{statuses[item.status]} · 负责人 {item.owner_label}</p>
    {item.due_at && <p>{item.last_contact_result === 'not_reached' ? '稍后跟进' : '约定时间'} {displayTime(item.due_at)}</p>}
    {active && item.channel && <p>获准渠道 · {channels[item.channel]} {item.owned && item.contact &&
      <a href={'tel:' + item.contact}>{item.contact}</a>}</p>}
    {active && item.owned && <form onSubmit={e => {
      e.preventDefault();
      if (outcome) submit(path + '/result', {version: item.version, outcome, note: note.trim(), next_at: canSchedule ? appointment(next) : null}, true);
    }}><fieldset disabled={disabled}>
      {item.opening && <label>开场参考（可改）<textarea value={opening} onChange={e => setOpening(e.target.value)} maxLength={300}/></label>}
      <button type="button" onClick={() => void prepareDraft()} disabled={draftBusy}>
        {draftBusy ? '正在准备开场…' : '用 AI 准备开场和问题'}</button>
      {draftError && <p role="alert">{draftError}</p>}
      {draft && <div aria-live="polite">
        <h4>{draft.source === 'ai' ? 'AI 起草' : draft.source === 'pending' ? '草稿正在生成，可先用这两句' : '通用开场和问题'}</h4>
        <p>{draft.opening}</p><p>{draft.question}</p>
        <button type="button" onClick={() => setOpening(draft.opening + draft.question)}>采用到开场参考</button>
      </div>}
      <label>本次结果<select required value={outcome} onChange={e => setOutcome(e.target.value)}>
        <option value="">选择联系结果</option><option value="not_reached">未联系上，稍后跟进</option><option value="awaiting_reply">已联系待回复</option>
        <option value="replied">已回复</option><option value="closed">无需再联系，结束本次约定</option>
        <option value="do_not_contact">顾客要求本店不再联系</option></select></label>
      {outcome === 'do_not_contact' && <p>保存后，本店对这位顾客的其他回访和提醒也会停止。</p>}
      <label>结果说明（选填）<textarea value={note} onChange={e => setNote(e.target.value)} maxLength={500}/></label>
      {canSchedule && <label>{outcome === 'not_reached' ? '下次跟进提醒' : '下次已约时间'}（选填，北京时间）<input type="datetime-local" value={next} onChange={e => setNext(e.target.value)}/></label>}
      <button className="fu-primary" disabled={!outcome}>保存结果</button>
    </fieldset></form>}
    {active && (role === 'manager' || item.owned) && <div className="fu-transfer">
      <button type="button" onClick={() => setTransfer(v => !v)} disabled={disabled}>{role === 'manager' ? '调整负责人' : '移交本店店长'}</button>
      {transfer && <form onSubmit={e => {
        e.preventDefault();
        if (!why.trim()) return;
        if (role === 'manager') submit(path + '/assign', {version: item.version, staff_id: Number(target), reason: why.trim()}, true);
        else submit(path + '/handoff', {version: item.version, reason: why.trim()}, true);
      }}><fieldset disabled={disabled}>
        {role === 'manager' && (options.value ? <label>新负责人<select value={target} required onChange={e => setTarget(e.target.value)}>
          <option value="">选择本店员工</option>{options.value.staff.map(s =>
            <option key={s.id} value={s.id}>{s.label} · {s.role === 'manager' ? '店长' : '技师'}</option>)}</select></label> : <ReadState read={options}/>)}
        <label>交接原因<textarea value={why} required maxLength={200} onChange={e => setWhy(e.target.value)}/></label>
        <button disabled={!why.trim() || (role === 'manager' && !target)}>确认交接</button>
      </fieldset></form>}
    </div>}
    <h4>处理记录</h4><ol className="fu-history">{item.history.map((e, i) =>
      <li key={i}>{historyLabels[e.kind] || e.kind} {e.actor_label && <span>· {e.actor_label}</span>}
        <small>{displayTime(e.created_at)}</small>{e.note && <p>{e.note}</p>}
        {e.next_at && <small>{e.kind === 'not_reached' ? '下次提醒' : '约定'} {displayTime(e.next_at)}</small>}</li>)}</ol>
  </section>;
}

function Workspace({role, token, taskId, deliveryId, grantId, compact}: Props) {
  const [chosen, setChosen] = useState(deliveryId ? '/notices/' + encodeURIComponent(deliveryId) : taskId ? '/' + encodeURIComponent(taskId) : '');
  const [entryId, setEntryId] = useState(grantId);
  const [create, setCreate] = useState(Boolean(grantId && !taskId && !deliveryId && !compact));
  const [keyword, setKeyword] = useState('');
  const [offset, setOffset] = useState(0);
  const [revision, setRevision] = useState(0);
  const [visible, setVisible] = useState(!document.hidden);
  const [busy, setBusy] = useState(false);
  const [uncertain, setUncertain] = useState(false);
  const [error, setError] = useState('');
  const [message, setMessage] = useState('');
  const sending = useRef(false);
  const pending = useRef<Operation | null>(null);
  const current = useTechnicianSession();
  useEffect(() => {
    const hide = () => setVisible(false);
    const show = () => {setVisible(!document.hidden); setRevision(v => v + 1);};
    const visibility = () => document.hidden ? hide() : show();
    document.addEventListener('visibilitychange', visibility);
    window.addEventListener('pageshow', show); window.addEventListener('pagehide', hide);
    return () => {document.removeEventListener('visibilitychange', visibility);
      window.removeEventListener('pageshow', show); window.removeEventListener('pagehide', hide);};
  }, []);
  const listQuery = (compact ? '?due_only=true' : '?offset=' + offset) + (role === 'manager' ? '&read_only=true' : '');
  const list = useRead<List>(role, token, !create && !chosen ? listQuery : null, revision, visible);
  const readDetail = chosen && role === 'manager' && !chosen.startsWith('/notices/') ? chosen + '?read_only=true' : chosen;
  const detail = useRead<Detail>(role, token, readDetail || null, revision, visible);
  const entry = useRead<GrantEntry>(role, token, create && entryId ? '/grants/' + entryId : null, revision, visible);
  const options = useRead<Options>(role, token, create && !entryId
    ? '/options?keyword=' + encodeURIComponent(keyword) : null, revision, visible);
  const goList = () => {setEntryId(undefined); setChosen(''); setCreate(false); setOffset(0); setKeyword(''); setError(''); setUncertain(false);};
  const perform = useCallback(async (op: Operation) => {
    if (sending.current || !current()) return;
    sending.current = true;
    pending.current = op;
    setBusy(true); setError(''); setMessage('');
    try {
      await fetchFollowup(role, token, op.path, {body: op.body, key: op.key});
      if (!current()) return;
      pending.current = null; setUncertain(false);
      if (op.listAfter) goList();
      setMessage('已保存'); setRevision(v => v + 1);
    } catch (problem) {
      if (!current()) return;
      const unknown = !(problem instanceof FollowupRequestError) || problem.uncertain;
      setUncertain(unknown);
      setError(unknown ? '尚未收到提交回执，请重试本次提交。' : (problem as Error).message);
      if (!unknown) pending.current = null;
    } finally {
      sending.current = false;
      if (current()) setBusy(false);
    }
  }, [current, role, token]);
  function submit(path: string, body: object, listAfter = true) {
    if (pending.current || sending.current) return;
    void perform({path, body, listAfter, key: globalThis.crypto?.randomUUID?.() || `followup-${Date.now()}-${Math.random().toString(16).slice(2)}`});
  }
  if (!visible) return null;
  const first = list.value?.items[0];
  if (compact) {
    if (list.code === 'FOLLOWUP_DISABLED') return null;
    if (list.error) return <div className="fu-panel"><ReadState read={list}/></div>;
    if (!first) return null;
    return <section className="fu-panel fu-compact"><h3>到期回访 · {first.member_label}</h3>
      <p>{first.reason}</p><p className="fu-meta">{displayTime(first.due_at)} · {first.channel && channels[first.channel]}</p>
      <a className="fu-action" href={'/technician/followups?task=' + encodeURIComponent(first.id)}>打开回访</a></section>;
  }
  let content: ReactNode;
  if (create && entryId && !entry.value) content = <ReadState read={entry}/>;
  else if (create && entry.value?.state === 'assigned') content = <p>这次服务已有回访约定，由原店负责人处理。</p>;
  else if (create && entry.value?.state === 'existing') {
    const existingId = entry.value.task_id;
    content = <section><h3>这次服务已有回访约定</h3><button onClick={() => {setCreate(false);setChosen('/' + existingId);}}>打开已有约定</button></section>;
  } else if (create) content = <CreateForm options={options} fixed={entry.value?.state === 'available' ? entry.value.grant : undefined} search={setKeyword} submit={body => submit('', body)} disabled={busy || uncertain}/>;
  else if (chosen) content = detail.value ? <TaskDetail key={detail.value.id + ':' + detail.value.version}
    role={role} item={detail.value} token={token} submit={submit} disabled={busy || uncertain}/> : <ReadState read={detail}/>;
  else content = <section><h2>{role === 'manager' ? '本店回访' : '我的回访'}</h2>
    <button className="fu-action" onClick={() => {setCreate(true); setMessage('');}}>建立回访约定</button>
    {list.value ? list.value.items.length ? <ul className="fu-list">{list.value.items.map(item =>
      <li key={item.id}>{item.available ? <button type="button" onClick={() => {setChosen('/' + item.id); setMessage('');}}>
        <strong>{item.member_label} · {statuses[item.status]}</strong><span>{item.reason}</span>
        <small>{item.due_at && displayTime(item.due_at) + ' · '}{item.owner_label}</small></button> :
        <p>联系授权已结束 · {item.owner_label}</p>}</li>)}</ul> :
      <p>{role === 'manager' ? '本店还没有回访约定。' : '暂时没有分给你的回访。'}</p> : <ReadState read={list}/>}
    <div className="fu-pages">{offset > 0 && <button onClick={() => setOffset(n => Math.max(0, n - 40))}>上一页</button>}
      {list.value?.next_offset != null && <button onClick={() => setOffset(list.value!.next_offset!)}>下一页</button>}</div>
  </section>;
  return <div className="fu-panel">
    {(create || chosen) && <button disabled={busy || uncertain} onClick={goList}>返回回访列表</button>}
    {message && <p role="status">{message}</p>}
    {error && <div role="alert">{error} {uncertain && pending.current
      ? <button disabled={busy} onClick={() => pending.current && void perform(pending.current)}>重试本次提交</button>
      : <button onClick={() => {setError(''); setRevision(v => v + 1);}}>刷新核对</button>}</div>}
    {content}
  </div>;
}

export default function FollowupPanel(props: Props) {
  return <Workspace key={[props.role, props.token, props.scopeKey, props.deliveryId, props.taskId, props.grantId, props.compact].join('|')} {...props}/>;
}
