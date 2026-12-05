import { useState } from 'react';
import { Button, Spin, message } from 'antd';
import { AudioOutlined, RightOutlined } from '@ant-design/icons';
import { getManagerDaily, submitManagerDaily, type InspectionArea } from '../api';
import ManagerAreaPhotos from './ManagerAreaPhotos';
import InspectionHistory from './InspectionHistory';
import type { InspectionEntry } from './inspectionAgenda';

type Daily = Awaited<ReturnType<typeof getManagerDaily>>['data'];
export default function ManagerDailyOpsView({ daily, loading, onRefresh, onOpenRecordings, focusIssue, focusArea, entry = 'today' }: {
  entry?: InspectionEntry; focusIssue?: number | null; focusArea?: string; daily: Daily | null; loading: boolean; onRefresh: () => Promise<void>; onOpenRecordings: () => void;
}) {
  const [view, setView] = useState<'today' | 'issues' | 'history'>(focusIssue || entry === 'actions' || entry === 'progress' ? 'issues' : 'today');
  const [selectedIssue, setSelectedIssue] = useState(focusIssue ?? null);
  const [uploading, setUploading] = useState(false);
  const [submitting, setSubmitting] = useState(false);

  const submit = async () => {
    if (submitting || uploading) return;
    setSubmitting(true);
    try {
      await submitManagerDaily();
      await onRefresh();
      message.success('今日巡检已提交');
    } catch (failure) {
      const detail = (failure as { response?: { data?: { detail?: { message?: string } } } })?.response?.data?.detail;
      message.error(detail?.message || '请先完成各区域照片和晨会录音');
    } finally { setSubmitting(false); }
  };

  const period = <div className="inspection-period" role="group" aria-label="巡检时间">
    <button type="button" aria-pressed={view === 'today'} disabled={uploading || submitting} onClick={() => setView('today')}>今日巡检</button>
    <button type="button" aria-pressed={view === 'issues'} disabled={uploading || submitting} onClick={() => { setSelectedIssue(null); setView('issues'); }}>整改复查</button>
    <button type="button" aria-pressed={view === 'history'} disabled={uploading || submitting} onClick={() => setView('history')}>历史巡检</button>
  </div>;
  if (view === 'history' || !daily) {
    const today = daily?.business_date ?? new Date().toLocaleDateString('sv-SE', { timeZone: 'Asia/Shanghai' });
    return <div className="manager-p0-stack inspection-workspace">
      {period}
      {view === 'history' ? <InspectionHistory key={today} today={today} /> : <div className="manager-p0-loading" role="status">
        {loading ? <><Spin /> 正在加载今日巡检…</> : '今日巡检暂时不可用'}
      </div>}
    </div>;
  }

  const done = daily.completion.areas_done;
  const total = daily.completion.areas_total;
  const remaining = (daily.areas as InspectionArea[]).filter(area => !area.done);
  const canSubmit = total > 0 && done === total && !uploading && !submitting && daily.completion.has_meeting && daily.status !== 'submitted';
  const areas = <ManagerAreaPhotos key={view} areas={daily.areas} issues={daily.open_issues} focusIssue={selectedIssue} focusArea={focusArea}
    onOpenIssue={id => { setSelectedIssue(id); setView('issues'); }}
    worklist={view === 'issues' ? entry === 'progress' ? 'progress' : 'actions' : undefined} missingOnly={entry === 'missing'}
    reviewEnabled={daily.inspection_ai_enabled === true} limit={daily.max_photos_per_area} businessDate={daily.business_date}
    submitted={daily.status === 'submitted'} disabled={submitting || uploading} onBusy={setUploading} onRefresh={onRefresh} />;
  if (view === 'issues') return <div className="manager-p0-stack inspection-workspace">{period}{areas}</div>;
  return <div className="manager-p0-stack inspection-workspace">
    {period}
    <section className="inspection-summary manager-p0-progress-card">
      <div className="inspection-progress-label"><div><h2>拍摄进度</h2>
        <time className="inspection-business-date" dateTime={daily.business_date}>{daily.business_date}</time></div><strong>{done}<small> / {total}</small></strong></div>
      <progress className="inspection-progress" value={done} max={total || 1} aria-label="已完成拍摄点" />
      {remaining.length > 0 && remaining.length <= 3 && <p className="inspection-camera-note">
        待拍：{remaining.map(area => area.group === 'spa_rooms' ? 'SPA 房·' + area.label : area.label).join('、')}
      </p>}
      <button type="button" className="inspection-meeting" onClick={onOpenRecordings}>
        <span><AudioOutlined />晨会录音</span><span>{daily.completion.has_meeting ? '查看录音' : '去录音'}<RightOutlined /></span>
      </button>
    </section>

    {areas}

    <section className="inspection-submit">
      <Button type="primary" size="large" block disabled={!canSubmit} loading={submitting} onClick={() => void submit()}>
        {daily.status === 'submitted' ? '今日巡检已提交' : '提交今日巡检'}
      </Button>
      {!canSubmit && daily.status !== 'submitted' && !uploading && !submitting && <p>{[
        remaining.length ? '还有 ' + remaining.length + ' 个拍摄点待拍' : '',
        daily.completion.has_meeting ? '' : '晨会录音待上传',
      ].filter(Boolean).join('，')}</p>}
    </section>
  </div>;
}
