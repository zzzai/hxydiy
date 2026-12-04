import { useEffect, useState, type FormEvent } from 'react';
import { Modal } from 'antd';
import { client } from '../api';
import { entryNames, inventoryPath, stockRequestId, type EntryMode, type Inventory, type PendingStock, type StockProduct, type StockRow } from './managerInventory';

type TrafficRecord = { day: string; guests: number | null; evidence: string | null; revision: number };
type Props = { mode: EntryMode; data: Inventory; storeCode: string; product?: StockProduct; row?: StockRow; busy: boolean;
  error: string; onClose: () => void; onSave: (record: PendingStock) => void };
export default function ManagerInventoryEntry({ mode, data, storeCode, product, row, busy, error, onClose, onSave }: Props) {
  const rule = row?.last_rule;
  const [day, setDay] = useState(data.business_day);
  const [basis, setBasis] = useState(rule?.basis || (product?.category === '耗材类' ? 'guest' : 'manual'));
  const [traffic, setTraffic] = useState<TrafficRecord>();
  const [attempt, retry] = useState(0);
  const [readError, setReadError] = useState(false);
  const [localError, setLocalError] = useState('');
  const [countUnit, setCountUnit] = useState(row?.counted_unit || product?.unit || '');
  useEffect(() => {
    if (mode !== 'traffic' || !day || day > data.business_day) return;
    let current = true;
    setReadError(false); setTraffic(undefined);
    client.get<TrafficRecord>(inventoryPath + '/traffic', {params: {day}}).then(({data: result}) => {
      if (result.day !== day) throw new Error('Date mismatch');
      if (current) setTraffic(result);
    }).catch(() => { if (current) setReadError(true); });
    return () => { current = false; };
  }, [mode, day, data.store_id, data.business_day, attempt]);
  const activeTraffic = traffic?.day === day ? traffic : undefined;
  const purchaseUnit = product?.unit ?? '';
  const stockUnit = row?.rule?.stock_unit || rule?.stock_unit || countUnit.trim();
  const number = (name: string, label: string, initial?: string | number, min = 0, max?: number, step = '0.0001') =>
    <label>{label}<input name={name} type="number" inputMode={step === '1' ? 'numeric' : 'decimal'}
      required min={min} max={max} step={step} defaultValue={initial} /></label>;

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy) return;
    setLocalError('');
    const fields = new FormData(event.currentTarget);
    const value = (name: string) => String(fields.get(name) ?? '').trim();
    const body: PendingStock['body'] = { request_id: stockRequestId(), store_id: data.store_id };
    if (mode === 'traffic') {
      if (!activeTraffic) return;
      Object.assign(body, { day, guests: Number(value('guests')), evidence: value('evidence'), previous_revision: activeTraffic.revision });
    } else if (mode === 'rules' && product) {
      if (Number(value('target')) < Number(value('safety'))) { setLocalError('补至数量应大于或等于预警线。'); return; }
      Object.assign(body, { sku: product.code, area: value('area'), stock_unit: value('stock_unit'), purchase_unit: purchaseUnit, basis,
        pack_size: value('pack_size'), per_guest: basis === 'guest' ? value('per_guest') : '0', safety: value('safety'),
        target: value('target'), previous_rule_id: rule?.request_id ?? null });
    } else if (product && row) {
      if (mode === 'count' && !stockUnit) { setLocalError('请填写现场实盘使用的单位。'); return; }
      Object.assign(body, {sku: product.code, kind: mode, day, quantity: value('quantity'),
        stock_unit: stockUnit, order: null,
        previous_count_id: mode === 'count' ? row.count_id : null, note: value('note')});
    } else return;
    onSave({path: mode === 'rules' || mode === 'traffic' ? mode : 'events', body});
  }
  const until = day <= data.business_day;
  return <Modal open title={entryNames[mode]} footer={null} width={460} className="stock-modal" onCancel={() => { if (!busy) onClose(); }}
    maskClosable={!busy} closable={!busy} keyboard={!busy}>
    {product && <p className="stock-caption">{product.name} · {product.code}</p>}
    <form className="stock-form" onSubmit={submit}><fieldset disabled={busy}>
      {mode !== 'rules' && <label>营业日<input type="date" required max={data.business_day}
        min={mode === 'count' ? row?.counted_on || undefined : undefined} value={day} onChange={e => setDay(e.target.value)} /></label>}
      {mode === 'rules' && <>
        <label>存放区域<input name="area" maxLength={64} required defaultValue={rule?.area} /></label>
        <label>盘点单位<input name="stock_unit" maxLength={32} required readOnly={!!rule || !!row?.counted_unit} defaultValue={rule?.stock_unit || row?.counted_unit || undefined} placeholder="例如：只、袋、瓶" /></label>
        {number('pack_size', '每' + purchaseUnit + '含多少盘点单位', rule?.pack_size, 0.0001)}
        <label>耗用方式<select value={basis} onChange={e => setBasis(e.target.value as 'guest' | 'manual')}>
          {product?.category === '耗材类' && <option value="guest">按全店客量估用</option>}<option value="manual">按实际领用登记</option>
        </select></label>
        {basis === 'guest' && number('per_guest', '每客用量（盘点单位）', rule?.per_guest, 0.0001)}
        <div className="stock-field-pair">{number('safety', '预警线', rule?.safety)}{number('target', '补至数量', rule?.target)}</div>
        <p>预警线和补至数量均按盘点单位填写。当天已日结的规则调整次日生效。</p>
      </>}
      {mode === 'traffic' && <>
        {activeTraffic && <div className="stock-form-fields" key={day + '/' + activeTraffic.revision}>
          {activeTraffic.revision > 0 && <p>本日已登记 {activeTraffic.guests} 人，可核对后更正。</p>}
          {number('guests', storeCode === 'hxy-anyang-ziwei-001' ? '全店首钟客流人数' : '全店实际客流人数', activeTraffic.guests ?? undefined, 0, 1000000, '1')}
          <label>客量依据<input name="evidence" maxLength={200} required defaultValue={activeTraffic.evidence || ''} placeholder="例如：当日收银交班表" /></label>
        </div>}
        {readError && <p role="alert">该日记录读取失败。<button type="button" onClick={() => retry(i => i + 1)}>重新读取</button></p>}
        {!activeTraffic && !readError && until && <p role="status">正在核对该日记录…</p>}
        <p>{storeCode === 'hxy-anyang-ziwei-001' ? '营业日从 09:00 至次日 09:00，按全店首钟客流登记。' : '按本店营业日登记全店实际客量。'}无客可填 0 人。</p>
      </>}
      {mode !== 'rules' && mode !== 'traffic' && <>
        {mode === 'count' && !rule && <label>盘点单位<input name="count_unit" required maxLength={32} value={countUnit}
          onChange={e => setCountUnit(e.target.value)} placeholder="例如瓶、盒、只" /></label>}
        {number('quantity', (mode === 'count' ? '闭店实盘数量' : '实际数量') + '（' + stockUnit + '）', undefined, mode === 'count' ? 0 : 0.0001)}
        <label>{mode === 'issue' || mode === 'loss' ? '登记原因' : '备注（选填）'}
          <input name="note" maxLength={200} required={mode === 'issue' || mode === 'loss'} /></label>
        {mode === 'count' ? <p>填写闭店时实际数到的数量，包含当天收发。确认没有存货时填 0。</p>
          : <p>{mode === 'issue' && row?.rule?.basis === 'guest' ? '只登记每客用量之外的额外领用。' : ''}收发记录须晚于最近一次闭店实盘日。</p>}
      </>}
      {(localError || error) && <p role="alert" className="stock-error">{localError || error}</p>}
      <button className="stock-primary" disabled={busy || (mode === 'traffic' && !activeTraffic)}>{busy ? '保存中…' : '保存' + entryNames[mode]}</button>
    </fieldset></form>
  </Modal>;
}
