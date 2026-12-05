import { useEffect, useState } from 'react';
import { AppstoreOutlined, InboxOutlined, RightOutlined } from '@ant-design/icons';
import { client } from '../api';
import { inventoryPath, qty, stateNames, type Inventory } from './managerInventory';
import { supplyPath, type Supply } from './ManagerSupplyShelf';
import { useTechnicianSession } from './useTechnicianSession';
import { RecordingEntry } from './ManagerTodayHomeView';
import type { useManagerAgenda } from './useManagerAgenda';
import { needsVisit, type InspectionEntry } from './inspectionAgenda';

type Props = { storeId: number; agenda: ReturnType<typeof useManagerAgenda>; recording: () => void;
  inspect: (area?: string, issue?: number, entry?: InspectionEntry) => void; shelf: (product?: string) => void;
  orders: () => void; business: () => void };
export default function ManagerStoreHome({storeId, agenda, recording, inspect, shelf, orders, business}: Props) {
  const [supply, setSupply] = useState<Supply>();
  const [inventory, setInventory] = useState<Inventory>();
  const [attempt, setAttempt] = useState(0);
  const [error, setError] = useState('');
  const current = useTechnicianSession();
  useEffect(() => {
    const ctrl = new AbortController();
    setSupply(undefined); setInventory(undefined); setError('');
    Promise.allSettled([client.get<Supply>(supplyPath, {signal: ctrl.signal}), client.get<Inventory>(inventoryPath, {signal: ctrl.signal})])
      .then(([catalog, balances]) => {
        if (ctrl.signal.aborted || !current()) return;
        if (catalog.status === 'fulfilled' && catalog.value.data.store_id === storeId) setSupply(catalog.value.data);
        else { setError('货架资料未加载'); return; }
        if (balances.status === 'fulfilled' && balances.value.data.store_id === storeId) setInventory(balances.value.data);
        else setError('库存记录未加载');
      });
    return () => ctrl.abort();
  }, [storeId, attempt, current]);
  const checklist = agenda.snapshot?.checklist;
  const issues = agenda.snapshot?.issues;
  const repairs = issues?.filter(item => needsVisit(item.status)).length;
  const regionCount = new Set(issues?.filter(item => needsVisit(item.status)).map(item => item.area)).size;
  const fixes = issues?.filter(item => item.status === 'fix').length || 0;
  const reviews = issues?.filter(item => item.status === 'reviewing' || item.status === 'unreviewed').length;
  const rows = new Map(inventory?.rows.map(row => [row.code, row]));
  const products = supply?.available ? supply.products : [];
  const covers = [...products].sort((a, b) => Number(rows.get(b.code)?.state === 'low') - Number(rows.get(a.code)?.state === 'low')).slice(0, 2);
  return <div className="jade-page"><header className="jade-title"><h1>门店</h1><button className="jade-link" onClick={business}>门店事务 <RightOutlined aria-hidden="true" /></button></header>
    <RecordingEntry agenda={agenda} open={recording}/>
    <div className="jade-section-head"><h2>区域巡检</h2><button className="jade-link" aria-label="全部区域巡检" onClick={() => inspect()}>{checklist ? '全部 ' + checklist.length + ' 区' : '全部巡检'} <RightOutlined aria-hidden="true" /></button></div>
    <section className="jade-paper" aria-label="区域巡检安排">{checklist ? (['public','spa'] as const).map(group => {
      const areas = checklist.filter(area => area.group === group);
      if (!areas.length) return null;
      return <details className="jade-area-group" key={group}><summary><span className="jade-group-icon"><AppstoreOutlined aria-hidden="true" /></span><span><strong>{group === 'spa' ? 'SPA 房' : '公共区域'}</strong>
        <small>{areas.map(area => area.label).join('、')}</small></span><span className="jade-counter">{areas.filter(area => area.photographed).length} / {areas.length}</span><RightOutlined aria-hidden="true" /></summary>
        {areas.map(area => <button className="jade-row" key={area.key} onClick={() => inspect(area.key)}><span>{area.label}</span><span className="jade-row-end">{area.photographed ? '已拍' : '待拍'} <RightOutlined aria-hidden="true" /></span></button>)}</details>;
    }) : <p className="jade-note" role="status">{agenda.errors.includes('回访与巡检') ? '区域清单未加载' : '正在读取本店清单…'}</p>}
    {checklist && agenda.snapshot && agenda.snapshot.areas.length > 0 && <button className="jade-row" onClick={() => inspect(undefined, undefined, 'missing')}><span>{agenda.snapshot.areas.length} 个区域待拍</span><span className="jade-row-end">去拍摄 <RightOutlined aria-hidden="true" /></span></button>}
    {Boolean(repairs) && <button className="jade-row" onClick={() => inspect(undefined, undefined, 'actions')}><span><strong>整改与补拍</strong><small>{regionCount} 个区域 · {[fixes && fixes + ' 张需整改', repairs! > fixes && (repairs! - fixes) + ' 张需补拍'].filter(Boolean).join(' · ')}</small></span><span className="jade-row-end">去处理 <RightOutlined aria-hidden="true" /></span></button>}
    {Boolean(reviews) && <button className="jade-row" onClick={() => inspect(undefined, undefined, 'progress')}><span>复查进度</span><span className="jade-row-end">{reviews} 张 <RightOutlined aria-hidden="true" /></span></button>}</section>
    <div className="jade-section-head"><h2>区域货架</h2><button className="jade-link" onClick={() => shelf()}>看全部货品 <RightOutlined aria-hidden="true" /></button></div>
    {error && <p className="jade-note" role="alert">{error} <button className="jade-link" onClick={() => setAttempt(n => n + 1)}>重试</button></p>}
    {supply?.stale && <p className="jade-note">供货资料更新延迟，以下为上次同步的目录。</p>}
    {covers.length > 0 ? <div className="jade-products">{covers.map(product => {
      const row = rows.get(product.code);
      const amount = !row ? '库存待读取' : row.state === 'return_check' ? stateNames.return_check : row.estimate != null && row.rule ? '估余 ' + qty(row.estimate) + ' ' + row.rule.stock_unit
        : row.count_id && row.counted != null ? '实盘 ' + qty(row.counted) + ' ' + (row.counted_unit || product.unit) : '尚未实盘';
      return <button key={product.code} onClick={() => shelf(product.code)}><span className="jade-product-art">
        {product.image?.startsWith('data:image/webp;base64,') ? <img src={product.image} alt="" loading="lazy"/> : <InboxOutlined aria-hidden="true" />}</span>
        <span className="jade-product-copy"><small>{row?.rule?.area || row?.last_rule?.area || product.category || '本店货品'}</small><strong>{product.name}</strong><span>{amount}</span></span></button>;
    })}</div> : !error && <p className="jade-note">{!supply ? '正在读取本店货品…' : supply.available ? '供货目录暂无商品。' : '本店尚未接入供货目录。'}</p>}
    <button className="jade-row jade-paper" onClick={orders}><span><strong>采购与收货</strong><small>核对供货单、到货和退货记录</small></span><RightOutlined aria-hidden="true" /></button>
  </div>;
}
