import { client, getStaff } from '../api';
import { partCount, readPart, expired, type Draft } from './meetingDrafts';

export class RecordingScopeError extends Error {}
export const recordingBase = '/admin/v2/manager/daily/recordings';
export type Part = { index: number; url: string | null; transcript?: string; asr_status?: string; media_id: number; duration_seconds: number; start_seconds?: number };
export type Evidence = { part_index: number; start_seconds: number; end_seconds: number; quote: string };
export type MeetingSession = {
  staff_id?: number; capture_id: string; store_id: number; business_date: string; status: 'open' | 'saved';
  quality: 'pending' | 'valid' | 'review' | 'invalid'; reason: string; duration_seconds: number;
  parts: Part[]; evidence: Evidence[]; hard_failure?: boolean; parent_id?: string; duplicate_of?: string;
  original_result?: { verdict: string; reason: string; at?: string }; reviews?: { decision?: string; verdict?: string; reason?: string; note?: string; staff_id?: number; at: string; part_index?: number; start_seconds?: number; end_seconds?: number }[];
  review_note?: string; appeal?: {note: string; resolved_at?: string | null} | null; decision?: {note: string; owner: string; due: string} | null;
  supports_actions?: boolean; can_edit_capture?: boolean; created_at?: string; retention_until?: string;
};
export function validateReceipt(row: MeetingSession, id: string, store: number, date?: string) {
  if (!row || row.capture_id !== id || row.store_id !== store || !/^\d{4}-\d{2}-\d{2}$/.test(row.business_date)
    || (date && row.business_date !== date) || !Array.isArray(row.parts) || !['open','saved'].includes(row.status)) {
    throw new RecordingScopeError('服务器回执与本次录音归属不符，请核对后重试');
  }
  return row;
}
export async function sendDraft(draft: Draft, check: () => void, progress: (uploaded: number, total: number) => void) {
  const path = recordingBase + '/' + draft.id;
  const total = partCount(draft);
  const checked = (row: MeetingSession) => {
    check();
    if (row.can_edit_capture === false || (row.staff_id !== undefined && row.staff_id !== getStaff()?.id)) throw new RecordingScopeError('录音记录人不符');
    return validateReceipt(row, draft.id, draft.storeId, draft.date);
  };
  check();
  if (expired(draft)) throw new RecordingScopeError('原音已到保留期限');
  let session = checked((await client.get<MeetingSession>(path)).data);
  const indices = new Set(session.parts.map(part => part.index));
  for (let index = 0; index < total; index++) {
    check();
    if (!indices.has(index) && session.status !== 'saved') {
      const blob = await readPart(draft, index);
      const form = new FormData(); form.append('file', blob, 'meeting-' + index + '.wav');
      check();
      session = checked((await client.put<MeetingSession>(path + '/parts/' + index, form, { timeout: 60000 })).data);
      if (!session.parts.some(part => part.index === index && part.media_id > 0)) throw new Error('未取得片段回执');
    }
    progress(index + 1, total);
  }
  if (session.status !== 'saved') {
    check();
    session = checked((await client.post<MeetingSession>(path + '/finish', { part_count: total, interrupted: draft.interrupted }, { timeout: 60000 })).data);
  }
  if (!total || session.status !== 'saved' || session.parts.length !== total ||
    !Array.from({length: total}, (_, i) => i).every(i => session.parts.some(p => p.index === i && p.media_id > 0 && p.duration_seconds > 0))) {
    throw new Error('完整会议回执尚未确认');
  }
  return session;
}
