import { useState } from 'react';
import { Drawer } from 'antd';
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
  const [view, setView] = useState<'now' | 'later'>();
  const [filter, setFilter] = useState<Task['group'] | '全部'>('全部');
  const first = tasks[0];
  const issue = first?.target === 'issue' ? agenda.snapshot?.issues.find(item => String(item.id) === first.ref) : null;
  const day = agenda.snapshot?.business_date || agenda.meetings?.business_date;
  const date = day && new Intl.DateTimeFormat('zh-CN', {month:'long',day:'numeric',timeZone:'Asia/Shanghai'}).format(new Date(day + 'T12:00:00+08:00'));
  const records = agenda.meetings?.items.filter(row => row.status === 'saved') || [];
  const pending = records.some(row => row.quality === 'pending');
  const meetings = records.length + (agenda.meetings?.legacy_count || 0);
  const links = agenda.work.filter(row => row.day === day);
  const title = agenda.draft ? '继续上次录音' : !agenda.meetings ? '查看会议进度' : pending ? '已保存 · 正在转写' :
    !meetings ? '今天还没有录音' : (agenda.meetings.day_complete ? '已计入' : '暂未计入') + ' · ' + meetings + ' 场' +
      (links.length ? ' · 完成 ' + links.filter(row => row.done).length + '/' + links.length + ' 项' : '');
  const visits = tasks.filter(t => t.target === 'followup' && !t.later).length;
  const groups = ['人', '货', '场'] as const;
  const icons = {人:'people',货:'supplies',场:'place'};
  const names = {人:'会员与技师',货:'库存与采购',场:'区域巡检'};
  const buckets = { now: tasks.filter(t => !t.later), later: tasks.filter(t => t.later) };
  const count = buckets.now.length;
  const visible = buckets[view ?? 'now'];
  const filtered = visible.filter(t => filter === '全部' || t.group === filter);
  const incomplete = agenda.errors.length > 0;
  const show = (tab: 'now' | 'later') => { setView(tab); setFilter('全部'); };
  const statuses = (['now', 'later'] as const).map(tab => <button key={tab} aria-pressed={view ? view === tab : undefined}
    onClick={() => show(tab)}>{tab === 'now' ? '待办' : '跟进中'} <b>{buckets[tab].length}</b></button>);
  return <div className="jade-page jade-today">
    <div className="daily-summary"><span>{date}{agenda.loading ? ' · 读取中' : incomplete ? ' · 部分数据' : ''}</span>
      {(!agenda.loading || tasks.length > 0) && <div className="daily-counts">{statuses}</div>}</div>
    <AgendaStatus agenda={agenda}/>
    {first ? <section className="jade-focus" aria-label="先办事项">
      <div className="jade-focus-body"><div>
        <span className="jade-kicker">{first.later ? '跟进中' : '优先处理'} · {first.business}</span>
        <h2>{first.subject}{issue && !first.later ? '还需复拍' : ''}</h2>
        <p>{issue?.action || issue?.evidence || first.reason}</p>
        <button className="jade-primary" onClick={() => openTask(first)}>{issue && !first.later ? '去复拍' : first.action}<RightOutlined aria-hidden="true"/></button>
      </div>
      {issue?.image_url && <PhotoPreview key={issue.image_url} photo={{ media: { url: issue.image_url } }} label={issue.label + '巡检照片'} size={98}/>}</div>
      {tasks.length > 1 && <button className="daily-all" onClick={() => show(count > 1 ? 'now' : 'later')}>
        <span>{count > 1 ? '还有 ' + (count - 1) + ' 件待办' : '查看跟进进度'}</span><span>全部事项 <RightOutlined/></span>
      </button>}
    </section> : <section className="jade-empty-focus" role="status">{agenda.loading ? '正在读取本店安排…' : agenda.errors.length ? '部分事项待读取' : '当前没有优先事项'}</section>}
    <Drawer title="今日事项" placement="bottom" height="78vh" open={!!view} onClose={() => setView(undefined)}
      rootClassName="daily-drawer" styles={{body:{padding:'0 18px calc(16px + env(safe-area-inset-bottom))'}}}>
      <div className="daily-toolbar">
        <div className="daily-counts">{statuses}</div>
        <div className="daily-scope" role="group" aria-label="事项分类">
          {(['全部', ...groups] as const).map(group => <button key={group} aria-pressed={filter === group}
            onClick={() => setFilter(group)}>{group} {group === '全部' ? visible.length : visible.filter(t => t.group === group).length}</button>)}
        </div>
      </div>
      <AgendaStatus agenda={agenda}/>
      <div className="daily-list" key={view + '/' + filter}>
        {filtered.map(t => <button key={t.id} onClick={() => {setView(undefined); openTask(t);}}>
          <span><small>{t.business}</small><strong>{t.subject}</strong></span>
          <span>{t.action} <RightOutlined/></span></button>)}
        {!filtered.length && <p role="status">{incomplete || agenda.loading ? '事项尚未全部读取' : view === 'later' ? '暂无跟进中的事项' : '暂无待办事项'}</p>}
      </div>
    </Drawer>
    <div className="daily-work" aria-label="门店工作">
      {groups.map(group => <button key={group} onClick={() => openDomain(group)}>
        <img src={import.meta.env.BASE_URL + 'manager-work/' + icons[group] + '.webp'} alt=""/><strong>{group}<span>{names[group]}</span></strong>
        <small>{buckets.now.filter(t => t.group === group).length || (incomplete || agenda.loading ? '—' : 0)} 件待办</small></button>)}
    </div>
    <div className="jade-section-head"><h2>今日记录</h2></div>
    <section><button className="jade-row" onClick={openRecordings}><FileTextOutlined/><span><strong>会议纪要</strong><small>{title}</small></span><RightOutlined/></button>
      <button className="jade-row" onClick={members}><IdcardOutlined/><span><strong>会员跟进</strong>
        <small>{visits ? visits + ' 项服务约定到期' : '查看会员与服务约定'}</small></span><RightOutlined/></button>
    </section>
  </div>;
}
