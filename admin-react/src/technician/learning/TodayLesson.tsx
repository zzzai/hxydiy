import { ArrowRightOutlined, CheckCircleOutlined, ReadOutlined } from '@ant-design/icons';
import { Link } from 'react-router-dom';
import { isComplete, latestAttempt, orderedLessons, progressLabel } from './dailyLearningModel';
import type { LearningActor, LearningAssignment, LearningCourse } from './learningModel';

type Props = { actor: LearningActor; tasks: LearningAssignment[]; courses: LearningCourse[]; today: string };

export default function TodayLesson({ actor, tasks, courses, today }: Props) {
  if (actor.role === 'manager') return <Link className="tw-action-row" to="/learning"><ReadOutlined />团队学习<ArrowRightOutlined /></Link>;
  const own = tasks.filter(item => item.storeId === actor.storeId && item.staffId === actor.id
    && item.dailyPlanId && item.learningDate && item.learningDate <= today
    && (item.learningDate === today || item.overdue));
  const pending = orderedLessons(own, courses).filter(item => !isComplete(item));
  const next = pending.find(item => item.dailyStatus !== 'needs_coaching') ?? pending[0];
  const course = courses.find(item => item.id === next?.courseId && item.version === next?.courseVersion);
  const finishedToday = own.some(item => item.learningDate === today && isComplete(item));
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
