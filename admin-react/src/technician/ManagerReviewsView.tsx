import { useCallback, useEffect, useRef, useState } from 'react';
import { Alert, App, Button, Drawer, Input, Select, Spin, Tag } from 'antd';
import { ReloadOutlined } from '@ant-design/icons';
import ManagerReviewSharing from './ManagerReviewSharing';
import type { PendingReview } from '../wecomSession';
import { getFeedback, getFeedbackDetail, updateFeedbackFollowUp } from '../api';

type Review = {
  id: number;
  feedback_type: 'service_review' | 'visit_feedback';
  selection_session_id: string | null;
  rating: number;
  tags: string[];
  note: string;
  follow_up_status: 'open' | 'in_progress' | 'resolved' | 'dismissed';
  follow_up_note: string;
  followed_up_at: string | null;
  created_at: string | null;
  customer_phone?: string | null;
  callback_phone?: string | null;
};

const statusText: Record<string, string> = { open: '待跟进', in_progress: '处理中', resolved: '已解决', dismissed: '已忽略' };
const statusColor: Record<string, string> = { open: 'red', in_progress: 'gold', resolved: 'green', dismissed: 'default' };

function timeText(value: string | null) {
  if (!value || Number.isNaN(Date.parse(value))) return '时间待核实';
  return new Date(value).toLocaleString('zh-CN', { month: 'numeric', day: 'numeric', hour: '2-digit', minute: '2-digit', hour12: false });
}

/** 店长查看本店评价并记录跟进；不能修改顾客原文。 */
export default function ManagerReviewsView({ focus, onFocusConsumed, onChanged, onFocusError }: { focus?: PendingReview | null; onFocusConsumed?: () => void; onChanged?: () => void; onFocusError?: () => void }) {
  const [rows, setRows] = useState<Review[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [selected, setSelected] = useState<Review | null>(null);
  const [initial, setInitial] = useState<Review | null>(null);
  const [saving, setSaving] = useState(false);
  const savingRef = useRef(false);
  const [saveError, setSaveError] = useState('');
  const selectedRef = useRef<Review | null>(null);
  selectedRef.current = selected;
  const [picked, setPicked] = useState<PendingReview | null>(null);
  const target = focus ?? picked;
  const fromLink = Boolean(focus);
  const focusHandlers = useRef({ onFocusConsumed, onFocusError });
  focusHandlers.current = { onFocusConsumed, onFocusError };
  const { modal, message } = App.useApp();

  const load = useCallback(async (silent = false) => {
    if (!silent) setLoading(true);
    try {
      const response = await getFeedback({ page: 1, page_size: 50 });
      const items = Array.isArray(response.data?.items) ? response.data.items : [];
      setRows(items.sort((left: Review, right: Review) => {
        const leftAttention = left.follow_up_status === 'open' ? 1 : 0;
        const rightAttention = right.follow_up_status === 'open' ? 1 : 0;
        return rightAttention - leftAttention
          || Number(left.rating <= 2) * -1 - Number(right.rating <= 2) * -1
          || String(right.created_at || '').localeCompare(String(left.created_at || ''));
      }));
      setError('');
    } catch {
      setError('评价加载失败，请重试');
    } finally {
      if (!silent) setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
    const refresh = () => {
      if (document.visibilityState === 'visible' && !selectedRef.current) void load(true);
    };
    const timer = window.setInterval(refresh, 10000);
    window.addEventListener('focus', refresh);
    document.addEventListener('visibilitychange', refresh);
    return () => {
      window.clearInterval(timer);
      window.removeEventListener('focus', refresh);
      document.removeEventListener('visibilitychange', refresh);
    };
  }, [load]);
  useEffect(() => {
    if (!target) return;
    let active = true;
    void getFeedbackDetail(target.type, target.id)
      .then(response => { if (active) { setSelected(response.data); setInitial(response.data); setSaveError(''); } })
      .catch(() => {
        if (!active) return;
        if (fromLink) focusHandlers.current.onFocusError?.();
        else void message.error('评价详情加载失败，请重试');
      })
      .finally(() => {
        if (!active) return;
        setPicked(null);
        if (fromLink) focusHandlers.current.onFocusConsumed?.();
      });
    return () => { active = false; };
  }, [target?.id, target?.type, fromLink, message]);

  const save = async () => {
    if (!selected || savingRef.current) return;
    savingRef.current = true;
    setSaving(true);
    try {
      const response = await updateFeedbackFollowUp(selected.feedback_type, selected.id, {
        follow_up_status: selected.follow_up_status,
        follow_up_note: selected.follow_up_note,
      });
      const updated = { ...response.data, callback_phone: selected.callback_phone };
      setSelected(updated);
      setInitial(updated);
      setSaveError('');
      await load(true);
      onChanged?.();
    } catch {
      setSaveError('跟进保存失败，请重试');
    } finally {
      savingRef.current = false;
      setSaving(false);
    }
  };

  const dirty = Boolean(selected && (
    selected.follow_up_status !== initial?.follow_up_status ||
    selected.follow_up_note !== initial?.follow_up_note
  ));
  const close = () => {
    if (savingRef.current) return;
    if (!dirty) { setSelected(null); setInitial(null); return; }
    modal.confirm({
      title: '跟进还没有保存',
      content: '继续编辑，或放弃本次未保存的跟进。',
      okText: '继续编辑', cancelText: '放弃修改', maskClosable: false, closable: false,
      onOk: () => undefined,
      onCancel: () => { setSelected(null); setInitial(null); setSaveError(''); },
    });
  };

  return <section className="manager-reviews-view">
    <div className="manager-reviews-heading">
      <div><h2>顾客评价 <span>{rows.length}</span></h2><p>低分和待跟进优先；只能记录跟进，不能修改顾客原文。</p></div>
      <Button icon={<ReloadOutlined />} aria-label="刷新评价" onClick={() => void load()} loading={loading} />
    </div>
    {error && <Alert type="error" showIcon message={error} action={<Button onClick={() => void load()}>重试</Button>} />}
    {loading && !rows.length ? <div className="manager-empty"><Spin size="small" /><span>正在加载评价</span></div>
      : !rows.length ? <div className="manager-empty"><strong>暂无评价</strong><span>顾客提交的服务评价和到店扫码评价会在这里显示</span></div>
        : <div className="manager-review-list">{rows.map(row => <button type="button" className="manager-review-card" key={`${row.feedback_type}:${row.id}`} onClick={() => setPicked({ type: row.feedback_type, id: row.id })}>
          <div className="manager-review-top"><Tag color={row.rating <= 2 ? 'red' : 'gold'}>{row.rating} 星</Tag><Tag color={statusColor[row.follow_up_status]}>{statusText[row.follow_up_status] || row.follow_up_status}</Tag></div>
          <p>{row.note || row.tags.join('、') || '顾客未填写文字'}</p>
          <div className="manager-review-meta"><span>{row.tags.join('、') || '未选择标签'}{row.customer_phone ? ' · ' + row.customer_phone : ''}</span><time>{timeText(row.created_at)}</time></div>
        </button>)}</div>}
    <Drawer title="评价详情" placement="bottom" height="min(90dvh, 760px)" rootClassName="manager-detail-drawer" open={Boolean(selected)} onClose={close} destroyOnClose footer={<div className="manager-detail-actions"><Button size="large" onClick={close}>关闭详情</Button><Button size="large" type="primary" loading={saving} disabled={saving || !dirty} onClick={() => void save()}>保存跟进</Button></div>}>
      {selected && <>
        {saveError && <Alert type="error" showIcon message={saveError} />}
        <div className="manager-detail-intro"><span><Tag color={selected.rating <= 2 ? 'red' : 'gold'}>{selected.rating} 星</Tag></span><Tag color={statusColor[selected.follow_up_status]}>{statusText[selected.follow_up_status]}</Tag></div>
        <p className="manager-review-note">{selected.note || '顾客未填写文字评价'}</p>
        {selected.feedback_type === 'service_review' && <ManagerReviewSharing key={selected.id} reviewId={selected.id} />}
        <dl className="manager-detail-meta">
          <div><dt>来源</dt><dd>{selected.feedback_type === 'visit_feedback' ? '到店扫码评价' : '服务评价'}</dd></div>
          <div><dt>标签</dt><dd>{selected.tags.join('、') || '未选择标签'}</dd></div>
          {selected.callback_phone && <div><dt>回访手机号</dt><dd><a href={'tel:' + selected.callback_phone}>{selected.callback_phone}</a></dd></div>}
          {selected.customer_phone && selected.customer_phone !== selected.callback_phone && <div><dt>账号手机号</dt><dd>{selected.customer_phone}</dd></div>}
          <div><dt>时间</dt><dd>{timeText(selected.created_at)}</dd></div>
          <div><dt>订单</dt><dd>{selected.selection_session_id ? selected.selection_session_id.slice(-8) : '未关联服务单'}</dd></div>
        </dl>
        <label className="manager-action-form">跟进状态<Select value={selected.follow_up_status} onChange={value => setSelected({ ...selected, follow_up_status: value as Review['follow_up_status'] })} options={Object.entries(statusText).map(([value, label]) => ({ value, label }))} /></label>
        <label className="manager-action-form">跟进备注<Input.TextArea maxLength={1000} autoSize={{ minRows: 3, maxRows: 8 }} value={selected.follow_up_note} onChange={event => setSelected({ ...selected, follow_up_note: event.target.value })} placeholder="记录跟进结果，不要填写无关顾客隐私" /></label>
      </>}
    </Drawer>
  </section>;
}
