import { ArrowRightOutlined, CheckCircleOutlined, ReadOutlined, ReloadOutlined } from '@ant-design/icons';
import { Link } from 'react-router-dom';
import { latestAttempt, learningQueue, progressLabel } from './dailyLearningModel';
import type { LearningActor, LearningAssignment, LearningCourse, LearningGateway } from './learningModel';
import { cycleLabels, followUpPlans } from './learningCycleModel';
import { useLearningBoard } from './LearningProgressBoard';

type Props = { actor: LearningActor; tasks: LearningAssignment[]; courses: LearningCourse[]; today: string; gateway?: LearningGateway };

function Lesson({ stage, title, detail, plan, action, progress }: {
  stage: string; title: string; detail: string; plan: string; action: string; progress: string;
}) {
  return <section className="tw-next" aria-labelledby="tw-lesson-title">
    <div className="tw-next-meta"><span><ReadOutlined/>{stage}</span><span>{progress}</span></div>
    <h2 id="tw-lesson-title">{title}</h2>
    <p>{detail}</p>
    <Link className="tw-primary" to={'/learning?lesson=' + encodeURIComponent(plan)}>{action}<ArrowRightOutlined/></Link>
  </section>;
}

export default function TodayLesson({ actor, tasks, courses, today, gateway }: Props) {
  const tracked = tasks.some(task => (task.activityTracked || task.practiceVersion) && task.storeId === actor.storeId && task.staffId === actor.id && !task.readOnly);
  const board = useLearningBoard(actor, gateway, actor.role === 'technician' && tracked);
  if (actor.role === 'manager') return <Link className="tw-action-row" to="/learning"><ReadOutlined />团队学习<ArrowRightOutlined /></Link>;
  const stages = new Map(board.rows.map(row => [row.plan_id, row.stage]));
  const queue = learningQueue(actor, tasks, courses, today, stages);
  const { next, assigned, completed } = queue;
  const progress = assigned && !board.error && !board.loading && !queue.unresolved ? '今日完成 ' + completed + ' / ' + assigned : '';
  const followup = followUpPlans(board.rows, today).find(row => row.staff_id === actor.id &&
    queue.available.some(item => item.dailyPlanId === row.plan_id));
  if (followup && (!next || ['retest', 'recommend', 'practice'].includes(followup.stage))) {
    const stage = followup.stage;
    const detail = stage === 'onsite' ? '已完成复测，等店长现场复评' :
      stage === 'waiting' ? (followup.due_date ? followup.due_date + ' 换图复测' : '复测日期待确认') :
      stage === 'retest' ? '换一张图，检验上次的练习' : '根据上次答题结果，练习薄弱点';
    return <Lesson stage={cycleLabels[stage]} progress={progress} title={followup.title} detail={detail}
      plan={'daily:' + followup.plan_id} action={stage === 'retest' ? '开始复测' :
        stage === 'practice' || stage === 'recommend' ? '去做针对性练习' : '查看进度'}/>;
  }
  if (!next && board.loading) return <p role="status">正在读取学习安排…</p>;
  if (!next && (board.error || queue.unresolved)) return <Link className="tw-quiet-row" to="/learning">
    <ReloadOutlined/><span>课程或进度待核对</span><span className="tw-link-label">查看每日学习</span></Link>;
  if (!next) return <Link className="tw-quiet-row" to="/learning">
    {assigned ? <CheckCircleOutlined /> : <ReadOutlined/>}
    <span>{assigned ? '今天的学习已完成' : '今天没有学习安排'}</span><span className="tw-link-label">学习记录</span>
  </Link>;
  const course = courses.find(item => item.id === next.courseId && item.version === next.courseVersion)!;
  const attempt = latestAttempt(next);
  const retry = next.dailyStatus === 'needs_retry';
  const coaching = next.dailyStatus === 'needs_coaching';
  const action = retry ? '去复练' : coaching ? '查看错题' : next.dailyStatus === 'ready' ? '去答题' : next.sectionsRead.length ? '继续学习' : '开始学习';
  const detail = (retry || coaching) && attempt ? [progressLabel(next), attempt.total - attempt.correct + ' 道错题'] :
    [next.overdue ? '待补学' : '', course.minutes, course.sections.length + ' 个要点', course.questions.length + ' 道题'];
  return <Lesson stage={retry ? '待复练' : coaching ? '待辅导' : '每日学习'} progress={progress}
    title={course.title} plan={next.id} detail={detail.filter(Boolean).join(' · ')} action={action}/>;
}
