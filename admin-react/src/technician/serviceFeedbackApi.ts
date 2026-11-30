import { client } from '../api';

const path = '/technician/service-workbench';
export type Grant = {
  id: number; source: 'formal' | 'offline'; phase: 'before' | 'after'; status: string;
  store_name: string; technician_name: string; nickname?: string; record_expires_at: string | null;
  token?: string | null; token_expires_at?: string; confirmed: boolean;
};
export type Fields = { customer_request: string; action: string; response: string; private_note: string };
export type Note = Fields & { id: number; grant_id: number | null; proposed: string[]; reviewed: boolean; created_at: string };
export type Context = Grant & { can_schedule_followup: boolean; followup_expires_at: string | null; can_read_previous: boolean; handoffs: { label: string; confirmed_at: string }[]; note: Note | null };
export type Home = {
  services: { occupancy_id: number; nickname: string; ended: boolean; at: string | null }[];
  grants: Grant[]; notes: Note[]; options: Record<string, string>;
};
export type Excerpt = { review_id: number; project: string; action: string; shared_at: string };
export type DraftItem = { field: 'customer_request' | 'action' | 'response'; source: string };

export const feedbackApi = {
  home: async () => (await client.get<Home>(path)).data,
  excerpts: async () => (await client.get<{ items: Excerpt[] }>(path + '/review-excerpts')).data.items,
  context: async (id: number) => (await client.get<Context>(path + '/grants/' + id)).data,
  issue: async (request_key: string, phase: 'before' | 'after', occupancy_id?: number) =>
    (await client.post<Grant>(path + '/grants', { request_key, phase, occupancy_id })).data,
  save: async (grant_id: number | null, request_key: string, fields: Fields, proposed: string[], review_id?: number) =>
    (await client.post<Note>(path + '/notes', { grant_id, request_key, ...fields, proposed, review_id })).data,
  draft: async (grant_id: number, text: string) =>
    (await client.post<{ available: boolean; items: DraftItem[] }>(path + '/draft', { grant_id, text })).data,
};

export const choicesByDimension: Record<string, string> = {
  quiet: 'communication', chat: 'communication', lighter: 'pressure', warmer: 'temperature', cooler: 'temperature', ask_first: 'next_action',
};
export function requestKey() {
  const bytes = new Uint8Array(16);
  crypto.getRandomValues(bytes);
  return Array.from(bytes, byte => byte.toString(16).padStart(2, '0')).join('');
}
export function localTime(value?: string | null) {
  return value ? new Date(value.match(/[zZ]|[+-]\d\d:\d\d$/) ? value : value + 'Z')
    .toLocaleString('zh-CN', { month: 'numeric', day: 'numeric', hour: '2-digit', minute: '2-digit', hour12: false }) : '';
}
export function errorText(error: unknown) {
  const detail = (error as { response?: { data?: { detail?: unknown } } })?.response?.data?.detail;
  return typeof detail === 'string' ? detail : '暂时未能完成，请重试';
}
