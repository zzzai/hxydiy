import { useState } from 'react';
import { Alert, Button, Drawer, Segmented, Typography } from 'antd';
import './StoreTrade.css';
import { comparePeriods, metrics } from './tradeComparison';

type Period = {
  start: string; through: string; bills: number; gross_cents: number; project_bills: number;
  card_bills: number; card_cents: number; projects: Record<string, number>;
  meituan: number; douyin: number; dual: number; meituan_cents: number; douyin_cents: number;
};
type Channel = {
  marked_bills: number; bills_with_unique_code: number; unique_codes: number; repeated_codes: number;
  missing_codes: number; identified: number; eligible_30: number; returned_30: number;
};
export type Trade = {
  observed: string; origin: 'scheduled' | 'verified_replay'; full: Period;
  recent: Period | null; previous: Period | null;
  channels: Record<'meituan' | 'douyin', Channel>;
  payments: { paid: number; linked: number; matched: number; matched_cents: number; refunds: number;
    other: number; duplicate: number };
  quality: { closed_rows: number; excluded: number; paired: number; no_quantity: number; package: number; unpaired: number };
};

const date = (v: string) => v.slice(5).replace('-', '/');
const span = (p: Period) => date(p.start) + ' – ' + date(p.through);
const money = (v: number) => (v / 100).toLocaleString('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const delta = (v: number) => v > 0 ? '+' + v : String(v);
const units = (p: Period) => Object.values(p.projects).reduce((a, b) => a + b, 0);
const groupBills = metrics.group.read;

function Projects({ current, last }: { current: Period; last?: Period }) {
  const names = Array.from(new Set([...Object.keys(current.projects), ...Object.keys(last?.projects ?? {})]));
  names.sort((a, b) => (current.projects[b] ?? 0) - (current.projects[a] ?? 0));
  return <>
    <h3>收银项目份数</h3>
    <table><thead><tr><th>项目</th><th>{last ? '近七天' : '合计'}</th>{last && <><th>前七天</th><th>变化</th></>}</tr></thead>
      <tbody>{names.map(name => {
        const n = current.projects[name] ?? 0;
        const old = last?.projects[name] ?? 0;
        return <tr key={name}><td>{name}</td><td>{n}</td>{last && <><td>{old}</td><td>{delta(n - old)}</td></>}</tr>;
      })}</tbody>
    </table>
    <p>统计可逐行配对的目录项目，零售品和未确认的套餐不计入。份数不能代替到店人数或实际服务时长。</p>
  </>;
}

function Weeks({ trade }: { trade: Trade }) {
  const { recent: a, previous: b } = trade;
  if (!a || !b) return <p>可用记录不足两个完整星期，先看「全期核对」。</p>;
  const difference = a.gross_cents - b.gross_cents;
  const card = a.card_cents - b.card_cents;
  const change = (v: number) => v === 0 ? '持平' : (v > 0 ? '增加 ' : '减少 ') + money(Math.abs(v)) + ' 元';
  const series = [
    ['正常单数', a.bills, b.bills], ['含卡单数', a.card_bills, b.card_bills],
    ['含目录项目单数', a.project_bills, b.project_bills], ['项目份数', units(a), units(b)],
    ['团购单数 · 去重', groupBills(a), groupBills(b)],
    ['美团标记', a.meituan, b.meituan], ['抖音标记', a.douyin, b.douyin], ['两者都有', a.dual, b.dual],
    ['账单合计（元）', money(a.gross_cents), money(b.gross_cents)],
    ['含卡整单（元）', money(a.card_cents), money(b.card_cents)],
    ['其他账单（元）', money(a.gross_cents - a.card_cents), money(b.gross_cents - b.card_cents)],
  ];
  return <>
    <div className="trade-brief">
      <strong>正常单金额{change(difference)}</strong>
      <div>含卡整单{change(card)}</div>
      <div>其他账单{change(difference - card)}</div>
    </div>
    <p>含卡整单指明细标有「卡」的整张账单。合计包含储值、优惠等，不能当作服务收入或平台结算。</p>
    <table><thead><tr><th>收银记录</th><th>{span(a)}</th><th>{span(b)}</th></tr></thead>
      <tbody>{series.map(([label, current, previous]) => <tr key={label}><td>{label}</td><td>{current}</td><td>{previous}</td></tr>)}</tbody>
    </table>
    <Projects current={a} last={b} />
  </>;
}

function Channels({ trade }: { trade: Trade }) {
  const { full, channels: { meituan: a, douyin: b } } = trade;
  const cohort = (c: Channel) => c.eligible_30 ? c.returned_30 + ' / ' + c.eligible_30 : '无满期样本';
  const lines = [
    ['标记单数', a.marked_bills, b.marked_bills],
    ['渠道栏金额（元）', money(full.meituan_cents), money(full.douyin_cents)],
    ['有单次券码的单数', a.bills_with_unique_code, b.bills_with_unique_code],
    ['只出现一次的券码', a.unique_codes, b.unique_codes],
    ['重复券码种数', a.repeated_codes, b.repeated_codes],
    ['缺码或格式异常', a.missing_codes, b.missing_codes],
    ['可识别会员（人）', a.identified, b.identified],
    ['再消费 / 满 30 天', cohort(a), cohort(b)],
  ];
  return <>
    <h3>团购顾客后来还来过吗？</h3>
    <div className="trade-brief">
      <strong>{!a.identified && !b.identified ? '暂时无法识别团购回访' : !a.eligible_30 && !b.eligible_30
        ? '还没有观察满 30 天的会员' : '30 天内再消费 · 仅可识别会员'}</strong>
      {a.eligible_30 + b.eligible_30 > 0 && <div>美团 {cohort(a)}　抖音 {cohort(b)}</div>}
      <div>团购标记单 {groupBills(full)} 张，含双渠道 {full.dual} 张。</div>
    </div>
    <table><thead><tr><th>智荟宝登记</th><th>美团</th><th>抖音</th></tr></thead>
      <tbody>{lines.map(([label, mt, dy]) => <tr key={label}><td>{label}</td><td>{mt}</td><td>{dy}</td></tr>)}</tbody>
    </table>
    <p>只计算券码在本店正常单中出现一次、且能确认归属的单人服务。从首次观察到用券的次日起，统计 30 天内再次在本店结账的会员。含零元单，不把同一天的多笔消费算作再来。</p>
    <p>多人单、散客和仅有掩码的记录不认人。没有满期样本时无法计算。小样本不能推断全渠道复购，收银登记也不能证明平台结算。</p>
  </>;
}

function Checks({ trade }: { trade: Trade }) {
  const { full, payments: pay, quality: q } = trade;
  return <>
    <h3>正常单与收款分开核对</h3>
    <div className="trade-brief">
      <strong>{full.bills} 张正常单 · ¥{money(full.gross_cents)}</strong>
      <div>共 {q.closed_rows} 行，剔除撤单、重录等 {q.excluded} 行。</div>
    </div>
    <p>含卡整单 {full.card_bills} 张，合计 ¥{money(full.card_cents)}。全店金额包含卡、券、免单等，未扣退款，不能与 DIY 订单相加。</p>
    <h3>微信与支付宝收款</h3>
    <table><tbody>{[
      ['唯一成功交易', pay.paid], ['能关联正常单', pay.linked],
      ['单号、方式与金额相符', pay.matched], ['相符部分（元）', money(pay.matched_cents)],
      ['有关联但金额未对上', pay.linked - pay.matched], ['未关联正常单', pay.paid - pay.linked],
      ['退款记录', pay.refunds], ['重复或无交易号', pay.duplicate], ['其他状态', pay.other],
    ].map(([label, value]) => <tr key={label}><td>{label}</td><td>{value}</td></tr>)}</tbody></table>
    <p>一单分多次支付时按方式合计核对。无法关联的收款单独保留，不按相近金额猜单，差异不等于损失。</p>
    <h3>项目范围</h3>
    <p>内容与数量配对 {q.paired} 单，未填数量 {q.no_quantity} 单，另列套卡 {q.package} 单，无法配对 {q.unpaired} 单。配对中有 {full.project_bills} 单含目录项目，共 {units(full)} 份。</p>
    <Projects current={full} />
  </>;
}

export default function StoreTrade({ name, trade, asOf }: { name: string; trade?: Trade | null; asOf: string }) {
  const [open, setOpen] = useState(false);
  const [tab, setTab] = useState('近七天');
  if (!trade) return <Typography.Text type="secondary">未取得全店流水</Typography.Text>;
  const { full } = trade;
  const { pair, reason } = comparePeriods(trade, asOf);
  const lag = (Date.parse(asOf.slice(0, 10)) - Date.parse(full.through)) / 86400000 - 1;
  return <>
    <Button onClick={() => { setTab(pair ? '近七天' : '全期核对'); setOpen(true); }}>
      全店流水{lag > 0 && ' · 至 ' + date(full.through)}
    </Button>
    <Drawer title={name + ' · 全店流水'} width={510} open={open} onClose={() => setOpen(false)}
      styles={{ body: { padding: '14px 18px 28px' } }}>
      <div className="store-trade">
        <Segmented block options={['近七天', '团购回访', '全期核对']} value={tab} onChange={setTab} />
        <p>智荟宝 · {tab === '近七天' && pair ? pair.previous.start : full.start} 至 {full.through}
          {trade.origin === 'verified_replay' && ' · 双次核对'}</p>
        {lag > 0 && <Alert type="warning" message={'距昨日差 ' + lag + ' 天，仅展示已有记录'} />}
        {tab === '近七天' ? (pair ? <Weeks trade={trade} /> : <p>{reason}，暂不比较周变化。</p>) : tab === '团购回访' ? <Channels trade={trade} /> : <Checks trade={trade} />}
      </div>
    </Drawer>
  </>;
}
