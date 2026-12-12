import { useEffect, useRef, useState } from 'react';
import { DownOutlined, RightOutlined } from '@ant-design/icons';
import type { InspectionArea, InspectionIssue } from '../api';
import PhotoPreview from './InspectionPhotoPreview';
import { inspectionLabels, needsVisit } from './inspectionAgenda';

type Bucket = 'actions' | 'progress';
function statusOf(issue: InspectionIssue) {
  return issue.last_review.retry_scheduled ? 'reviewing' : issue.status;
}
function bucketOf(issue: InspectionIssue): Bucket {
  return needsVisit(statusOf(issue)) ? 'actions' : 'progress';
}
function photoLabel(issue: InspectionIssue) {
  return issue.business_date + (issue.slot ? ' · 照片 ' + issue.slot : '');
}

export default function ManagerInspectionQueue({ issues, closedIssues, areas, initial, focusIssue, locked, retake }: {
  issues: InspectionIssue[]; closedIssues?: Pick<InspectionIssue, 'id'|'label'|'business_date'|'original_media'|'last_media'>[]; areas: InspectionArea[]; initial: Bucket; focusIssue?: number | null;
  locked: boolean; retake: (issue: InspectionIssue) => void;
}) {
  const [filter, setFilter] = useState<Bucket>(initial);
  const [area, setArea] = useState<string | null>(null);
  const [selectedId, select] = useState<number | null>(focusIssue ?? null);
  const list = useRef<HTMLHeadingElement>(null);
  const selected = issues.find(issue => issue.id === selectedId);
  const detailTitle = useRef<HTMLHeadingElement>(null);
  const currentId = selected?.id;
  useEffect(() => {
    if (currentId !== undefined) {
      detailTitle.current?.focus({ preventScroll: true });
      detailTitle.current?.scrollIntoView({ block: 'nearest' });
    }
  }, [currentId]);
  const bucket = selected ? bucketOf(selected) : filter;
  const openArea = selected?.area ?? area;
  const actions = issues.filter(issue => bucketOf(issue) === 'actions').length;
  const groups = new Map<string, InspectionIssue[]>();
  for (const issue of issues) {
    if (bucketOf(issue) !== bucket) continue;
    const rows = groups.get(issue.area);
    if (rows) rows.push(issue); else groups.set(issue.area, [issue]);
  }
  function changeFilter(next: Bucket) {
    select(null); setArea(null); setFilter(next);
  }
  function continueWork() {
    changeFilter('actions');
    list.current?.focus();
  }
  function photos(issue: InspectionIssue) {
    const latest = issue.last_review.result ?? issue.original;
    const status = statusOf(issue);
    return <div className="inspection-evidence-detail" role="region" aria-label={issue.label + '照片详情'}>
      <h4 ref={detailTitle} tabIndex={-1}>{issue.label} · {inspectionLabels[status]}</h4>
      <small>{photoLabel(issue)}</small>
      <div className="inspection-evidence-images">
        <figure><PhotoPreview key={issue.original_media?.url} photo={{media:issue.original_media}} label={issue.label + '原图'} size={108} /><figcaption>原图</figcaption></figure>
        {issue.last_media && <figure><PhotoPreview key={issue.last_media.url} photo={{media:issue.last_media}} label={issue.label + '最近复拍'} size={108} /><figcaption>最近复拍</figcaption></figure>}
      </div>
      <dl><dt>发现的问题</dt><dd>{[latest.location, latest.evidence].filter(Boolean).join(' · ') || '本张照片暂无问题说明'}</dd>
        {latest.action && <><dt>处理方法</dt><dd>{latest.action}</dd></>}</dl>
      {status === 'reviewing' ? <button type="button" className="inspection-queue-action" onClick={continueWork}>继续处理其他区域</button>
        : <button type="button" className="inspection-queue-action" disabled={locked} onClick={() => retake(issue)}>现场复拍</button>}
    </div>;
  }
  const closed = closedIssues?.find(v => v.id === selectedId) ?? areas.flatMap(a => a.photos || (a.photo ? [a.photo] : [])).find(p => p.issue?.id === selectedId && p.issue.status === 'closed')?.issue;
  return <section className="inspection-queue" aria-label="本店待处理巡检">
    <h3 ref={list} tabIndex={-1}>按区域处理</h3>
    <div className="inspection-queue-filters" role="group" aria-label="处理状态">
      <button type="button" aria-pressed={bucket === 'actions'} onClick={() => changeFilter('actions')}>待处理 {actions}</button>
      <button type="button" aria-pressed={bucket === 'progress'} onClick={() => changeFilter('progress')}>复查进度 {issues.length - actions}</button>
    </div>
    {selectedId !== null && !selected && <div className="inspection-queue-notice"><p role="status">{closed ? closed.label + '复查通过，已结案。' : '这张照片已不在本店待办列表。'}</p>
      {closed && <div className="inspection-evidence-images">
        <figure><PhotoPreview photo={{media:closed.original_media}} label={closed.label + '原图'} size={108}/><figcaption>整改前</figcaption></figure>
        {closed.last_media && <figure><PhotoPreview photo={{media:closed.last_media}} label={closed.label + '通过照片'} size={108}/><figcaption>复查通过</figcaption></figure>}
      </div>}
      <button type="button" onClick={continueWork}>返回待处理列表</button></div>}
    {[...groups].map(([key, rows]) => {
      const open = openArea === key;
      return <div key={key} className="inspection-queue-area">
        <button type="button" className="inspection-queue-area-toggle" aria-expanded={open}
          onClick={() => { setFilter(bucket); setArea(open ? null : key); select(!open && rows.length === 1 ? rows[0].id : null); }}>
          <strong>{rows[0].label}</strong><span>{rows.length} 张 {open ? <DownOutlined /> : <RightOutlined />}</span>
        </button>
        {open && <div className="inspection-queue-photos">{rows.map(issue => <div key={issue.id}>
          {(rows.length > 1 || issue.id !== selectedId) && <button type="button" className="inspection-photo-picker" aria-expanded={issue.id === selectedId}
            onClick={() => {setArea(key); setFilter(bucket); select(issue.id === selectedId ? null : issue.id);}}>
            <span><strong>{photoLabel(issue)} · {inspectionLabels[statusOf(issue)]}</strong>
              <small>{(issue.last_review.result ?? issue.original).location || (issue.last_review.result ?? issue.original).evidence}</small></span><RightOutlined />
          </button>}
          {issue.id === selectedId && photos(issue)}
        </div>)}</div>}
      </div>;
    })}
    {!groups.size && <p className="inspection-queue-empty" role="status">{bucket === 'actions' ? '当前没有需要整改或补拍的照片。' : '当前没有待复查的照片。'}</p>}
  </section>;
}
