import { LogOut, ShieldCheck, X } from "lucide-react"
import { useCallback, useEffect, useMemo, useRef, useState } from "react"

import { CNav, type CDetail, type CPage, type MemberSection } from "@/components/manager/c/CShell"
import {
  managerApi,
  isManagerSession,
  isStoreDataSession,
  legacyHref,
  legacyRecordingsHref,
  readAdminStaff,
  redirectToLogin,
  type ApiDaily,
  type ApiAiMemberSegments,
  type ApiFeedback,
  type ApiFollowups,
  type ApiInsights,
  type ApiInventory,
  type ApiMemberDirectory,
  type ApiPositionMap,
  type ApiPurchaseOrderSummary,
  type ApiShelf,
  type ApiSignals,
  type ApiSupplyOrder,
  type ApiTeam,
  type ApiToday,
  type ApiWorkbench,
} from "./api"
import { LiveBusiness } from "./pages/Business"
import { LiveDaily } from "./pages/Daily"
import { LiveInspection } from "./pages/Inspection"
import { LiveFloor } from "./pages/Live"
import { LiveMemberDetail } from "./pages/MemberDetail"
import { LiveMembers } from "./pages/Members"
import { LiveWorkbench } from "./pages/Workbench"
import { LiveAskSheet } from "./LiveAskSheet"
import { LegacyWorkspaceSheet } from "./LegacyWorkspaceSheet"
import { ErrorState, openLegacyWorkspace, shortStoreName, Skeleton } from "./ui"

type Boot = {
  today?: ApiToday
  workbench?: ApiWorkbench
  daily?: ApiDaily
  team?: ApiTeam
  insights?: ApiInsights
  directory?: ApiMemberDirectory
  followups?: ApiFollowups
  shelf?: ApiShelf
  inventory?: ApiInventory
  orders?: ApiPurchaseOrderSummary[]
  positions?: ApiPositionMap
  feedback?: ApiFeedback
  segments?: ApiAiMemberSegments
}

function buildSignals(boot: Boot): ApiSignals {
  const today = boot.today
  const daily = boot.daily
  const shelf = boot.shelf
  const rows = boot.inventory?.rows ?? []
  return {
    as_of: today?.as_of,
    store: today?.store_name,
    inspection: today ? {
      business_date: today.business_date,
      areas_total: daily?.completion.areas_total ?? today.areas.length,
      areas_done: daily?.completion.areas_done ?? 0,
      open_issues_total: today.issues.length,
      open_issues_sample: today.issues.slice(0, 12).map((issue) => ({ area: issue.label, status: issue.status, action: issue.action, evidence: issue.evidence })),
      ai_review_enabled: daily?.inspection_ai_enabled,
      has_meeting: daily?.completion.has_meeting,
    } : undefined,
    service_now: boot.workbench?.summary,
    members: boot.directory ? {
      total: boot.directory.total,
      balance_cents_total: boot.directory.items.reduce((sum, item) => sum + item.balance_cents, 0),
      settled_cents_total: boot.directory.items.reduce((sum, item) => sum + item.total_settled_cents, 0),
      do_not_contact: boot.directory.items.filter((item) => item.do_not_contact).length,
      stage_counts: Object.fromEntries(Array.from(new Set(boot.directory.items.map((item) => item.stage_label))).map((label) => [label, boot.directory!.items.filter((item) => item.stage_label === label).length])),
      top_members: [...boot.directory.items].sort((a, b) => b.total_settled_cents - a.total_settled_cents).slice(0, 10).map((item) => ({
        member_id: item.id, member: item.member, stage: item.stage_label, cards: item.cards.map((card) => card.label),
        balance_cents: item.balance_cents, settled_cents: item.total_settled_cents, visit_days: item.visit_days, latest: item.latest,
        do_not_contact: item.do_not_contact,
      })),
    } : undefined,
    goods: shelf ? {
      products: shelf.products.length, orders: shelf.orders.length, stale: shelf.stale,
      categories: Object.fromEntries(Array.from(new Set(shelf.products.map((product) => product.category || "未分类"))).map((category) => [category, shelf.products.filter((product) => (product.category || "未分类") === category).length])),
      inventory_rows: rows.length,
      low_or_threshold: rows.filter((row) => row.state === "low" || row.state === "at_threshold").length,
      in_transit_rows: rows.filter((row) => (row.in_transit_packs ?? 0) > 0).length,
      needs_rule: rows.filter((row) => row.state === "needs_rule").length,
    } : undefined,
    team: boot.team ? { summary: boot.team.summary, people: boot.team.technicians.map((person) => ({ name: person.name, role: person.role, progress: person.progress, overdue: person.overdue, complete: person.complete })) } : undefined,
    feedback: boot.feedback?.items?.map((item) => ({ type: item.feedback_type, rating: item.rating, tags: item.tags, note: item.note })) ?? [],
    member_segments: boot.segments ? {
      total_members: boot.segments.total_members,
      assigned_count: boot.segments.assigned_count,
      note: "会员分层由本店规则判定，不是按旧规则阶段（回头客/首次到店/仅持卡）划分",
      segments: boot.segments.segments.map((segment) => ({
        name: segment.name, count: segment.count, priority: segment.priority,
        should_follow_up: segment.follow_up.should_follow_up, timing: segment.follow_up.timing, evidence: segment.evidence,
      })),
    } : undefined,
  }
}

function loadSettled<T>(result: PromiseSettledResult<T>): T | undefined {
  return result.status === "fulfilled" ? result.value : undefined
}

export function LiveApp() {
  const staff = readAdminStaff()
  const managerMode = isManagerSession()
  const staffDataMode = !managerMode && isStoreDataSession()
  const staffName = staff?.name || (staffDataMode ? "店员" : "店长")
  const staffRoleLabel = staff?.role === "technician" ? "技师" : staff?.role === "staff" ? "店员" : "店长"
  const [page, setPage] = useState<CPage>(() => (isManagerSession() ? "workbench" : "members"))
  const [detail, setDetail] = useState<CDetail | null>(null)
  const [boot, setBoot] = useState<Boot>({})
  const [loading, setLoading] = useState(true)
  const [loadError, setLoadError] = useState("")
  const [reloadKey, setReloadKey] = useState(0)
  const [accountOpen, setAccountOpen] = useState(false)
  const [askOpen, setAskOpen] = useState(false)
  const [writeOpen, setWriteOpen] = useState(false)
  const [writePath, setWritePath] = useState(legacyHref())
  const scrollRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    try {
      // Consume the one-shot flag set by the legacy shell before its handoff.
      // Later departures must keep the existing WeCom session cleanup behaviour.
      window.sessionStorage.removeItem("hxy_manager_v9_handoff")
    } catch {
      // ignore storage access errors
    }
    if (!isManagerSession() && !isStoreDataSession()) {
      redirectToLogin()
      setLoading(false)
      setLoadError("请从门店工作台登录后进入")
      return
    }
    let alive = true
    setLoading(true)
    setLoadError("")
    if (!isManagerSession() && isStoreDataSession()) {
      // Store staff (technician/staff) get the customer-data view only: full
      // member directory, member records, TCM reports and service reference.
      // Management pages and write workspaces stay manager-only.
      managerApi.directory()
        .then((directory) => {
          if (!alive) return
          setBoot({ directory })
          setLoading(false)
        })
        .catch((error: unknown) => {
          if (!alive) return
          setLoadError(error instanceof Error ? error.message : "会员数据没有读到，请检查网络后重试")
          setLoading(false)
        })
      return () => {
        alive = false
      }
    }
    const safe = <T,>(p: Promise<T>) => p.then((value) => value).catch(() => null)
    Promise.all([
      safe(managerApi.today()),
      safe(managerApi.workbench()),
      safe(managerApi.daily()),
      safe(managerApi.team()),
      safe(managerApi.insights()),
      safe(managerApi.directory()),
      safe(managerApi.followups()),
      safe(managerApi.shelf()),
      safe(managerApi.inventory()),
      safe(managerApi.orders()),
      safe(managerApi.positions()),
      safe(managerApi.feedback()),
      safe(managerApi.aiSegments()),
    ]).then(([today, workbench, daily, team, insights, directory, followups, shelf, inventory, orders, positions, feedback, segments]) => {
      if (!alive) return
      setBoot({
        today: today ?? undefined,
        workbench: workbench ?? undefined,
        daily: daily ?? undefined,
        team: team ?? undefined,
        insights: insights ?? undefined,
        directory: directory ?? undefined,
        followups: followups ?? undefined,
        shelf: shelf ?? undefined,
        inventory: inventory ?? undefined,
        orders: orders?.orders,
        positions: positions ?? undefined,
        feedback: feedback ?? undefined,
        segments: segments ?? undefined,
      })
      if (!today) setLoadError("今日门店数据没有读到，请检查网络后重试；如登录已过期会回到登录页。")
      setLoading(false)
    })
    return () => {
      alive = false
    }
  }, [reloadKey])

  useEffect(() => {
    const handleOpen = (event: Event) => {
      if (!isManagerSession()) return
      event.preventDefault()
      const requested = (event as CustomEvent<{ path?: unknown }>).detail?.path
      setWritePath(requested === legacyRecordingsHref() ? requested : legacyHref())
      setWriteOpen(true)
    }
    window.addEventListener("hxy:open-legacy-workspace", handleOpen)
    return () => window.removeEventListener("hxy:open-legacy-workspace", handleOpen)
  }, [])

  useEffect(() => {
    scrollRef.current?.scrollTo({ top: 0 })
  }, [page, detail])

  const navigate = useCallback((key: CPage) => {
    setDetail(null)
    setPage(key)
  }, [])

  const openInspection = useCallback(
    (area?: string) => {
      const fallback = boot.daily?.areas.find((item) => !item.done)?.key ?? boot.today?.areas[0]?.key ?? ""
      setDetail({ type: "inspection", area: area || fallback })
    },
    [boot.daily, boot.today]
  )

  const openMember = useCallback((id: string, section?: MemberSection) => {
    setDetail({ type: "member", id, section })
  }, [])

  const onAvatar = useCallback(() => setAccountOpen(true), [])
  const onAI = useCallback(() => setAskOpen(true), [])
  const signals = useMemo(() => buildSignals(boot), [boot])
  const currentPage: CPage = managerMode ? page : "members"

  const memberId = detail?.type === "member" ? detail.id : null
  const memberInsight = useMemo(() => boot.insights?.items.find((item) => String(item.id) === String(memberId)), [boot.insights, memberId])

  if (loading) return <Skeleton />
  if (loadError && (staffDataMode ? !boot.directory : !boot.today)) {
    return (
      <div className="min-h-[100dvh] bg-[#FAF6EE] px-5 py-10">
        <ErrorState message={loadError} onRetry={() => setReloadKey((key) => key + 1)} />
        <p className="mt-4 text-center text-[11px] text-[#6B7A70]">登录问题请返回企微工作台重新进入。</p>
      </div>
    )
  }

  return (
    <div className="c-app relative flex h-[100dvh] min-h-0 flex-col overflow-hidden">
      <div ref={scrollRef} className="c-scroll no-scrollbar flex-1 overflow-y-auto">
        {detail?.type === "member" ? (
          <LiveMemberDetail
            key={`${detail.id}-${detail.section ?? "business"}`}
            memberId={detail.id}
            initialSection={detail.section}
            onBack={() => setDetail(null)}
            onAI={onAI}
          />
        ) : null}
        {detail?.type === "inspection" ? (
          <LiveInspection today={boot.today} daily={boot.daily} areaKey={detail.area ?? ""} onBack={() => setDetail(null)} />
        ) : null}
        {detail?.type === "meeting" ? null : null}

        {!detail && currentPage === "workbench" ? (
          <LiveWorkbench
            today={boot.today}
            workbench={boot.workbench}
            daily={boot.daily}
            staffName={staffName}
            onNavigate={navigate}
            onOpenInspection={openInspection}
            onOpenMember={(id) => openMember(id, "followup")}
            onAvatar={onAvatar}
            onAI={onAI}
          />
        ) : null}
        {!detail && currentPage === "daily" ? (
          <LiveDaily today={boot.today} daily={boot.daily} staffName={staffName} onAvatar={onAvatar} onOpenInspection={openInspection} onAI={onAI} />
        ) : null}
        {!detail && currentPage === "live" ? (
          <LiveFloor
            today={boot.today} workbench={boot.workbench} positions={boot.positions} feedback={boot.feedback} staffName={staffName} onAvatar={onAvatar} onAI={onAI}
            onFeedbackUpdated={(updated) => setBoot((current) => current.feedback ? {
              ...current,
              feedback: { ...current.feedback, items: current.feedback.items.map((item) => (item.id === updated.id && item.feedback_type === updated.feedback_type ? { ...item, ...updated } : item)) },
            } : current)}
          />
        ) : null}
        {!detail && currentPage === "members" ? (
          <LiveMembers directory={boot.directory} staffName={staffName} storeName={boot.today?.store_name || staff?.store_name} businessDate={boot.today?.business_date} onAvatar={onAvatar} onOpenMember={(id) => openMember(id, "business")} onAI={onAI} audience={staffDataMode ? "staff" : "manager"} showLegacy={managerMode} />
        ) : null}
        {!detail && currentPage === "business" ? (
          <LiveBusiness
            today={boot.today}
            workbench={boot.workbench}
            insights={boot.insights}
            shelf={boot.shelf}
            inventory={boot.inventory}
            orders={boot.orders}
            team={boot.team}
            daily={boot.daily}
            staffName={staffName}
            onAvatar={onAvatar}
            onAI={onAI}
            signals={signals}
            onOpenMember={(id) => openMember(id, "report")}
          />
        ) : null}
      </div>

      {detail || staffDataMode ? null : <CNav active={currentPage} onNavigate={navigate} />}

      {accountOpen ? (
        <div className="fixed inset-0 z-[150] flex items-end justify-center bg-[#0A1914]/40 backdrop-blur-[2px]" role="dialog" aria-modal="true" aria-label="我的">
          <button type="button" aria-label="关闭" className="absolute inset-0 cursor-default" onClick={() => setAccountOpen(false)} />
          <div className="relative w-full max-w-[480px] rounded-t-[26px] bg-[#FAF6EE] px-5 pb-8 pt-4 shadow-[0_-18px_50px_rgba(15,40,28,0.22)]">
            <div className="flex items-center justify-between">
              <p className="text-[16px] font-semibold">我的</p>
              <button type="button" aria-label="关闭" onClick={() => setAccountOpen(false)} className="grid size-9 place-items-center rounded-full bg-white text-[#26352C]">
                <X className="size-4" />
              </button>
            </div>
            <div className="mt-4 rounded-[22px] bg-white p-4">
              <p className="text-[15px] font-semibold">{staffName} · {staffRoleLabel}</p>
              <p className="mt-1 text-[11.5px] leading-relaxed text-[#6B7A70]">
                {shortStoreName(boot.today?.store_name || staff?.store_name)} · {staffDataMode ? "已获顾客同意，本店会员档案、检测报告与服务参考向本店店员开放；详情查看与分析使用留审计。" : "本店全量数据与报告已按店长授权开放；详情查看与分析使用留审计。"}
              </p>
            </div>
            <div className="mt-4 space-y-2.5">
              {managerMode ? (
                <button type="button" onClick={() => { setAccountOpen(false); openLegacyWorkspace() }} className="flex h-12 w-full items-center justify-between rounded-2xl bg-white px-4 text-left text-[13px] font-medium text-[#1F2B24]">
                  <span>全部写操作（巡检拍照 / 回访 / 采购 / 库存 / 券 / 学习）</span>
                  <span className="text-[11px] text-[#197A3B]">进入 →</span>
                </button>
              ) : null}
              <button
                type="button"
                onClick={() => {
                  try {
                    window.localStorage.removeItem("hxy_admin_token")
                    window.localStorage.removeItem("hxy_admin_staff")
                    window.localStorage.removeItem("hxy_staff_auth_method")
                    if (staff?.role === "technician") {
                      window.localStorage.removeItem("hxy_technician_token")
                      window.localStorage.removeItem("hxy_technician_staff")
                      window.localStorage.removeItem("hxy_technician_auth_method")
                    }
                  } catch {
                    // ignore
                  }
                  window.location.replace(staff?.role === "technician" ? "/technician/login" : staff?.role === "staff" ? "/admin/#/login" : "/technician/store/login")
                }}
                className="flex h-12 w-full items-center justify-center gap-1.5 rounded-2xl bg-white text-[13px] font-medium text-[#A9482F]"
              >
                <LogOut className="size-4" /> 退出登录
              </button>
            </div>
            <p className="mt-4 flex items-start gap-1.5 px-1 text-[10.5px] leading-relaxed text-[#6B7A70]">
              <ShieldCheck className="mt-0.5 size-3.5 shrink-0" />
              {staffDataMode ? "本店会员档案、体质检测报告与服务参考已获顾客同意向店员开放；仅限本店、为服务目的查看；详情查看与分析使用留审计，不可跨店或用于推送/新增诊断。" : "新版已开放本店全量数据、体质检测报告与会员分析；巡检拍照/复核、回访提交、采购/盘点等写操作请使用「旧版完整功能」。"}
            </p>
          </div>
        </div>
      ) : null}
      <LiveAskSheet open={askOpen} onClose={() => setAskOpen(false)} signals={signals} />
      {managerMode ? (
        <LegacyWorkspaceSheet
          open={writeOpen}
          path={writePath}
          onClose={() => {
            setWriteOpen(false)
            setReloadKey((key) => key + 1)
          }}
        />
      ) : null}
    </div>
  )
}
