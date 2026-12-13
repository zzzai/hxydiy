export type FollowupRole = 'manager' | 'technician';
export type FollowupPanelProps = { token: string; taskId?: string; deliveryId?: string; grantId?: number; compact?: boolean; scopeKey?: string | number };
export type Status = 'pending' | 'awaiting_reply' | 'replied' | 'closed' | 'stopped';
export type Channel = 'phone' | 'in_person';
export type Followup = {
  id: string; version: number; status: Status; last_contact_result?: 'not_reached' | 'awaiting_reply' | 'replied' | null; due_at: string | null; owner_label: string;
  owner_role: FollowupRole; owned: boolean; available: boolean; member_label: string; reason: string; channel: Channel | null;
};
export type Detail = Followup & {
  history: {kind: string; note: string; next_at: string | null; created_at: string; actor_label?: string}[];
  contact?: string; opening?: string;
};
export type Options = {
  grants: {id: number; label: string; channel: Channel; confirmed_at: string; expires_at: string}[];
  staff: {id: number; label: string; role: FollowupRole}[];
};
export type GrantEntry = {state: 'available'; grant: Options['grants'][number]} | {state: 'existing'; task_id: string} | {state: 'assigned'};
export type OpeningDraft = {source: 'ai' | 'neutral' | 'pending'; opening: string; question: string};
export type List = {items: Followup[]; next_offset: number | null};
export const channels = {phone: '电话', in_person: '到店当面沟通'};
export const statuses: Record<Status, string> = {
  pending: '待联系', awaiting_reply: '已联系待回复', replied: '已回复', closed: '无需再联系', stopped: '已停止联系',
};
export const historyLabels: Record<string, string> = {
  not_reached: '未联系上', created: '建立约定', assign: '店长转派', handoff: '移交店长', returned_to_manager: '原店店长接手',
  authority_ended: '联系授权结束', do_not_contact: '顾客要求本店不再联系', ...statuses,
};

const clock = new Intl.DateTimeFormat('zh-CN', {
  timeZone: 'Asia/Shanghai', month: 'numeric', day: 'numeric', hour: '2-digit', minute: '2-digit', hour12: false,
});
export function displayTime(value: string | null) {
  return value ? clock.format(new Date(value)) : '';
}
export function appointment(value: string) {
  return value ? new Date(value + ':00+08:00').toISOString() : null;
}
export function followupPath(role: FollowupRole, path: string) {
  return '/api/v1/' + (role === 'manager' ? 'admin/v2/manager' : 'technician') + '/member-followups' + path;
}
export class FollowupRequestError extends Error {
  readonly uncertain: boolean;
  readonly code?: string;
  constructor(message: string, uncertain: boolean, code?: string) {
    super(message);
    this.uncertain = uncertain;
    this.code = code;
  }
}
export async function fetchFollowup<T>(role: FollowupRole, token: string, path: string,
  options: {signal?: AbortSignal; body?: object; key?: string} = {}): Promise<T> {
  const headers: Record<string, string> = {Authorization: 'Bearer ' + token};
  if (options.body) {
    headers['Content-Type'] = 'application/json';
    if (options.key) headers['Idempotency-Key'] = options.key;
  }
  const response = await fetch(followupPath(role, path), {method: options.body ? 'POST' : 'GET',
    headers, cache: 'no-store', signal: options.signal, body: options.body ? JSON.stringify(options.body) : undefined});
  if (!response.ok) {
    const data = await response.json().catch(() => null);
    const detail = data?.detail;
    const text = typeof detail === 'string' ? detail : detail?.message;
    throw new FollowupRequestError(text || (response.status === 422 ? '请核对填写内容和约定时间' : '回访暂时无法加载'), response.status >= 500, detail?.code);
  }
  return response.json() as Promise<T>;
}

export function activeCommitment(item: Followup) {
  return item.available && (item.status === 'pending' || item.status === 'awaiting_reply');
}

export function dueForManager(item: Followup, asOf: string) {
  return activeCommitment(item) && item.owned && !!item.due_at && Date.parse(item.due_at) <= Date.parse(asOf);
}
