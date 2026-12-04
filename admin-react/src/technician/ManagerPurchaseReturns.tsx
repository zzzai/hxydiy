import { useCallback, useEffect, useRef, useState } from 'react';
import { client, getStaff } from '../api';
import { requestErrorMessage } from '../requestError';
import ManagerPurchaseReceipt, { type LocalReceiving, type Shipment } from './ManagerPurchaseReceipt';
import { qty, stockRequestId } from './managerInventory';
import { useTechnicianSession } from './useTechnicianSession';

type ReturnEvent = { kind: 'handoff' | 'warehouse'; at: string; packs: string; document: string | null };
type ReturnLine = {
  code: string; unit: string; received_packs: string; handed_packs: string; warehouse_packs: string;
  in_transit_packs: string; remaining_packs: string; blocked_reason: string | null; events: ReturnEvent[];
};
type Progress = {
  store_id: number; purchase_id: string; order_number: string; as_of: string | null; source_ready: boolean;
  shipments: { shipment_id: string; lines: ReturnLine[] }[];
  unmatched?: { document: string; shipment_id: string | null; code: string | null; reason: string }[];
};
type Handoff = { store_id: number; request_id: string; shipment_id: string; code: string; unit: string; packs: string };
type Scope = { storeId: number; staffId: number; purchaseId: string };
type Props = Scope & {
  orderNumber: string; storageKey: string; shipments: Shipment[]; receiving?: Record<string, LocalReceiving>;
  onStocked: () => void; onHandoff: () => void;
};

const returnPath = (purchaseId: string) => '/admin/v2/manager/supply/purchases/' + encodeURIComponent(purchaseId) + '/returns';
const lineKey = (code: string, unit: string) => JSON.stringify([code, unit]);
const timeFormat = new Intl.DateTimeFormat('zh-CN', {
  timeZone: 'Asia/Shanghai', year: 'numeric', month: 'numeric', day: 'numeric', hour: '2-digit', minute: '2-digit', hourCycle: 'h23',
});
function time(value: string | null) {
  const timestamp = value && Date.parse(value);
  return typeof timestamp === 'number' && Number.isFinite(timestamp) ? timeFormat.format(timestamp) : '暂无记录';
}
function sameManager(storeId: number, staffId: number) {
  const staff = getStaff();
  return staff?.role === 'manager' && staff.id === staffId && staff.store_id === storeId;
}

function savedHandoff(key: string, storeId: number, shipmentId: string): Handoff | null {
  const value: Handoff | null = JSON.parse(localStorage.getItem(key) || 'null');
  if (value && (value.store_id !== storeId || value.shipment_id !== shipmentId || !value.code || !value.unit ||
      !/^[0-9a-f-]{36}$/i.test(value.request_id) || !/^\d+(?:\.\d{1,4})?$/.test(value.packs) || !(Number(value.packs) > 0))) {
    throw new Error('Invalid saved handoff');
  }
  return value;
}

function ReturnBatch({storeId, staffId, purchaseId, shipmentId, lines, names, ready, refresh, onHandoff}: Scope & {
  shipmentId: string; lines: ReturnLine[]; names: Map<string, string>; ready: boolean; refresh: () => Promise<void>; onHandoff: () => void;
}) {
  const key = 'hxy.manager.return.v1.' + JSON.stringify([staffId, storeId, purchaseId, shipmentId]);
  const [pending, setPending] = useState<Handoff | null>(() => {
    try { return savedHandoff(key, storeId, shipmentId); } catch { return null; }
  });
  const [selection, setSelection] = useState('');
  const [editing, setEditing] = useState(false);
  const [packs, setPacks] = useState('');
  const [message, setMessage] = useState('');
  const [busy, setBusy] = useState(false);
  const current = useTechnicianSession();
  const running = useRef(false);
  const selected = pending ? lineKey(pending.code, pending.unit) : selection;
  const line = lines.find(item => lineKey(item.code, item.unit) === selected) || (!pending ? lines[0] : undefined);
  const available = ready && !!line && !line.blocked_reason && Number(line.remaining_packs) > 0;
  const units = packs.trim();
  const valid = /^\d+(?:\.\d{1,4})?$/.test(units) && Number(units) > 0 && !!line && Number(units) <= Number(line.remaining_packs);
  const title = (code: string, unit: string) => names.get(lineKey(code, unit)) || code;

  useEffect(() => {
    const changed = (event: StorageEvent) => {
      if (event.key === key) {
        try { setPending(savedHandoff(key, storeId, shipmentId)); } catch { setMessage('本机交接记录无法读取，请核对原记录。'); }
        setEditing(false); setPacks(''); void refresh();
      }
    };
    window.addEventListener('storage', changed);
    return () => window.removeEventListener('storage', changed);
  }, [key, storeId, shipmentId, refresh]);

  async function handoff() {
    if (running.current || !current() || !sameManager(storeId, staffId) || !ready) return;
    if (!pending && (!editing || !available || !valid || !line)) return;
    let record: Handoff;
    try {
      const saved = savedHandoff(key, storeId, shipmentId);
      if (saved?.request_id !== pending?.request_id) {
        setPending(saved); setEditing(false); setPacks(''); void refresh(); return;
      }
      record = saved || { store_id: storeId, request_id: stockRequestId(), shipment_id: shipmentId,
        code: line!.code, unit: line!.unit, packs: units };
      localStorage.setItem(key, JSON.stringify(record));
    } catch {
      setMessage('无法保存原请求，请恢复浏览器存储后再登记。'); return;
    }
    running.current = true;
    setBusy(true); setPending(record); setEditing(false); setMessage('');
    let acknowledged = false;
    try {
      const {data} = await client.post<{state: string; request_id: string}>(returnPath(purchaseId), record, {timeout: 15000});
      if (!['recorded','already_recorded'].includes(data.state) || data.request_id !== record.request_id) throw new Error('Unconfirmed handoff');
      acknowledged = true;
      if (current() && sameManager(storeId, staffId)) {
        setMessage('已登记本店交出 ' + qty(record.packs) + ' ' + record.unit); onHandoff();
      }
    } catch (error) {
      const status = Number((error as {response?: {status?: number}}).response?.status);
      acknowledged = [403, 404, 409, 422].includes(status);
      if (current() && sameManager(storeId, staffId)) setMessage(acknowledged ?
        '本次登记未通过。' + requestErrorMessage(error) : '交接回执待核对，请用原请求重试。');
    } finally {
      if (acknowledged) {
        try {
          if (savedHandoff(key, storeId, shipmentId)?.request_id === record.request_id) localStorage.removeItem(key);
        } catch { /* A retained receipt can be checked with its original request. */ }
      }
      if (current() && sameManager(storeId, staffId)) {
        if (acknowledged) { setPending(null); setPacks(''); await refresh(); }
        setBusy(false);
      }
      running.current = false;
    }
  }

  if (!line && !pending) return null;
  return <section className="purchase-return" aria-label="本批退货交接">
    <h3>退货交接</h3>
    {lines.length > 1 && <label>本批商品<select value={line ? lineKey(line.code, line.unit) : ''}
      disabled={busy || !!pending} onChange={e => { setSelection(e.target.value); setEditing(false); setMessage(''); setPacks(''); }}>
      {!line && <option value="">上次交接的商品</option>}
      {lines.map(item => <option key={lineKey(item.code, item.unit)} value={lineKey(item.code, item.unit)}>
        {title(item.code, item.unit)} · {item.code}（{item.unit}）</option>)}
    </select></label>}
    {line && <>
      {lines.length === 1 && <strong>{title(line.code, line.unit)} <small>{line.code}</small></strong>}
      <dl className="return-quantities">
        <div><dt>本批已入库</dt><dd>{qty(line.received_packs)} {line.unit}</dd></div>
        <div><dt>本店已交出</dt><dd>{qty(line.handed_packs)} {line.unit}</dd></div>
        <div><dt>退货在途</dt><dd>{qty(line.in_transit_packs)} {line.unit}</dd></div>
        <div><dt>仓库已收回</dt><dd>{qty(line.warehouse_packs)} {line.unit}</dd></div>
      </dl>
      <p>本批还能交出 <strong>{qty(line.remaining_packs)} {line.unit}</strong></p>
      {line.events.length > 0 && <details className="return-events"><summary>交接记录与仓库单据（{line.events.length}）</summary>
        <ol>{line.events.map((event, index) => <li key={index}>
          <strong>{event.kind === 'warehouse' ? '仓库收回' : '本店交出'} {qty(event.packs)} {line.unit}</strong>
          <small>{time(event.at)}{event.document && ' · 单号 ' + event.document}</small>
        </li>)}</ol></details>}
      {Number(line.warehouse_packs) > Number(line.handed_packs) && <p>仓库已有收回记录，以前交出的货无需补登。</p>}
      {line.blocked_reason && <p className="stock-notice">{line.blocked_reason}</p>}
    </>}
    {pending ? <div className="return-form">
      <strong>待核对交接 · {title(pending.code, pending.unit)} {qty(pending.packs)} {pending.unit}</strong>
      <button type="button" disabled={busy || !ready} onClick={() => void handoff()}>{busy ? '正在核对交接…' : '用原请求核对交接回执'}</button>
    </div> : editing && line ? <div className="return-form">
      <label>本次交出数量（{line.unit}）<input inputMode="decimal" autoFocus value={packs} onChange={e => setPacks(e.target.value)} /></label>
      {!!units && !valid && <small role="alert">请输入大于 0 且不超过 {qty(line.remaining_packs)} 的数量，最多四位小数。</small>}
      <p>货已交给取货人后再确认。</p>
      <div className="return-actions"><button type="button" onClick={() => { setEditing(false); setPacks(''); }}>取消</button>
        <button type="button" className="purchase-confirm" disabled={busy || !available || !valid} onClick={() => void handoff()}>货已交出，确认登记</button></div>
    </div> : line && !line.blocked_reason && Number(line.remaining_packs) > 0 &&
      <button type="button" disabled={!available || busy} onClick={() => { setEditing(true); setMessage(''); }}>登记本次交出</button>}
    {message && <p role="status">{message}</p>}
  </section>;
}

export default function ManagerPurchaseReturns({storeId, staffId, purchaseId, orderNumber, shipments, receiving, storageKey, onStocked, onHandoff}: Props) {
  const [data, setData] = useState<Progress | null>(null);
  const [reading, setReading] = useState(true);
  const [failed, setFailed] = useState(false);
  const current = useTechnicianSession();
  const revision = useRef(0);
  const refresh = useCallback(async () => {
    const version = ++revision.current;
    if (!current() || !sameManager(storeId, staffId)) return;
    setReading(true);
    try {
      const {data: next} = await client.get<Progress>(returnPath(purchaseId), {timeout: 15000});
      if (!current() || version !== revision.current || !sameManager(storeId, staffId)) return;
      if (next.store_id !== storeId || next.purchase_id !== purchaseId || next.order_number !== orderNumber) {
        setData(null); throw new Error('Return scope mismatch');
      }
      setData(previous => next.as_of || !previous?.as_of ? next : {...next, as_of: previous.as_of}); setFailed(false);
    } catch (error) {
      if (current() && version === revision.current && sameManager(storeId, staffId)) {
        if ([401,403,404].includes(Number((error as {response?: {status?: number}}).response?.status))) setData(null);
        setFailed(true);
      }
    } finally { if (current() && version === revision.current) setReading(false); }
  }, [current, storeId, staffId, purchaseId, orderNumber]);
  useEffect(() => {
    void refresh();
    const resume = () => { if (!document.hidden) void refresh(); };
    window.addEventListener('focus', resume);
    window.addEventListener('pageshow', resume);
    document.addEventListener('visibilitychange', resume);
    return () => { ++revision.current; window.removeEventListener('focus', resume); window.removeEventListener('pageshow', resume); document.removeEventListener('visibilitychange', resume); };
  }, [refresh]);
  const names = new Map(shipments.flatMap(batch => batch.lines.map(row => [lineKey(row.code, row.unit), row.name] as const)));
  const progress = new Map(data?.shipments.map(row => [row.shipment_id, row.lines]));
  const ready = !!data?.source_ready && !failed && !reading;
  const batch = (id: string) => <ReturnBatch storeId={storeId} staffId={staffId} purchaseId={purchaseId}
    shipmentId={id} lines={progress.get(id) || []} names={names} ready={ready} refresh={refresh} onHandoff={onHandoff} />;
  return <>
    <div className="return-source">
      {failed || (data && !data.source_ready) ? <p role="status">退货资料暂无法核对，暂停登记新交接。上次核对时间 {time(data?.as_of || null)}。</p> :
        data ? <p>退货资料核对于 {time(data.as_of)}</p> : <p role="status">正在读取退货资料…</p>}
      <button type="button" disabled={reading} onClick={() => void refresh()}>刷新退货进度</button>
    </div>
    {shipments.map(shipment => <ManagerPurchaseReceipt key={shipment.shipment_id} shipment={shipment} storeId={storeId}
      purchaseId={purchaseId} storageKey={storageKey} progress={receiving?.[shipment.shipment_id]} onStocked={() => { onStocked(); void refresh(); }}>
      {batch(shipment.shipment_id)}
    </ManagerPurchaseReceipt>)}
    {data?.shipments.filter(row => !shipments.some(s => s.shipment_id === row.shipment_id)).map(row =>
      <details key={row.shipment_id} className="agenda-detail"><summary>发货批次 {row.shipment_id}</summary>{batch(row.shipment_id)}</details>)}
    {!!data?.unmatched?.length && <details className="agenda-detail return-events"><summary>待核对的仓库单据（{data.unmatched.length}）</summary>
      <ul>{data.unmatched.map((row, i) => <li key={i}><strong>{row.document}</strong>
        <small>{[row.shipment_id && '批次 ' + row.shipment_id, row.code && '货号 ' + row.code, row.reason].filter(Boolean).join(' · ')}</small></li>)}</ul>
    </details>}
  </>;
}
