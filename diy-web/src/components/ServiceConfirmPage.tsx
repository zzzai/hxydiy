import { useCallback, useEffect, useRef, useState } from 'react';
import { clearCustomerAuth, readCustomerAuth, type CustomerAuth } from '../customerAuth';
import RecordLoginDialog from './RecordLoginDialog';
import './service-confirm.css';

type Grant = { id: number; store_name: string; technician_name: string; source: string; phase: string; status: string;
  confirmed: boolean; followup_channel: string | null; followup_expires_at: string | null; record_expires_at: string | null;
  proposed: string[]; approved: string[]; options: Record<string, string> };
type Channel = '' | 'phone' | 'in_person';
const dimensions: Record<string, string> = { quiet: '沟通', chat: '沟通', lighter: '力度', warmer: '温度', cooler: '温度', ask_first: '开始前确认' };
function dateText(value: string | null) { if (!value) return ''; return new Date(/[zZ]|[+-]\d\d:\d\d$/.test(value) ? value : value + 'Z').toLocaleString('zh-CN', { month: 'numeric', day: 'numeric', hour: '2-digit', minute: '2-digit', hour12: false }); }

async function api<T>(path: string, token: string | undefined, method = 'GET', data?: unknown): Promise<T> {
  const res = await fetch('/api/v1/service-confirm/' + path, { method, cache: 'no-store',
    headers: { ...(token ? { Authorization: 'Bearer ' + token } : {}), ...(data ? { 'Content-Type': 'application/json' } : {}) },
    ...(data ? { body: JSON.stringify(data) } : {}) });
  const body = await res.json();
  if (!res.ok) { const e = new Error(typeof body.detail === 'string' ? body.detail : body.detail?.message || '暂时无法完成，请重试'); e.name = String(res.status); throw e; }
  return body as T;
}

export default function ServiceConfirmPage() {
  const [code] = useState(() => window.location.hash.slice(1));
  const [auth, setAuth] = useState<CustomerAuth | null>(() => readCustomerAuth());
  const [login, setLogin] = useState(false);
  const [items, setItems] = useState<Grant[]>([]);
  const [selected, setSelected] = useState<Grant | null>(null);
  const [choice, setChoice] = useState<string[]>([]);
  const [channel, setChannel] = useState<Channel>('');
  const [before, setBefore] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const inflight = useRef(false);
  const active = useRef(true);
  const seq = useRef(0);
  const view = (row: Grant | null) => { setSelected(row); setChoice(row?.approved || []); setBefore(false); setChannel(''); };
  const handleError = useCallback((e: unknown) => {
    if (e instanceof Error && e.name === '401') {
      clearCustomerAuth(); setAuth(null); setLogin(true); setItems([]); view(null);
    }
    setError(e instanceof Error ? e.message : '暂时无法完成，请重试');
  }, []);
  const load = useCallback(async () => {
    const request = ++seq.current;
    try {
      if (code) {
        const result = await api<Grant>('code/' + encodeURIComponent(code), auth?.token);
        if (active.current && request === seq.current) view(result);
      } else if (auth) {
        const result = await api<{ items: Grant[] }>('mine', auth.token);
        if (active.current && request === seq.current) {
          setItems(result.items);
          setSelected(prev => prev ? result.items.find(g => g.id === prev.id) || null : null);
        }
      }
      if (active.current && request === seq.current) setError('');
    } catch (e) { if (active.current && request === seq.current) { view(null); setItems([]); handleError(e); } }
    finally { if (active.current && request === seq.current) setLoading(false); }
  }, [code, auth, handleError]);
  useEffect(() => { active.current = true; setLoading(true); void load();
    return () => { active.current = false; ++seq.current; }; }, [load]);
  async function submit(path: string, method: string, body?: unknown) {
    if (!auth) { setLogin(true); return; }
    if (inflight.current) return;
    inflight.current = true; setBusy(true); setError(''); setNotice('');
    try {
      const result = await api<Grant>(path, auth.token, method, body);
      if (!active.current) return;
      if (result.status === 'declined' || result.status === 'revoked') {
        setNotice(result.status === 'declined' ? '已谢绝本次记录，可以照常接受服务。' : '已撤回，本次交接与回访均已停止。');
        view(null); setItems(prev => prev.filter(x => x.id !== selected?.id));
      } else {
        view(result); setItems(prev => prev.map(x => x.id === result.id ? result : x));
        setNotice('已保存您的选择。');
      }
    } catch (e) { if (active.current) handleError(e); }
    finally { inflight.current = false; if (active.current) setBusy(false); }
  }
  const fresh = selected && !selected.confirmed && Boolean(code) && selected.status !== 'revoked';
  const approved = selected?.status === 'authorized' && selected.confirmed;
  return <main className="service-confirm"><header><a href="/?view=profile" aria-label="返回我的">返回我的</a><h1>{code ? '本次服务记录' : '我的服务授权'}</h1></header>
    {loading && <p role="status">正在读取…</p>}{notice && <p role="status">{notice}</p>}{error && <div role="alert">{error} <button onClick={() => void load()}>重新读取</button></div>}
    {selected?.status === 'withdrawal_only' && <section><h2>本店记录已暂停开放</h2><button disabled={busy} onClick={() => void submit('mine/' + selected.id + '/revoke', 'POST')}>撤回本次记录授权</button></section>}
    {selected && selected.status !== 'withdrawal_only' && <section><h2>{selected.store_name}</h2><p>{selected.technician_name} · {selected.source === 'formal' ? '本次正式服务' : '本次线下服务'}</p>
      {fresh && <><p>同意后，这位技师可记录本次要求、调整和反馈，补记至 {dateText(selected.record_expires_at)}。本人私记仅技师自己可见。</p>
        {selected.phase === 'before' && <label><input type="checkbox" checked={before} onChange={e => setBefore(e.target.checked)} />服务尚未开始，允许这位技师查看我在本店确认过的有效要点</label>}
        <p>涉及下次服务的要点由您逐项确认，确认后 90 天内仅本店下一位获准服务者可见。</p>
        <label><input type="checkbox" checked={Boolean(channel)} onChange={e => setChannel(e.target.checked ? 'in_person' : '')} />允许本店工作人员在 7 天内就这次服务回访</label>
        {channel && <label>我允许的方式<select value={channel} onChange={e => setChannel(e.target.value as Channel)}><option value="in_person">下次到店当面问</option><option value="phone">致电我已验证的账号手机号</option></select></label>}
        <button className="primary" disabled={busy} onClick={() => void submit('code/' + code, 'POST', { decision: 'accept', phase: before ? 'before' : 'after', followup_channel: channel || null })}>{auth ? '同意本次服务记录' : '会员登录后确认'}</button>
        <button disabled={busy} onClick={() => auth ? void submit('code/' + code, 'POST', { decision: 'decline' }) : (view(null), setNotice('您可以照常接受服务，未确认的码会自动失效。'))}>谢绝本次记录</button></>}
      {approved && <><p>本次记录已确认。{selected.followup_channel ? '回访有效至 ' + dateText(selected.followup_expires_at) + '。' : '未允许本次回访。'}</p>
        {selected.proposed.length ? <><h3>可留给下次本店服务的要点</h3>
          {Array.from(new Set(selected.proposed.map(v => dimensions[v]))).map(dim => <label key={dim}>{dim}<select value={choice.find(v => dimensions[v] === dim) || ''} onChange={event => {
            const value = event.currentTarget.value;
            setChoice(prev => [...prev.filter(v => dimensions[v] !== dim), ...(value ? [value] : [])]);
          }}>
            <option value="">不交接这项</option>{Object.entries(selected.options).filter(([v]) => dimensions[v] === dim).map(([v, label]) => <option key={v} value={v}>{label}</option>)}
          </select><small>技师提议：{selected.proposed.filter(v => dimensions[v] === dim).map(v => selected.options[v]).join('、')}</small></label>)}
          <button className="primary" disabled={busy} onClick={() => void submit('mine/' + selected.id + '/handoff', 'PUT', { values: choice })}>确认或更正我的选择</button></> :
          <><p>目前没有待确认的交接项，可稍后从「我的服务授权」查看。</p><button onClick={() => void load()}>刷新要点</button></>}
        {selected.followup_channel && <button disabled={busy} onClick={() => void submit('mine/' + selected.id + '/followup', 'DELETE')}>停止本次回访</button>}
        <button disabled={busy} onClick={() => void submit('mine/' + selected.id + '/revoke', 'POST')}>撤回本次记录授权</button></>}
      {selected.status === 'revoked' && <p>授权已撤回。</p>}
    </section>}
    {!code && !selected && !loading && (auth ? <section><h2>我在各店确认的服务</h2>
      {items.length ? items.map(g => <button key={g.id} onClick={() => view(g)}>{g.status === 'withdrawal_only' ? '已暂停的服务记录 #' + g.id : g.store_name + ' · ' + g.technician_name} · {g.status === 'revoked' ? '已撤回' : g.confirmed ? '已确认' : '已有正式服务'}</button>) : <p>暂无服务授权。</p>}</section>
      : <button className="primary" onClick={() => setLogin(true)}>登录查看本人的授权</button>)}
    {!code && selected && <button onClick={() => { view(null); void load(); }}>返回服务列表</button>}
    <RecordLoginDialog open={login} purpose="service-consent" selectionSessionId="" selectionToken="" onClose={() => setLogin(false)} onSuccess={next => { setLogin(false); view(null); setAuth(next); }} />
  </main>;
}
