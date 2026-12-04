import { Modal } from 'antd';
import { entryNames, qty, stateNames, type EntryMode, type StockProduct, type StockRow } from './managerInventory';

export default function ManagerStockDetail({ product, row, day, editable, close, edit }: {
  product: StockProduct; row?: StockRow; day?: string; editable: boolean; close: () => void; edit: (mode: EntryMode) => void;
}) {
  const rule = row?.rule;
  const unit = rule?.stock_unit || row?.counted_unit || '';
  const actions: EntryMode[] = ['count', 'rules'];
  if (rule && row?.counted_on && day && row.counted_on < day) {
    actions.push('issue','loss');
  }
  return <Modal open title={product.name} footer={null} width={470} className="stock-modal" onCancel={close}>
    <p className="stock-caption">{[product.category, product.spec, product.code].filter(Boolean).join(' · ')}</p>
    {row && <>
      <section className="stock-detail-balance"><small>{stateNames[row.state] || '状态待核对'}</small>
        <strong>{row.estimate != null ? qty(row.estimate) + ' ' + unit
          : row.counted_on ? '实盘 ' + qty(row.counted) + ' ' + (row.counted_unit || unit) : '尚未实盘'}</strong>
        {row.counted_on && <span>{row.counted_on} 闭店实盘{row.estimate != null && ' ' + qty(row.counted) + ' ' + (row.counted_unit || unit)}</span>}</section>
      {rule && <dl className="stock-facts">
        <dt>存放区域</dt><dd>{rule.area}</dd>
        <dt>日常用量</dt><dd>{rule.basis === 'guest' ? qty(rule.per_guest) + ' ' + unit + ' / 客' : '按实际领用'}</dd>
        <dt>包装换算</dt><dd>1 {product.unit} = {qty(rule.pack_size)} {unit}</dd>
        <dt>预警 / 补至</dt><dd>{qty(rule.safety)} / {qty(rule.target)} {unit}</dd>
      </dl>}
      {row.last_rule && row.last_rule.request_id !== rule?.request_id && <p>新规则将于 {row.last_rule.effective_on} 生效。</p>}
      {rule && row.counted_on && row.state !== 'rule_gap' && <dl className="stock-facts">
        <dt>客量估用至 {row.through}</dt><dd>{qty(row.estimated_used)} {unit}</dd>
        <dt>盘后实收 / 领用 / 报损</dt><dd>{qty(row.received)} / {qty(row.issued)} / {qty(row.loss)} {unit}</dd>
        {row.returned != null && <><dt>盘后实际退货</dt><dd>{row.state === 'return_check' ? '待核对' : qty(row.returned) + ' ' + unit}</dd></>}
      </dl>}
      <dl className="stock-facts">
        <dt>已订未发 / 在途</dt><dd>{qty(row.ordered_packs)} / {qty(row.in_transit_packs)} {product.unit}</dd>
        {row.state !== 'return_check' && row.recommended_packs != null && <><dt>建议采购</dt><dd>{qty(row.recommended_packs)} {product.unit}</dd></>}
      </dl>
      {row.state === 'return_check' && row.return_reason && <p>{row.return_reason}</p>}
      {row.state === 'rule_gap' && <p>上次实盘与规则生效日之间缺少耗用依据。重新盘点后可计算余量。</p>}
      {!rule && row.counted_on && <p>已保存实盘。设置用量和补货规则后可计算预计余量。</p>}
      {row.state === 'missing_days' && <p>还有 {row.missing_days} 个营业日缺少全店客量，补齐后重新计算。</p>}
      {row.state === 'recount' && <p>登记数量推算为负，请核对收发并重新实盘。</p>}
      {row.order_units_verified === false && <p>供货单单位与当前单位不一致，需核对单据。</p>}
      {rule && row.counted_on === day && <p>当日收发已计入闭店实盘，需要更正时请重新实盘。</p>}
      {editable && <div className="stock-actions">{actions.map(mode => <button key={mode}
        className={mode === (!row.count_id || rule ? 'count' : 'rules') ? 'stock-primary' : ''} onClick={() => edit(mode)}>
        {mode === 'count' && !row.counted_on ? '登记期初实盘' : entryNames[mode]}</button>)}</div>}
    </>}
    {!row && <p>暂未读取到本店库存记录。</p>}
  </Modal>;
}
