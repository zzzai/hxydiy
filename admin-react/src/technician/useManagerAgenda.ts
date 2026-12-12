import type { BoardRow } from './learning/learningCycleModel';
import type { WorkResponse } from './meetingWork';
import { useCallback, useEffect, useRef, useState } from 'react';
import { client, getManagerTeam } from '../api';
import { readMeetingDraftStatus, subscribeMeetingDrafts } from './meetingDrafts';
import { recordingBase, type MeetingSession } from './meetingRecordingApi';
import { supplyPath, type Supply } from './ManagerSupplyShelf';
import { useTechnicianSession } from './useTechnicianSession';
import type { Goal, TodaySnapshot } from './managerAgenda';

export type Meetings = { store_id: number; business_date: string; day_complete: boolean; legacy_count: number; items: MeetingSession[] };
export function useManagerAgenda(staffId: number, storeId: number, training: boolean, active: boolean, learning: boolean) {
  const current = useTechnicianSession();
  const [snapshot, setSnapshot] = useState<TodaySnapshot | null>(null);
  const [team, setTeam] = useState<Awaited<ReturnType<typeof getManagerTeam>>['data'] | null>(null);
  const [supply, setSupply] = useState<Supply | null>(null);
  const [goals, setGoals] = useState<Goal[]>([]);
  const [meetings, setMeetings] = useState<Meetings | null>(null);
  const [draft, setDraft] = useState<'pending' | 'recording' | null>(null);
  const [work, setWork] = useState<WorkResponse['items']>([]);
  const [board, setBoard] = useState<BoardRow[]>([]);
  const [errors, setErrors] = useState<string[]>([]);
  const [loading, setLoading] = useState(true);
  const revision = useRef(0);
  const refresh = useCallback(async () => {
    if (!current() || !active || !staffId || !storeId || document.hidden) return;
    const version = ++revision.current;
    const result = await Promise.allSettled([
      client.get<TodaySnapshot>('/admin/v2/manager/today'), getManagerTeam(),
      client.get<Meetings>(recordingBase),
      training ? client.get<{goals: Goal[]}>('/personal-training/goals') : Promise.resolve({ data: {goals: []} }),
      client.get<Supply>(supplyPath, {params: {summary: true}}),
      client.get<WorkResponse>(recordingBase + '/work/actions'),
      learning && training ? client.get<{rows: BoardRow[]}>('/staff-learning/progress-board') : Promise.resolve({data: {rows: []}}),
    ] as const);
    if (!current() || revision.current !== version) return;
    const [agenda, roster, records, personal, inventory, linked, progress] = result;
    const missing: string[] = [];
    if (agenda.status === 'fulfilled' && agenda.value.data.staff_id === staffId && agenda.value.data.store_id === storeId) {
      setSnapshot(agenda.value.data);
    } else { setSnapshot(null); missing.push('回访与巡检'); }
    if (roster.status === 'fulfilled') setTeam(roster.value.data);
    else { setTeam(null); missing.push('团队学习'); }
    const record = records.status === 'fulfilled' ? records.value.data : null;
    if (record && record.store_id === storeId && Array.isArray(record.items) && record.items.every(row => row.store_id === storeId && row.business_date === record.business_date)) {
      setMeetings(record);
    } else { setMeetings(null); missing.push('会议录音'); }
    if (personal.status === 'fulfilled') setGoals(personal.value.data.goals);
    else { setGoals([]); missing.push('个人培养'); }
    if (inventory.status === 'fulfilled' && inventory.value.data.store_id === storeId) setSupply(inventory.value.data);
    else { setSupply(null); missing.push('供货单据'); }
    if (linked.status === 'fulfilled' && linked.value.data.store_id === storeId && linked.value.data.staff_id === staffId && Array.isArray(linked.value.data.items)) setWork(linked.value.data.items);
    else { setWork([]); missing.push('会议事项'); }
    if (progress.status === 'fulfilled' && Array.isArray(progress.value.data.rows)) setBoard(progress.value.data.rows);
    else { setBoard([]); missing.push('复练进度'); }
    setErrors(missing); setLoading(false);
  }, [current, active, staffId, storeId, training, learning]);
  useEffect(() => {
    if (!active) return;
    void refresh();
    const timer = window.setInterval(refresh, 60000);
    window.addEventListener('focus', refresh);
    document.addEventListener('visibilitychange', refresh);
    return () => {
      ++revision.current;
      window.clearInterval(timer);
      window.removeEventListener('focus', refresh);
      document.removeEventListener('visibilitychange', refresh);
    };
  }, [refresh, active]);
  const businessDate = meetings?.business_date || snapshot?.business_date || '';
  useEffect(() => {
    let version = 0;
    setDraft(null);
    if (!current() || !businessDate || !active) return;
    const update = async () => {
      const read = ++version;
      const value = await readMeetingDraftStatus(staffId, storeId, businessDate).catch(() => null);
      if (current() && read === version) setDraft(value);
    };
    void update();
    const unsubscribe = subscribeMeetingDrafts(update);
    window.addEventListener('focus', update);
    return () => { ++version; unsubscribe(); window.removeEventListener('focus', update); };
  }, [current, staffId, storeId, businessDate, active]);
  return { snapshot, work, board, supply, team, goals, meetings, draft, errors, loading, refresh };
}
