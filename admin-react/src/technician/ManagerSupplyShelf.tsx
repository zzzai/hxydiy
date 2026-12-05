import { useCallback, useEffect, useRef, useState } from 'react';
import { client, getStaff } from '../api';
import { requestErrorMessage } from '../requestError';
import ManagerInventoryEntry from './ManagerInventoryEntry';
import ManagerPurchase from './ManagerPurchase';
import ManagerStockBoard from './ManagerStockBoard';
import ManagerStockDetail from './ManagerStockDetail';
import ManagerSupplyOrders from './ManagerSupplyOrders';
import { entryNames, inventoryPath, type EntryMode, type Inventory, type PendingStock, type StockProduct } from './managerInventory';
import './manager-stock.css';

export const supplyPath = '/admin/v2/manager/supply/shelf';
export type Supply = {
  available: boolean; store_id: number; store_code: string; as_of: string; stale: boolean; products: StockProduct[];
  orders: {number: string; status: string; updated_at: string; lines: {code: string; name: string; unit: string; ordered: number; shipped: number}[]}[];
};
const storeTime = new Intl.DateTimeFormat('zh-CN', {timeZone: 'Asia/Shanghai', month: 'numeric', day: 'numeric', hour: '2-digit', minute: '2-digit', hourCycle: 'h23'});
function shownTime(value: string) {
  const time = Date.parse(value);
  return Number.isFinite(time) ? storeTime.format(time) : '未记录';
}
type Panel = 'stock' | 'purchase' | 'orders';

const pendingMemory = new Map<string, PendingStock>();
function pendingFor(key: string, storeId: number) {
  if (pendingMemory.has(key)) return pendingMemory.get(key);
  try {
    const raw = sessionStorage.getItem(key);
    const value = raw && JSON.parse(raw) as PendingStock;
    if (value && ['rules','events','traffic'].includes(value.path) && value.body.store_id === storeId && typeof value.body.request_id === 'string') return value;
  } catch { /* An in-memory retry remains available when browser storage is disabled. */ }
}
function keepPending(key: string, value?: PendingStock) {
  if (value) pendingMemory.set(key, value); else pendingMemory.delete(key);
  try { if (value) sessionStorage.setItem(key, JSON.stringify(value)); else sessionStorage.removeItem(key); } catch { /* Retain the in-memory copy. */ }
}

type Entry = {storeId: number; order?: string; product?: string; initialPanel?: Panel};
function Shelf({storeId, order, product: initialProduct, initialPanel, staffId}: Entry & {staffId: number}) {
  const [panel, setPanel] = useState<Panel>(order ? 'orders' : initialPanel || 'stock');
  const [shelf, setShelf] = useState<Supply>();
  const [stock, setStock] = useState<Inventory>();
  const [shelfError, setShelfError] = useState(false);
  const [stockError, setStockError] = useState(false);
  const [attempt, retry] = useState(0);
  const [selected, setSelected] = useState(initialProduct || '');
  const [focusOrder, setFocusOrder] = useState(order);
  const [purchaseOrder, setPurchaseOrder] = useState<string>();
  const [mode, setMode] = useState<EntryMode>();
  const [countFromList, setCountFromList] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [saved, setSaved] = useState('');
  const key = 'hxy-stock-pending:' + staffId + '/' + storeId;
  const [pending, setPending] = useState(() => pendingFor(key, storeId));
  const submitting = useRef(false);
  const active = useRef(false);
  const generation = useRef(0);
  const refreshStock = useCallback(async () => {
    const version = ++generation.current;
    setStockError(false);
    try {
      const {data} = await client.get<Inventory>(inventoryPath);
      if (data.store_id !== storeId) throw new Error('Store mismatch');
      if (active.current && generation.current === version) setStock(data);
    } catch { if (active.current && generation.current === version) { setStock(undefined); setStockError(true); } }
  }, [storeId]);
  useEffect(() => {
    let alive = true; active.current = true; setShelfError(false);
    client.get<Supply>(supplyPath).then(({data}) => {
      if (data.store_id !== storeId) throw new Error('Store mismatch');
      if (alive) setShelf(data);
    }).catch(() => { if (alive) setShelfError(true); });
    void refreshStock();
    return () => { alive = false; active.current = false; ++generation.current; };
  }, [storeId, attempt, refreshStock]);

  async function save(record: PendingStock) {
    if (submitting.current || getStaff()?.store_id !== storeId || getStaff()?.id !== staffId) return;
    if (pending && pending.body.request_id !== record.body.request_id) return;
    submitting.current = true;
    keepPending(key, record); setPending(record); setBusy(true); setError(''); setSaved('');
    try {
      const result = await client.post(inventoryPath + '/' + record.path, record.body);
      if (result.data?.saved !== true || result.data?.request_id !== record.body.request_id) throw new Error('Unconfirmed save');
      keepPending(key);
      if (active.current) {
        setPending(undefined); setMode(undefined);
        if (countFromList && record.body.kind === 'count') {
          setSelected(''); setCountFromList(false); setSaved('实盘已保存');
        } else setSaved('已保存门店登记');
        await refreshStock();
      }
    } catch (err) {
      const status = Number((err as {response?: {status?: number}}).response?.status || 0);
      const uncertain = !status || status >= 500 || status === 408;
      if (!uncertain) keepPending(key);
      if (active.current) {
        if (!uncertain) setPending(undefined);
        if (uncertain) setMode(undefined);
        if (status === 409 && record.body.kind === 'count') {
          setMode(undefined); setSelected(''); setCountFromList(false); await refreshStock();
        }
        setError(uncertain ? '尚未确认上次保存结果，请按原记录重试。' : requestErrorMessage(err));
      }
    } finally { submitting.current = false; if (active.current) setBusy(false); }
  }
  const product = shelf?.products.find(item => item.code === selected);
  const row = stock?.rows.find(item => item.code === selected);
  const rows = new Map(stock?.rows.map(item => [item.code, item]));
  const suggestions = Object.fromEntries((stock?.rows || []).filter(item => item.state === 'low' && Number(item.recommended_packs) > 0)
    .map(item => [item.code, Number(item.recommended_packs)]));
  const begin = (next: EntryMode) => { setError(''); setSaved(''); setMode(next); };
  const close = () => { setMode(undefined); setSelected(''); setCountFromList(false); setError(''); };
  return <div className="manager-stock">
    <div className="stock-switch" role="group" aria-label="货架业务">{([['stock','本店库存'],['purchase','采购下单'],['orders','供货单']] as const).map(([value,label]) =>
      <button key={value} aria-pressed={panel === value} onClick={() => { close(); setPurchaseOrder(undefined); setPanel(value); if (value === 'stock' && panel !== 'stock') void refreshStock(); }}>{label}</button>)}</div>
    {shelfError && <div className="stock-notice" role="alert">供货资料加载失败<button onClick={() => retry(n => n + 1)}>重试</button></div>}
    {!shelf && !shelfError && <p role="status">正在读取本店供货资料…</p>}
    {shelf && !shelf.available && <p>本店暂未接入供货资料。</p>}
    {shelf?.available && <>
      <p className="stock-caption">{shelf.stale ? '供货资料更新延迟，上次更新于 ' : '供货资料更新于 '}{shownTime(shelf.as_of)}{saved && <span role="status"> · {saved}</span>}</p>
      {pending && !busy && <div className="stock-notice" role="alert"><span>待确认的{entryNames[(pending.body.kind || pending.path) as EntryMode]}
        {pending.body.sku ? ' · ' + pending.body.sku : ''}{pending.body.day ? ' · ' + pending.body.day : ''}{pending.body.quantity != null ? ' · ' + pending.body.quantity + ' ' + pending.body.stock_unit : ''}</span>
        <button onClick={() => void save(pending)}>重试原记录</button></div>}
      {error && !mode && <p role="alert" className="stock-error">{error}</p>}
      {panel === 'stock' && <>
        {stockError && <div className="stock-notice" role="alert">本店库存读取失败<button onClick={() => void refreshStock()}>重新读取库存</button></div>}
        {!stock && !stockError && <p role="status">正在核对本店库存…</p>}
        <ManagerStockBoard busy={!!pending || busy} products={shelf.products} data={stock} stale={shelf.stale} open={code => { setSelected(code); setCountFromList(false); setError(''); }}
          count={code => { if (!busy && !pending) { setSelected(code); setCountFromList(true); begin('count'); } }}
          traffic={() => { if (!pending && !busy) begin('traffic'); }} purchase={() => setPanel('purchase')} />
      </>}
      {panel === 'orders' && <ManagerSupplyOrders shelf={shelf} focus={focusOrder} time={shownTime} openPurchase={number => { setPurchaseOrder(number); setPanel('purchase'); }} />}
      {product && !mode && !pending && <ManagerStockDetail product={product} row={row} day={stock?.business_day} editable={!shelf.stale && !pending && !busy} close={close} edit={begin} />}
      {mode && stock && <ManagerInventoryEntry key={mode + selected} mode={mode} data={stock} storeCode={shelf.store_code} row={row} product={product} busy={busy} error={error}
        onClose={() => { close(); void refreshStock(); }} onSave={record => void save(record)} />}
    </>}
      {panel === 'purchase' && <><h2>{getStaff()?.store_name || '本店'}采购</h2><p className="stock-caption">提交前按本店当前报价核对单价和总额。</p><ManagerPurchase storeId={storeId}
        items={(shelf?.available ? shelf.products : []).map(item => ({...item, area: rows.get(item.code)?.rule?.area || rows.get(item.code)?.last_rule?.area || ''}))}
        suggestedCodes={shelf?.available && !shelf.stale ? Object.keys(suggestions) : []} suggestedQuantities={suggestions} orderNumber={purchaseOrder} onSelectPurchase={setPurchaseOrder} onStocked={() => void refreshStock()} onOpenOrder={number => { setFocusOrder(number); setPanel('orders'); retry(n => n + 1); }} /></>}
  </div>;
}

export default function ManagerSupplyShelf(props: Entry) {
  const staffId = Number(getStaff()?.id);
  return <Shelf key={[staffId, props.storeId, props.order, props.product, props.initialPanel].join('/')} {...props} staffId={staffId} />;
}
