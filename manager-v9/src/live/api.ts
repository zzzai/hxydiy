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
  technician_id?: number | null
}

export function readAdminToken(): string {
  try {
    return window.localStorage.getItem("hxy_admin_token") || window.localStorage.getItem("hxy_technician_token") || ""
  } catch {
    return ""
  }
}

export function readAdminStaff(): AdminStaff | null {
  try {
    const raw = window.localStorage.getItem("hxy_admin_staff") || window.localStorage.getItem("hxy_technician_staff")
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

export function legacyRecordingsHref(): string {
  return "/technician/store/recordings?legacy=1"
}

export function isManagerSession(): boolean {
  const staff = readAdminStaff()
  return !!readAdminToken() && !!staff && (staff.role === "manager" || staff.role === "store_manager")
}

export function isStoreDataSession(): boolean {
  const staff = readAdminStaff()
  return !!readAdminToken() && !!staff && ["manager", "store_manager", "admin", "staff", "technician"].includes(staff.role) && Number(staff.store_id) > 0
}

export function redirectToLogin() {
  if (import.meta.env.DEV) return
  const staff = readAdminStaff()
  if (staff?.role === "technician") {
    window.location.replace("/technician/login")
    return
  }
  if (staff?.role === "staff") {
    window.location.replace("/admin/#/login")
    return
  }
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

export async function apiPost<T>(path: string, body: unknown = {}): Promise<T> {
  const token = readAdminToken()
  const response = await fetch(`${API_BASE}${path}`, {
    method: "POST",
    headers: {
      Accept: "application/json",
      "Content-Type": "application/json",
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
    },
    credentials: "same-origin",
    body: JSON.stringify(body),
  })
  if (response.status === 401 || response.status === 403) {
    redirectToLogin()
  }
  if (!response.ok) {
    let message = `操作失败（${response.status}）`
    try {
      const detail = (await response.json())?.detail
      if (typeof detail === "string") message = detail
      else if (detail && typeof detail === "object" && typeof detail.message === "string") message = detail.message
    } catch {
      // ignore body read errors
    }
    throw new Error(message)
  }
  return (await response.json()) as T
}

export async function apiPatch<T>(path: string, body: unknown = {}): Promise<T> {
  const token = readAdminToken()
  const response = await fetch(`${API_BASE}${path}`, {
    method: "PATCH",
    headers: {
      Accept: "application/json",
      "Content-Type": "application/json",
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
    },
    credentials: "same-origin",
    body: JSON.stringify(body),
  })
  if (response.status === 401 || response.status === 403) {
    redirectToLogin()
  }
  if (!response.ok) {
    let message = `保存失败（${response.status}）`
    try {
      const detail = (await response.json())?.detail
      if (typeof detail === "string") message = detail
      else if (detail && typeof detail === "object" && typeof detail.message === "string") message = detail.message
    } catch {
      // ignore body read errors
    }
    throw new Error(message)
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
export type ApiPurchaseItem = { code: string; qty: number }
export type ApiPurchasePriceLine = ApiPurchaseItem & { name: string; unit: string; unit_price_milli: number; amount_milli: number }
export type ApiPurchaseQuote = { id: string; total_milli: number; lines: ApiPurchasePriceLine[]; warnings: string[] }
export type ApiPurchaseReceipt = {
  order_no?: string
  total_milli?: number
  message?: string
  source_status?: string
  source_updated_at?: string
  shipments?: ApiShipment[]
  [key: string]: unknown
}
export type ApiPurchaseOrderSummary = { request_id: string; order_no: string; source_status: string }
export type ApiShipmentLine = { line_id: string; order_item_id: string; code: string; name: string; unit: string; shipped_qty: number }
export type ApiShipment = {
  shipment_id: string
  shipment_no: string
  status: "SHIPPED" | "RECEIVED" | string
  shipped_at: string
  received_at: string | null
  all_lines_visible: boolean
  lines: ApiShipmentLine[]
}
export type ApiPurchase = {
  store_id: number
  request_id: string
  status: "draft" | "quoted" | "pending" | "ordered" | "rejected" | string
  items: ApiPurchaseItem[]
  quote: ApiPurchaseQuote | null
  receipt: ApiPurchaseReceipt | null
  message?: string | null
  can_retry?: boolean
  local_receiving?: Record<string, unknown>
}
export type ApiPurchasePrices = {
  store_id: number
  as_of?: string | null
  generated_at: string
  cached: boolean
  reference_qty: number
  quote: { total_milli: number; lines: ApiPurchasePriceLine[]; warnings: string[] } | null
  stale?: boolean
  quote_updated_at?: string | null
  message?: string | null
  unavailable?: boolean
  note?: string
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
  follow_up_note?: string
  follow_up_staff_id?: number | null
  followed_up_at?: string | null
  created_at?: string
  customer_phone?: string | null
}
export type ApiFeedback = { items: ApiFeedbackItem[]; total: number }

export type ApiDirectoryCard = {
  id: number
  card_type: string
  label: string
  balance_cents: number
  status: string
  expires_at?: string | null
}
export type ApiDirectoryItem = {
  id: number
  member: string
  phone: string
  phone_masked: string
  is_member: boolean
  member_type?: string | null
  member_expire_at?: string | null
  stage: string
  stage_label: string
  strategy: string
  strategy_label: string
  visit_days: number
  latest?: string | null
  cards: ApiDirectoryCard[]
  card_types: string[]
  balance_cents: number
  total_settled_cents: number
  bills: number
  do_not_contact: boolean
}
export type ApiMemberDirectory = {
  store_id: number
  as_of: string
  total: number
  items: ApiDirectoryItem[]
  coverage?: { start: string; through: string; complete?: boolean } | null
  can_view_phone?: boolean
  data_authorization?: string
}
export type ApiMemberCardRecord = {
  id: number
  card_type: string
  card_type_label: string
  status: string
  status_label: string
  started_at?: string | null
  expires_at?: string | null
  balance_cents: number
  observed_at?: string | null
  snapshot?: { observed_at?: string | null; principal_cents?: number | null; bonus_cents?: number | null; total_cents?: number | null } | null
}
export type ApiConsumptionLine = { name: string; quantity?: number | null; settled_cents?: number | null }
export type ApiConsumptionItem = {
  id: number
  occurred_at: string
  settled_at?: string | null
  settled_cents?: number | null
  store_price_cents?: number | null
  projects: ApiConsumptionLine[]
  payment: Record<string, number | null | undefined>
  refund_status?: string
  source?: string
}
export type ApiConsumption = {
  total_bills: number
  total_settled_cents: number
  visit_days: number
  first_visit?: string | null
  last_visit?: string | null
  items: ApiConsumptionItem[]
}
export type ApiPreference = {
  id: number
  profile_code: string
  profile_value_key: string
  profile_value: unknown
  body_area_code?: string
  body_side?: string
  first_confirmed_at?: string | null
  last_confirmed_at?: string | null
  confirmation_count?: number
  valid_until?: string | null
  sensitivity_level?: string
}
export type ApiProfileRecord = {
  id: number
  profile: unknown
  signals: unknown
  note?: string
  customer_confirmed?: boolean
  confirmed_at?: string | null
  created_at?: string | null
  source?: string
}
export type ApiBenefit = {
  id: number
  benefit_type: string
  status: string
  membership_cycle_id?: string
  membership_started_at?: string | null
  membership_expires_at?: string | null
  used_at?: string | null
  used_service_line_id?: string | null
  rights_confirmed?: boolean
  cycle_state?: string
}
export type ApiServiceRecord = {
  id: string
  status: string
  created_at?: string | null
  submitted_at?: string | null
  items: unknown[]
  store_total_cents?: number
  member_total_cents?: number
  source?: string
}
export type ApiMemberFeedback = {
  type: string
  id: number
  rating?: number | null
  note?: string
  tags?: string[]
  created_at?: string | null
  follow_up_status?: string
  follow_up_note?: string
  followed_up_at?: string | null
  source?: string
}
export type ApiMemberFollowup = {
  id: string
  status: string
  reason?: string
  channel?: string
  due_at?: string | null
  created_at?: string | null
  owner_role?: string
  owner_staff_id?: number | null
}
export type ApiMemberRecord = {
  store_id: number
  as_of: string
  member: {
    id: number
    member: string
    nickname?: string
    phone: string
    phone_masked: string
    is_member: boolean
    member_type?: string | null
    member_expire_at?: string | null
    balance_cents: number
    annual_membership_cycle_id?: string | null
    membership_store_id?: number | null
    created_at?: string | null
    last_login_at?: string | null
    do_not_contact: boolean
    do_not_contact_since?: string | null
  }
  cards: ApiMemberCardRecord[]
  benefits: ApiBenefit[]
  consumption: ApiConsumption
  preferences: ApiPreference[]
  profile_records: ApiProfileRecord[]
  service_records: ApiServiceRecord[]
  feedback: ApiMemberFeedback[]
  followups: ApiMemberFollowup[]
  recharges: Array<{ id: number; amount_cents: number; gift_cents: number; status: string; created_at?: string | null }>
  data_authorization?: string
}
export type ApiTcmList = {
  available: boolean
  member_id: number
  items: Array<{ report_id: string; reported_at?: string | null; title?: string }>
  reason?: string | null
  source?: string
}
export type ApiTcmDetail = {
  available?: boolean
  member_id: number
  report_id: string
  reported_at?: string | null
  title?: string
  physiques?: Array<{ name: string; score?: number | null }>
  risk_estimate?: ApiRiskItem[]
  physical_therapy_index?: ApiRiskItem[]
  meridian_bar_chart?: ApiRiskItem[]
  heart_rate?: number | null
  blood_oxygen?: number | null
  moisture?: number | null
  original_report_url?: string | null
  source?: string
  notice?: string
  data_authorization?: string
}
export type ApiRiskItem = {
  code?: string
  name: string
  value: string
  value_desp?: string
  value_ext?: string
}
export type ApiRevenueOverview = {
  store_id: number
  as_of: string
  source: string
  note: string
  all_time: { settled_cents: number; bills: number; members: number; avg_cents: number; first?: string | null; last?: string | null }
  last_30_days: { settled_cents: number; bills: number; members: number; avg_cents: number }
  period: { start: string; through: string; days: number }
  daily: Array<{ date: string; settled_cents: number; bills: number; members: number; avg_cents: number }>
  projects: Array<{ name: string; settled_cents: number; quantity: number; bills: number }>
  recent: Array<{ date?: string | null; member_id?: number | null; member: string; settled_cents?: number | null; projects: string[] }>
  recent_total: number
}
export type ApiWellnessOverview = {
  available: boolean
  store_id: number
  as_of: string
  source: string
  note: string
  members_total: number
  with_phone: number
  members_with_reports: number
  reports_total: number
  physiques: Array<{ name: string; members: number; avg_score?: number | null; highest?: number | null }>
  risks?: Array<{ name: string; members: number; normal: number; light: number; medium: number; heavy: number; other: number; abnormal: number }>
  risk_members?: number
  risk_note?: string
  vitals: { heart_rate_avg?: number | null; blood_oxygen_avg?: number | null; moisture_avg?: number | null }
  members_with: Array<{
    member_id: number
    member: string
    reports_count: number
    latest_report_id?: string
    reported_at?: string | null
    top_physiques: Array<{ name: string; score?: number | null }>
    heart_rate?: number | null
    blood_oxygen?: number | null
    moisture?: number | null
  }>
  unavailable_members: Array<{ member_id: number; member: string; reason?: string }>
  data_authorization?: string
}
export type ApiAiFollowUp = {
  should_follow_up: "建议跟进" | "先观察" | "暂不联系" | string
  timing: string
  channel: string
  approach: string
  avoid: string
}
export type ApiAiMemberAnalysis = {
  member_id: number
  segment?: string
  summary: string
  priority: "high" | "medium" | "low"
  priority_label: string
  reasons: string[]
  next_action: string
  suggested_services: string[]
  followup_script: string
  follow_up?: ApiAiFollowUp
  cautions: string[]
  data_gaps: string[]
  include_health?: boolean
  generated_at: string
  provider: string
  cached: boolean
  disclaimer: string
}
export type ApiAiSegment = {
  key: string
  name: string
  description: string
  member_ids: number[]
  count: number
  priority: "high" | "medium" | "low"
  follow_up: ApiAiFollowUp
  evidence: string
}
export type ApiAiMemberSegments = {
  store_id: number
  headline: string
  summary: string
  segments: ApiAiSegment[]
  total_members: number
  assigned_count: number
  coverage_complete: boolean
  missing_member_ids: number[]
  next_focus: string
  cautions: string[]
  data_gaps: string[]
  generated_at: string
  provider: string
  cached: boolean
  disclaimer: string
}
export type ApiAiStoreAdvice = {
  headline: string
  summary: string
  findings: string[]
  actions: string[]
  cautions: string[]
  data_gaps: string[]
  generated_at: string
  provider: string
  cached: boolean
  disclaimer: string
}
export type ApiAiAsk = {
  question: string
  answer: string
  sources: string[]
  cautions: string[]
  data_gaps: string[]
  generated_at: string
  provider: string
  cached: boolean
  disclaimer: string
}
export type ApiSignals = Record<string, unknown>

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
  orders: () => apiGet<{ orders: ApiPurchaseOrderSummary[]; more?: boolean }>("/admin/v2/manager/supply/purchases/orders"),
  purchaseCurrent: () => apiGet<{ purchase: ApiPurchase | null }>("/admin/v2/manager/supply/purchases/current"),
  purchaseReceipt: (requestId: string) => apiGet<ApiPurchase>(`/admin/v2/manager/supply/purchases/${encodeURIComponent(requestId)}`),
  purchasePreview: (payload: { store_id: number; request_id: string; items: Array<{ code: string; qty: number }> }) =>
    apiPost<ApiPurchase>("/admin/v2/manager/supply/purchases/preview", payload),
  purchaseConfirm: (requestId: string, payload: { store_id: number; confirmed: true; quote_id: string }) =>
    apiPost<ApiPurchase>(`/admin/v2/manager/supply/purchases/${encodeURIComponent(requestId)}/confirm`, payload),
  purchasePrices: () => apiGet<ApiPurchasePrices>("/admin/v2/manager/supply/purchases/price-list"),
  positions: () => apiGet<ApiPositionMap>("/admin/live-service-position-map"),
  feedback: () => apiGet<ApiFeedback>("/admin/v2/feedback", { limit: 10 }),
  profile: (memberId: string | number) => apiGet<ApiMemberProfile>(`/admin/v2/manager/member-profile/${encodeURIComponent(String(memberId))}`),
  directory: () => apiGet<ApiMemberDirectory>("/admin/v2/manager/member-directory"),
  memberRecords: (memberId: string | number) => apiGet<ApiMemberRecord>(`/admin/v2/manager/member-records/${encodeURIComponent(String(memberId))}`),
  tcmList: (memberId: string | number) => apiGet<ApiTcmList>(`/admin/v2/manager/member-records/${encodeURIComponent(String(memberId))}/tcm-reports`),
  tcmDetail: (memberId: string | number, reportId: string) => apiGet<ApiTcmDetail>(`/admin/v2/manager/member-records/${encodeURIComponent(String(memberId))}/tcm-reports/${encodeURIComponent(reportId)}`),
  revenue: (days = 30) => apiGet<ApiRevenueOverview>("/admin/v2/manager/revenue-overview", { days }),
  wellness: () => apiGet<ApiWellnessOverview>("/admin/v2/manager/wellness-overview"),
  aiMember: (memberId: string | number, includeHealth = true, refresh = false) => apiPost<ApiAiMemberAnalysis>("/admin/v2/manager/ai/member-analysis", { member_id: Number(memberId), include_health: includeHealth, refresh }),
  aiStoreAdvice: (signals?: ApiSignals, refresh = false) => apiPost<ApiAiStoreAdvice>("/admin/v2/manager/ai/store-advice", { signals, refresh }),
  aiAsk: (question: string, signals?: ApiSignals) => apiPost<ApiAiAsk>("/admin/v2/manager/ai/ask", { question, signals }),
  aiSegments: (refresh = false) => apiPost<ApiAiMemberSegments>("/admin/v2/manager/ai/member-segments", { refresh }),
  updateFeedback: (type: string, id: number, payload: { follow_up_status: string; follow_up_note: string }) =>
    apiPatch<ApiFeedbackItem>(`/admin/v2/feedback/${encodeURIComponent(type)}/${id}`, payload),
}

export const READ_ONLY_NOTICE = "本页数据来自当前门店实时接口；写操作请使用旧版入口。"
