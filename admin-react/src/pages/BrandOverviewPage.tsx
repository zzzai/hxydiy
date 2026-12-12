import { useEffect, useRef, useState } from 'react';
import { PageContainer } from '@ant-design/pro-components';
import { Alert, Button, Card, Col, DatePicker, Empty, Row, Space, Statistic, Table, Tag, Typography } from 'antd';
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

export default function BrandOverviewPage() {
  const [range, setRange] = useState<[Dayjs, Dayjs]>([dayjs().subtract(6, 'day'), dayjs()]);
  const [data, setData] = useState<Overview>();
  const [exceptions, setExceptions] = useState<{ items: any[]; total: number; summary?: { by_store?: any[]; overdue?: number } }>();
  const [workforce, setWorkforce] = useState<{ date?: string; summary?: any; stores?: any[] }>();
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');

  const request = useRef(0);
  const load = async (next = range) => {
    const version = ++request.current;
    setData(undefined);
    setLoading(true);
    setError('');
    try {
      const [response, exceptionResponse, workforceResponse] = await Promise.all([
        getBrandOverview(next[0].format('YYYY-MM-DD'), next[1].format('YYYY-MM-DD')),
        getBrandExceptions('open').catch(() => undefined),
        getBrandWorkforce().catch(() => undefined),
      ]);
      if (version !== request.current) return;
      setData(response.data);
      setExceptions(exceptionResponse?.data);
      setWorkforce(workforceResponse?.data);
    } catch {
      if (version !== request.current) return;
      setData(undefined);
      setError('品牌经营数据加载失败，请稍后重试。');
    } finally {
      if (version === request.current) setLoading(false);
    }
  };

  useEffect(() => { void load(); }, []);

  const stores = data?.stores || [];
  const summary = data?.summary;

  return (
    <PageContainer
      title="品牌总览"
      content="按北京时间统计。金额仅含 DIY 有效已付订单，不含智荟宝收银。评价包含到店和服务评价，待跟进指所选期间收到、当前尚未开始处理的 1～2 星评价。"
      extra={[
        <DatePicker.RangePicker
          key="range"
          value={range}
          allowClear={false}
          onChange={(values) => {
            if (!values?.[0] || !values[1]) return;
            const next: [Dayjs, Dayjs] = [values[0], values[1]];
            setRange(next);
            void load(next);
          }}
        />,
        <Button key="refresh" icon={<ReloadOutlined />} loading={loading} onClick={() => void load()}>刷新</Button>,
      ]}
    >
      {error && <Alert type="error" showIcon message={error} action={<Button size="small" onClick={() => void load()}>重试</Button>} style={{ marginBottom: 16 }} />}
      {!error && !data && !loading && <Empty description="暂无品牌经营数据" />}
      {loading && !summary && <Card loading />}
      {summary && <>
        <Row gutter={[12, 12]}>
          <Col xs={12} md={8} xl={4}><Card><Statistic title="门店数" value={summary.store_count} suffix={`/ ${summary.open_store_count} 营业`} /></Card></Col>
          <Col xs={12} md={8} xl={4}><Card><Statistic title="DIY 已付金额" value={summary.paid_amount_cents / 100} precision={2} prefix="¥" /></Card></Col>
          <Col xs={12} md={8} xl={4}><Card><Statistic title="有效订单" value={summary.paid_order_count} /></Card></Col>
          <Col xs={12} md={8} xl={4}><Card><Statistic title="每单均额" value={money(summary.average_order_value_cents)} /></Card></Col>
          <Col xs={12} md={8} xl={4}><Card><Statistic title="评价数" value={summary.review_count} suffix={summary.average_rating === null ? '' : `均分 ${ratio(summary.average_rating)}`} /></Card></Col>
          <Col xs={12} md={8} xl={4}><Card><Statistic title="低分待跟进" value={summary.pending_low_rating_count} valueStyle={summary.pending_low_rating_count > 0 ? { color: 'var(--hxy-warning)' } : undefined} /></Card></Col>
        </Row>
        <OperatingReview />
        <Card style={{ marginTop: 16 }}>
          <Space style={{ width: '100%', justifyContent: 'space-between', marginBottom: 12 }}>
            <Typography.Text strong>门店经营明细</Typography.Text>
            <Typography.Text type="secondary">更新于 {data?.generated_at ? dayjs(data.generated_at).format('YYYY-MM-DD HH:mm') : '—'}</Typography.Text>
          </Space>
          <Table<StoreOverview>
            rowKey="store_id"
            loading={loading}
            dataSource={stores}
            pagination={false}
            scroll={{ x: 1130 }}
            locale={{ emptyText: <Empty description="所选日期暂无门店数据" /> }}
            columns={[
              { title: '门店', dataIndex: 'name', render: (value, row) => <Space direction="vertical" size={0}><Typography.Text strong>{value}</Typography.Text><Typography.Text type="secondary">{row.store_code}</Typography.Text></Space> },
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
        {!workforce ? <Alert type="warning" showIcon message="跨店人力未能加载，请刷新重试。" /> :
        <Card style={{ marginTop: 16 }} title={`跨店人力${workforce?.date ? ` · ${workforce.date}` : ''}`} extra={<Space size={6}><Tag color="green">标记在岗 {workforce?.summary?.on_duty ?? 0}</Tag><Tag color="gold">请假 {workforce?.summary?.on_leave ?? 0}</Tag><Tag color="blue">今日预约 {workforce?.summary?.bookings ?? 0}</Tag></Space>}>
          <Table
            rowKey="store_id"
            size="small"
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
        </Card>}
        {!exceptions ? <Alert type="warning" showIcon message="跨店异常未能加载，请刷新重试。" /> :
        <Card style={{ marginTop: 16 }} title="跨店异常" extra={<Space size={6}><Typography.Text type="secondary">待处理 {exceptions?.total || 0} 条</Typography.Text>{exceptions?.summary?.overdue ? <Tag color="red">逾期 {exceptions.summary.overdue}</Tag> : null}</Space>}>
          <Table
            rowKey="id"
            size="small"
            dataSource={exceptions?.items || []}
            pagination={false}
            locale={{ emptyText: <Empty description="当前没有跨店待处理异常" /> }}
            columns={[
              { title: '门店', width: 180, render: (_: any, row: any) => <Space direction="vertical" size={0}><Typography.Text strong>{row.store_name}</Typography.Text><Typography.Text type="secondary">{row.store_code}</Typography.Text></Space> },
              { title: '类型', dataIndex: 'exception_type', width: 140, render: (value: string, row: any) => <Tag color={row.overdue ? 'red' : 'orange'}>{value}</Tag> },
              { title: '问题', dataIndex: 'title', ellipsis: true },
              { title: '责任人', dataIndex: 'owner', width: 110, render: (value: string) => value || <Typography.Text type="danger">未指派</Typography.Text> },
              { title: 'SLA 截止', dataIndex: 'due_at', width: 170, render: (value: string, row: any) => value ? <span style={{ color: row.overdue ? 'var(--hxy-danger)' : undefined }}>{value.slice(0, 19).replace('T', ' ')}</span> : '-' },
              { title: '发现时间', dataIndex: 'created_at', width: 170, render: (value: string) => value?.slice(0, 19).replace('T', ' ') || '-' },
            ]}
          />
        </Card>}
      </>}
    </PageContainer>
  );
}
