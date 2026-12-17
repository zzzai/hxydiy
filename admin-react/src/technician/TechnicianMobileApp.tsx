import { useEffect, useRef, useState, useSyncExternalStore } from 'react';
import { flushSync } from 'react-dom';
import { Spin } from 'antd';
import { Navigate, BrowserRouter, Routes, Route, useLocation, useNavigate } from 'react-router-dom';
import { getStaff, getToken } from '../api';
import { clearStaffSession, getSessionEpoch, isWecomEntryPending, clearDepartingWecomSession, wecomSessionPath, subscribeSessionEpoch } from '../wecomSession';
import ManagerP0Page from './ManagerP0Page';
import ManagerV9Entry, { MANAGER_V9_HANDOFF_KEY } from './ManagerV9Entry';
import StaffV9Entry from './StaffV9Entry';
import { useWorkbenchAccess } from './workbenchAccess';
import WorkbenchModule from './WorkbenchModule';
import ManagerRecordingsPage from './ManagerRecordingsPage';
import LearningTrialPage from './learning/LearningTrialPage';
import LearningLive from './learning/LearningLive';
import { isMobileManager } from './managerMobile';
import TechnicianMobileLoginPage from './TechnicianMobileLoginPage';
import TechnicianMobileShell from './TechnicianMobileShell';
import TechnicianTodayPage from './TechnicianTodayPage';
import TechnicianMyServicesPage from './TechnicianMyServicesPage';
import TechnicianWorkbenchToday from './TechnicianWorkbenchToday';
import TechnicianHistoryPage from './TechnicianHistoryPage';
import TechnicianMePage from './TechnicianMePage';
import TechnicianMembershipPausedPage from './TechnicianMembershipPausedPage';
import TechnicianWecomGate from './TechnicianWecomGate';
import { technicianMobileHome } from './technicianMobile';
import './technician-mobile.css';
import './technician-layout.css';

export { TECHNICIAN_MOBILE_ROUTES, technicianStatusLabel, technicianActions } from './technicianMobile';

function TechnicianSessionRoutes() {
  const learningEnabled = import.meta.env.VITE_STAFF_LEARNING_ENABLED === 'true';
  const epoch = useSyncExternalStore(subscribeSessionEpoch, getSessionEpoch);
  const location = useLocation();
  const navigate = useNavigate();
  const [suspended, setSuspended] = useState(false);
  const [reverify, setReverify] = useState(false);
  const restoreIdentity = useRef(false);
  const restorePath = useRef('');
  const intentionalDesktop = useRef(false);
  const staff = getStaff();
  const technicianId = staff?.technician_id;
  const hasTechnician = Number.isInteger(technicianId) && Number(technicianId) > 0;
  const manager = isMobileManager(staff);
  const loggedIn = !!getToken() && (staff?.role === 'technician' || manager);
  const workbenchAccess = useWorkbenchAccess(loggedIn && !suspended && !isWecomEntryPending() ? staff?.id : undefined, staff?.store_id, epoch);
  const managerPath = location.pathname === '/store' || location.pathname.startsWith('/store/');
  const loginPath = managerPath ? '/store/login' : '/login';
  const logout = () => clearStaffSession();
  useEffect(() => {
    const hide = () => {
      // This shell can be embedded as the v9 "全部写操作" iframe. Unmounting
      // that iframe must not clear the verified WeCom session of the parent
      // manager app; only a real top-level departure should run cleanup.
      if (window.self !== window.top) return
      // Internal handoff to the v9 manager app must keep the verified WeCom
      // session. Without this, pagehide clears it and the new app lands on login.
      try {
        if (sessionStorage.getItem(MANAGER_V9_HANDOFF_KEY) === '1') return;
      } catch {
        // fall through to the existing departure cleanup
      }
      restorePath.current = wecomSessionPath();
      flushSync(() => {
        if (!clearDepartingWecomSession(intentionalDesktop.current)) return;
        restoreIdentity.current = true;
        setSuspended(true);
      });
    };
    const show = (event: PageTransitionEvent) => {
      if (!event.persisted) return;
      if (intentionalDesktop.current && !restoreIdentity.current) {
        intentionalDesktop.current = false;
        setSuspended(false);
        return;
      }
      if (!restoreIdentity.current) return;
      restoreIdentity.current = false;
      intentionalDesktop.current = false;
      clearStaffSession(restorePath.current);
      navigate(restorePath.current.startsWith('/technician/store') ? '/store/wecom' : '/wecom', { replace: true });
      setSuspended(false); setReverify(true);
    };
    window.addEventListener('pagehide', hide);
    window.addEventListener('pageshow', show);
    return () => { window.removeEventListener('pagehide', hide); window.removeEventListener('pageshow', show); };
  }, [navigate]);
  useEffect(() => { if (getToken() && !['technician', 'manager'].includes(getStaff()?.role || '')) logout(); }, [epoch]);
  useEffect(() => { setReverify(false); }, [location.pathname]);
  const home = technicianMobileHome(staff?.role, technicianId);
  const path = location.pathname.replace(/\/$/, '');
  const managerSearch = new URLSearchParams(location.search);
  const legacyManagerEntry = managerSearch.get('legacy') === '1'
    || ['order', 'review', 'inspection', 'notice', 'workbench_notice'].some((key) => managerSearch.has(key));
  if (suspended) return <main className="technician-login-page"><Spin /><p>返回后重新验证身份</p></main>;
  if (path === '/wecom/complete') return <TechnicianWecomGate key="complete" complete />;
  if (path === '/wecom' || path === '/store/wecom' || reverify || isWecomEntryPending()) return <TechnicianWecomGate key="begin" />;
  const onLogin = (staff: { role?: string; technician_id?: number | null }) => navigate(technicianMobileHome(staff.role, staff.technician_id), { replace: true });
  const openDesktop = () => {
    if (!isMobileManager(getStaff())) return;
    intentionalDesktop.current = true;
    flushSync(() => setSuspended(true));
    window.location.assign('/admin/#/today');
  };
  const homeRedirect = <Navigate to={home} replace />;
  return <Routes>
    <Route path="/store/login" element={loggedIn && manager ? homeRedirect : <TechnicianMobileLoginPage key={epoch} managerOnly onLogin={onLogin} />} />
    <Route path="/login" element={loggedIn ? homeRedirect : <TechnicianMobileLoginPage key={epoch} onLogin={onLogin} />} />
    <Route path="/*" element={loggedIn
      ? <TechnicianMobileShell key={epoch} onLogout={logout} onOpenDesktop={openDesktop} learningEnabled={learningEnabled}>
          <Routes>
            <Route path="store" element={manager ? (legacyManagerEntry
              ? <ManagerP0Page workbenchAccess={workbenchAccess} learningEnabled={learningEnabled} />
              : <ManagerV9Entry />) : <Navigate to="/store/login" replace />} />
            <Route path="store/recordings" element={manager ? <ManagerRecordingsPage /> : <Navigate to="/store/login" replace />} />
            {manager && <>
              {learningEnabled && <Route path="store/learning" element={<LearningLive trainingEnabled={workbenchAccess.value?.training} />} />}
              {learningEnabled && hasTechnician && <Route path="store/learning-trial/:trialId" element={<LearningTrialPage />} />}
              <Route path="store/training" element={<WorkbenchModule manager feature="training" access={workbenchAccess}/>} />
              <Route path="store/followups" element={<WorkbenchModule manager feature="followups" access={workbenchAccess}/>} />
            </>}
            {(!manager || hasTechnician) && <>
              <Route path="members" element={<StaffV9Entry />} />
              <Route path="today" element={<TechnicianWorkbenchToday learningEnabled={learningEnabled} access={workbenchAccess} />} />
              <Route path="customers" element={<WorkbenchModule feature="feedback" access={workbenchAccess}/>} />
              <Route path="followups" element={<WorkbenchModule feature="followups" access={workbenchAccess}/>} />
              <Route path="training" element={<WorkbenchModule feature="training" access={workbenchAccess}/>} />
              <Route path="services" element={<TechnicianMyServicesPage />} />
              <Route path="positions" element={<TechnicianTodayPage />} />
              <Route path="history" element={<TechnicianHistoryPage />} />
              <Route path="me" element={<TechnicianMePage learningEntry={learningEnabled && <LearningLive entry />} />} />
            </>}
            {learningEnabled && <Route path="learning" element={<LearningLive trainingEnabled={workbenchAccess.value?.training} />} />}
            <Route path="member-verify" element={manager ? <TechnicianMembershipPausedPage /> : <Navigate to="/today" replace />} />
            <Route path="*" element={homeRedirect} />
          </Routes>
        </TechnicianMobileShell>
      : <Navigate to={loginPath} replace />} />
  </Routes>;
}

export default function TechnicianMobileApp() {
  return <BrowserRouter basename="/technician"><TechnicianSessionRoutes /></BrowserRouter>;
}
