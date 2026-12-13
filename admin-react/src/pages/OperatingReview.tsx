import { useEffect, useState } from 'react';
import { Alert, Button, Card, Drawer, Empty, Space, Table, Tag, Typography } from 'antd';
import { formatTrade, metrics, tradeComparison, type Metric } from './tradeComparison';
import './brandOperations.css';
import { getOperatingReview } from '../api';
import StoreTrade, { type Trade } from './StoreTrade';

const states = {
  unknown: '未见接入批次', incomplete: '批次不完整', before_check: '未到核对时间',
  late: '更新滞后', on_time: '已到昨日',
};
const verdicts = { pass: '通过', fix: '整改', retake: '补拍', unknown: '缺少结论' };
type Verdict = keyof typeof verdicts;
type Check = { date: string; through: string | null; state: keyof typeof states; days_behind: number | null };
type Area = {
  area: string; earlier: Verdict | null; latest: Verdict; repeat: boolean;
  earlier_manual: Verdict[]; latest_manual: Verdict[];
};
type StoreResult = {
  store_id: number; name: string;
  trade?: Trade | null;
  membership: {
    current: Check; checks: Check[]; partial: boolean;
    cohort: null | { start: string; before: string; through: string; initial: number; additional: number;
      still_one: number; excluded: number };
  };
  inspection: { dates: string[]; areas: Area[]; repeated: string[] };
};
type Review = { as_of: string; stores: StoreResult[] };

const short = (date: string) => date.slice(5).replace('-', '/');
const status = (item: Check) => item.state === 'late' ? '落后 ' + item.days_behind + ' 天' : states[item.state];

function firstStep({ membership, inspection }: StoreResult) {
  const now = membership.current;
  if (now.state === 'incomplete') return '先查采集时间和末页，暂停解读变化';
  if (now.state === 'late') return '先查智荟宝采集与入库记录';
  if (inspection.repeated.length) return '核对' + inspection.repeated.join('、') + '的两次原图和整改结果';
  if (now.state === 'unknown') return '核对本店智荟宝接入范围';
  if (membership.checks[membership.checks.length - 1]?.state === 'late' && now.state === 'on_time') return '核对上午采集延迟的原因';
  if (inspection.dates.length < 2) return '核对巡检提交记录';
  if (now.state === 'before_check') return '等待上午 10 点核对会员批次';
  return '本次核对未见新增提醒';
}

function conclusion(value: Verdict | null, manual: Verdict[]) {
  if (!value) return <Typography.Text type="secondary">未纳入</Typography.Text>;
  return <>{verdicts[value]}{manual.length > 0 && <div><Typography.Text type="secondary">
    人工{manual.map(v => verdicts[v]).join('、')}
  </Typography.Text></div>}</>;
}

function Evidence({ store }: { store: StoreResult }) {
  const { membership: { checks, cohort, current, partial }, inspection: { areas, dates, repeated } } = store;
  return <>
    <Typography.Title level={5}>智荟宝 · 会员消费</Typography.Title>
    <Typography.Paragraph>
      {current.through ? '可用批次覆盖至 ' + current.through : '未查到可用批次，无法判断消费变化。'}
      {current.through && partial && '。范围有限，仅分析可确认归属的消费记录。'}
    </Typography.Paragraph>
    {cohort && <Card size="small" style={{ background: '#f1faf6', marginBottom: 16 }}>
      从 {cohort.start} 至 {cohort.before}，有 {cohort.initial} 位会员仅在一天消费。
      继续观察至 {cohort.through}，<strong>{cohort.additional} 位新增消费日</strong>，
      {cohort.still_one} 位仍只有一天，{cohort.excluded} 位因记录变化排除。
      <div><Typography.Text type="secondary">仅描述同一批人，不代表营销效果或全店回访率。</Typography.Text></div>
    </Card>}
    <Typography.Paragraph type="secondary">最近 7 天 · 北京时间 10 点回放，按当时已入库的批次还原。晚到的记录不会消除上午的缺口。</Typography.Paragraph>
    <Table<Check> rowKey="date" size="small" pagination={false} dataSource={[...checks].reverse()} columns={[
      { title: '核对日', render: (_, row) => short(row.date) },
      { title: '覆盖至', render: (_, row) => row.through ? short(row.through) : '未知' },
      { title: '当时进度', render: (_, row) => status(row) },
    ]} />
    <Typography.Title level={5} style={{ marginTop: 24 }}>区域巡检 · 最近两次正式提交</Typography.Title>
    {!dates.length ? <Typography.Paragraph>近 90 天未查到已提交的巡检，无法对照。</Typography.Paragraph> : <>
      <Typography.Paragraph>
        {dates.length === 1 ? '仅有一次提交，无法判断重复。' : repeated.length
          ? repeated.join('、') + '连续两次被 AI 提示整改。请对照原图，核对问题是否相同。'
          : '未发现同一标准下连续两次提示整改的区域。'}
      </Typography.Paragraph>
      <Table<Area> rowKey="area" size="small" pagination={false} dataSource={areas} columns={[
        { title: '区域', render: (_, row) => <>{row.area}{row.repeat && <div><Tag color="gold">重复提示</Tag></div>}</> },
        { title: dates[1] ? short(dates[1]) : '无上次', render: (_, row) => conclusion(row.earlier, row.earlier_manual) },
        { title: short(dates[0]), render: (_, row) => conclusion(row.latest, row.latest_manual) },
      ]} />
      <Typography.Paragraph type="secondary" style={{ marginTop: 12 }}>
        按原图显示 AI 初判，人工处理另列。补拍不算整改。历史提示不代表问题仍未解决，不派单、不扣分。
      </Typography.Paragraph>
    </>}
  </>;
}

export default function OperatingReview() {
  const [metric, setMetric] = useState<Metric>('gross');
  const [review, setReview] = useState<Review>();
  const [failed, setFailed] = useState(false);
  const [retry, setRetry] = useState(0);
  const [selected, setSelected] = useState<StoreResult>();
  useEffect(() => {
    const controller = new AbortController();
    setFailed(false); setReview(undefined); setSelected(undefined);
    getOperatingReview(controller.signal).then(({ data }) => {
      if (!controller.signal.aborted) setReview(data);
    }).catch(() => { if (!controller.signal.aborted) setFailed(true); });
    return () => controller.abort();
  }, [retry]);

  if (failed) return <Alert type="warning" message="经营核对读取失败" action={
    <Button size="small" onClick={() => setRetry(n => n + 1)}>重试</Button>} />;
  if (!review) return <Card loading aria-label="正在读取经营核对"/>;
  if (!review.stores.length) return <Empty description="当前没有营业中的试点门店" />;
  const { rows, totals, max } = tradeComparison(review.stores, review.as_of, metric);
  const difference = (now: number, prior: number) => now === prior ? '持平' : formatTrade(now - prior, metric, true);
  const period = (p: { start: string; through: string }) => short(p.start) + ' – ' + short(p.through);
  return <div className="brand-review">
    <section className="brand-surface" aria-label="全店经营核对">
      <header className="brand-caption">
        <h2>智荟宝 · 全店收银</h2>
        <time>核对时间 {review.as_of.slice(0,16).replace('T',' ')} 北京时间</time>
      </header>
      <div className="brand-metrics" role="group" aria-label="选择收银指标">
        {(Object.keys(metrics) as Metric[]).map(key => <button key={key} aria-pressed={metric === key}
          onClick={() => setMetric(key)}>{metrics[key].label}</button>)}
      </div>
      <div className="brand-chart" aria-live="polite">
        <div className="brand-figure">
          <span>{totals ? rows.length + ' 店合计 · ' : '分店查看 · '}{metrics[metric].label}</span>
          {totals ? <>
            <strong>{formatTrade(totals.current, metric)}</strong>
            <span>较前七天 <b>{difference(totals.current, totals.prior)}</b></span>
            <small>本期 {period(totals.period.recent)}<br/>上期 {period(totals.period.previous)}</small>
            {totals.period.lag > 0 && <em>历史数据 · 距昨日差 {totals.period.lag} 天</em>}
          </> : <p>覆盖日期不同或记录不足，暂不合计。</p>}
        </div>
        <div className="brand-bars">
          {rows.map(({store, pair, values, reason}) => <article key={store.store_id}>
            <header><strong>{store.name}</strong>
              {values && <span>变化 {difference(values.current, values.prior)}</span>}</header>
            {values && pair ? <>
              {!totals && <small>{pair.recent.through} 截止{pair.lag > 0 && ' · 距昨日差 ' + pair.lag + ' 天'}</small>}
              {(['current', 'prior'] as const).map(k => <div className={'brand-bar ' + k} key={k}>
                <span>{k === 'current' ? '本期' : '上期'}</span><i aria-hidden="true"><i style={{width: (100 * values[k] / max) + '%'}}/></i>
                <b>{formatTrade(values[k], metric)}</b></div>)}
            </> : <small>{reason}</small>}
          </article>)}
        </div>
      </div>
      <p className="brand-note">{metric === 'group' ? '美团、抖音按正常单的收银标记去重。双渠道只计一张，平台结算另核。'
        : metric === 'bills' ? '正常单按账单计数。一张单可含多位顾客，单数不能替代客流。' :
          '正常单含储值、优惠等，未扣退款。其他账单已剔除含卡整单。金额不代表服务收入，勿与 DIY 相加。'}</p>
    </section>
    <div className="brand-caption"><h2>逐店核对</h2><span>会员、巡检分别核查</span></div>
    <div className="brand-stores">{review.stores.map((store, index) => {
      const {current, partial} = store.membership;
      const {dates, repeated} = store.inspection;
      const {pair} = rows[index];
      return <article key={store.store_id} className="brand-surface">
        <h3>{store.name}</h3>
        {pair && <div className="brand-breakdown">
          <span>含卡整单变化<b>{formatTrade(pair.recent.card_cents - pair.previous.card_cents, 'gross', true)}</b></span>
          <span>其他账单变化<b>{formatTrade(metrics.other.read(pair.recent) - metrics.other.read(pair.previous), 'other', true)}</b></span>
        </div>}
        <dl>
          <dt>会员消费</dt><dd>{status(current)}{current.through ? ' · 至 ' + short(current.through) : ''}{partial && ' · 部分数据'}</dd>
          <dt>区域巡检</dt><dd>{dates.length ? '上次 ' + short(dates[0]) : '近 90 天无正式提交'}
            {dates.length > 0 && (dates.length < 2 ? ' · 无法对照' : repeated.length ? ' · ' + repeated.length + ' 区连续提示整改' : ' · 未见连续整改提示')}</dd>
        </dl>
        <p>{firstStep(store)}</p>
        <Space wrap><StoreTrade name={store.name} trade={store.trade} asOf={review.as_of} />
          <Button onClick={() => setSelected(store)}>查看依据</Button></Space>
      </article>;
    })}</div>
    <Drawer title={selected?.name} open={!!selected} width={480} onClose={() => setSelected(undefined)}>
      {selected && <Evidence store={selected} />}
    </Drawer>
  </div>;
}
