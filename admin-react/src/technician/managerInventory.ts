export const inventoryPath = '/admin/v2/manager/supply/inventory';
export type Quantity = number | string;
export type StockRule = {
  request_id: string; area: string; basis: 'guest' | 'manual'; stock_unit: string; purchase_unit: string;
  pack_size: Quantity; per_guest: Quantity; safety: Quantity; target: Quantity; effective_on: string;
};
export type StockRow = {
  code: string; rule: StockRule | null; last_rule: StockRule | null; state: string; estimate: Quantity | null;
  return_reason?: string; counted_unit?: string | null; counted: Quantity | null; count_id: string | null; counted_on: string | null; estimated_used: Quantity | null;
  received: Quantity; returned?: Quantity; issued: Quantity; loss: Quantity; in_transit_packs: Quantity; ordered_packs: Quantity;
  receivable: { order: string; available_packs: Quantity; source_status: string }[];
  recommended_packs: Quantity | null; missing_days: number; through: string; order_units_verified?: boolean;
};
export type GuestDay = { day: string; guests: number; revision: number; source: string };
export type Inventory = {store_id: number; business_day: string; as_of: string; rows: StockRow[]; recent_guests: GuestDay[]};
export type StockProduct = {code: string; name: string; spec: string; unit: string; category: string; image: string | null};
export type EntryMode = 'rules' | 'count' | 'issue' | 'loss' | 'traffic';
export const entryNames: Record<EntryMode, string> = {
  rules: '库存规则', count: '闭店实盘', issue: '登记领用', loss: '登记报损', traffic: '全店客量日结',
};
export const stateNames: Record<string, string> = {
  needs_rule: '待设规则', rule_gap: '请按新规则复盘', needs_count: '待录期初', ok: '高于预警线', low: '需要补货', covered: '在订在途已覆盖',
  at_threshold: '已到预警线', unit_changed: '需核对单位', missing_days: '待补客量', recount: '需要复盘', check_supply: '需核对供货单', return_check: '退货需核对',
};
export function qty(value: Quantity | null | undefined) {
  return value == null || !Number.isFinite(Number(value)) ? '—' : new Intl.NumberFormat('zh-CN', {maximumFractionDigits: 4}).format(Number(value));
}
export type PendingStock = { path: 'rules' | 'events' | 'traffic'; body: Record<string, string | number | null> & {store_id: number; request_id: string} };
export function stockRequestId() {
  if (crypto.randomUUID) return crypto.randomUUID();
  const bytes = crypto.getRandomValues(new Uint8Array(16));
  bytes[6] = (bytes[6] & 15) | 64; bytes[8] = (bytes[8] & 63) | 128;
  const h = Array.from(bytes, n => n.toString(16).padStart(2, '0')).join('');
  return [h.slice(0,8),h.slice(8,12),h.slice(12,16),h.slice(16,20),h.slice(20)].join('-');
}
