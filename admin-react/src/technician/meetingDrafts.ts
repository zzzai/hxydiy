import { wavBlob } from './wavRecorder.ts';

export type Draft = {
  scope: string; id: string; storeId: number; date: string; state: 'recording' | 'paused' | 'queued' | 'blocked'; expiresAt?: number;
  chunks: number; samples: number; interrupted: boolean; writer: string; lastWrite: number;
};
const MAX_AGE = 20000;
const RETENTION = 90 * 86400000;
export function captureExpiry(serverLimit?: string) {
  const limit = Date.parse(serverLimit || '');
  return Math.min(Date.now() + RETENTION, Number.isFinite(limit) ? limit : Infinity);
}
export function expired(row: Draft) {
  const limit = row.expiresAt ?? Date.parse(row.date + 'T00:00:00+08:00') + RETENTION;
  return !Number.isFinite(limit) || Date.now() >= limit;
}
function erase(tx: IDBTransaction, row: Draft) {
  tx.objectStore('pcm').delete(IDBKeyRange.bound([row.scope, row.id, 0], [row.scope, row.id, Number.MAX_SAFE_INTEGER]));
  tx.objectStore('drafts').delete(row.scope);
}
let lastSweep = 0;
export const CHUNKS_PER_PART = 12;
let connection: Promise<IDBDatabase> | undefined;
const listeners = new Set<() => void>();
let channel: BroadcastChannel | null = null;
function bus() {
  try {
    if (!channel && typeof BroadcastChannel === 'function') {
      channel = new BroadcastChannel('manager-meeting-changed');
      channel.onmessage = () => listeners.forEach(listener => listener());
    }
  } catch { /* Older WebViews rely on focus and storage events. */ }
  return channel;
}
function changed() {
  listeners.forEach(listener => listener());
  if (bus()) channel!.postMessage(1);
  else { try { localStorage.setItem('manager-meeting-changed', String(Date.now())); } catch { /* Storage may be disabled. */ } }
}
export function subscribeMeetingDrafts(listener: () => void) {
  bus(); listeners.add(listener);
  const onStorage = (event: StorageEvent) => { if (event.key === 'manager-meeting-changed') listener(); };
  window.addEventListener('storage', onStorage);
  return () => { listeners.delete(listener); window.removeEventListener('storage', onStorage); };
}
function open() {
  if (!connection) connection = new Promise<IDBDatabase>((resolve, reject) => {
    const req = indexedDB.open('manager-meeting-drafts-v1', 1);
    req.onupgradeneeded = () => {
      req.result.createObjectStore('drafts', { keyPath: 'scope' });
      req.result.createObjectStore('pcm');
      req.result.createObjectStore('leases');
    };
    req.onerror = () => reject(req.error);
    req.onsuccess = () => {
      req.result.onversionchange = () => { req.result.close(); connection = undefined; };
      resolve(req.result);
    };
  }).catch(error => { connection = undefined; throw error; });
  return connection;
}
function value<T>(req: IDBRequest<T>) {
  return new Promise<T>((resolve, reject) => {
    req.onsuccess = () => resolve(req.result);
    req.onerror = () => reject(req.error);
  });
}
async function transaction<T>(stores: string[], mode: IDBTransactionMode, work: (tx: IDBTransaction) => Promise<T>) {
  const tx = (await open()).transaction(stores, mode);
  const done = new Promise<void>((resolve, reject) => {
    tx.oncomplete = () => resolve();
    tx.onabort = () => reject(tx.error || new Error('本机存储操作中断'));
  });
  try {
    const [result] = await Promise.all([work(tx), done]);
    return result;
  } catch (error) { try { tx.abort(); } catch { /* Already closed. */ } throw error; }
}
export async function readDraft(scope: string): Promise<Draft | undefined> {
  return transaction(['drafts','pcm'], 'readwrite', async tx => {
    const store = tx.objectStore('drafts');
    if (Date.now() - lastSweep >= 60000) {
      const rows: Draft[] = await value(store.getAll());
      rows.filter(expired).forEach(row => erase(tx, row));
      lastSweep = Date.now();
    }
    const row: Draft | undefined = await value(store.get(scope));
    if (row && expired(row)) { erase(tx, row); return undefined; }
    return row;
  });
}
export async function readMeetingDraftStatus(staffId: number, storeId: number, businessDate: string) {
  const draft = await readDraft(staffId + '/' + storeId);
  if (!draft || draft.date !== businessDate) return null;
  if (draft.samples && isLive(draft)) return 'recording' as const;
  return draft.samples ? 'pending' as const : null;
}
export function isLive(draft: Draft) {
  return draft.state === 'recording' && Date.now() - draft.lastWrite < MAX_AGE;
}
export async function lease(name: string, writer: string, release = false) {
  return transaction(['leases'], 'readwrite', async tx => {
    const store = tx.objectStore('leases');
    const old = await value(store.get(name));
    if (old && old.writer !== writer && old.until > Date.now()) return false;
    if (release) store.delete(name);
    else store.put({ writer, until: Date.now() + MAX_AGE }, name);
    return true;
  });
}
export async function createDraft(draft: Draft) {
  await transaction(['drafts'], 'readwrite', tx => value(tx.objectStore('drafts').add(draft)));
  changed();
}
export async function changeDraft(draft: Draft, action: 'recording' | 'paused' | 'queued' | 'blocked' | 'remove' | Blob, writer: string, interrupted = false) {
  const result = await transaction(['drafts','pcm','leases'], 'readwrite', async tx => {
    const store = tx.objectStore('drafts');
    const row: Draft | undefined = await value(store.get(draft.scope));
    if (!row || row.id !== draft.id) throw new Error('草稿已更新，请重新查看');
    if (isLive(row) && row.writer !== writer) throw new Error('另一页面正在录音');
    if (action === 'paused' && row.writer !== writer) throw new Error('录音窗口已切换');
    if ((action === 'remove' || action === 'queued') && (row.state !== draft.state || row.chunks !== draft.chunks)) {
      throw new Error('草稿已有新的片段，请重新核对');
    }
    if (action === 'recording' || action instanceof Blob) {
      const lock = await value(tx.objectStore('leases').get('microphone'));
      if (lock?.writer !== writer || lock.until <= Date.now()) throw new Error('录音窗口已失去麦克风使用权');
      if (row.state === 'queued' || row.state === 'blocked') throw new Error('这份录音已结束');
      tx.objectStore('leases').put({ writer, until: Date.now() + MAX_AGE }, 'microphone');
    }
    if (action === 'remove') {
      erase(tx, row); return row;
    }
    if (action instanceof Blob) {
      if (row.state !== 'recording' || row.writer !== writer) throw new Error('草稿已结束录制');
      tx.objectStore('pcm').add(action, [row.scope, row.id, row.chunks]);
      row.samples += action.size / 2; row.chunks++;
    } else {
      if ((row.state === 'queued' || row.state === 'blocked') && !['queued','blocked'].includes(action)) throw new Error('这份录音已结束');
      row.state = action;
    }
    row.writer = writer; row.lastWrite = Date.now();
    row.interrupted ||= interrupted;
    store.put(row); return row;
  });
  changed(); return result;
}
export function partCount(draft: Draft) { return Math.ceil(draft.chunks / CHUNKS_PER_PART); }
export async function readPart(draft: Draft, index: number) {
  if (expired(draft)) throw new Error('该原音已到保留期限');
  const start = index * CHUNKS_PER_PART;
  const end = Math.min(start + CHUNKS_PER_PART, draft.chunks);
  if (index < 0 || end <= start) throw new Error('片段不存在');
  const result: Blob[] = await transaction(['pcm'], 'readonly', tx => value(tx.objectStore('pcm').getAll(
    IDBKeyRange.bound([draft.scope, draft.id, start], [draft.scope, draft.id, end - 1]))));
  if (result.length !== end - start) throw new Error('本机录音片段不完整，请核对草稿');
  return wavBlob(result, result.reduce((sum, blob) => sum + blob.size / 2, 0));
}
