import { createContext, useEffect, useState } from 'react';
import { App } from 'antd';
import { CalendarOutlined, ReadOutlined, UserOutlined } from '@ant-design/icons';
import { useLocation, useNavigate } from 'react-router-dom';
import { getStaff, getTechnicianMe } from '../api';
import { isMobileManager } from './managerMobile';
import { technicianMobileTabs, TECHNICIAN_MOBILE_TAB_PATHS } from './technicianMobile';

export const ManagerHeaderSlot = createContext<HTMLDivElement | null>(null);
export const ManagerStoreNameContext = createContext<(name: string) => void>(() => undefined);

const tabs = [
  { path: TECHNICIAN_MOBILE_TAB_PATHS[0], label: '今天', icon: <CalendarOutlined /> },
  { path: TECHNICIAN_MOBILE_TAB_PATHS[1], label: '顾客', icon: <UserOutlined /> },
  { path: TECHNICIAN_MOBILE_TAB_PATHS[2], label: '学习', icon: <ReadOutlined /> },
];

export default function TechnicianMobileShell({ children, onLogout, onOpenDesktop, learningEnabled }: { children: React.ReactNode; learningEnabled: boolean; onLogout: () => void; onOpenDesktop?: () => void }) {
  const navigate = useNavigate();
  const location = useLocation();
  const { message } = App.useApp();
  const [me, setMe] = useState<any>();
  const [slot, setSlot] = useState<HTMLDivElement | null>(null);
  const [verifiedStoreName, setVerifiedStoreName] = useState('');
  const manager = isMobileManager(getStaff());
  const managerTechnician = manager && Boolean(getStaff()?.technician_id);
  const technicianSurface = !manager || ['/today', '/customers', '/services', '/positions', '/history', '/me'].includes(location.pathname);
  useEffect(() => {
    if (manager && !managerTechnician) return;
    let active = true;
    void getTechnicianMe().then((res) => { if (active) setMe(res.data); }).catch(() => undefined);
    return () => { active = false; };
  }, [manager, managerTechnician]);
  const staff = me?.staff || me?.technician?.staff || getStaff();
  const visiblePaths = technicianMobileTabs(staff?.role, staff?.technician_id);
  // Managers work from the store workbench; technician-only tabs stay out of
  // the manager shell. Desktop/logout remain in the header's “更多” menu.
  const visibleTabs = manager ? [] : tabs.filter(tab => visiblePaths.includes(tab.path) && (tab.path !== '/learning' || learningEnabled));
  const activeTab = ({ '/history': '/customers', '/followups': '/customers', '/training': '/learning', '/services': '/today', '/positions': '/today' } as Record<string, string>)[location.pathname] ?? location.pathname;
  const logout = () => { onLogout(); message.success('已退出登录'); navigate(manager ? '/store/login' : '/login', { replace: true }); };
  return (
    <div className={'technician-mobile-app' + (manager ? ' manager-mobile-app' : '') + (technicianSurface ? ' technician-layout' : '')}>
      <header className="technician-mobile-header">
        <div>{manager ? <details className="manager-mobile-more manager-store-switch"><summary aria-label="查看当前门店或切换账号">{(verifiedStoreName || staff?.store_name || '当前门店').replace(/^.*[（(](.+店)[）)]$/, '$1')} ▾</summary><div>
          <button onClick={() => { onLogout(); navigate('/store/login', {replace: true}); }}>切换门店账号</button></div></details>
          : <strong>{staff?.store_name || me?.store?.name || '当前门店'}</strong>}<span>{me?.technician?.name || staff?.name || (manager ? '店长' : '技师')}</span></div>
        {manager && location.pathname === '/store' && <div className="daily-slot" ref={setSlot} />}
        <>{manager ? <details className="manager-mobile-more"><summary>更多</summary><div><button onClick={() => navigate('/store')}>门店工作台</button><button onClick={onOpenDesktop}>电脑后台</button><button onClick={logout}>退出登录</button></div></details> : <details className="manager-mobile-more"><summary>我的</summary><div><button onClick={() => navigate('/me')}>个人资料</button><button onClick={logout}>退出登录</button></div></details>}</>
      </header>
      <main className="technician-mobile-content"><ManagerStoreNameContext.Provider value={setVerifiedStoreName}><ManagerHeaderSlot.Provider value={slot}>{children}</ManagerHeaderSlot.Provider></ManagerStoreNameContext.Provider></main>
      {visibleTabs.length > 0 && <nav className="technician-mobile-tabbar" aria-label="技师端导航" style={{ gridTemplateColumns: `repeat(${visibleTabs.length}, 1fr)` }}>
        {visibleTabs.map((tab) => <button key={tab.path} aria-label={tab.label} className={activeTab === tab.path ? 'active' : ''} aria-current={activeTab === tab.path ? 'page' : undefined} onClick={() => navigate(tab.path)}>{tab.icon}<span>{tab.label}</span></button>)}
      </nav>}
    </div>
  );
}
