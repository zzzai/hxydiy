import { useEffect, useState } from 'react';
import { Alert, Button, Card, Col, Drawer, Empty, Row, Space, Table, Tag, Typography } from 'antd';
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
  if (inspection.repeated.length) return '对照' + inspection.repeated.join('、') + '两次原图与人工记录';
  if (now.state === 'unknown') return '核对本店智荟宝接入范围';
  if (membership.checks[membership.checks.length - 1]?.state === 'late' && now.state === 'on_time') return '核对上午采集延迟的原因';
  if (inspection.dates.length < 2) return '核对巡检提交记录';
  return '按现有流程跟进';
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
  const [review, setReview] = useState<Review>();
  const [failed, setFailed] = useState(false);
  const [retry, setRetry] = useState(0);
  const [selected, setSelected] = useState<StoreResult>();
  useEffect(() => {
    const controller = new AbortController();
    setFailed(false);
    getOperatingReview(controller.signal).then(({ data }) => {
      if (!controller.signal.aborted) setReview(data);
    }).catch(() => { if (!controller.signal.aborted) setFailed(true); });
    return () => controller.abort();
  }, [retry]);

  return <Card title="经营核对" style={{ marginTop: 16 }} loading={!failed && !review}>
    {failed && <Alert type="warning" message="经营核对读取失败" action={
      <Button size="small" onClick={() => setRetry(n => n + 1)}>重试</Button>} />}
    {review && <>
      <Typography.Paragraph type="secondary">
        {review.as_of.slice(0, 16).replace('T', ' ')} · 北京时间 · 不随上方日期变化
      </Typography.Paragraph>
      {!review.stores.length && <Empty description="当前没有营业中的试点门店" />}
      {review.stores.map(store => {
        const { current, partial } = store.membership;
        const { dates, repeated } = store.inspection;
        return <Row align="middle" key={store.store_id} gutter={[12, 10]} style={{ borderTop: '1px solid #edf1ee', padding: '14px 0' }}>
          <Col xs={24} md={8} xl={6}>
            <Typography.Text strong>{store.name}</Typography.Text>
            <div>{firstStep(store)}</div>
          </Col>
          <Col xs={24} md={6} xl={6}>
            <Space wrap size={4}>会员消费<Tag color={current.state === 'late' ? 'orange' : 'default'}>{status(current)}</Tag></Space>
            <div><Typography.Text type="secondary">
              {current.through ? '覆盖至 ' + current.through + (partial ? ' · 部分数据' : '') : '覆盖范围未知'}
            </Typography.Text></div>
          </Col>
          <Col xs={24} md={6} xl={8}>
            巡检 · {dates.length ? '最近提交 ' + short(dates[0]) : '近 90 天无正式提交'}
            <div><Typography.Text type="secondary">
              {dates.length < 2 ? '记录不足，无法对照' : repeated.length ? repeated.join('、') + '连续两次提示整改' : '未见连续整改提示'}
            </Typography.Text></div>
          </Col>
          <Col xs={24} md={4}>
            <Space wrap size={6}>
              <StoreTrade name={store.name} trade={store.trade} asOf={review.as_of} />
              <Button onClick={() => setSelected(store)}>查看依据</Button>
            </Space>
          </Col>
        </Row>;
      })}
    </>}
    <Drawer title={selected?.name} open={!!selected} width={480} onClose={() => setSelected(undefined)}>
      {selected && <Evidence store={selected} />}
    </Drawer>
  </Card>;
}
