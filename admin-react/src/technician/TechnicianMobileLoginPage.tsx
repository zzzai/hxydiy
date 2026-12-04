import { useState } from 'react';
import { App, Button, Form, Input, Typography } from 'antd';
import { LockOutlined, UserOutlined } from '@ant-design/icons';
import { activateTechnician, login, selectStaffWorkspace } from '../api';
import { interpretStaffLogin, finishWorkspaceSelection, type WorkspaceSelection } from '../workspaceLogin';
import { isMobileManager } from './managerMobile';
import { commitStaffSession, getSessionEpoch } from '../wecomSession';

type LoginValues = { username?: string; password: string; token?: string; confirmPassword?: string };

export default function TechnicianMobileLoginPage({ onLogin, managerOnly = false }: { onLogin: (staff: any) => void; managerOnly?: boolean }) {
  const { message } = App.useApp();
  const [loading, setLoading] = useState(false);
  const [selection, setSelection] = useState<WorkspaceSelection>();
  const selectStore = async (assignment: number) => {
    if (!selection || loading) return;
    const epoch = getSessionEpoch();
    setLoading(true);
    try {
      const response = await selectStaffWorkspace(assignment, selection.selectorToken);
      const session = finishWorkspaceSelection(response.data, assignment);
      if (isMobileManager(session.staff) && commitStaffSession(session, epoch)) onLogin(session.staff);
    } catch { message.error('选择门店失败，请重新登录'); setSelection(undefined); }
    finally { setLoading(false); }
  };
  const [mode, setMode] = useState<'login' | 'activate'>('login');
  const submit = async (values: LoginValues) => {
    const epoch = getSessionEpoch();
    setLoading(true);
    try {
      if (mode === 'activate') {
        if (values.password !== values.confirmPassword) {
          message.error('两次输入的密码不一致');
          return;
        }
        const response = await activateTechnician(values.token || '', values.password);
        if (commitStaffSession(response.data, epoch)) onLogin(response.data.staff);
        return;
      }
      const response = await login(values.username || '', values.password);
      if (epoch !== getSessionEpoch()) return;
      const session = interpretStaffLogin({ ...response.data, workspaces: response.data.workspaces || [] });
      if (managerOnly && session.kind === 'select') {
        const workspaces = session.workspaces.filter(w => w.role === 'store_manager' && w.scope_type === 'store');
        if (workspaces.length) setSelection({...session, workspaces});
        else message.error('该账号没有已授权的店长门店');
        return;
      }
      if (session.kind !== 'ready' || (managerOnly ? !isMobileManager(session.staff) : session.staff.role !== 'technician' && !isMobileManager(session.staff))) {
        message.error('该账号没有移动端权限');
        return;
      }
      if (commitStaffSession({ token: session.token, staff: session.staff }, epoch)) onLogin(session.staff);
    } catch {
      // API interceptor displays the server error.
    } finally {
      setLoading(false);
    }
  };

  return <main className="technician-login-page">
    <section className="technician-login-card">
      <div className="technician-login-brand"><span>荷</span><div><Typography.Title level={2}>门店移动工作台</Typography.Title><Typography.Text>{managerOnly ? '处理本店选单与加选' : '技师服务与服务记录'}</Typography.Text></div></div>
      {selection ? <div className="manager-store-login"><h3>选择已授权门店</h3>{selection.workspaces.map(w =>
        <Button key={w.assignment_id} size="large" disabled={loading} onClick={() => void selectStore(w.assignment_id)}>{w.scope_name}</Button>)}
        <Button onClick={() => setSelection(undefined)}>返回登录</Button></div> : <Form layout="vertical" size="large" onFinish={submit} preserve>
        {mode === 'login' ? <>
          <Form.Item name="username" label="账号" rules={[{ required: true, message: '请输入账号' }]}><Input prefix={<UserOutlined />} placeholder={managerOnly ? '请输入店长账号' : '请输入技师或店长账号'} autoComplete="username" /></Form.Item>
          <Form.Item name="password" label="密码" rules={[{ required: true, message: '请输入密码' }]}><Input.Password prefix={<LockOutlined />} placeholder="请输入密码" autoComplete="current-password" /></Form.Item>
          <Button type="primary" htmlType="submit" block loading={loading} className="technician-primary-button">登录移动工作台</Button>
          {!managerOnly && <Button type="link" block onClick={() => setMode('activate')}>首次激活 / 重置密码</Button>}
        </> : <>
          <Form.Item name="token" label="激活凭证" rules={[{ required: true, message: '请输入店长提供的激活凭证' }]}><Input.TextArea autoSize={{ minRows: 2, maxRows: 4 }} placeholder="粘贴店长提供的一次性凭证" /></Form.Item>
          <Form.Item name="password" label="新密码" rules={[{ required: true, min: 8, message: '密码至少 8 位' }]}><Input.Password prefix={<LockOutlined />} placeholder="设置新密码" autoComplete="new-password" /></Form.Item>
          <Form.Item name="confirmPassword" label="确认密码" rules={[{ required: true, message: '请再次输入新密码' }]}><Input.Password prefix={<LockOutlined />} placeholder="再次输入新密码" autoComplete="new-password" /></Form.Item>
          <Button type="primary" htmlType="submit" block loading={loading} className="technician-primary-button">完成激活</Button>
          <Button type="link" block onClick={() => setMode('login')}>返回账号登录</Button>
        </>}
      </Form>}
    </section>
  </main>;
}
