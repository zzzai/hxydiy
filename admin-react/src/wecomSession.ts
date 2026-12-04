import { interpretStaffLogin, type StaffLoginResponse } from './workspaceLogin.ts';
import { ADMIN_TOKEN_KEY, TECHNICIAN_TOKEN_KEY, clearActiveStaffSession, readActiveAuthMethod, readActiveToken, writeStaffSession, browserPathname, isManagerMobilePath, readActiveStaff } from './staffSession.ts';

type StaffSessionResponse = { token: string; staff: object; auth_method?: 'wecom' };
type PendingEntry = { entry_nonce: string; attempt_id?: string; entry_path?: string; inspection_notice?: string; workbench_notice?: string };
export type PendingReview = { type: 'service_review' | 'visit_feedback'; id: number };
export function parseManagerReview(raw: string | null): PendingReview | null {
  const match = raw?.match(/^(service_review|visit_feedback):([1-9][0-9]{0,15})$/);
  if (!match || !Number.isSafeInteger(Number(match[2]))) return null;
  return { type: match[1] as PendingReview['type'], id: Number(match[2]) };
}
const DELIVERY_ID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
export function workbenchNoticeQuery(query: URLSearchParams): string | undefined {
  const notices = [...query].filter(([key]) => key === 'training' || key === 'followup' || key === 'trial' || key === 'digest');
  if (notices.length !== 1) return undefined;
  if (notices[0][0] === 'digest') return notices[0][1] === 'stock_alert' ? 'digest=' + notices[0][1] : undefined;
  if (!DELIVERY_ID.test(notices[0][1])) return undefined;
  return new URLSearchParams([[notices[0][0], notices[0][1].toLowerCase()]]).toString();
}
export function workbenchNoticePath(pending: Pick<PendingEntry, 'entry_path' | 'workbench_notice'>, role: 'technician' | 'manager'): string | undefined {
  const entry = role === 'manager' ? '/technician/store/wecom' : '/technician/wecom';
  if (pending.entry_path !== entry || !pending.workbench_notice) return undefined;
  const canonical = workbenchNoticeQuery(new URLSearchParams(pending.workbench_notice));
  if (!canonical) return undefined;
  const [kind, delivery] = canonical.split('=');
  if (kind === 'digest') {
    if (role !== 'manager') return undefined;
    return '/store?section=shelf';
  }
  if (kind === 'trial') return role === 'manager' ? '/store/learning-trial/' + delivery : undefined;
  const module = kind === 'training' ? 'training' : 'followups';
  return (role === 'manager' ? '/store/' : '/') + module + '?notice=' + delivery;
}
const PENDING_KEY = 'hxy_wecom_pending';
const MANAGER_INSPECTION_KEY = 'hxy_manager_pending_inspection';
export function parseInspectionId(value: string | null): number | null {
  return value && /^[1-9][0-9]{0,15}$/.test(value) && Number.isSafeInteger(Number(value)) ? Number(value) : null;
}
export function takeManagerPendingInspection(): number | null {
  try {
    const value = sessionStorage.getItem(MANAGER_INSPECTION_KEY);
    sessionStorage.removeItem(MANAGER_INSPECTION_KEY);
    return parseInspectionId(value);
  } catch { return null; }
}
const MANAGER_ORDER_KEY = 'hxy_manager_pending_order';
const MANAGER_REVIEW_KEY = 'hxy_manager_pending_review';
const listeners = new Set<() => void>();
let epoch = 0;
let observedToken: string | null | undefined;

function token(): string | null { return readActiveToken(localStorage); }
function changed(): void {
  observedToken = token();
  epoch += 1;
  for (const listener of [...listeners]) listener();
}
export function getSessionEpoch(): number {
  const current = token();
  if (observedToken === undefined) observedToken = current;
  else if (current !== observedToken) changed();
  return epoch;
}
export function subscribeSessionEpoch(listener: () => void): () => void {
  listeners.add(listener);
  return () => listeners.delete(listener);
}
export class StaleSessionError extends Error {
  constructor() { super('Session changed'); this.name = 'StaleSessionError'; }
}
export function isStaleSessionError(error: unknown): boolean {
  return error instanceof StaleSessionError;
}
export function isWecomSession(): boolean {
  return Boolean(token()) && readActiveAuthMethod(localStorage) === 'wecom';
}
function pendingEntry(): PendingEntry | null {
  try {
    const pending = JSON.parse(sessionStorage.getItem(PENDING_KEY) || 'null');
    return typeof pending?.entry_nonce === 'string' ? pending : null;
  } catch { return null; }
}
function rememberManagerOrder(): void {
  try {
    const order = new URLSearchParams(window.location.search).get('order');
    if (order && /^[A-Za-z0-9_-]{8,128}$/.test(order)) sessionStorage.setItem(MANAGER_ORDER_KEY, order);
  } catch { /* Ignore malformed deep links. */ }
}
function rememberManagerReview(): void {
  try {
    const raw = new URLSearchParams(window.location.search).get('review');
    const review = parseManagerReview(raw);
    sessionStorage.removeItem(MANAGER_REVIEW_KEY);
    if (review) sessionStorage.setItem(MANAGER_REVIEW_KEY, JSON.stringify(review));
  } catch { /* Ignore malformed deep links. */ }
}
export function takeManagerPendingReview(): PendingReview | null {
  try {
    const stored = sessionStorage.getItem(MANAGER_REVIEW_KEY);
    sessionStorage.removeItem(MANAGER_REVIEW_KEY);
    const parsed = JSON.parse(stored || 'null') as PendingReview | null;
    return parsed ? parseManagerReview(`${parsed.type}:${parsed.id}`) : null;
  } catch { return null; }
}
export function takeManagerPendingOrder(): string | null {
  try {
    const order = sessionStorage.getItem(MANAGER_ORDER_KEY);
    sessionStorage.removeItem(MANAGER_ORDER_KEY);
    return order && /^[A-Za-z0-9_-]{8,128}$/.test(order) ? order : null;
  } catch { return null; }
}
export function hasManagerPendingDeepLink(): boolean {
  try { return Boolean(sessionStorage.getItem(MANAGER_ORDER_KEY) || sessionStorage.getItem(MANAGER_REVIEW_KEY) || sessionStorage.getItem(MANAGER_INSPECTION_KEY)); }
  catch { return false; }
}
export function isWecomEntryPending(): boolean { return pendingEntry() !== null; }
export function wecomSessionPath(): string {
  return isManagerMobilePath(pendingEntry()?.entry_path || '') ? '/technician/store' : browserPathname();
}
export function clearDepartingWecomSession(preserveSession = false): boolean {
  const path = wecomSessionPath();
  const callbackPending = browserPathname() === '/technician/wecom/complete' && isWecomEntryPending();
  const staff = readActiveStaff(localStorage, path);
  const verified = readActiveToken(localStorage, path) && readActiveAuthMethod(localStorage, path) === 'wecom'
    && ['technician', 'manager'].includes(staff?.role || '');
  if (!callbackPending && !verified) return false;
  if (!preserveSession) clearStaffSession(path);
  return true;
}
export function wecomLoginPath(): '/store/login' | '/login' {
  return isManagerMobilePath(pendingEntry()?.entry_path || browserPathname()) ? '/store/login' : '/login';
}
export function clearStaffSession(pathname = browserPathname()): void {
  clearActiveStaffSession(localStorage, pathname);
  sessionStorage.removeItem(PENDING_KEY);
  changed();
}
export function commitStaffSession(response: StaffSessionResponse, expectedEpoch: number): boolean {
  if (getSessionEpoch() !== expectedEpoch) return false;
  if (!response.token || !response.staff || typeof response.staff !== 'object') throw new Error('登录响应无效');
  writeStaffSession(localStorage, { token: response.token, staff: response.staff, authMethod: response.auth_method });
  sessionStorage.removeItem(PENDING_KEY);
  changed();
  return true;
}
async function post(path: string, body: object): Promise<Record<string, any>> {
  const response = await fetch('/api/v1/auth/wecom/' + path, {
    method: 'POST', credentials: 'same-origin', cache: 'no-store',
    headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
  });
  const data = await response.json();
  if (!response.ok) {
    const detail = data?.detail;
    throw new Error(typeof detail === 'string' ? detail : detail?.message || '企业微信身份验证失败，请重新进入工作台');
  }
  return data;
}
export async function beginWecomEntry(): Promise<void> {
  const inspection = isManagerMobilePath(browserPathname())
    ? parseInspectionId(new URLSearchParams(window.location.search).get('inspection')) : null;
  sessionStorage.removeItem(MANAGER_INSPECTION_KEY);
  if (inspection) sessionStorage.setItem(MANAGER_INSPECTION_KEY, String(inspection));
  rememberManagerOrder();
  rememberManagerReview();
  const entry_path = browserPathname();
  const query = new URLSearchParams(window.location.search);
  const workbench_notice = workbenchNoticeQuery(query);
  const rawNotice = query.get('notice') || '';
  const inspection_notice = isManagerMobilePath(entry_path) && /^[1-9][0-9]{0,9}\.[0-9a-f]{32}$/.test(rawNotice)
    ? rawNotice : undefined;
  clearStaffSession();
  const expectedEpoch = getSessionEpoch();
  const entry_nonce = crypto.randomUUID();
  sessionStorage.setItem(PENDING_KEY, JSON.stringify({ entry_nonce, entry_path }));
  try {
    const data = await post('authorize', { entry_nonce });
    if (getSessionEpoch() !== expectedEpoch || pendingEntry()?.entry_nonce !== entry_nonce) return;
    const destination = new URL(data.authorization_url);
    if (destination.origin !== 'https://open.weixin.qq.com' || destination.pathname !== '/connect/oauth2/authorize'
        || typeof data.attempt_id !== 'string' || !data.attempt_id) throw new Error('企业微信登录地址无效');
    sessionStorage.setItem(PENDING_KEY, JSON.stringify({ entry_nonce, attempt_id: data.attempt_id, entry_path, inspection_notice, workbench_notice }));
    window.location.assign(destination.href);
  } catch (error) {
    if (getSessionEpoch() !== expectedEpoch || pendingEntry()?.entry_nonce !== entry_nonce) return;
    sessionStorage.removeItem(PENDING_KEY);
    throw error;
  }
}
export async function completeWecomEntry(onAccepted?: (role: 'technician' | 'manager', weeklySummary?: string, workbenchPath?: string) => void): Promise<boolean> {
  const pending = pendingEntry();
  if (!pending?.attempt_id) return false;
  const expectedEpoch = getSessionEpoch();
  let data: Record<string, any>;
  try { data = await post('exchange', { entry_nonce: pending.entry_nonce, attempt_id: pending.attempt_id, inspection_notice: pending.inspection_notice }); }
  catch (error) {
    if (getSessionEpoch() !== expectedEpoch || pendingEntry()?.entry_nonce !== pending.entry_nonce) return false;
    throw error;
  }
  if (getSessionEpoch() !== expectedEpoch || pendingEntry()?.entry_nonce !== pending.entry_nonce) return false;
  if (data.auth_method !== 'wecom' || !Number.isInteger(data.staff?.id)
      || !Number.isInteger(data.staff?.store_id) || data.staff.store_id <= 0
      || typeof data.token !== 'string' || !data.token) {
    throw new Error('企业微信身份响应无效');
  }
  if (data.staff.role === 'technician') {
    if (!Number.isInteger(data.staff.technician_id) || data.staff.technician_id <= 0) {
      throw new Error('企业微信身份响应无效');
    }
    const accepted = commitStaffSession(data as StaffSessionResponse, expectedEpoch);
    if (accepted) onAccepted?.('technician', undefined, workbenchNoticePath(pending, 'technician'));
    return accepted;
  }
  const workspace = Array.isArray(data.workspaces) && data.workspaces.length === 1 ? data.workspaces[0] : null;
  const managerTechnicianId = data.staff.technician_id;
  if (managerTechnicianId !== null && (!Number.isInteger(managerTechnicianId) || managerTechnicianId <= 0)) {
    throw new Error('企业微信身份响应无效');
  }
  if (data.staff.role !== 'store_manager' || data.staff.id <= 0
      || data.selector_token !== null || !Number.isInteger(workspace?.assignment_id) || workspace.assignment_id <= 0
      || workspace.role !== 'store_manager' || workspace.scope_type !== 'store' || workspace.scope_id !== data.staff.store_id) {
    throw new Error('企业微信身份响应无效');
  }
  const session = interpretStaffLogin(data as StaffLoginResponse);
  if (session.kind !== 'ready' || session.staff.role !== 'manager') throw new Error('企业微信身份响应无效');
  const accepted = commitStaffSession({ token: session.token, staff: session.staff, auth_method: 'wecom' }, expectedEpoch);
  if (accepted) onAccepted?.('manager', pending.inspection_notice && typeof data.inspection_weekly_summary === 'string' ? data.inspection_weekly_summary : undefined, workbenchNoticePath(pending, 'manager'));
  return accepted;
}
if (typeof window !== 'undefined') {
  window.addEventListener('storage', (event: StorageEvent) => {
    if (event.key === ADMIN_TOKEN_KEY || event.key === TECHNICIAN_TOKEN_KEY || event.key === null) getSessionEpoch();
  });
}
