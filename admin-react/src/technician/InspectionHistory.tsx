import { useCallback, useEffect, useRef, useState } from 'react';
import { getManagerDaily, type InspectionArea } from '../api';
import ManagerAreaPhotos from './ManagerAreaPhotos';
import { useTechnicianSession } from './useTechnicianSession';

type Day = { business_date: string; areas: InspectionArea[]; inspection_ai_enabled: boolean };
function shiftDate(isoDate: string, days: number) {
  const date = new Date(isoDate + 'T12:00:00Z');
  date.setUTCDate(date.getUTCDate() + days);
  return date.toISOString().slice(0, 10);
}

export default function InspectionHistory({ today }: { today: string }) {
  const last = shiftDate(today, -1);
  const first = shiftDate(today, -89);
  const [date, setDate] = useState(last);
  const [day, setDay] = useState<Day | null>(null);
  const [failed, setFailed] = useState(false);
  const current = useTechnicianSession();
  const sequence = useRef(0);
  const refresh = useCallback(async () => {
    const version = ++sequence.current;
    if (!date || date < first || date > last) return;
    setFailed(false);
    try {
      const { data } = await getManagerDaily(date);
      if (current() && version === sequence.current && data.business_date === date) setDay(data);
    } catch {
      if (current() && version === sequence.current) setFailed(true);
    }
  }, [date, first, last, current]);
  useEffect(() => {
    void refresh();
    return () => { sequence.current++; };
  }, [refresh]);
  const shown = day?.business_date === date ? day : null;
  const areas = shown?.areas.filter(area => area.photos?.length || area.photo);
  const waiting = shown?.inspection_ai_enabled && areas?.some(area =>
    (area.photos ?? (area.photo ? [area.photo] : [])).some(p => p.reviewable &&
      (!p.review || ['pending', 'running', 'superseded'].includes(p.review.state) || p.review.retry_scheduled)));
  useEffect(() => {
    if (!waiting) return;
    let active = true;
    let timer: number;
    const poll = async () => {
      if (document.visibilityState === 'visible') await refresh();
      if (active) timer = window.setTimeout(poll, 6000);
    };
    timer = window.setTimeout(poll, 6000);
    return () => { active = false; window.clearTimeout(timer); };
  }, [waiting, refresh]);
  return <section className="manager-p0-card inspection-history" aria-label="历史巡检照片">
    <div className="inspection-history-head"><label htmlFor="inspection-history-date">巡检日期</label>
      <button type="button" className="manager-p0-text-link" onClick={() => void refresh()}>刷新记录</button>
    </div>
    <div className="inspection-history-dates">
      <button type="button" disabled={!date || date <= first || date > last} onClick={() => setDate(shiftDate(date, -1))}>前一天</button>
      <input id="inspection-history-date" type="date" value={date} min={first} max={last} onChange={event => setDate(event.target.value)} />
      <button type="button" disabled={!date || date >= last || date < first} onClick={() => setDate(shiftDate(date, 1))}>后一天</button>
    </div>
    {failed ? <p role="status">暂时无法读取这天的记录，请刷新。</p>
      : !date || date < first || date > last ? <p role="status">请选择近 90 天内已结束的营业日。</p>
      : !shown ? <p role="status">正在读取照片…</p>
      : areas?.length ? <ManagerAreaPhotos historical areas={areas} reviewEnabled={shown.inspection_ai_enabled}
        businessDate={date} submitted disabled={false} onRefresh={refresh} />
      : <p role="status">这天没有巡检照片。</p>}
  </section>;
}
