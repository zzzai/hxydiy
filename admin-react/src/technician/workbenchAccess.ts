import { useEffect, useState } from 'react';
import { client } from '../api';
import { getSessionEpoch } from '../wecomSession';
import { requestErrorMessage } from '../requestError';

type Capabilities = { staff_id: number; store_id: number; training: boolean; feedback: boolean; followups: boolean };
type Result = { key: string; value?: Capabilities; error?: string };
export function useWorkbenchAccess(staffId: number | undefined, storeId: number | null | undefined, epoch: number) {
  const key = staffId && storeId ? [epoch, storeId, staffId].join(':') : '';
  const [result, setResult] = useState<Result>({key: ''});
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    if (!key) return;
    let active = true;
    setResult({key});
    void client.get<Capabilities>('/staff-workbench/capabilities').then(({data}) => {
      if (!active || epoch !== getSessionEpoch()) return;
      if (data.staff_id !== staffId || data.store_id !== storeId) throw new Error('工作台身份已变化，请重新进入');
      setResult({key, value: data});
    }).catch(error => { if (active && epoch === getSessionEpoch()) setResult({key, error:requestErrorMessage(error)}); });
    return () => { active = false; };
  }, [key, staffId, storeId, epoch, attempt]);
  const latest = result.key === key ? result : undefined;
  return { value: latest?.value, error: latest?.error, reload: () => setAttempt(item => item + 1) };
}
export type WorkbenchAccess = ReturnType<typeof useWorkbenchAccess>;
