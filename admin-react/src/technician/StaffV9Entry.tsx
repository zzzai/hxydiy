import { useEffect } from 'react';
import { MANAGER_V9_HANDOFF_KEY } from './ManagerV9Entry';

/**
 * Technician/staff entry to the v9 customer-data view. Technician sessions live
 * in separate localStorage keys; v9 reads the admin slot, so copy the verified
 * technician identity there only when no admin identity is present, then hand
 * off. The technician slot remains intact for returning to /technician/today.
 */
export default function StaffV9Entry() {
  useEffect(() => {
    try {
      const hasAdmin = !!localStorage.getItem('hxy_admin_token') && !!localStorage.getItem('hxy_admin_staff');
      if (!hasAdmin) {
        const token = localStorage.getItem('hxy_technician_token');
        const staff = localStorage.getItem('hxy_technician_staff');
        if (token && staff) {
          localStorage.setItem('hxy_admin_token', token);
          localStorage.setItem('hxy_admin_staff', staff);
          const method = localStorage.getItem('hxy_technician_auth_method');
          if (method) localStorage.setItem('hxy_staff_auth_method', method);
        }
      }
      // Keep the verified WeCom session during the internal handoff (the
      // legacy shell's pagehide clears WeCom sessions unless this flag is set).
      sessionStorage.setItem(MANAGER_V9_HANDOFF_KEY, '1');
    } catch {
      // storage unavailable: v9 will redirect to login as usual
    }
    window.location.replace('/admin/manager-v9/index.html');
  }, []);
  return (
    <main className="technician-login-page">
      <div className="technician-login-card">
        <div className="technician-login-brand">
          <span>荷</span>
          <div>
            <h2 style={{ margin: 0 }}>正在进入会员档案…</h2>
            <p style={{ margin: '6px 0 0', color: '#64746a', fontSize: 13 }}>已获顾客同意 · 向本店店员开放</p>
          </div>
        </div>
      </div>
    </main>
  );
}
