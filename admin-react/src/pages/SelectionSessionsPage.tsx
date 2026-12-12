import { useEffect, useRef, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { Alert, App, Button, Card, Collapse, Descriptions, Drawer, Empty, Input, Modal, Segmented, Select, Space, Table, Tag, Typography } from 'antd';
import { CheckOutlined, CloseOutlined, ReloadOutlined } from '@ant-design/icons';
import { approveSelectionChangeRequest, cancelSelectionServiceLine, cancelSelectionSession, confirmSelectionSession, getCustomerProfileRecords, getSelectionChangeRequests, getSelectionSessions, getStaff, redeemAnnualGift, rejectSelectionChangeRequest } from '../api';
import { assignSelectionPosition, getLiveServicePositionMap } from '../api';
import { canApproveSelectionChange, canRejectSelectionChange, selectionChangeItemSummary } from '../selectionChanges';
import { selectionSource } from '../dailyOperations';
import { buildServiceReferenceDisplay } from '../serviceReferenceDisplay';

const STATUS: Record<string, { label: string; color: string }> = {
  submitted: { label: '待确认', color: 'processing' }, confirmed: { label: '已确认', color: 'success' },
  cancelled: { label: '已取消', color: 'default' }, expired: { label: '已过期', color: 'default' },
};
const sourceLabel = selectionSource;
const itemSummary = (items: any[]) => (items || []).map((item) => `${item.name || `项目 ${item.project_id}`}${item.quantity > 1 ? ` ×${item.quantity}` : ''}`).join('、') || '未填写项目';
const dateText = (value?: string) => value ? new Date(value).toLocaleString('zh-CN', { hour12: false }) : '-';

export default function SelectionSessionsPage() {
  const { message, modal } = App.useApp();
  const readOnly = getStaff()?.role === 'staff';
  const [params, setParams] = useSearchParams();
  const [filter, setFilter] = useState('submitted');
  const status = !readOnly && params.get('stale') === '1' ? 'stale' : filter;
  const [page, setPage] = useState(1);
  const [total, setTotal] = useState(0);
  const pagination = { current: page, pageSize: 20, total, showSizeChanger: false, onChange: setPage };
  const [items, setItems] = useState<any[]>([]);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState('');
  const [changeError, setChangeError] = useState('');
  const [positionError, setPositionError] = useState('');
  const loadVersion = useRef(0);
  const [selected, setSelected] = useState<any | null>(null);
  const [changeRequests, setChangeRequests] = useState<any[]>([]);
  const [changeLoading, setChangeLoading] = useState(false);
  const [profileRecords, setProfileRecords] = useState<any[]>([]);
  const [assignment, setAssignment] = useState<any | null>(null);
  const [positionOptions, setPositionOptions] = useState<Array<{ value: number; label: string }>>([]);
  const [targetRoomId, setTargetRoomId] = useState<number | undefined>();
  const [positionLoading, setPositionLoading] = useState(false);
  const [assigning, setAssigning] = useState(false);
  const load = async () => {
    const version = ++loadVersion.current;
    setLoading(true); setLoadError('');
    try {
      const response = await getSelectionSessions(
        ['all', 'unassigned', 'stale'].includes(status) ? undefined : status,
        status === 'unassigned' || undefined, { page, page_size: 20 }, undefined, status === 'stale' || undefined,
      );
      if (!Array.isArray(response.data?.items) || !Number.isFinite(response.data.total)) throw new Error('Invalid selection response');
      if (version === loadVersion.current) {
        setItems(response.data.items);
        setTotal(response.data.total);
        if (!response.data.items.length && page > 1) setPage(Math.max(1, Math.ceil(response.data.total / 20)));
      }
    } catch { if (version === loadVersion.current) { setItems([]); setLoadError('选单加载失败，暂时无法确认是否有新需求。请重试。'); } }
    finally { if (version === loadVersion.current) setLoading(false); }
  };
  const loadChangeRequests = async () => {
    setChangeLoading(true); setChangeError('');
    try { const response = await getSelectionChangeRequests(); setChangeRequests(response.data?.items || []); }
    catch { setChangeError('追加项目加载失败，请重新获取，避免遗漏顾客加选。'); }
    finally { setChangeLoading(false); }
  };
  useEffect(() => { setItems([]); void load(); return () => { loadVersion.current++; }; }, [status, page]);
  useEffect(() => { if (!readOnly) void loadChangeRequests(); }, [readOnly]);
  useEffect(() => {
    let active = true;
    setProfileRecords([]);
    if (readOnly || !selected?.customer?.id) return;
    void getCustomerProfileRecords(selected.customer.id).then(response => {
      if (active) setProfileRecords(response.data?.items || []);
    }).catch(() => { if (active) setProfileRecords([]); });
    return () => { active = false; };
  }, [readOnly, selected]);
  const loadPositionOptions = async () => {
    setPositionLoading(true); setPositionError('');
    try {
      const response = await getLiveServicePositionMap();
      setPositionOptions(response.data.positions
        .filter((position) => position.state === 'available' && position.operational_status === 'active')
        .map((position) => ({ value: position.id, label: position.customer_label || position.name })));
    } catch { setPositionOptions([]); setPositionError('服务位加载失败，请刷新后再安排。'); }
    finally { setPositionLoading(false); }
  };
  const openAssignment = (record: any) => {
    setAssignment(record); setTargetRoomId(undefined); setPositionOptions([]);
    void loadPositionOptions();
  };
  const assignPosition = async () => {
    if (!assignment || !targetRoomId || assigning) return;
    setAssigning(true);
    try {
      await assignSelectionPosition(assignment.id, targetRoomId);
      message.success('座位已安排，原选单项目与价格保持不变');
      setAssignment(null); setSelected(null); await load();
    } catch { /* Keep the same target so an uncertain request can be safely retried. */ }
    finally { setAssigning(false); }
  };
  const act = (record: any, action: 'confirm' | 'cancel') => modal.confirm({
    title: action === 'confirm' ? '确认接收这份选单？' : '取消这份选单？',
    content: action === 'confirm' ? '确认本次服务项目与金额；未入座也可先确认，座位稍后安排。' : '取消后本次需求不再进入门店处理队列。',
    okText: action === 'confirm' ? '确认接收' : '取消选单', cancelText: '返回',
    okButtonProps: action === 'cancel' ? { danger: true } : undefined,
    onOk: async () => { try { await (action === 'confirm' ? confirmSelectionSession(record.id) : cancelSelectionSession(record.id)); message.success(action === 'confirm' ? '已确认服务项目' : '已取消服务选单'); setSelected(null); await load(); } catch { /* 全局请求拦截器已提示 */ } },
  });
  const approveChange = (request: any) => modal.confirm({
    title: '确认这次服务中加选？',
    content: '确认后新增项目会进入实际服务项；服务结束后系统会再次拒绝过期请求。',
    okText: '确认加选',
    cancelText: '返回',
    onOk: async () => {
      await approveSelectionChangeRequest(request.id);
      message.success('加选已确认并进入服务项');
      await loadChangeRequests();
    },
  });
  const rejectChange = (request: any) => {
    let reason = '';
    modal.confirm({
      title: '拒绝这次服务中加选？',
      content: <Input.TextArea autoFocus rows={3} maxLength={256} placeholder="填写拒绝原因" onChange={(event) => { reason = event.target.value; }} />,
      okText: '拒绝加选',
      cancelText: '返回',
      okButtonProps: { danger: true },
      onOk: async () => {
        if (!reason.trim()) {
          message.error('请填写拒绝原因');
          return Promise.reject(new Error('reason-required'));
        }
        await rejectSelectionChangeRequest(request.id, reason.trim());
        message.success('加选已拒绝');
        await loadChangeRequests();
      },
    });
  };
  const redeemGift = (item: any) => {
    if (!selected?.customer?.membership_cycle_id || !item.service_line_id) {
      message.error('当前顾客没有可核销的年度会员周期');
      return;
    }
    modal.confirm({
      title: '核销年度赠送服务？',
      content: '系统会再次验证该服务为本店已发布、门店价不高于99元且无加项的未开始服务；核销后该服务行金额将变为0元。',
      okText: '确认核销', cancelText: '返回',
      onOk: async () => {
        const idempotencyKey = globalThis.crypto?.randomUUID?.() || `annual-gift-${Date.now()}-${item.service_line_id}`;
        const response = await redeemAnnualGift(selected.id, { cycle_id: selected.customer.membership_cycle_id, service_line_id: item.service_line_id, idempotency_key: idempotencyKey });
        setSelected(response.data); message.success('年度赠送权益已核销'); await load();
      },
    });
  };
  const cancelServiceLine = (item: any) => {
    if (!selected?.id || !item.service_line_id) return;
    let reason = '';
    modal.confirm({
      title: '取消这项服务？',
      content: <Input.TextArea autoFocus rows={3} maxLength={200} placeholder="填写取消原因" onChange={(event) => { reason = event.target.value; }} />,
      okText: '取消服务', cancelText: '返回', okButtonProps: { danger: true },
      onOk: async () => {
        if (reason.trim().length < 2) { message.error('请填写至少2个字的取消原因'); return Promise.reject(new Error('reason-required')); }
        const response = await cancelSelectionServiceLine(selected.id, item.service_line_id, reason.trim());
        setSelected(response.data); message.success('服务项目已取消；如已核销赠送权益，权益已释放'); await load();
      },
    });
  };
  if (readOnly) return <Space direction="vertical" size={18} style={{ width: '100%' }}>
    <div className="page-heading"><div><Typography.Title level={3} style={{ margin: 0 }}>到店服务选单</Typography.Title><Typography.Text type="secondary">仅查看本店已提交的服务需求</Typography.Text></div><Button icon={<ReloadOutlined />} onClick={() => void load()} loading={loading}>刷新</Button></div>
    <Card>{loadError ? <Alert type="error" showIcon message={loadError} action={<Button onClick={() => void load()}>重试加载</Button>} /> : !loading && !items.length ? <Empty description="暂无选单" /> : <Table rowKey="id" loading={loading} dataSource={items} pagination={pagination} columns={[
      { title: '提交时间', dataIndex: 'submitted_at', width: 180, render: dateText },
      { title: '来源', dataIndex: 'source', width: 180, render: (value: string, record: any) => <Tag>{sourceLabel(value)}{record.device_label ? ` · ${record.device_label}` : ''}</Tag> },
      { title: '座位', render: (_: unknown, record: any) => record.position?.name || (record.needs_position_assignment ? '待安排座位' : '未安排座位') },
      { title: '服务需求', dataIndex: 'items', render: (value: any[]) => <Typography.Text ellipsis style={{ maxWidth: 480, display: 'inline-block' }}>{itemSummary(value)}</Typography.Text> },
      { title: '状态', dataIndex: 'status', width: 90, render: (value: string) => <Tag color={STATUS[value]?.color}>{STATUS[value]?.label || value}</Tag> },
    ]} />}</Card>
  </Space>;
  return <Space direction="vertical" size={18} style={{ width: '100%' }}>
    <div className="page-heading"><div><Typography.Title level={3} style={{ margin: 0 }}>到店服务选单</Typography.Title><Typography.Text type="secondary">先接收顾客选单，再安排服务；未入座也可确认项目与金额</Typography.Text></div><Button icon={<ReloadOutlined />} onClick={() => void load()} loading={loading}>刷新</Button></div>
    <Modal title="给这份选单安排座位" open={Boolean(assignment)} okText="确认安排" cancelText="返回" confirmLoading={assigning} okButtonProps={{ disabled: !targetRoomId || positionLoading }} onOk={() => void assignPosition()} onCancel={() => { if (!assigning) setAssignment(null); }}>
      <Space direction="vertical" style={{ width: '100%' }}>
        <Typography.Text>选单号：{assignment?.id}</Typography.Text>
        <Typography.Paragraph>{itemSummary(assignment?.items)}</Typography.Paragraph>
        {positionError && <Alert type="error" showIcon message={positionError} />}
        <Select aria-label="安排座位" placeholder="选择当前可用的座位" style={{ width: '100%' }} value={targetRoomId} onChange={setTargetRoomId} loading={positionLoading} options={positionOptions} disabled={assigning} notFoundContent={positionLoading ? '正在加载' : positionError ? '暂未获取服务位，请刷新' : '暂无可用座位'} />
        <Button onClick={() => void loadPositionOptions()} loading={positionLoading} disabled={assigning}>刷新可用座位</Button>
        <Typography.Text type="secondary">安排后保留原选单，服务仍需技师确认开始。多人房间的其他床位是否可接待，以系统核验为准。</Typography.Text>
      </Space>
    </Modal>
    <Card><Segmented value={status} onChange={value => {
      setPage(1);
      if (value !== 'stale') setFilter(String(value));
      setParams(value === 'stale' ? { stale: '1' } : {}, { replace: true });
    }} options={[{ label: '待安排座位', value: 'unassigned' }, { label: '待确认', value: 'submitted' }, { label: '已确认', value: 'confirmed' }, { label: '超 30 分钟', value: 'stale' }, { label: '已取消', value: 'cancelled' }, { label: '全部', value: 'all' }]} /></Card>
    {status === 'stale' && <Alert type="info" showIcon message="提交超过 30 分钟且未记录开始服务。旧单缺少提交时间时按确认时间计算，两者都缺时不判超时。" />}
    {changeError && <Alert type="error" showIcon message={changeError} action={<Button onClick={() => void loadChangeRequests()}>重新获取加选</Button>} />}
    {changeLoading || changeRequests.length > 0 ? <Card title="服务中追加项目" extra={<Button icon={<ReloadOutlined />} loading={changeLoading} onClick={() => void loadChangeRequests()}>刷新</Button>}>
      <Table rowKey="id" loading={changeLoading} dataSource={changeRequests} pagination={false} columns={[
        { title: '提交时间', dataIndex: 'created_at', width: 180, render: dateText },
        { title: '服务位来源', render: (_: unknown, record: any) => `${sourceLabel(record.selection?.source)} · ${record.selection?.device_label || '顾客设备'}` },
        { title: '新增项目', dataIndex: ['revision', 'added_items'], render: (value: any[]) => (value || []).map(selectionChangeItemSummary).join('、') || '无新增项目' },
        { title: '状态', dataIndex: 'state', width: 150, render: (value: string) => <Tag color="processing">{value === 'awaiting_staff_confirmation' ? '待确认' : value}</Tag> },
        { title: '操作', width: 210, render: (_: unknown, record: any) => canApproveSelectionChange(record.state) ? <Space size={6}><Button size="small" type="primary" icon={<CheckOutlined />} onClick={() => approveChange(record)}>确认加选</Button>{canRejectSelectionChange(record.state) && <Button size="small" danger icon={<CloseOutlined />} onClick={() => rejectChange(record)}>拒绝</Button>}</Space> : <Typography.Text type="secondary">已处理</Typography.Text> },
      ]} />
    </Card> : !changeError && <div className="selection-change-quiet"><span>服务中追加项目</span><Typography.Text type="secondary">暂无待确认加选</Typography.Text></div>}
    <Card className="selection-list-card">{loadError ? <Alert type="error" showIcon message={loadError} action={<Button onClick={() => void load()}>重试加载</Button>} /> : !loading && !items.length ? <Empty description="暂无选单" /> : <Table rowKey="id" loading={loading} dataSource={items} pagination={pagination} scroll={{ x: 1180 }} tableLayout="fixed" onRow={(record) => ({ onClick: () => setSelected(record), style: { cursor: 'pointer' } })} columns={[
      { title: '提交时间', dataIndex: 'submitted_at', width: 185, render: (value, row) =>
        !value && row.confirmed_at ? '确认于 ' + dateText(row.confirmed_at) : dateText(value) },
      { title: '选单号', width: 112, render: (_: unknown, record: any) => <Typography.Text className="selection-id" copyable={{ text: record.id }}>{record.id.slice(0, 8)}</Typography.Text> },
      { title: '座位', width: 140, render: (_: unknown, record: any) => record.position?.name || <Tag color={record.needs_position_assignment ? 'orange' : 'default'}>{record.needs_position_assignment ? '待安排座位' : '未安排座位'}</Tag> },
      { title: '顾客', dataIndex: 'customer', width: 170, render: (customer: any) => customer ? <Space size={4}><span>{customer.nickname || '已登录顾客'}</span>{customer.is_member && <Tag color="gold">会员</Tag>}</Space> : <Typography.Text type="secondary">未登录</Typography.Text> },
      { title: '来源', dataIndex: 'source', width: 130, responsive: ['xl'], render: (value: string, record: any) => <Tag>{sourceLabel(value)}{record.device_label ? ` · ${record.device_label}` : ''}</Tag> },
      { title: '服务需求', dataIndex: 'items', render: (value: any[]) => <Typography.Text ellipsis style={{ maxWidth: 380, display: 'inline-block' }}>{itemSummary(value)}</Typography.Text> },
      { title: '评价', dataIndex: 'feedback', width: 130, responsive: ['xl'], render: (feedback: any) => feedback ? <Space size={4}><Tag color="gold">{feedback.rating} 星</Tag><Typography.Text type="secondary">{feedback.tags?.length || 0} 项</Typography.Text></Space> : <Typography.Text type="secondary">未评价</Typography.Text> },
      { title: '状态', dataIndex: 'status', width: 90, render: (value: string) => <Tag color={STATUS[value]?.color}>{STATUS[value]?.label || value}</Tag> },
      { title: '操作', width: 260, fixed: 'right', render: (_: any, record: any) => <Space wrap onClick={(event) => event.stopPropagation()}>{record.needs_position_assignment && <Button size="small" onClick={() => openAssignment(record)}>安排座位</Button>}{record.status === 'submitted' ? <><Button size="small" type="primary" icon={<CheckOutlined />} onClick={() => act(record, 'confirm')}>确认选单</Button><Button size="small" danger icon={<CloseOutlined />} onClick={() => act(record, 'cancel')}>取消</Button></> : <Typography.Text type="secondary">查看详情</Typography.Text>}</Space> },
    ]} />}</Card>
    <Drawer title="选单详情" open={Boolean(selected)} onClose={() => setSelected(null)} width={420}>{selected && <Space direction="vertical" size={18} style={{ width: '100%' }}>
      <Descriptions column={1} size="small" items={[{ label: '状态', children: <Tag color={STATUS[selected.status]?.color}>{STATUS[selected.status]?.label || selected.status}</Tag> }, { label: '顾客', children: selected.customer ? `${selected.customer.nickname || '已登录顾客'} · ${selected.customer.phone}` : '匿名访客，尚未登录' }, { label: '会员身份', children: selected.customer?.is_member ? <Tag color="gold">会员</Tag> : selected.customer ? '非会员' : '-' }, { label: '来源', children: sourceLabel(selected.source) }, { label: '设备', children: selected.device_label || '-' }, { label: '提交时间', children: dateText(selected.submitted_at) }]} />
      <Typography.Text copyable={{ text: selected.id }}>选单号：{selected.id}</Typography.Text>
      <Space><Typography.Text>座位：{selected.position?.name || '未安排座位'}</Typography.Text>{selected.needs_position_assignment && <Button onClick={() => openAssignment(selected)}>安排座位</Button>}</Space>
      <div><Typography.Text strong>项目</Typography.Text><Typography.Paragraph style={{ marginTop: 8 }}>{itemSummary(selected.items)}</Typography.Paragraph></div>
      {selected.status === 'confirmed' && selected.customer?.is_member && <Card size="small" title="年度赠送服务">
        <Typography.Paragraph type="secondary" style={{ marginTop: 0 }}>只可核销一项本店已发布、门店价不高于99元且无加项的未开始服务。取消该服务项目会释放仍有效周期的赠送权益。</Typography.Paragraph>
        <Space direction="vertical" style={{ width: '100%' }}>
          {(selected.items || []).map((item: any) => <Space key={item.service_line_id || `${item.project_id}-${item.name}`} wrap>
            <Typography.Text>{item.name || `项目 ${item.project_id}`}</Typography.Text>
            {item.annual_gift_cycle_id ? <Tag color="gold">年度赠送已核销</Tag> : <Button size="small" type="primary" onClick={() => redeemGift(item)}>核销年度赠送</Button>}
            <Button size="small" danger onClick={() => cancelServiceLine(item)}>取消项目</Button>
          </Space>)}
        </Space>
      </Card>}
      <Descriptions column={1} size="small" items={[
        { label: '计价档位', children: selected.pricing_snapshot?.applied_price_type === 'member' ? <Tag color="gold">会员价</Tag> : selected.pricing_snapshot?.applied_price_type === 'group' ? <Tag color="blue">团购价</Tag> : <Tag>门店价</Tag> },
        { label: selected.status === 'confirmed' ? '已确认金额' : '当前预计金额', children: `¥${((selected.pricing_snapshot?.payable_total_cents ?? selected.store_total_cents ?? 0) / 100).toFixed(1)}` },
        ...(selected.pricing_snapshot?.promotion_adjustment_cents ? [{ label: '组合优惠', children: `-¥${Math.abs(selected.pricing_snapshot.promotion_adjustment_cents / 100).toFixed(1)}` }] : []),
      ]} />
      <div><Typography.Text strong>DIY 需求</Typography.Text><Typography.Paragraph style={{ marginTop: 8 }}>{(selected.items || []).flatMap((item: any) => item.diy_preferences || []).join('、') || '未填写'}</Typography.Paragraph></div>
      <div><Typography.Text strong>服务评价</Typography.Text>{selected.feedback ? <Descriptions column={1} size="small" style={{ marginTop: 8 }} items={[{ label: '评分', children: <Tag color="gold">{selected.feedback.rating} 星</Tag> }, { label: '标签', children: selected.feedback.tags?.join('、') || '未选择标签' }, { label: '反馈', children: selected.feedback.note || '未填写文字反馈' }, { label: '时间', children: dateText(selected.feedback.created_at) }]} /> : <Typography.Paragraph type="secondary" style={{ marginTop: 8 }}>服务完成后，顾客评价会显示在这里。</Typography.Paragraph>}</div>
      {selected.customer && <Card size="small" title="服务参考（只读）">
        <Typography.Paragraph type="secondary" style={{ marginBottom: 8 }}>仅作到店服务参考，不构成医疗建议；结构化记录不会转为普通运营标签。</Typography.Paragraph>
        {profileRecords.length ? profileRecords.slice(0, 5).map((record: any) => {
          const display = buildServiceReferenceDisplay(record);
          const isStructured = Boolean(display.version);
          return <div key={record.id} style={{ marginBottom: 12, paddingBottom: 10, borderBottom: '1px solid #f0f0f0' }}>
            {isStructured ? <>
              <Space wrap size={[4, 4]}><Tag color="green">{display.version}</Tag><Tag color={record.customer_confirmed ? 'success' : 'default'}>{record.customer_confirmed ? '顾客已确认' : '本次观察，未确认'}</Tag></Space>
              {display.groups.map(group => <div key={group.title} style={{ marginTop: 8 }}><Typography.Text strong>{group.title}</Typography.Text><Descriptions column={1} size="small" items={group.items.map(item => ({ label: item.label, children: item.value }))} /></div>)}
              {display.collapsedQuote && <Collapse size="small" ghost items={[{ key: 'quote', label: '查看相关情况原话（服务前须再次确认）', children: <Typography.Paragraph>{display.collapsedQuote}</Typography.Paragraph> }]} />}
            </> : <><Space wrap size={[4, 4]}>{Object.values(record.profile || {}).filter(value => typeof value === 'string' && value).map((value: any) => <Tag key={String(value)} color="blue">{String(value)}</Tag>)}{(record.signals || []).map((signal: string) => <Tag key={signal}>{signal}</Tag>)}</Space>{record.note && <Typography.Paragraph style={{ margin: '4px 0 0' }}>{record.note}</Typography.Paragraph>}</>}
            <Typography.Text type="secondary" style={{ display: 'block', marginTop: 6 }}>{dateText(record.created_at)} · {record.created_by_name || '技师'} · 来源：{record.source || '-'}{record.customer_confirmed && record.confirmed_at ? ` · 确认于 ${dateText(record.confirmed_at)}` : ''}</Typography.Text>
          </div>;
        }) : <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="暂无服务参考" />}
      </Card>}
      {selected.status === 'submitted' && <Space><Button type="primary" icon={<CheckOutlined />} onClick={() => act(selected, 'confirm')}>确认服务项目</Button><Button danger icon={<CloseOutlined />} onClick={() => act(selected, 'cancel')}>取消服务选单</Button></Space>}
    </Space>}</Drawer>
  </Space>;
}
