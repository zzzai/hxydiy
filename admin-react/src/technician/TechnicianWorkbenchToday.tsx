import { RightOutlined, ClockCircleOutlined, FormOutlined, HistoryOutlined, MessageOutlined, AimOutlined } from '@ant-design/icons';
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
    {!access.value && !access.error && <p role="status">正在读取今日安排…</p>}
    {learningEnabled && (access.value || access.error) && <LearningLive todayEntry trainingEnabled={access.value?.training} />}
    {access.error && <p role="alert">{access.error} <button className="dl-secondary" onClick={access.reload}>重新读取工作台</button></p>}
    {(access.value?.feedback || access.value?.followups || access.value?.training) && <section className="tw-shortcuts" aria-label="服务工作">
      {access.value?.feedback && <Link to="/customers?compose=1"><FormOutlined />记服务反馈</Link>}
      {access.value?.followups && <Link to="/followups"><MessageOutlined />我的回访</Link>}
      {access.value?.training && <Link to="/training" aria-label="我的个人训练"><AimOutlined />个人训练</Link>}
    </section>}
    <section className="tw-links" aria-label="服务查询">
      <h2>我的服务</h2>
      <Link className="tw-action-row" to="/services"><ClockCircleOutlined /><span>本人服务</span><RightOutlined /></Link>
      <Link className="tw-action-row" to="/history"><HistoryOutlined /><span>服务记录</span><RightOutlined /></Link>
    </section>
  </div>;
}
