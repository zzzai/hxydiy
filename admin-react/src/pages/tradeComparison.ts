import type { Trade } from './StoreTrade';

type Period = Trade['full'];
export const metrics = {
  gross: { label: '正常单金额', money: true, read: (p: Period) => p.gross_cents },
  other: { label: '其他账单金额', money: true, read: (p: Period) => p.gross_cents - p.card_cents },
  bills: { label: '正常单数', money: false, read: (p: Period) => p.bills },
  group: { label: '团购标记单', money: false, read: (p: Period) => p.meituan + p.douyin - p.dual },
};
export type Metric = keyof typeof metrics;
const day = (v: string) => {
  const stamp = Date.parse(v);
  return /^\d{4}-\d{2}-\d{2}$/.test(v) && Number.isFinite(stamp) && new Date(stamp).toISOString().slice(0,10) === v
    ? stamp / 86400000 : NaN;
};

function valid(p: Period | null): p is Period {
  if (!p || day(p.through) - day(p.start) !== 6) return false;
  const values = [p.bills, p.gross_cents, p.card_cents, p.card_bills, p.meituan, p.douyin, p.dual];
  return values.every(n => Number.isSafeInteger(n) && n >= 0)
    && p.card_cents <= p.gross_cents && p.card_bills <= p.bills
    && p.dual <= Math.min(p.meituan, p.douyin) && metrics.group.read(p) <= p.bills;
}

type Pair = { recent: Period; previous: Period; lag: number };
type Result = { pair: Pair; reason?: never } | { reason: string; pair?: never };
export function comparePeriods(trade: Trade | null | undefined, asOf: string): Result {
  if (!trade) return { reason: '未取得全店流水' };
  const { recent, previous, full } = trade;
  if (!recent || !previous) return { reason: '不足两个完整星期' };
  const lag = day(asOf.slice(0, 10)) - day(full.through) - 1;
  if (!valid(previous) || !valid(recent) || !Number.isFinite(lag) || lag < 0
    || day(recent.start) - day(previous.through) !== 1 || recent.through !== full.through
    || !(day(full.start) <= day(previous.start))) return { reason: '日期或分项待核对' };
  return { pair: { recent, previous, lag } };
}

export type TradeInput = { store_id: number; name: string; trade?: Trade | null };
export function tradeComparison(stores: TradeInput[], asOf: string, metric: Metric) {
  const read = metrics[metric].read;
  const rows = stores.map(store => {
    const result = comparePeriods(store.trade, asOf);
    const pair = result.pair;
    const values = pair ? { current: read(pair.recent), prior: read(pair.previous) } : undefined;
    return { store, ...result, values };
  });
  const common = rows[0]?.pair;
  const aligned = common && new Set(stores.map(store => store.store_id)).size === stores.length
    && rows.every(row => row.pair?.recent.through === common.recent.through);
  const sum = (key: 'current' | 'prior') => rows.reduce((total, row) => total + row.values![key], 0);
  const totals = aligned ? { current: sum('current'), prior: sum('prior'), period: common } : undefined;
  const max = Math.max(1, ...rows.flatMap(({values}) => values ? [values.current, values.prior] : []));
  return { rows, totals, max };
}

export function formatTrade(n: number, metric: Metric, signed = false) {
  const amount = metrics[metric].money;
  const digits = amount ? 2 : 0;
  const sign = n < 0 ? '−' : signed && n > 0 ? '+' : '';
  return sign + (amount ? '¥' : '') + (Math.abs(n) / (amount ? 100 : 1)).toLocaleString('zh-CN',
    { minimumFractionDigits: digits, maximumFractionDigits: digits }) + (amount ? '' : ' 张');
}
