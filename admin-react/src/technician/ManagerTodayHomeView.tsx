import { useState } from 'react';
import { AudioOutlined, RightOutlined } from '@ant-design/icons';
import { needsVisit, type InspectionEntry } from './inspectionAgenda';
import type { Task, TodaySnapshot } from './managerAgenda';
import type { useManagerAgenda } from './useManagerAgenda';

type Agenda = ReturnType<typeof useManagerAgenda>;
const domains = { 人: '会员与技师', 货: '货品耗材', 场: '区域巡检' } as const;
const groups = Object.keys(domains) as Array<keyof typeof domains>;
function TaskRow({ item, open }: { item: Task; open: (task: Task) => void }) {
  return <button className="agenda-row" onClick={() => open(item)}>
    <span><strong>{item.subject} · {item.business}</strong><small>{item.reason}</small></span><RightOutlined />
  </button>;
}
export function AgendaStatus({ agenda }: { agenda: Agenda }) {
  if (!agenda.errors.length) return null;
  return <div className="agenda-status" role="status"><span>{agenda.errors.join('、')}暂未加载</span>
    <button onClick={() => void agenda.refresh()}>重新加载</button></div>;
}
export function Handoff({ tasks, agenda, openTask, openRecordings }: {
  tasks: Task[]; agenda: Agenda; openTask: (task: Task) => void; openRecordings: () => void;
}) {
  const decisions = agenda.meetings?.items.filter(item => item.status === 'saved' && item.decision);
  return <div className="agenda-handoff"><AgendaStatus agenda={agenda} />
    <h2>本店未完成事项</h2>{tasks.map(item => <TaskRow key={item.id} item={item} open={openTask} />)}
    {!tasks.length && <p>{agenda.loading ? '正在读取本店事项…' : '已读取的业务中暂无未完成事项'}</p>}
    <h2>当日会议决定</h2>{decisions?.map(item => <button key={item.capture_id} className="agenda-row" onClick={openRecordings}>
      <span><strong>{item.decision!.note}</strong><small>{item.decision!.owner} · 跟进日期 {item.decision!.due}</small></span><RightOutlined /></button>)}
    {decisions && !decisions.length && <p>今天还没有已登记的会议决定</p>}</div>;
}
function RecordingEntry({agenda, open}: {agenda: Agenda; open: () => void}) {
  const { meetings, draft } = agenda;
  const saved = meetings?.items.filter(row => row.status === 'saved') ?? [];
  const legacy = meetings?.legacy_count ?? 0;
  const parts = [
    draft === 'recording' ? '正在录音' : draft === 'pending' ? '本机草稿待上传' : '',
    meetings?.items.some(row => row.status === 'open') && !draft ? '有未结束会话' : '',
    ...(['valid', 'review', 'invalid', 'pending'] as const).map((quality, i) => {
      const count = saved.filter(row => row.quality === quality).length;
      return count ? ['有效', '待回听', '未计入', '待判断'][i] + ' ' + count + ' 条' : '';
    }), legacy ? '历史口径 ' + legacy + ' 条' : '',
  ].filter(Boolean);
  return <button className="agenda-record" onClick={open}>
    <span className="agenda-mic"><AudioOutlined /></span><span><strong>每日会议录音</strong>
      <small>{meetings ? (saved.length + legacy ? '已保存 ' + (saved.length + legacy) + ' 条' : '今天还没有保存录音') : agenda.errors.includes('会议录音') ? '录音状态暂未加载' : '正在核对录音状态'}</small>
      {(parts.length > 0 || meetings?.day_complete) && <small>{[...parts, meetings?.day_complete ? '已计入当日' : '当日未完成'].join(' · ')}</small>}</span>
    <b>{draft === 'recording' ? '回到录音' : draft === 'pending' ? '继续上传' : '录音室'} ›</b>
  </button>;
}
export function InspectionAgenda({ snapshot, open }: { snapshot: TodaySnapshot | null; open: (entry: InspectionEntry) => void }) {
  const issues = snapshot?.issues ?? [];
  const work = issues.filter(issue => needsVisit(issue.status));
  const waiting = issues.filter(issue => issue.status === 'reviewing' || issue.status === 'unreviewed');
  const missing = snapshot?.areas.length ?? 0;
  const areaCount = new Set(work.map(issue => issue.area)).size;
  const fixes = work.filter(issue => issue.status === 'fix').length;
  const counts = [fixes && fixes + ' 张需整改', work.length > fixes && (work.length - fixes) + ' 张需补拍'].filter(Boolean).join(' · ');
  return <section className="agenda-inspection" aria-label="区域巡检安排">
    <header><h2><span aria-hidden="true">场</span>区域巡检</h2><button aria-label="全部区域巡检" onClick={() => open('today')}>全部巡检 <RightOutlined /></button></header>
    {work.length > 0 && <button className="inspection-agenda-row is-primary" onClick={() => open('actions')}>
      <span><strong>整改与补拍</strong><small>{areaCount} 个区域 · {counts}</small></span><b>去处理 <RightOutlined /></b></button>}
    {snapshot && <button className="inspection-agenda-row" onClick={() => open(missing ? 'missing' : 'today')}>
      <span><strong>今日拍摄</strong><small>{missing ? missing + ' 个区域待拍' : '各区域已拍齐'}</small></span>
      <b>{missing ? '去拍摄' : '查看'} <RightOutlined /></b></button>}
    {waiting.length > 0 && <button className="inspection-agenda-row" onClick={() => open('progress')}>
      <span><strong>复查进度</strong><small>{waiting.length} 张照片</small></span><b>查看 <RightOutlined /></b></button>}
  </section>;
}
export default function ManagerTodayHomeView({agenda, tasks, openRecordings, openTask, openDomain, openInspection}: {
  agenda: Agenda; tasks: Task[]; openRecordings: () => void; openTask: (task: Task) => void;
  openDomain: (group: Task['group']) => void; openInspection: (entry: InspectionEntry) => void;
}) {
  const [order, setOrder] = useState(false);
  const active = tasks.filter(task => !task.later);
  const first = active[0]?.group === '场' ? undefined : active[0];
  const remaining = first ? active.slice(1) : active;
  const nextGroup = remaining[0]?.group;
  const day = agenda.snapshot?.business_date || agenda.meetings?.business_date;
  const date = day ? new Intl.DateTimeFormat('zh-CN', { month: 'long', day: 'numeric', weekday: 'short', timeZone: 'Asia/Shanghai' }).format(new Date(day + 'T12:00:00+08:00')) : '';
  const showGroup = (group: Task['group'], expanded: boolean) => {
    if (group === '场') return <InspectionAgenda key={group} snapshot={agenda.snapshot} open={openInspection} />;
    const rows = remaining.filter(task => task.group === group);
    const lead = rows[0];
    const later = tasks.filter(item => item.later && item.group === group);
    return <section key={group} className={'agenda-domain' + (expanded ? ' expanded' : '')}>
      <button className="agenda-domain-title" onClick={() => openDomain(group)}><b>{group}</b><strong>{domains[group]}</strong>
        <small>{rows.length ? rows.length + ' 件' : '查看 ›'}</small></button>
      {lead && <div className="agenda-next"><button onClick={() => openTask(lead)}>
        {expanded && <small>接着办</small>}<strong>{lead.subject} · {lead.business}</strong>
        {expanded && <span>{lead.reason}</span>}</button></div>}
      {rows.length > 1 && <div className="agenda-links">{rows.slice(1).map(item =>
        <button key={item.id} onClick={() => openTask(item)}>{item.subject} ›</button>)}</div>}
      {later.length > 0 && <details className="agenda-later"><summary>稍后跟进 {later.length} 件</summary>
        {later.map(item => <TaskRow key={item.id} item={item} open={openTask} />)}</details>}
    </section>;
  };
  return <div className="agenda-home">
    <div className="agenda-heading"><h1>今日</h1><span>{date}</span></div>
    <RecordingEntry agenda={agenda} open={openRecordings} />
    <AgendaStatus agenda={agenda}/>
    {first ? <section className="agenda-focus" aria-label="先办事项"><div><b>先办</b> {first.group} · {first.business}</div>
      <h2>{first.subject}</h2><p>{first.reason}</p><button onClick={() => openTask(first)}>{first.action} →</button></section>
      : !active.length && <div className="agenda-blank" role="status">{agenda.loading ? '正在读取本店安排…' : '已读取的业务中暂无需要先办的事项'}</div>}
    <div className="agenda-section-title"><h2>本班安排</h2>{remaining.some(item => item.group !== '场') && <button aria-expanded={order} onClick={() => setOrder(!order)}>{order ? '收起顺序' : '查看办理顺序'} <RightOutlined /></button>}</div>
    {order ? <section aria-label="本班办理顺序">{remaining.map((item, i) => item.group !== '场' ? <TaskRow key={item.id} item={item} open={openTask} />
        : i === remaining.findIndex(task => task.group === '场') ? showGroup('场', true) : null)}
      {!remaining.some(item => item.group === '场') && showGroup('场', false)}</section>
      : <>{nextGroup && showGroup(nextGroup, true)}<div className="agenda-domains">{groups.filter(g => g !== nextGroup).map(g => showGroup(g, false))}</div></>}
  </div>;
}
