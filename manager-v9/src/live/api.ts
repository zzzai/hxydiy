/**
 * Live manager data access for the v9 manager UI.
 *
 * Auth/session are owned by the existing admin-react manager entry: the manager
 * token and staff live in the existing admin session slots. This app only reads
 * them and calls the same-origin /api/v1 endpoints; it never creates a second
 * login/session.
 */
const API_BASE = "/api/v1"

export type AdminStaff = {
  id: number
  name: string
  role: string
  store_id: number
  store_name?: string
}

export function readAdminToken(): string {
  try {
    return window.localStorage.getItem("hxy_admin_token") || ""
  } catch {
    return ""
  }
}

export function readAdminStaff(): AdminStaff | null {
  try {
    const raw = window.localStorage.getItem("hxy_admin_staff")
    if (!raw) return null
    const parsed = JSON.parse(raw) as AdminStaff
    return parsed && typeof parsed === "object" ? parsed : null
  } catch {
    return null
  }
}

export function legacyHref(): string {
  return "/technician/store?legacy=1"
}

export function isManagerSession(): boolean {
  const staff = readAdminStaff()
  return !!readAdminToken() && !!staff && (staff.role === "manager" || staff.role === "store_manager")
}

export function redirectToLogin() {
  if (import.meta.env.DEV) return
  window.location.replace("/technician/store/login")
}

type Query = Record<string, string | number | boolean | undefined | null>

export async function apiGet<T>(path: string, query?: Query): Promise<T> {
  const token = readAdminToken()
  const params = new URLSearchParams()
  if (query) {
    for (const [key, value] of Object.entries(query)) {
      if (value === undefined || value === null || value === "") continue
      params.set(key, String(value))
    }
  }
  const suffix = params.size ? `?${params.toString()}` : ""
  const response = await fetch(`${API_BASE}${path}${suffix}`, {
    method: "GET",
    headers: {
      Accept: "application/json",
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
    },
    credentials: "same-origin",
  })
  if (response.status === 401 || response.status === 403) {
    redirectToLogin()
    throw new Error("登录状态已失效，请返回工作台重新进入")
  }
  if (!response.ok) {
    let detail = ""
    try {
      detail = (await response.text()).slice(0, 160)
    } catch {
      // ignore body read errors
    }
    throw new Error(`读取失败（${response.status}）${detail ? `：${detail}` : ""}`)
  }
  return (await response.json()) as T
}

// ---------- response types (only fields the UI consumes) ----------
export type ApiArea = { key: string; label: string }
export type ApiChecklistItem = { key: string; label: string; group?: string; photographed: boolean }
export type ApiIssue = {
  id: number
  area: string
  label: string
  status: string
  image_url?: string | null
  location?: string
  evidence?: string
  action?: string
  business_date?: string
  original?: { verdict?: string; location?: string; evidence?: string; action?: string } | null
  original_media?: { url?: string; [key: string]: unknown } | null
}
export type ApiToday = {
  staff_id: number | string
  store_id: number | string
  store_name: string
  business_date: string
  as_of: string
  areas: ApiArea[]
  checklist: ApiChecklistItem[]
  issues: ApiIssue[]
  followups_available: boolean
  followups: Array<{ id: number | string; member?: string; title?: string; [key: string]: unknown }>
}
export type ApiWorkbench = {
  store_id: number
  generated_at: string
  summary: {
    today_orders: number
    waiting_service: number
    unassigned_service: number
    in_service: number
    completed_today: number
    service_anomalies: number
    pending_checkout: number
    open_exceptions: number
    overdue_exceptions: number
    attention: number
  }
  attention: Array<{ [key: string]: unknown }>
}
export type ApiDailyArea = { key: string; label: string; done: boolean; photos: Array<{ id?: number; url?: string; [key: string]: unknown }>; photo?: unknown }
export type ApiDailyIssue = ApiIssue & { expected_review_id?: number; followup_count?: number }
export type ApiDaily = {
  business_date: string
  checkin_id: number | string
  status: string
  submitted_at?: string | null
  open_issues: ApiDailyIssue[]
  closed_issues: ApiDailyIssue[]
  areas: ApiDailyArea[]
  max_photos_per_area: number
  inspection_ai_enabled: boolean
  meetings: Array<{ id: number | string; title?: string; status?: string; [key: string]: unknown }>
  completion: { areas_done: number; areas_total: number; has_meeting: boolean; submitted: boolean }
}
export type ApiTeam = {
  summary: { staff_count: number; on_track: number; overdue: number }
  technicians: Array<{
    staff_id: number
    name: string
    role: string
    technician_id?: number
    progress: number
    learning?: unknown
    complete?: boolean
    overdue?: boolean
    due_at?: string | null
    assessment?: unknown
  }>
}
export type ApiInsightItem = {
  id: number
  cards: string[]
  stage: string
  strategy: string
  visit_days: number
  latest: string
  member: string
}
export type ApiInsights = {
  store_id: number
  as_of: string
  coverage: { start: string; through: string; complete: boolean }
  total: number
  outcomes: Record<string, unknown>
  items: ApiInsightItem[]
}
export type ApiProfileItem = {
  occurred_at: string
  settled_cents: number
  projects: Array<{ name: string; quantity: number }>
}
export type ApiMemberProfile = {
  store_id: number
  member_id: number
  has_conflicts: boolean
  through: string
  since: string
  visit_days: number
  total: number
  items: ApiProfileItem[]
}
export type ApiFollowup = {
  id: number | string
  member_id?: number | string
  member_name?: string
  title?: string
  status?: string
  due_at?: string
  [key: string]: unknown
}
export type ApiFollowups = { items: ApiFollowup[]; next_offset?: number | string | null }
export type ApiProduct = { code: string; name: string; unit: string; spec?: string; category?: string; image?: string }
export type ApiSupplyOrder = {
  number: string
  status: string
  updated_at: string
  lines: Array<{ code: string; name?: string; unit: string; ordered: number; shipped: number }>
}
export type ApiShelf = {
  store_id: number
  store_code?: string
  available: boolean
  as_of: string
  stale: boolean
  products: ApiProduct[]
  orders: ApiSupplyOrder[]
  warehouse_returns?: unknown
}
export type ApiInventoryRow = {
  code: string
  rule?: unknown
  state: string
  estimate?: unknown
  recommended_packs?: number | null
  in_transit_packs?: number
  ordered_packs?: number
  counted?: number | null
  counted_unit?: string | null
  counted_on?: string | null
  received?: number
  issued?: number
  loss?: number
  returned?: number
  through?: string
}
export type ApiInventory = {
  store_id: number
  business_day: string
  as_of: string
  rows: ApiInventoryRow[]
  recent_guests?: unknown[]
}
export type ApiPurchaseCurrent = { purchase?: unknown | null }
export type ApiPosition = {
  id: number
  code: string
  name: string
  type: string
  state: string
  operational_status?: string
  maintenance_note?: string
  occupancy?: { status?: string; [key: string]: unknown } | null
  selection?: { items?: Array<{ name?: string; quantity?: number }>; store_total_cents?: number; [key: string]: unknown } | null
}
export type ApiPositionMap = { store_id: number; positions: ApiPosition[]; updated_at: string }
export type ApiFeedbackItem = {
  id: number
  feedback_type: string
  rating?: number | null
  tags?: string[]
  note?: string
  source?: string
  follow_up_status?: string
  created_at?: string
  customer_phone?: string | null
}
export type ApiFeedback = { items: ApiFeedbackItem[]; total: number }

export const managerApi = {
  today: () => apiGet<ApiToday>("/admin/v2/manager/today"),
  workbench: () => apiGet<ApiWorkbench>("/admin/v2/manager/workbench"),
  daily: () => apiGet<ApiDaily>("/admin/v2/manager/daily"),
  team: () => apiGet<ApiTeam>("/admin/v2/manager/daily/team"),
  insights: async (): Promise<ApiInsights> => {
    // API caps limit at 30; the store can have more than 30 insight rows.
    const first = await apiGet<ApiInsights>("/admin/v2/manager/member-insights", { offset: 0, limit: 30 })
    if (!first.total || first.items.length >= first.total) return first
    const rest = await apiGet<ApiInsights>("/admin/v2/manager/member-insights", { offset: first.items.length, limit: 30 })
    return { ...first, items: [...first.items, ...rest.items] }
  },
  followups: () => apiGet<ApiFollowups>("/admin/v2/manager/member-followups"),
  shelf: () => apiGet<ApiShelf>("/admin/v2/manager/supply/shelf"),
  inventory: () => apiGet<ApiInventory>("/admin/v2/manager/supply/inventory"),
  orders: () => apiGet<{ orders: ApiSupplyOrder[]; more?: boolean }>("/admin/v2/manager/supply/purchases/orders"),
  positions: () => apiGet<ApiPositionMap>("/admin/live-service-position-map"),
  feedback: () => apiGet<ApiFeedback>("/admin/v2/feedback", { limit: 10 }),
  profile: (memberId: string | number) => apiGet<ApiMemberProfile>(`/admin/v2/manager/member-profile/${encodeURIComponent(String(memberId))}`),
}

export const READ_ONLY_NOTICE = "本页数据来自当前门店实时接口；写操作请使用旧版入口。"
