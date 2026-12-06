import { AudioOutlined, RightOutlined, TeamOutlined, InboxOutlined, EnvironmentOutlined } from '@ant-design/icons';
import PhotoPreview from './InspectionPhotoPreview';
import { needsVisit, type InspectionEntry } from './inspectionAgenda';
import type { Task, TodaySnapshot } from './managerAgenda';
import type { useManagerAgenda } from './useManagerAgenda';

type Agenda = ReturnType<typeof useManagerAgenda>;
function TaskRow({ item, open }: { item: Task; open: (task: Task) => void }) {
  return <button className="agenda-row" onClick={() => open(item)}>
    <span><strong>{item.subject} · {item.business}</strong><small>{item.reason}</small></span><RightOutlined aria-hidden="true" />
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
      <span><strong>{item.decision!.note}</strong><small>{item.decision!.owner} · 跟进日期 {item.decision!.due}</small></span><RightOutlined aria-hidden="true" /></button>)}
    {decisions && !decisions.length && <p>今天还没有已登记的会议决定</p>}</div>;
}
export function RecordingEntry({agenda, open}: {agenda: Agenda; open: () => void}) {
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
    <header><h2><span aria-hidden="true">场</span>区域巡检</h2><button aria-label="全部区域巡检" onClick={() => open('today')}>全部巡检 <RightOutlined aria-hidden="true" /></button></header>
    {work.length > 0 && <button className="inspection-agenda-row is-primary" onClick={() => open('actions')}>
      <span><strong>整改与补拍</strong><small>{areaCount} 个区域 · {counts}</small></span><b>去处理 <RightOutlined aria-hidden="true" /></b></button>}
    {snapshot && <button className="inspection-agenda-row" onClick={() => open(missing ? 'missing' : 'today')}>
      <span><strong>今日拍摄</strong><small>{missing ? missing + ' 个区域待拍' : '各区域已拍齐'}</small></span>
      <b>{missing ? '去拍摄' : '查看'} <RightOutlined aria-hidden="true" /></b></button>}
    {waiting.length > 0 && <button className="inspection-agenda-row" onClick={() => open('progress')}>
      <span><strong>复查进度</strong><small>{waiting.length} 张照片</small></span><b>查看 <RightOutlined aria-hidden="true" /></b></button>}
  </section>;
}
export default function ManagerTodayHomeView({ agenda, tasks, openRecordings, openTask, openDomain, openInspection, handoff }: {
  agenda: Agenda; tasks: Task[]; openRecordings: () => void; openTask: (task: Task) => void;
  openDomain: (group: Task['group']) => void; openInspection: (entry: InspectionEntry) => void; handoff: () => void;
}) {
  const first = tasks.find(task => !task.later);
  const issue = first?.target === 'issue' ? agenda.snapshot?.issues.find(item => String(item.id) === first.ref) : null;
  const day = agenda.snapshot?.business_date || agenda.meetings?.business_date;
  const date = day && new Intl.DateTimeFormat('zh-CN', { month: 'long', day: 'numeric', weekday: 'long', timeZone: 'Asia/Shanghai' }).format(new Date(day + 'T12:00:00+08:00'));
  const checklist = agenda.snapshot?.checklist;
  const photographed = checklist?.filter(area => area.photographed).length;
  const visits = agenda.snapshot?.followups.filter(row => row.available).length;
  const shipped = tasks.filter(task => task.target === 'delivery').length;
  return <div className="jade-page jade-today">
    <header className="jade-title"><div>{date && <small>{date}</small>}<h1>今日</h1></div></header>
    <RecordingEntry agenda={agenda} open={openRecordings} />
    <AgendaStatus agenda={agenda}/>
    {first ? <section className="jade-focus" aria-label="先办事项">
      <span className="jade-kicker"><i/>优先处理 · {first.business}</span>
      <div className="jade-focus-body"><div><h2>{first.subject}</h2><p>{issue?.evidence || first.reason}</p></div>
        {issue?.image_url && <PhotoPreview key={issue.image_url} photo={{ media: { url: issue.image_url } }} label={issue.label + '巡检照片'} size={84} />}</div>
      <button className="jade-primary" onClick={() => openTask(first)}>{first.action}<RightOutlined aria-hidden="true" /></button></section>
      : <section className="jade-empty-focus" role="status">{agenda.loading ? '正在读取本店安排…' : agenda.errors.length ? '部分事项待读取' : '当前没有优先事项'}</section>}
    <div className="jade-section-head"><h2>门店工作</h2><button className="jade-link" onClick={handoff}>全部事项 <RightOutlined aria-hidden="true" /></button></div>
    <div className="jade-work"><div className="jade-work-pair">
      <button onClick={() => openDomain('人')}><span><TeamOutlined aria-hidden="true" /> 人</span><strong>会员与技师</strong><small>{visits == null || !agenda.snapshot?.followups_available ? '跟进与带教' : visits ? visits + ' 项服务约定' : '查看跟进与带教'}</small></button>
      <button onClick={() => openDomain('货')}><span><InboxOutlined aria-hidden="true" /> 货</span><strong>门店货架</strong><small>{shipped ? shipped + ' 张供货单待核对' : '库存与采购'}</small></button></div>
      <button className="jade-work-field" onClick={() => openInspection('today')}><span><EnvironmentOutlined aria-hidden="true" /> 场</span><div><strong>区域巡检</strong><small>{checklist ? '已拍 ' + photographed + ' / ' + checklist.length + ' 个区域' : '查看本店区域'}</small></div><RightOutlined aria-hidden="true" /></button>
    </div>
  </div>;
}
