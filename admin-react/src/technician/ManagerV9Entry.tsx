import { useEffect } from 'react';

/**
 * The v9 manager app is a self-contained static app (src lives in /manager-v9)
 * served from /admin/manager-v9/. It relies on the existing admin manager
 * session (localStorage) and the same-origin /api/v1 manager endpoints.
 *
 * Any legacy manager deep link (review/order/inspection/notice) keeps using
 * the existing ManagerP0Page; only the plain manager entry is handed to v9.
 */
export default function ManagerV9Entry() {
  useEffect(() => {
    window.location.replace('/admin/manager-v9/index.html');
  }, []);
  return (
    <main className="technician-login-page">
      <div className="technician-login-card">
        <div className="technician-login-brand">
          <span>荷</span>
          <div>
            <h2 style={{ margin: 0 }}>正在进入新版店长端…</h2>
            <p style={{ margin: '6px 0 0', color: '#64746a', fontSize: 13 }}>如未自动进入，请返回企微工作台重新打开。</p>
          </div>
        </div>
      </div>
    </main>
  );
}
