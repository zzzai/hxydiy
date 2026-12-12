import { useState } from 'react';
import { RightOutlined, FileTextOutlined, IdcardOutlined } from '@ant-design/icons';
import PhotoPreview from './InspectionPhotoPreview';
import type { Task } from './managerAgenda';
import type { useManagerAgenda } from './useManagerAgenda';

type Agenda = ReturnType<typeof useManagerAgenda>;
export function AgendaStatus({ agenda }: { agenda: Agenda }) {
  if (!agenda.errors.length) return null;
  return <div className="agenda-status" role="status"><span>{agenda.errors.join('、')}暂未加载</span>
    <button onClick={() => void agenda.refresh()}>重新加载</button></div>;
}

export default function ManagerTodayHomeView({agenda, tasks, openRecordings, openTask, openDomain, members}: {
  agenda: Agenda; tasks: Task[]; openRecordings: () => void; openTask: (task: Task) => void;
  openDomain: (group: Task['group']) => void; members: () => void;
}) {
  const [expanded, expand] = useState(false);
  const first = tasks[0];
  const issue = first?.target === 'issue' ? agenda.snapshot?.issues.find(item => String(item.id) === first.ref) : null;
  const day = agenda.snapshot?.business_date || agenda.meetings?.business_date;
  const date = day && new Intl.DateTimeFormat('zh-CN', {month:'long',day:'numeric',timeZone:'Asia/Shanghai'}).format(new Date(day + 'T12:00:00+08:00'));
  const count = tasks.filter(t => !t.later).length;
  const records = agenda.meetings?.items.filter(row => row.status === 'saved') || [];
  const pending = records.some(row => row.quality === 'pending');
  const meetings = records.length + (agenda.meetings?.legacy_count || 0);
  const links = agenda.work.filter(row => row.day === day);
  const title = agenda.draft ? '继续上次录音' : !agenda.meetings ? '查看会议进度' : pending ? '已保存 · 正在转写' :
    !meetings ? '今天还没有录音' : (agenda.meetings.day_complete ? '已计入' : '暂未计入') + ' · ' + meetings + ' 场' +
      (links.length ? ' · 完成 ' + links.filter(row => row.done).length + '/' + links.length + ' 项' : '');
  const areas = tasks.filter(t => t.target === 'area');
  const visits = tasks.filter(t => t.target === 'followup' && !t.later).length;
  const icons = {人:'people',货:'supplies',场:'place'};
  const hint = (group: Task['group']) => {
    const items = tasks.filter(t => t.group === group);
    if (group === '场') {
      const fixes = items.filter(t => t.target === 'issue' && !t.later).length;
      if (fixes && areas.length) return <>待拍 {areas.length} 区<br/>整改与补拍 {fixes} 项</>;
      return fixes ? '整改与补拍 ' + fixes + ' 项' : areas.length ? '待拍 ' + areas.length + ' 区' : '区域巡检';
    }
    if (group === '人') return items.length ? '跟进与带教 ' + items.length : '会员与技师';
    return items.length ? '货品事项 ' + items.length : '库存与采购';
  };
  const rest = tasks.slice(1);
  const ordered = [...rest.filter(t => t.target !== 'area'), ...rest.filter(t => t.target === 'area')];
  return <div className="jade-page jade-today">
    <div className="daily-summary">{date}{date && ' · '}{agenda.loading ? '正在读取' : '待办 ' + count + ' 件 · 等结果 ' + (tasks.length - count) + ' 件'}</div>
    <AgendaStatus agenda={agenda}/>
    {first ? <section className="jade-focus" aria-label="先办事项">
      <div className="jade-focus-body"><div>
        <span className="jade-kicker">{first.later ? '跟进中' : '优先处理'} · {first.business}</span>
        <h2>{first.subject}{issue && !first.later ? '还需复拍' : ''}</h2>
        <p>{issue?.action || issue?.evidence || first.reason}</p>
        <button className="jade-primary" onClick={() => openTask(first)}>{issue && !first.later ? '去复拍' : first.action}<RightOutlined aria-hidden="true"/></button>
      </div>
      {issue?.image_url && <PhotoPreview key={issue.image_url} photo={{ media: { url: issue.image_url } }} label={issue.label + '巡检照片'} size={98}/>}</div>
      {ordered.slice(0, expanded ? ordered.length : 2).map(t => <button key={t.id} className="daily-next" onClick={() => openTask(t)}>
        <small>{t.target === 'cycle' ? '带教' : t.target === 'stock' ? '会议' : t.group}</small>
        <span>{t.subject}</span><small>{t.business} ›</small></button>)}
      {ordered.length > 2 && <button className="daily-more" aria-expanded={expanded} onClick={() => expand(!expanded)}>{expanded ? '收起' : '另有 ' + (ordered.length-2) + ' 件'}</button>}
    </section> : <section className="jade-empty-focus" role="status">{agenda.loading ? '正在读取本店安排…' : agenda.errors.length ? '部分事项待读取' : '当前没有优先事项'}</section>}
    <div className="daily-work" aria-label="门店工作">
      {(['人','货','场'] as const).map(group => <button key={group} onClick={() => openDomain(group)}>
        <img src={import.meta.env.BASE_URL + 'manager-work/' + icons[group] + '.webp'} alt=""/><strong>{group}</strong><small>{hint(group)}</small></button>)}
    </div>
    <div className="jade-section-head"><h2>今日记录</h2></div>
    <section><button className="jade-row" onClick={openRecordings}><FileTextOutlined/><span><strong>会议纪要</strong><small>{title}</small></span><RightOutlined/></button>
      <button className="jade-row" onClick={members}><IdcardOutlined/><span><strong>会员跟进</strong>
        <small>{visits ? visits + ' 项服务约定到期' : '查看会员与服务约定'}</small></span><RightOutlined/></button>
    </section>
  </div>;
}
