import { useCallback } from 'react';
import { Link, useLocation, useNavigate, useSearchParams } from 'react-router-dom';
import { getToken } from '../api';
import type { WorkbenchAccess } from './workbenchAccess';
import TechnicianCustomersWorkbench from './TechnicianCustomersWorkbench';
import TechnicianMyServicesPage from './TechnicianMyServicesPage';
import TechnicianFollowupPanel from './TechnicianFollowupPanel';
import ManagerFollowupPanel from './ManagerFollowupPanel';
import PersonalTrainingPanel from './learning/PersonalTrainingPanel';

type Props = { feature: 'training' | 'feedback' | 'followups'; access: WorkbenchAccess; manager?: boolean };
export default function WorkbenchModule({ feature, access, manager = false }: Props) {
  const [params] = useSearchParams();
  const location = useLocation();
  const navigate = useNavigate();
  const learning = manager ? '/store/learning' : '/learning';
  const openLesson = useCallback((_assignment: string, dailyPlan: string) => {
    navigate(learning + '?lesson=' + encodeURIComponent(dailyPlan));
  }, [learning, navigate]);
  const home = manager ? '/store' : '/today';
  if (!access.value) return <section className="tw-page">
    {access.error ? <><p role="alert">{access.error}</p><button className="dl-secondary" onClick={access.reload}>重试</button></> : <p role="status">正在打开工作台…</p>}
  </section>;
  if (!access.value[feature]) {
    if (feature === 'feedback' && !manager) return <TechnicianMyServicesPage heading="顾客" />;
    return <section className="tw-page"><p>本店暂未启用这项服务。</p><Link to={home} state={manager ? location.state?.managerOrigin : undefined}>回到工作台</Link></section>;
  }
  const deliveryId = params.get('notice') || undefined;
  const rawGrant = params.get('grant');
  const parsedGrant = rawGrant && /^[1-9]\d*$/.test(rawGrant) ? Number(rawGrant) : undefined;
  const grantId = Number.isSafeInteger(parsedGrant) ? parsedGrant : undefined;
  const token = getToken();
  if (!token) return null;
  return <div className="tw-module">
    <Link className="tw-return" to={home} state={manager ? location.state?.managerOrigin : undefined}>‹ 回到{manager ? '门店工作台' : '今天'}</Link>
    {feature === 'feedback' && <TechnicianCustomersWorkbench followupsEnabled={access.value.followups} />}
    {feature === 'training' && <PersonalTrainingPanel focusGoal={manager ? params.get('goal') || undefined : undefined} deliveryId={deliveryId} onOpenLearning={openLesson} />}
    {feature === 'followups' && (manager
      ? <ManagerFollowupPanel token={token} scopeKey={access.value.store_id} deliveryId={deliveryId} taskId={params.get('task') || undefined} />
      : <TechnicianFollowupPanel token={token} scopeKey={access.value.store_id} deliveryId={deliveryId} taskId={params.get('task') || undefined} grantId={grantId} />)}
  </div>;
}
