import { ArrowRightOutlined, ClockCircleOutlined, FormOutlined, HistoryOutlined, MessageOutlined, ReadOutlined } from '@ant-design/icons';
import { Link } from 'react-router-dom';
import LearningLive from './learning/LearningLive';
import { getToken } from '../api';
import TechnicianFollowupPanel from './TechnicianFollowupPanel';
import type { WorkbenchAccess } from './workbenchAccess';
import './workbench.css';

export default function TechnicianWorkbenchToday({ learningEnabled, access }: { learningEnabled: boolean; access: WorkbenchAccess }) {
  const date = new Intl.DateTimeFormat('zh-CN', { timeZone: 'Asia/Shanghai', month: 'long', day: 'numeric', weekday: 'long' }).format(new Date());
  return <div className="tw-page">
    <header className="tw-heading"><h1>今天</h1><span>{date}</span></header>
    {access.value?.followups && getToken() && <TechnicianFollowupPanel compact token={getToken()!} scopeKey={access.value.store_id} />}
    {learningEnabled && <LearningLive todayEntry trainingEnabled={access.value?.training} />}
    {access.error && <p role="alert">{access.error} <button className="dl-secondary" onClick={access.reload}>重新读取工作台</button></p>}
    <section className="tw-links" aria-label="服务工作">
      {access.value?.feedback && <Link className="tw-action-row" to="/customers?compose=1"><FormOutlined /><strong>记服务反馈</strong><ArrowRightOutlined /></Link>}
      {access.value?.training && <Link className="tw-action-row" to="/training"><ReadOutlined /><span>我的个人训练</span><ArrowRightOutlined /></Link>}
      {access.value?.followups && <Link className="tw-action-row" to="/followups"><MessageOutlined /><span>我的回访</span><ArrowRightOutlined /></Link>}
      <Link className="tw-action-row" to="/services"><ClockCircleOutlined /><span>本人服务</span><ArrowRightOutlined /></Link>
      <Link className="tw-action-row" to="/history"><HistoryOutlined /><span>服务记录</span><ArrowRightOutlined /></Link>
    </section>
  </div>;
}
