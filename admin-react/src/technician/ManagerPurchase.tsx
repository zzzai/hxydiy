import { useEffect, useRef, useState } from 'react';
import { client } from '../api';
import { requestErrorMessage } from '../requestError';
import { readActiveStaff } from '../staffSession';
import './manager-purchase.css';
import type { LocalReceiving, Shipment } from './ManagerPurchaseReceipt';
import ManagerPurchaseReturns from './ManagerPurchaseReturns';

type Product = { code: string; name: string; unit: string; spec?: string };
type Props = {
  storeId: number;
  items: readonly Product[];
  orderNumber?: string;
  onOpenOrder?: (number: string) => void;
  onSelectPurchase?: (number: string) => void;
  onStocked?: () => void;
  suggestedCodes?: readonly string[];
  suggestedQuantities?: Readonly<Record<string, number>>;
};
type Item = { code: string; qty: number };
type Price = Item & { name: string; unit: string; unit_price_milli: number; amount_milli: number };
type Purchase = {
  store_id: number; request_id: string; status: 'draft' | 'quoted' | 'pending' | 'ordered' | 'rejected';
  items: Item[];
  local_receiving?: Record<string, LocalReceiving>;
  quote: { id: string; lines: Price[]; total_milli: number; warnings: string[] } | null;
  receipt: { order_no?: string; total_milli?: number; message?: string; source_status?: string; source_updated_at?: string; shipments?: Shipment[] } | null;
  message: string | null; can_retry: boolean;
};
type Cart = { id: string; quantities: Record<string, string>; saved: boolean; confirming: boolean };
const path = '/admin/v2/manager/supply/purchases';
const statusLabels: Record<string, string> = {
  PENDING: '待审核', CONFIRMED: '已审核', PARTIALLY_SHIPPED: '部分发货', SHIPPED: '已发货',
  RECEIVED: '已收货', COMPLETED: '已完成', CANCELLED: '已取消',
};
const money = (value: number) => '¥' + (value / 1000).toLocaleString('zh-CN', { maximumFractionDigits: 3 });

function emptyCart(): Cart {
  const bytes = crypto.getRandomValues(new Uint8Array(16));
  bytes[6] = (bytes[6] & 15) | 64;
  bytes[8] = (bytes[8] & 63) | 128;
  const hex = [...bytes].map(byte => byte.toString(16).padStart(2, '0')).join('');
  return { id: [hex.slice(0,8), hex.slice(8,12), hex.slice(12,16), hex.slice(16,20), hex.slice(20)].join('-'),
    quantities: {}, saved: false, confirming: false };
}

function restore(key: string): Cart {
  try {
    const raw = localStorage.getItem(key);
    if (raw) {
      const cart: Cart = JSON.parse(raw);
      if (/^[0-9a-f-]{36}$/.test(cart.id) && cart.quantities && typeof cart.quantities === 'object' &&
          !Array.isArray(cart.quantities) && Object.values(cart.quantities).every(qty => typeof qty === 'string')) return cart;
    }
  } catch { /* An unavailable browser store still allows server-side recovery. */ }
  return emptyCart();
}

function quantity(value: string) {
  return /^\d+(?:\.\d{1,2})?$/.test(value) && Number(value) > 0 && Number(value) <= 9999.99;
}

function CartView({ storeId, items, suggestedCodes = [], suggestedQuantities = {}, orderNumber, onOpenOrder, onSelectPurchase, onStocked, storageKey, staffId }: Props & { storageKey: string; staffId: number }) {
  const [cart, setCart] = useState<Cart>(() => restore(storageKey));
  const initial = useRef(cart);
  const [purchase, setPurchase] = useState<Purchase | null>(null);
  const [message, setMessage] = useState('');
  const [busy, setBusy] = useState(true);
  const [search, setSearch] = useState('');
  const [selected, setSelected] = useState('');
  const [recent, setRecent] = useState<{ request_id: string; order_no: string; source_status: string }[]>([]);
  const [moreOrders, setMoreOrders] = useState(false);
  const [orderQuery, setOrderQuery] = useState('');
  const running = useRef(false);
  const mounted = useRef(true);
  const storeCart = (next: Cart) => {
    try { localStorage.setItem(storageKey, JSON.stringify(next)); } catch { /* Keep the live cart in memory. */ }
    setCart(next);
  };

  function accept(data: Purchase) {
    if (data.store_id !== storeId) throw new Error('门店已切换，请重新进入采购车');
    setPurchase(data);
    setMessage(data.message || '');
    storeCart({ id: data.request_id, saved: true, confirming: data.status === 'pending',
      quantities: Object.fromEntries(data.items.map(row => [row.code, String(row.qty)])) });
  }

  useEffect(() => {
    mounted.current = true;
    let active = true;
    async function recover() {
      const prior = initial.current;
      try {
        if (orderNumber) {
          const { data } = await client.get<{ purchase: Purchase | null }>(path + '/orders/' + encodeURIComponent(orderNumber));
          if (active && data.purchase && data.purchase.receipt?.order_no === orderNumber) accept(data.purchase);
          else if (active) setMessage('未找到本店关联的采购申请，可在供货单中核对原单。');
        } else if (prior.saved || prior.confirming) {
          const { data } = await client.get<Purchase>(path + '/' + prior.id);
          if (active) accept(data);
        } else {
          const { data } = await client.get<{ purchase: Purchase | null }>(path + '/current');
          if (active && data.purchase) accept(data.purchase);
        }
      } catch (error) {
        if (active) setMessage(prior.confirming ? '回执待核对，请查询原请求号' : requestErrorMessage(error));
      } finally {
        if (active) setBusy(false);
      }
    }
    void recover();
    return () => { active = false; mounted.current = false; };
  }, [storageKey, orderNumber]);

  useEffect(() => {
    let active = true;
    void client.get<{ orders: typeof recent; more?: boolean }>(path + '/orders').then(({ data }) => {
      if (active) { setRecent(data.orders || []); setMoreOrders(data.more === true); }
    }).catch(() => {});
    return () => { active = false; };
  }, [storeId, purchase?.status]);
  const locked = cart.confirming || purchase?.status === 'pending' || purchase?.status === 'ordered';
  const entries = Object.entries(cart.quantities);
  const catalog = new Map(items.map(item => [item.code, item]));
  const suggested = [...new Set(suggestedCodes)].filter(code => catalog.has(code));
  const options = items.filter(item => (item.name + ' ' + item.code).toLowerCase().includes(search.trim().toLowerCase()));
  const chosen = options.some(item => item.code === selected) ? selected : options[0]?.code || '';

  function edit(quantities: Record<string, string>) {
    if (locked || busy) return;
    storeCart({ ...(cart.saved ? emptyCart() : cart), quantities });
    setPurchase(null);
    setMessage('');
  }
  async function operate(action: 'preview' | 'confirm' | 'lookup') {
    if (running.current || busy) return;
    if (action === 'preview' && (!entries.length || entries.some(([, qty]) => !quantity(qty)))) {
      setMessage('请输入大于 0 且不超过 9999.99 的数量，最多保留两位小数');
      return;
    }
    running.current = true;
    setBusy(true);
    setMessage('');
    try {
      let result;
      if (action === 'lookup') {
        result = await client.get<Purchase>(path + '/' + cart.id);
      } else if (action === 'preview') {
        result = await client.post<Purchase>(path + '/preview', {
          store_id: storeId, request_id: cart.id, items: entries.map(([code, qty]) => ({ code, qty: Number(qty) })),
        });
      } else {
        if (!purchase?.quote) return;
        storeCart({ ...cart, saved: true, confirming: true });
        result = await client.post<Purchase>(path + '/' + cart.id + '/confirm', {
          store_id: storeId, confirmed: true, quote_id: purchase.quote.id,
        });
      }
      if (mounted.current) {
        if (result.data.request_id !== cart.id) throw new Error('采购回执与本次请求不符');
        accept(result.data);
      }
    } catch (error) {
      if (mounted.current) setMessage(action === 'confirm' || action === 'lookup' ?
        '回执待核对，请查询这份采购请求' : requestErrorMessage(error));
    } finally {
      running.current = false;
      if (mounted.current) setBusy(false);
    }
  }

  const pending = cart.confirming || purchase?.status === 'pending';
  const ordered = purchase?.status === 'ordered';
  const rejected = purchase?.status === 'rejected';
  return <section className="manager-purchase" aria-label="本店采购车">
    <h2>本店采购车</h2>
    {recent.length > 0 && !pending && <details><summary>本店已订采购单</summary>
      {moreOrders && onSelectPurchase && <div className="purchase-order-lookup">
        <label>查更早的供货单<input value={orderQuery} placeholder="输入完整供货单号" maxLength={16} onChange={e => setOrderQuery(e.target.value.trim().toUpperCase())} /></label>
        <button type="button" disabled={busy || !/^HXY\d{8}-\d{4}$/.test(orderQuery)} onClick={() => onSelectPurchase(orderQuery)}>按单号查询</button>
      </div>}
      {recent.map(row => <button key={row.request_id} disabled={busy} onClick={() => onSelectPurchase && row.order_no !== orderNumber ? onSelectPurchase(row.order_no) :
        void client.get<Purchase>(path + '/' + row.request_id).then(({ data }) => { if (mounted.current) accept(data); })
          .catch(error => setMessage(requestErrorMessage(error)))}>
        {row.order_no} · {statusLabels[row.source_status] || '待核对'}</button>)}</details>}
    {!locked && <fieldset disabled={busy}>
      {suggested.length > 0 && <button onClick={() => {
        const quantities = { ...cart.quantities };
        suggested.forEach(code => {
          const qty = suggestedQuantities[code];
          if (!(code in quantities)) quantities[code] = quantity(String(qty)) ? String(qty) : '1';
        });
        edit(quantities);
      }}>加入缺货商品（{suggested.length}）</button>}
      <label>手动挑货<input type="search" placeholder="搜索商品名或货号" value={search} onChange={e => setSearch(e.target.value)} /></label>
      <label>选择商品<select value={chosen} onChange={e => setSelected(e.target.value)}>
        {!options.length && <option value="">没有匹配的商品</option>}
        {options.map(item => <option key={item.code} value={item.code}>{item.name}（{item.code} · {item.unit}）</option>)}
      </select></label>
      <button disabled={!chosen} onClick={() => {
        const old = Number(cart.quantities[chosen] || 0);
        edit({ ...cart.quantities, [chosen]: String(Math.min(9999.99, Math.round((old + 1) * 100) / 100)) });
      }}>加入采购车</button>
      {entries.map(([code, qty]) => <div key={code} className="purchase-row">
        <label>{catalog.get(code)?.name || code}<small>{code} · {catalog.get(code)?.unit || purchase?.quote?.lines.find(p => p.code === code)?.unit || '单位待核对'}</small>
          <input aria-label={(catalog.get(code)?.name || code) + '采购数量'} inputMode="decimal" value={qty}
            onChange={e => edit({ ...cart.quantities, [code]: e.target.value })} /></label>
        <button aria-label={'移除' + (catalog.get(code)?.name || code)} onClick={() => {
          edit(Object.fromEntries(entries.filter(([key]) => key !== code)));
        }}>移除</button>
      </div>)}
      {entries.length > 0 && <button onClick={() => {
        if (rejected) { storeCart({ ...emptyCart(), quantities: cart.quantities }); setPurchase(null); setMessage(''); }
        else void operate('preview');
      }}>{rejected ? '重新建立采购草稿' : '预览本店价格'}</button>}
    </fieldset>}
    {purchase?.quote && <div className="purchase-quote">
      <h3>本店采购明细</h3>
      {purchase.quote.lines.map(line => <div key={line.code}>
        <strong>{line.name}</strong><span>{line.qty} {line.unit} × {money(line.unit_price_milli)} / {line.unit}</span>
        <b>{money(line.amount_milli)}</b></div>)}
      <p>合计 <strong>{money(purchase.quote.total_milli)}</strong></p>
      {purchase.quote.warnings.map((warning, i) => <small key={i}>{warning}</small>)}
    </div>}
    <div aria-live="polite">
      {message && <p>{message}</p>}
      {rejected && <p>尚未下单。{purchase?.receipt?.message}</p>}
      {ordered && <p>已下单，供货单号 <strong>{purchase?.receipt?.order_no}</strong></p>}
      {pending && <p>待核对回执 · 请求号 {cart.id}</p>}
    </div>
    {pending && <button disabled={busy} onClick={() => void operate('lookup')}>查询原请求回执</button>}
    {!pending && purchase?.status === 'quoted' && <button className="purchase-confirm" disabled={busy}
      onClick={() => void operate('confirm')}>确认下单 {money(purchase.quote!.total_milli)}</button>}
    {pending && purchase?.can_retry && <button disabled={busy} onClick={() => void operate('confirm')}>用原请求号再次确认</button>}
    {ordered && purchase?.receipt?.source_status && <p>供货进度 · {statusLabels[purchase.receipt.source_status] || '待核对'}
      {purchase.receipt.source_updated_at && <small> · {new Date(purchase.receipt.source_updated_at).toLocaleString('zh-CN', { timeZone: 'Asia/Shanghai', hour12: false })}</small>}</p>}
    {ordered && purchase?.receipt?.order_no && onOpenOrder && <button onClick={() => onOpenOrder(purchase.receipt!.order_no!)}>查看供货单详情</button>}
    {ordered && purchase?.receipt?.order_no && <ManagerPurchaseReturns key={purchase.request_id} storeId={storeId} staffId={staffId}
      purchaseId={purchase.request_id} orderNumber={purchase.receipt.order_no} shipments={purchase.receipt.shipments || []}
      receiving={purchase.local_receiving} storageKey={storageKey} onHandoff={() => onStocked?.()}
      onStocked={() => { onStocked?.(); void operate('lookup'); }} />}
    {ordered && <button disabled={busy} onClick={() => void operate('lookup')}>更新供货进度</button>}
    {ordered && <button disabled={busy} onClick={() => { storeCart(emptyCart()); setPurchase(null); setMessage(''); }}>新建采购车</button>}
  </section>;
}

export default function ManagerPurchase(props: Props) {
  let staffId: number | undefined;
  try { staffId = readActiveStaff(localStorage)?.id; } catch { /* Server context remains authoritative. */ }
  const key = 'hxy.manager.purchase.v1.' + props.storeId + '.' + (staffId || 'session');
  const storageKey = props.orderNumber ? key + '.order.' + props.orderNumber : key;
  return <CartView key={storageKey} {...props} staffId={staffId || 0} storageKey={storageKey} />;
}
