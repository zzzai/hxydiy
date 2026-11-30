import { useCallback, useEffect, useState } from 'react';
import { Alert, Button, Select } from 'antd';
import { client } from '../api';
import { errorText } from './serviceFeedbackApi';

type Options = { projects: Record<string, { project: string; technician: string }>; codes: Record<string, string>; shared: string | null };
export default function ManagerReviewSharing({ reviewId }: { reviewId: number }) {
  const [data, setData] = useState<Options | null>(null);
  const [key, setKey] = useState('');
  const [code, setCode] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const path = '/manager/service-feedback/' + reviewId + '/sharing';
  const load = useCallback(async () => {
    try { setData((await client.get<Options>(path)).data); setError(''); }
    catch (e) {
      if ((e as { response?: { status?: number } }).response?.status === 404) { setData(null); setError(''); }
      else setError(errorText(e));
    }
  }, [path]);
  useEffect(() => { void load(); }, [load]);
  async function change(remove: boolean) {
    setBusy(true);
    try { if (remove) await client.delete(path); else await client.put(path, { project_key: key, code }); await load(); }
    catch (e) { setError(errorText(e)); }
    finally { setBusy(false); }
  }
  if (error) return <Alert type="error" message={error} action={<Button onClick={() => void load()}>重试</Button>} />;
  if (!data || (!data.shared && (!Object.keys(data.projects).length || !Object.keys(data.codes).length))) return null;
  return <section className="manager-action-form"><h3>给实际服务技师的反馈</h3>
    <p>选择本次具体项目和可分享的服务动作。技师只能查看选中的提示，有效期 30 天。</p>
    <Select aria-label="具体项目和实际服务者" placeholder="选择项目和服务者" value={key || undefined} onChange={setKey}
      options={Object.entries(data.projects).map(([value, p]) => ({ value, label: p.project + ' · ' + p.technician }))} />
    <Select aria-label="可分享的服务动作" placeholder="选择服务提示" value={code || undefined} onChange={setCode}
      options={Object.entries(data.codes).map(([value, label]) => ({ value, label }))} />
    <Button disabled={!key || !code || busy} loading={busy} onClick={() => void change(false)}>确认分享所选提示</Button>
    {data.shared && <Button disabled={busy} onClick={() => void change(true)}>撤回已分享的提示</Button>}
  </section>;
}
