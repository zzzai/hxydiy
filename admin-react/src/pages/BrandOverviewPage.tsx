import { useEffect, useState } from 'react';
import { PageContainer } from '@ant-design/pro-components';
import { Alert, Button, Card, DatePicker, Empty, Space, Table, Tag, Typography } from 'antd';
import { ReloadOutlined } from '@ant-design/icons';
import dayjs, { type Dayjs } from 'dayjs';
import OperatingReview from './OperatingReview';
import { getBrandExceptions, getBrandOverview, getBrandWorkforce } from '../api';

type StoreOverview = {
  store_id: number;
  store_code: string;
  name: string;
  city: string;
  status: string;
  paid_order_count: number;
  paid_amount_cents: number;
  customer_count: number;
  review_count: number;
  average_rating: number | null;
  low_rating_count: number;
  pending_low_rating_count: number;
};

type Overview = {
  period: { start_date: string; end_date: string; timezone: string };
  summary: {
    store_count: number;
    open_store_count: number;
    paid_order_count: number;
    paid_amount_cents: number;
    average_order_value_cents: number | null;
    review_count: number;
    average_rating: number | null;
    low_rating_count: number;
    pending_low_rating_count: number;
  };
  stores: StoreOverview[];
  generated_at: string;
};

const statusLabels: Record<string, string> = {
  preparing: '筹备中',
  trial_open: '试营业',
  open: '营业中',
  suspended: '暂停营业',
  closed: '已停业',
};

const statusColors: Record<string, string> = {
  preparing: 'gold',
  trial_open: 'green',
  open: 'green',
  suspended: 'orange',
  closed: 'default',
};

function money(cents?: number | null) {
  if (cents === null || cents === undefined) return '—';
  return `¥${(cents / 100).toFixed(2)}`;
}

function ratio(value?: number | null) {
  return value === null || value === undefined ? '—' : value.toFixed(2);
}


type DateRange = [Dayjs, Dayjs];
type Focus = 'all' | 'overdue' | 'unassigned';
type Issue = {
  id: number; store_id: number; store_name: string; exception_type: string; title: string;
  owner: string | null; assigned_staff_id: number | null; overdue: boolean; due_at?: string; created_at?: string;
};
type Issues = { total: number; matched: number; items: Issue[]; summary: { overdue: number; unassigned: number } };
const focusNames = {all: '全部', overdue: '已逾期', unassigned: '未指派'};
const perPage = 20;
const sections = ['经营核对', '跨店异常', '订单与评价', '跨店人力'] as const;

function beijingStamp(value?: string | null) {
  if (!value) return '—';
  const stamp = /(?:Z|[+-]\d\d:\d\d)$/.test(value) ? value : value + 'Z';
  const time = Date.parse(stamp);
  return Number.isFinite(time) ? new Date(time + 8 * 3600000).toISOString().slice(0,16).replace('T', ' ') : '—';
}

function Orders({ range, change }: { range: DateRange; change: (v: DateRange) => void }) {
  const [data, setData] = useState<Overview>();
  const [error, setError] = useState(false);
  const [revision, retry] = useState(0);
  useEffect(() => {
    let active = true;
    setError(false);
    getBrandOverview(range[0].format('YYYY-MM-DD'), range[1].format('YYYY-MM-DD'))
      .then(result => { if (active) setData(result.data); })
      .catch(() => { if (active) setError(true); });
    return () => { active = false; };
  }, [range, revision]);
  const summary = data?.summary;
  const stores = data?.stores || [];
  const loading = !data && !error;
  return <>
    <header className="brand-caption">
      <h2>DIY 订单与全部评价</h2>
      <DatePicker.RangePicker value={range} allowClear={false} onChange={dates => {
        if (dates?.[0] && dates[1]) { setData(undefined); change([dates[0], dates[1]]); }
      }}/>
    </header>
    <p className="brand-note">按北京时间筛选。订单按创建日统计，仅含有效已付 DIY 订单。评价含到店和服务评价，低分待跟进指期间收到且尚未开始处理的 1～2 星评价。</p>
    {error && <Alert type="warning" message="订单与评价未能加载" action={<Button onClick={() => retry(n => n+1)}>重试</Button>}/>}
    {loading && <Card loading/>}
    {summary && <>
      <dl className="brand-order-totals brand-surface">
        <div><dt>营业 / 全部门店</dt><dd>{summary.open_store_count} / {summary.store_count}</dd></div>
        <div><dt>DIY 已付金额</dt><dd>{money(summary.paid_amount_cents)}</dd></div>
        <div><dt>有效订单</dt><dd>{summary.paid_order_count}</dd></div>
        <div><dt>每单均额</dt><dd>{money(summary.average_order_value_cents)}</dd></div>
        <div><dt>评价数 / 均分</dt><dd>{summary.review_count} / {ratio(summary.average_rating)}</dd></div>
        <div><dt>低分待跟进</dt><dd>{summary.pending_low_rating_count}</dd></div>
      </dl>
        <Card style={{ marginTop: 16 }}>
          <Space wrap style={{ width: '100%', justifyContent: 'space-between', marginBottom: 12 }}>
            <Typography.Text strong>DIY 订单与评价明细</Typography.Text>
            <Typography.Text type="secondary">更新于 {data?.generated_at ? beijingStamp(data.generated_at) : '—'}</Typography.Text>
          </Space>
          <Table<StoreOverview>
            rowKey="store_id"
            loading={loading}
            dataSource={stores}
            pagination={false}
            scroll={{ x: 1130 }}
            locale={{ emptyText: <Empty description="所选日期暂无门店数据" /> }}
            columns={[
              { title: '门店', dataIndex: 'name', width: 164, fixed: 'left', render: (value, row) => <Space direction="vertical" size={0}><Typography.Text strong>{value}</Typography.Text><Typography.Text type="secondary">{row.store_code}</Typography.Text></Space> },
              { title: '城市', dataIndex: 'city', width: 110 },
              { title: '状态', dataIndex: 'status', width: 100, render: (value) => <Tag color={statusColors[value]}>{statusLabels[value] || value}</Tag> },
              { title: 'DIY 已付金额', dataIndex: 'paid_amount_cents', width: 130, align: 'right', render: (value) => money(value) },
              { title: '有效订单', dataIndex: 'paid_order_count', width: 100, align: 'right' },
              { title: '顾客数', dataIndex: 'customer_count', width: 100, align: 'right' },
              { title: '评价数', dataIndex: 'review_count', width: 90, align: 'right' },
              { title: '均分', dataIndex: 'average_rating', width: 80, align: 'right', render: (value) => ratio(value) },
              { title: '低分总数', dataIndex: 'low_rating_count', width: 96, align: 'right' },
              { title: '低分待跟进', dataIndex: 'pending_low_rating_count', width: 110, align: 'right', render: (value) => <span style={{ color: value > 0 ? 'var(--hxy-warning)' : undefined }}>{value}</span> },
            ]}
          />
        </Card>
    </>}
  </>;
}

function Workforce() {
  const [workforce, setWorkforce] = useState<{ date?: string; summary?: { on_duty: number; on_leave: number; bookings: number }; stores?: any[] }>();
  const [error, setError] = useState(false);
  useEffect(() => {
    let active = true;
    getBrandWorkforce().then(result => { if (active) setWorkforce(result.data); }).catch(() => { if (active) setError(true); });
    return () => { active = false; };
  }, []);
  if (error) return <Alert type="warning" showIcon message="跨店人力未能加载，请刷新重试。" />;
  if (!workforce) return <Card loading/>;
  return (
        <Card style={{ marginTop: 16 }} title={`跨店人力${workforce?.date ? ` · ${workforce.date}` : ''}`} extra={<Space wrap size={6}><Tag color="green">标记在岗 {workforce?.summary?.on_duty ?? '—'}</Tag><Tag color="gold">请假 {workforce?.summary?.on_leave ?? '—'}</Tag><Tag color="blue">今日预约 {workforce?.summary?.bookings ?? '—'}</Tag></Space>}>
          <Table
            rowKey="store_id"
            size="small" scroll={{ x: 690 }}
            caption="按技师档案的在岗、服务中状态统计，扣除请假人员，未核对实际出勤。"
            dataSource={workforce.stores || []}
            pagination={false}
            locale={{ emptyText: <Empty description="暂无门店人力数据" /> }}
            expandable={{
              expandedRowRender: (row: any) => <Space wrap size={6}>{(row.technicians || []).map((tech: any) => <Tag key={tech.technician_id} color={tech.on_leave ? 'gold' : tech.status === 'busy' ? 'processing' : tech.on_duty ? 'green' : 'default'}>{tech.name} · {tech.status_label}{tech.booking_count ? ` · ${tech.booking_count} 单` : ''}</Tag>)}</Space>,
            }}
            columns={[
              { title: '门店', dataIndex: 'store_name', render: (value: string, row: any) => <Space direction="vertical" size={0}><Typography.Text strong>{value}</Typography.Text><Typography.Text type="secondary">{row.store_code}</Typography.Text></Space> },
              { title: '技师数', dataIndex: 'technician_count', width: 100, align: 'right' },
              { title: '标记在岗', dataIndex: 'on_duty', width: 90, align: 'right' },
              { title: '请假', dataIndex: 'on_leave', width: 90, align: 'right' },
              { title: '今日预约', dataIndex: 'booking_count', width: 110, align: 'right' },
            ]}
          />
        </Card>
  );
}

function IssuesList({ issues, focus, page, select, failed }: {
  issues?: Issues; focus: Focus; page: number; failed: boolean; select: (focus: Focus, page: number) => void;
}) {
  if (failed) return <Alert type="warning" showIcon message="跨店异常读取失败，请刷新重试。"/>;
  if (!issues) return <Card loading/>;
  const counts = {all: issues.total, overdue: issues.summary.overdue, unassigned: issues.summary.unassigned};
  return <section className="brand-surface">
    <header className="brand-caption"><h2>待处理异常</h2><span>北京时间 · 逾期与未指派可重叠</span></header>
    <div className="brand-metrics" role="group" aria-label="异常筛选">
      {(Object.keys(focusNames) as Focus[]).map(key => <button key={key} aria-pressed={focus === key}
        onClick={() => select(key,1)}>{focusNames[key]} {counts[key]}</button>)}
    </div>
    <Table<Issue> rowKey="id" dataSource={issues.items} size="middle" scroll={{x:740}}
      pagination={{ current:page, total:issues.matched, pageSize:perPage, showSizeChanger:false, hideOnSinglePage:true,
        onChange: number => select(focus, number) }}
      locale={{emptyText:<Empty description="当前筛选下没有待处理异常"/>}}
      columns={[
        {title:'问题', width:240, render:(_,row)=><details className="brand-issue"><summary>{row.title || row.exception_type}</summary>
          <div>{row.exception_type} · 编号 {row.id}</div><div>发现于 {beijingStamp(row.created_at)}</div></details>},
        {title:'门店', dataIndex:'store_name'},
        {title:'责任人', width:120, render:(_,row) => row.assigned_staff_id == null
          ? <Typography.Text type="warning">未指派</Typography.Text> : row.owner || '姓名待核对'},
        {title:'处理期限', width:210, render:(_,row)=><Typography.Text type={row.overdue ? 'danger' : undefined}>
          {row.overdue && '已逾期 · '}{beijingStamp(row.due_at)}</Typography.Text>},
      ]}/>
  </section>;
}

export default function BrandOverviewPage() {
  const [active, setActive] = useState<typeof sections[number]>('经营核对');
  const [range, setRange] = useState<DateRange>(() => {
    const day = dayjs(beijingStamp(new Date().toISOString()).slice(0,10));
    return [day.subtract(6,'day'),day];
  });
  const [revision, refresh] = useState(0);
  const [focus, setFocus] = useState<Focus>('all');
  const [page, setPage] = useState(1);
  const [issues, setIssues] = useState<Issues>();
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    const controller = new AbortController();
    setFailed(false);
    setIssues(undefined);
    getBrandExceptions('open',focus,(page-1)*perPage,perPage,controller.signal)
      .then(({data}) => {
        if (controller.signal.aborted) return;
        if (!Number.isInteger(data.matched) || !Number.isInteger(data.summary?.unassigned)) throw new Error('Exception queue version mismatch');
        if (!data.items.length && page > 1) { setPage(1); return; }
        setIssues(data);
      }).catch(() => { if (!controller.signal.aborted) setFailed(true); });
    return () => controller.abort();
  }, [focus,page,revision]);
  const select = (next: Focus, number: number) => {
    if (next !== focus || number !== page) { setIssues(undefined); setFocus(next); setPage(number); }
    setActive('跨店异常');
  };
  return <PageContainer title="品牌总览" extra={[
    <Button key="refresh" icon={<ReloadOutlined/>} onClick={() => refresh(n=>n+1)}>刷新</Button>,
  ]}>
    <div className="brand-desk">
      <div className="brand-tabs" role="group" aria-label="总部业务">
        {sections.map(name => <button key={name} aria-pressed={active === name} onClick={() => setActive(name)}>{name}</button>)}
      </div>
      {active === '经营核对' && <>
        {issues ? <div className="brand-alerts"><button onClick={() => select('all', 1)}>待处理异常 <b>{issues.total}</b></button>
          <button onClick={() => select('overdue',1)}>已逾期 <b>{issues.summary.overdue}</b></button>
          <button onClick={() => select('unassigned',1)}>未指派 <b>{issues.summary.unassigned}</b></button></div>
          : <p className="brand-note" role="status">{failed ? '跨店异常未能加载，请刷新重试。' : '正在核对跨店异常…'}</p>}
        <OperatingReview key={revision}/>
      </>}
      {active === '跨店异常' && <IssuesList issues={issues} failed={failed} focus={focus} select={select} page={page}/>}
      {active === '订单与评价' && <Orders key={revision} range={range} change={setRange}/>}
      {active === '跨店人力' && <Workforce key={revision}/>}
    </div>
  </PageContainer>;
}
