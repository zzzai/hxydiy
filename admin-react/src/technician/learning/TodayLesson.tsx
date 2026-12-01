import { ArrowRightOutlined, CheckCircleOutlined, ReadOutlined } from '@ant-design/icons';
import { Link } from 'react-router-dom';
import { isComplete, latestAttempt, orderedLessons, progressLabel } from './dailyLearningModel';
import type { LearningActor, LearningAssignment, LearningCourse, LearningGateway } from './learningModel';
import { cycleLabels, followUpPlans } from './learningCycleModel';
import { useLearningBoard } from './LearningProgressBoard';

type Props = { actor: LearningActor; tasks: LearningAssignment[]; courses: LearningCourse[]; today: string; gateway?: LearningGateway };

export default function TodayLesson({ actor, tasks, courses, today, gateway }: Props) {
  const board = useLearningBoard(actor, gateway, actor.role === 'technician' && tasks.some(task => task.activityTracked));
  if (actor.role === 'manager') return <Link className="tw-action-row" to="/learning"><ReadOutlined />团队学习<ArrowRightOutlined /></Link>;
  const own = tasks.filter(item => !item.readOnly && item.storeId === actor.storeId && item.staffId === actor.id
    && item.dailyPlanId && item.learningDate && item.learningDate <= today
    && (item.learningDate === today || item.overdue));
  const pending = orderedLessons(own, courses).filter(item => !isComplete(item) && !(item.practiceVersion && item.attempts.length));
  const next = pending.find(item => item.dailyStatus !== 'needs_coaching') ?? pending[0];
  const course = courses.find(item => item.id === next?.courseId && item.version === next?.courseVersion);
  const finishedToday = own.some(item => item.learningDate === today && isComplete(item));
  const followup = followUpPlans(board.rows, today)[0];
  if (followup && (!next || ['retest', 'recommend', 'practice'].includes(followup.stage))) return <section className="tw-next" aria-labelledby="tw-cycle-lesson">
    <div className="tw-next-meta"><span><ReadOutlined/>每日学习</span><span>{cycleLabels[followup.stage]}</span></div>
    <h2 id="tw-cycle-lesson">{followup.title}</h2><p>{followup.due_date ? '复测日期 ' + followup.due_date : '学习安排于 ' + followup.learning_date}</p>
    <Link className="tw-primary" to={'/learning?lesson=' + encodeURIComponent('daily:' + followup.plan_id)}>
      {followup.stage === 'retest' ? '开始复测' : followup.stage === 'practice' || followup.stage === 'recommend' ? '去做针对性练习' : '查看进度'}<ArrowRightOutlined/></Link>
  </section>;
  if (!next && board.loading) return <p role="status">正在读取学习安排…</p>;
  if (!next && board.error) return <Link className="tw-quiet-row" to="/learning"><ReadOutlined/><span>复测进度暂未读取</span><span>查看每日学习</span></Link>;
  if (!next || !course) return <Link className="tw-quiet-row" to="/learning">
    <CheckCircleOutlined /><span>{finishedToday ? '今天的学习已完成' : '今天没有学习安排'}</span><span className="tw-link-label">学习记录</span>
  </Link>;
  const attempt = latestAttempt(next);
  const wrong = attempt && course.questions.find(question => {
    const review = attempt.review?.find(item => item.questionId === question.id);
    return review && attempt.answers[question.id] !== review.answer;
  });
  const retry = next.dailyStatus === 'needs_retry';
  const coaching = next.dailyStatus === 'needs_coaching';
  const action = retry ? '去复练' : coaching ? '查看错题' : next.sectionsRead.length ? '继续学习' : '开始学习';
  return <section className="tw-next" aria-labelledby="tw-lesson-title">
    <div className="tw-next-meta"><span><ReadOutlined />{retry ? '待复练' : '每日学习'}</span><span>{next.overdue ? '待补学' : course.minutes}</span></div>
    <h2 id="tw-lesson-title">{course.title}</h2>
    <p>{(retry || coaching) && wrong ? wrong.prompt : progressLabel(next)}</p>
    <Link className="tw-primary" to={'/learning?lesson=' + encodeURIComponent(next.id)}>{action}<ArrowRightOutlined /></Link>
  </section>;
}
