import { useEffect, useRef, useState, type ReactNode } from 'react';
import { client } from '../api';

export type Shipment = {
  shipment_id: string; shipment_no: string; status: 'SHIPPED' | 'RECEIVED';
  shipped_at: string; received_at: string | null; all_lines_visible: boolean;
  lines: { line_id: string; order_item_id: string; code: string; name: string; unit: string; shipped_qty: number }[];
};
export type LocalReceiving = { state: 'stocked' | 'included_in_count' | 'quantity_mismatch' | 'pending';
  request_id: string; lines: { code: string; unit: string; actual: string; expected: string }[];
  covered_lines: string[]; stocked_lines: string[] };
type ReceiptProps = {
  shipment: Shipment; progress?: LocalReceiving; storeId: number; purchaseId: string; storageKey: string; onStocked: () => void; children?: ReactNode;
};
type SavedCount = { request: string; lines: { code: string; unit: string; quantity: string }[] };
const url = '/admin/v2/manager/supply/inventory/receipts';

export default function ManagerPurchaseReceipt({ shipment, progress, storeId, purchaseId, storageKey, onStocked, children }: ReceiptProps) {
  const groups = new Map<string, { code: string; unit: string; name: string; qty: number }>();
  for (const line of shipment.lines) {
    const key = JSON.stringify([line.code, line.unit]);
    const prior = groups.get(key);
    groups.set(key, { code: line.code, unit: line.unit, name: line.name,
      qty: Math.round(((prior?.qty || 0) + line.shipped_qty) * 100) / 100 });
  }
  const key = storageKey + '.receive.' + shipment.shipment_id;
  const [localAttempt, setLocalAttempt] = useState<SavedCount | null>(() => {
    try { return JSON.parse(localStorage.getItem(key) || 'null'); } catch { return null; }
  });
  const [editedCounts, setCounts] = useState<Record<string, string> | null>(null);
  const serverLines = (progress?.lines || []).map(row => ({
    code: row.code, unit: row.unit, quantity: String(Number(row.actual)),
  }));
  const acknowledged = Boolean(localAttempt && progress?.request_id === localAttempt.request && progress.state !== 'pending');
  const serverAttempt = !editedCounts && progress?.state === 'pending' ?
    { request: progress.request_id, lines: serverLines } : null;
  const prior = (acknowledged ? null : localAttempt) || serverAttempt;
  const counts = editedCounts || Object.fromEntries((prior?.lines || serverLines)
    .map(row => [JSON.stringify([row.code, row.unit]), row.quantity]));
  useEffect(() => {
    if (acknowledged) {
      setLocalAttempt(null);
      try { localStorage.removeItem(key); } catch { /* The server retains the receipt. */ }
    }
  }, [acknowledged, key]);
  const [message, setMessage] = useState('');
  const [busy, setBusy] = useState(false);
  const [locallyStocked, setStocked] = useState(false);
  const stocked = locallyStocked || progress?.state === 'stocked' || progress?.state === 'included_in_count';
  const running = useRef(false);
  function remember(value: SavedCount | null) {
    setLocalAttempt(value);
    try {
      if (value) localStorage.setItem(key, JSON.stringify(value));
      else localStorage.removeItem(key);
    } catch { /* The server also enforces a single credit for every shipment. */ }
  }
  async function receive() {
    if (running.current) return;
    const lines = [...groups.entries()].map(([id, item]) => ({ code: item.code, unit: item.unit, quantity: counts[id]?.trim() || '' }));
    if (lines.some(row => !/^\d{1,6}(?:\.\d{1,2})?$/.test(row.quantity))) {
      setMessage('请逐项填写实际收到的数量，未收到填 0，最多保留两位小数');
      return;
    }
    lines.sort((a, b) => a.code < b.code ? -1 : a.code > b.code ? 1 : a.unit.localeCompare(b.unit));
    const request = prior?.request || crypto.randomUUID();
    remember({ request, lines });
    running.current = true;
    setBusy(true);
    try {
      const { data } = await client.post<{ state: string; covered_lines?: string[]; stocked_lines?: string[] }>(url, {
        store_id: storeId, request_id: request, purchase_id: purchaseId, shipment_id: shipment.shipment_id, lines,
      });
      if (['stocked', 'already_stocked', 'included_in_count'].includes(data.state)) {
        remember(null); setStocked(true); onStocked();
        const covered = data.covered_lines?.length || 0;
        const credited = data.stocked_lines?.length || 0;
        setMessage(covered && credited ? credited + ' 项已入库，' + covered + ' 项已计入最近实盘' :
          data.state === 'included_in_count' ? '这批已包含在最近实盘，无需再次增加库存' :
          data.state === 'stocked' ? '本批实收已入本店库存' : '本批实收已经入库');
      } else if (data.state === 'quantity_mismatch') {
        remember(null); setCounts(counts); setMessage('实点与实发有差异，待核对，尚未登记入库'); onStocked();
      } else setMessage('入库回执待核对，请用原请求再查');
    } catch {
      setMessage('入库回执待核对，请保留本批数量，用原请求再查');
    } finally {
      running.current = false; setBusy(false);
    }
  }
  return <details className="agenda-detail">
    <summary>{shipment.shipment_no} · {progress?.state === 'stocked' || locallyStocked ? '本店已入库' :
      progress?.state === 'included_in_count' ? '已含在实盘中' : progress?.state === 'quantity_mismatch' ? '实收差异待核' :
      progress?.state === 'pending' ? '入库回执待核' : shipment.status === 'RECEIVED' ? '供货方已记收货' : '已发货'}</summary>
    <p>{shipment.received_at ? '原单收货于 ' + new Date(shipment.received_at).toLocaleString('zh-CN', { timeZone: 'Asia/Shanghai', hour12: false }) : '到货后逐项核对实物'}</p>
    {[...groups.entries()].map(([id, line]) => <label key={id}>{line.name}（{line.code}） · 实发 {line.qty} {line.unit}
      {!stocked && <input aria-label={line.name + '本批实际收到的数量'} placeholder={'实收数量（' + line.unit + '）'}
        inputMode="decimal" value={counts[id] || ''} disabled={busy || Boolean(prior) || (!shipment.all_lines_visible && shipment.status !== 'RECEIVED')}
        onChange={e => setCounts({ ...counts, [id]: e.target.value })} />}
    </label>)}
    {!shipment.all_lines_visible && shipment.status !== 'RECEIVED' ? <p>本批含其他仓商品，请在原商城核对整批后签收。</p> :
      !stocked && <button disabled={busy} onClick={() => void receive()}>{prior ? '用原请求核对入库回执' : '确认本批实收并入库'}</button>}
    {message ? <p role="status">{message}</p> : progress && <p role="status">{progress.state === 'pending' ?
      '已登记实收清单，等待核对供货回执' : progress.state === 'quantity_mismatch' ? '上次实点与实发有差异，可重新核对' :
      progress.covered_lines.length && progress.stocked_lines.length ? progress.stocked_lines.length + ' 项已入库，' + progress.covered_lines.length + ' 项已计入最近实盘' :
      progress.state === 'included_in_count' ? '这批已包含在最近实盘，无需再次增加库存' : '本批实收已经入库'}</p>}
    {progress?.state === 'quantity_mismatch' && progress.lines.map(row => <small key={row.code}>
      {row.code}：上次实点 {Number(row.actual)} {row.unit}，实发 {Number(row.expected)} {row.unit} </small>)}
    {stocked && children}
  </details>;
}
