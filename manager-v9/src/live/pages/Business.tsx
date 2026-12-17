import { Activity, ArrowRight, BarChart3, Lightbulb, Boxes, ChevronRight, Clock3, FileHeart, GraduationCap, HeartPulse, LoaderCircle, Package, Plus, Receipt, RefreshCw, Search, ShieldAlert, ShoppingBag, Sparkles, Truck, Users } from "lucide-react"
import { useEffect, useMemo, useState } from "react"

import { CPageHeader, CSection, CTabs, Pill } from "@/components/manager/c/CShell"
import { managerApi, type ApiAiStoreAdvice, type ApiDaily, type ApiInsights, type ApiInventory, type ApiInventoryRow, type ApiPurchaseOrderSummary, type ApiPurchasePrices, type ApiRevenueOverview, type ApiShelf, type ApiSignals, type ApiSupplyOrder, type ApiTeam, type ApiToday, type ApiWellnessOverview, type ApiWorkbench } from "../api"
import { milliMoney, PurchaseCartBar, PurchaseCartSheet, usePurchaseCart } from "../PurchaseCart"
import { cnDate, dayOf, EmptyState, ErrorState, LegacyLink, money, muted, panel, shortStoreName, smallMuted, timeOf } from "../ui"

type BusinessTab = "revenue" | "wellness" | "goods" | "staff"
type GoodsTab = "shelf" | "orders" | "stock"

export const orderStatus: Record<string, string> = {
  PENDING: "待供货方确认",
  CONFIRMED: "供货方已确认",
  PARTIALLY_SHIPPED: "部分发货",
  SHIPPED: "已发货",
  RECEIVED: "已收货",
  COMPLETED: "已完成",
  CANCELLED: "已取消",
}

const stockState: Record<string, string> = {
  needs_rule: "待设规则",
  rule_gap: "请按新规则复盘",
  needs_count: "待录期初",
  ok: "高于预警线",
  low: "需要补货",
  covered: "在订在途已覆盖",
  at_threshold: "已到预警线",
  unit_changed: "需核对单位",
  missing_days: "待补客量",
  recount: "需要复盘",
  check_supply: "需核对供货单",
  return_check: "退货需核对",
}

function stateTone(state: string): "green" | "gold" | "neutral" | "coral" {
  if (state === "ok" || state === "covered") return "green"
  if (state === "low" || state === "at_threshold") return "coral"
  if (state === "needs_rule" || state === "needs_count" || state === "missing_days" || state === "rule_gap") return "gold"
  return "neutral"
}

function quantity(row: ApiInventoryRow): string {
  if (row.estimate === null || row.estimate === undefined) return "—"
  if (typeof row.estimate === "number") return String(row.estimate)
  if (typeof row.estimate === "object") {
    const value = row.estimate as { value?: number; unit?: string }
    return value.value !== undefined ? `${value.value}${value.unit ?? ""}` : "—"
  }
  return String(row.estimate)
}

export function LiveBusiness({
  today,
  workbench,
  shelf,
  inventory,
  orders,
  team,
  daily,
  staffName,
  onAvatar,
  onAI,
  signals,
  onOpenMember,
}: {
  today?: ApiToday
  workbench?: ApiWorkbench
  insights?: ApiInsights
  shelf?: ApiShelf
  inventory?: ApiInventory
  orders?: ApiPurchaseOrderSummary[]
  team?: ApiTeam
  daily?: ApiDaily
  staffName: string
  onAvatar: () => void
  onAI?: () => void
  signals?: ApiSignals
  onOpenMember?: (id: string) => void
}) {
  const [tab, setTab] = useState<BusinessTab>("revenue")
  const [revenue, setRevenue] = useState<ApiRevenueOverview | null>(null)
  const [revenueError, setRevenueError] = useState("")
  const [revenueLoading, setRevenueLoading] = useState(false)
  const [wellness, setWellness] = useState<ApiWellnessOverview | null>(null)
  const [wellnessError, setWellnessError] = useState("")
  const [wellnessLoading, setWellnessLoading] = useState(false)
  const [reloadKey, setReloadKey] = useState(0)
  const storeName = shortStoreName(today?.store_name)
  const staffChar = staffName.slice(0, 1) || "店"

  useEffect(() => {
    if (tab !== "revenue") return
    let alive = true
    setRevenueLoading(true)
    setRevenueError("")
    managerApi.revenue(30)
      .then((data) => { if (alive) setRevenue(data) })
      .catch((err: unknown) => { if (alive) setRevenueError(err instanceof Error ? err.message : "营收数据读取失败") })
      .finally(() => { if (alive) setRevenueLoading(false) })
    return () => { alive = false }
  }, [tab, reloadKey])

  useEffect(() => {
    if (tab !== "wellness") return
    if (wellness && reloadKey === 0) return
    let alive = true
    setWellnessLoading(true)
    setWellnessError("")
    managerApi.wellness()
      .then((data) => { if (alive) setWellness(data) })
      .catch((err: unknown) => { if (alive) setWellnessError(err instanceof Error ? err.message : "体质检测数据读取失败") })
      .finally(() => { if (alive) setWellnessLoading(false) })
    return () => { alive = false }
  }, [tab, reloadKey, wellness])

  return (
    <>
      <CPageHeader
        eyebrow={cnDate(today?.business_date)}
        title="经营"
        meta={`${storeName} · 营收 / 体质检测 / 货品 / 员工 · 数据截至 ${timeOf(today?.as_of, false)}`}
        onAvatar={onAvatar}
        onAI={onAI}
        avatarText={staffChar}
      />
      <div className="flex-1 space-y-6 px-5 pb-5 pt-5">
        <CTabs
          tabs={[
            { key: "revenue", label: "营收" },
            { key: "wellness", label: "体质检测" },
            { key: "goods", label: "货品" },
            { key: "staff", label: "员工" },
          ]}
          value={tab}
          onChange={setTab}
          label="经营视图"
        />
        {tab === "revenue" ? (
<RevenueTab
  revenue={revenue}
  loading={revenueLoading}
  error={revenueError}
  onRetry={() => setReloadKey((key) => key + 1)}
  workbench={workbench}
  signals={signals}
  storeId={today?.store_id}
/>
        ) : null}
        {tab === "wellness" ? (
          <WellnessTab
            wellness={wellness}
            loading={wellnessLoading}
            error={wellnessError}
            onRetry={() => { setWellness(null); setReloadKey((key) => key + 1) }}
            onOpenMember={onOpenMember}
          />
        ) : null}
        {tab === "goods" ? <GoodsTab shelf={shelf} inventory={inventory} orders={orders} storeId={today?.store_id} storeName={today?.store_name} /> : null}
        {tab === "staff" ? <StaffTab team={team} daily={daily} /> : null}
        <div className="flex flex-wrap items-center justify-between gap-2 px-1 text-[11px] text-[#6B7A70]">
          <span className="inline-flex items-center gap-1.5"><Clock3 className="size-3.5" /> 数据截至 {timeOf(today?.as_of, false)} · 本店实时接口</span>
          <LegacyLink compact />
        </div>
      </div>
    </>
  )
}

function RevenueTab({
  revenue,
  loading,
  error,
  onRetry,
  workbench,
  signals,
  storeId,
}: {
  revenue: ApiRevenueOverview | null
  loading: boolean
  error: string
  onRetry: () => void
  workbench?: ApiWorkbench
  signals?: ApiSignals
  storeId?: number | string
}) {
  const adviceStorageKey = `hxy.manager.v9.advice.v1.${storeId ?? "store"}`
  const [advice, setAdvice] = useState<ApiAiStoreAdvice | null>(() => {
    try {
      const raw = window.sessionStorage.getItem(adviceStorageKey)
      return raw ? JSON.parse(raw) as ApiAiStoreAdvice : null
    } catch {
      return null
    }
  })
  const [adviceError, setAdviceError] = useState("")
  const [adviceLoading, setAdviceLoading] = useState(false)

  async function generateAdvice() {
    if (adviceLoading) return
    setAdviceLoading(true)
    setAdviceError("")
    try {
      const data = await managerApi.aiStoreAdvice(signals, Boolean(advice))
      setAdvice(data)
      try {
        window.sessionStorage.setItem(adviceStorageKey, JSON.stringify(data))
      } catch {
        // session persistence is optional; in-memory advice still works
      }
    } catch (err) {
      setAdviceError(err instanceof Error ? err.message : "经营建议暂时不可用")
    } finally {
      setAdviceLoading(false)
    }
  }

  if (loading && !revenue) {
    return (
      <div className={`${panel} flex items-center gap-3 text-[12px] ${muted}`}>
        <LoaderCircle className="size-4 animate-spin text-[#197A3B]" /> 正在读取本店真实消费流水…
      </div>
    )
  }
  if (error && !revenue) return <ErrorState message={error} onRetry={onRetry} />
  if (!revenue) return <EmptyState title="营收数据暂不可用" description="本店会员消费流水接口没有返回数据。" />

  const summary = workbench?.summary
  const recent = revenue.recent
  const maxDaily = Math.max(...revenue.daily.map((day) => day.settled_cents), 1)
  return (
    <>
      <section className={`${panel} space-y-4`}>
        <div className="flex items-start justify-between gap-3">
          <div>
            <p className="text-[11px] font-semibold tracking-[0.14em] text-[#197A3B]">近 30 天会员消费实收</p>
            <h2 className="mt-1.5 text-[31px] font-semibold leading-none tracking-[-0.035em] tabular-nums">{money(revenue.last_30_days.settled_cents)}</h2>
            <p className={`mt-2 text-[11.5px] leading-relaxed ${muted}`}>{revenue.period.start} 至 {revenue.period.through} · {revenue.last_30_days.bills} 笔 · {revenue.last_30_days.members} 位会员 · 笔均 {money(revenue.last_30_days.avg_cents)}</p>
          </div>
          <span className="grid size-11 shrink-0 place-items-center rounded-full bg-[#E6F1E9] text-[#197A3B]"><BarChart3 className="size-[20px]" /></span>
        </div>
        <div className="rounded-2xl bg-[#F7F5EF] px-3.5 py-3 text-[11px] leading-relaxed text-[#5F6B61]">
          <p className="font-semibold text-[#26352C]">{revenue.source}</p>
          <p className="mt-0.5">{revenue.note}</p>
          <p className="mt-1">全周期 {revenue.all_time.first || "—"} 至 {revenue.all_time.last || "—"}：{revenue.all_time.bills} 笔 / {revenue.all_time.members} 位会员 / {money(revenue.all_time.settled_cents)}；历史笔均 {money(revenue.all_time.avg_cents)}。</p>
          <LegacyLink compact label="旧版经营/门店" />
        </div>
      </section>

      <CSection title="近 30 天每日实收" hint={`${revenue.daily.filter((day) => day.bills > 0).length} 天有消费`}>
        <div className={`${panel} overflow-hidden`}>
          <div className="flex h-28 items-end gap-[3px]">
            {revenue.daily.map((day) => (
              <div key={day.date} className="flex min-w-0 flex-1 flex-col items-center justify-end gap-1" title={`${day.date} · ${money(day.settled_cents)} · ${day.bills} 笔`}>
                <div className={`w-full rounded-t-[4px] ${day.settled_cents ? "bg-[#197A3B]" : "bg-[#EEF1EC]"}`} style={{ height: `${Math.max(2, Math.round((day.settled_cents / maxDaily) * 86))}px` }} />
              </div>
            ))}
          </div>
          <div className="mt-2 flex items-center justify-between text-[10px] text-[#6B7A70]">
            <span>{revenue.daily[0]?.date?.slice(5)}</span><span>每日会员消费实收 · 按会员消费流水入账日</span><span>{revenue.daily[revenue.daily.length - 1]?.date?.slice(5)}</span>
          </div>
        </div>
      </CSection>

      <CSection title="项目结构" hint={`${revenue.projects.length} 项`}>
        {revenue.projects.length ? (
          <div className={`${panel} space-y-3`}>
            {revenue.projects.map((project, index) => {
              const max = revenue.projects[0]?.settled_cents || 1
              return (
                <div key={project.name}>
                  <div className="flex items-baseline justify-between gap-3 text-[12px]">
                    <span className="min-w-0 flex-1 truncate font-medium"><span className="mr-1.5 text-[#6B7A70]">{String(index + 1).padStart(2, "0")}</span>{project.name}</span>
                    <span className="shrink-0 font-semibold tabular-nums">{money(project.settled_cents)}</span>
                    <span className="w-12 shrink-0 text-right text-[10.5px] text-[#6B7A70]">{project.bills} 笔</span>
                  </div>
                  <div className="mt-1.5 h-1.5 overflow-hidden rounded-full bg-[#F1EEE6]"><div className="h-full rounded-full bg-[#197A3B]" style={{ width: `${Math.max(3, Math.round((project.settled_cents / max) * 100))}%` }} /></div>
                </div>
              )
            })}
            <p className={`text-[10.5px] leading-relaxed ${smallMuted}`}>按消费账单明细项目归集；同一账单多项目分别计入，金额为项目折后实收。数量含套餐/多次卡的折算，仅作项目热度参考。</p>
          </div>
        ) : <EmptyState title="近 30 天暂无项目消费" description="没有可归集到项目的消费明细。" />}
      </CSection>

      <CSection title="最近消费" hint={`${revenue.recent_total} 笔`}>
        {recent.length ? (
          <div className="overflow-hidden rounded-[26px] bg-white shadow-[0_10px_26px_rgba(24,45,32,0.055)]">
            {recent.map((row, index) => (
              <div key={`${row.date}-${row.member_id}-${index}`}>
                {index > 0 ? <div className="mx-4 h-px bg-[#F2EFE7]" /> : null}
                <div className="flex items-center gap-3 px-4 py-3.5">
                  <span className="grid size-9 shrink-0 place-items-center rounded-full bg-[#E6F1E9] text-[#197A3B]"><Receipt className="size-[16px]" /></span>
                  <div className="min-w-0 flex-1">
                    <p className="truncate text-[12.5px] font-semibold">{row.member} · {row.projects?.join("、") || "会员消费"}</p>
                    <p className={`mt-0.5 text-[10.5px] ${smallMuted}`}>{row.date}</p>
                  </div>
                  <span className="shrink-0 text-[13px] font-semibold tabular-nums">{money(row.settled_cents)}</span>
                </div>
              </div>
            ))}
          </div>
        ) : <EmptyState title="暂无消费记录" description="近 30 天没有会员消费实收。" />}
      </CSection>

      <section className={`${panel} space-y-3`}>
        <div className="flex items-start justify-between gap-3">
          <div>
            <p className="text-[11px] font-semibold tracking-[0.14em] text-[#197A3B]">今日服务概览</p>
            <h2 className="mt-1.5 text-[21px] font-semibold tracking-[-0.02em]">门店此刻的订单与服务</h2>
            <p className={`mt-1 text-[11.5px] leading-relaxed ${muted}`}>来自本店工作台实时接口；与上方财务口径分开。</p>
          </div>
          <span className="grid size-10 shrink-0 place-items-center rounded-full bg-[#FBF0DE] text-[#8A5A1E]"><Clock3 className="size-[18px]" /></span>
        </div>
        <div className="grid grid-cols-3 gap-2">
          {[
            ["今日选单", summary?.today_orders ?? 0],
            ["待服务", summary?.waiting_service ?? 0],
            ["服务中", summary?.in_service ?? 0],
            ["今日完成", summary?.completed_today ?? 0],
            ["待结账", summary?.pending_checkout ?? 0],
            ["异常关注", summary?.attention ?? 0],
          ].map(([label, value]) => (
            <div key={String(label)} className="rounded-2xl bg-[#F7F5EF] px-3 py-3.5 text-center">
              <p className="text-[24px] font-semibold leading-none tracking-[-0.03em] tabular-nums">{value}</p>
              <p className="mt-2 text-[11px] text-[#5F6F64]">{label}</p>
            </div>
          ))}
        </div>
      </section>

      <CSection title="经营建议" hint="基于本店真实数据">
        <div className={`${panel} space-y-3`}>
          <div className="flex items-start gap-3">
            <span className="grid size-11 shrink-0 place-items-center rounded-full bg-[#0F5132] text-white"><Sparkles className="size-[19px]" /></span>
            <div className="min-w-0 flex-1">
              <p className="text-[14px] font-semibold">结合会员、消费、会员卡余额、体质检测、巡检、货品与员工数据，整理重点与可执行动作</p>
              <p className={`mt-1 text-[11.5px] leading-relaxed ${muted}`}>基于本店真实数据，输出重点发现与可执行动作；不编造、不诊断、不自动改数据，结果留审计。</p>
            </div>
          </div>
          <button type="button" onClick={() => void generateAdvice()} disabled={adviceLoading} className="inline-flex h-11 w-full items-center justify-center gap-1.5 rounded-full bg-[#0F5132] px-5 text-[12.5px] font-semibold text-white shadow-[0_10px_22px_rgba(15,81,50,0.2)] disabled:opacity-55">
            {adviceLoading ? <LoaderCircle className="size-4 animate-spin" /> : advice ? <RefreshCw className="size-4" /> : <Lightbulb className="size-4" />}
            {adviceLoading ? "正在整理本店经营数据…" : advice ? "重新整理经营建议" : "整理经营建议"}
          </button>
          {adviceError ? <div className="rounded-2xl border border-[#F1D7C9] bg-[#FFF7F2] px-3.5 py-3 text-[12px] text-[#7A4A3B]"><p className="font-semibold text-[#A9482F]">经营建议未完成</p><p className="mt-1">{adviceError}</p><button type="button" onClick={() => void generateAdvice()} className="mt-2 font-semibold text-[#197A3B]">重试</button></div> : null}
          {advice ? (
            <div className="space-y-3">
              <div className="flex items-center justify-between gap-2"><p className="text-[16px] font-semibold leading-snug">{advice.headline}</p><span className={`shrink-0 text-[10px] ${smallMuted}`}>{timeOf(advice.generated_at)} 更新</span></div>
              <p className="text-[12.5px] leading-[1.8] text-[#26352C]">{advice.summary}</p>
              {advice.findings?.length ? <div><p className="text-[10.5px] font-semibold tracking-[0.08em] text-[#6B7A70]">数据发现</p><ul className="mt-1.5 space-y-1 text-[12px] leading-relaxed text-[#3F5147]">{advice.findings.map((line) => <li key={line}>· {line}</li>)}</ul></div> : null}
              {advice.actions?.length ? <div className="rounded-2xl bg-[#F4F8F3] px-3.5 py-3"><p className="text-[10.5px] font-semibold tracking-[0.08em] text-[#197A3B]">建议动作</p><ol className="mt-1.5 space-y-1.5 text-[12px] leading-relaxed text-[#26352C]">{advice.actions.map((line, index) => <li key={line}>{index + 1}. {line}</li>)}</ol></div> : null}
              {advice.cautions?.length || advice.data_gaps?.length ? <div className="space-y-1 rounded-2xl bg-[#FCFAF5] px-3.5 py-3 text-[11px] leading-relaxed text-[#6B5A3D]">{advice.cautions?.map((line) => <p key={line}>· {line}</p>)}{advice.data_gaps?.map((line) => <p key={line}>· 数据缺口：{line}</p>)}</div> : null}
              <p className={`text-[10.5px] leading-relaxed ${smallMuted}`}>{advice.disclaimer}</p>
            </div>
          ) : (!adviceLoading ? <div className="rounded-2xl bg-[#F7F5EF] px-3.5 py-3 text-[11.5px] leading-relaxed text-[#5F6B61]">点击整理后，会结合本店真实经营与会员数据给出重点与动作；结果仅作经营参考，不会自动改价、发券、外发或写库。</div> : null)}
        </div>
      </CSection>
    </>
  )
}

function WellnessTab({
  wellness,
  loading,
  error,
  onRetry,
  onOpenMember,
}: {
  wellness: ApiWellnessOverview | null
  loading: boolean
  error: string
  onRetry: () => void
  onOpenMember?: (id: string) => void
}) {
  if (loading && !wellness) {
    return (
      <div className={`${panel} flex items-center gap-3 text-[12px] ${muted}`}>
        <LoaderCircle className="size-4 animate-spin text-[#197A3B]" /> 正在聚合本店会员的检测报告（检测方只读接口）…
      </div>
    )
  }
  if (error && !wellness) return <ErrorState message={error} onRetry={onRetry} />
  if (!wellness) return <EmptyState title="体质检测数据暂不可用" description="本店会员检测报告接口没有返回数据。" />
  if (!wellness.available && !wellness.members_with_reports) {
    return <EmptyState icon={<FileHeart className="size-5" />} title="体质检测报告暂时不可用" description="检测方报告服务暂不可用或尚未返回报告；不会用演示数据填充。" />
  }
  const reportMembers = wellness.members_with ?? []
  return (
    <>
      <section className={`${panel} space-y-4`}>
        <div className="flex items-start justify-between gap-3">
          <div>
            <p className="text-[11px] font-semibold tracking-[0.14em] text-[#197A3B]">本店体质检测 · 真实覆盖</p>
            <h2 className="mt-1.5 text-[26px] font-semibold leading-[1.2] tracking-[-0.025em]">{wellness.members_with_reports}<span className="text-[14px] font-medium text-[#6B7A70]"> / {wellness.members_total} 位会员有报告</span></h2>
            <p className={`mt-1 text-[11.5px] leading-relaxed ${muted}`}>共 {wellness.reports_total} 份报告 · 有手机号可查询 {wellness.with_phone} 位 · 检测方来源只读</p>
          </div>
          <span className="grid size-11 shrink-0 place-items-center rounded-full bg-[#FBF0DE] text-[#8A5A1E]"><FileHeart className="size-[20px]" /></span>
        </div>
        <div className="rounded-2xl bg-[#F7F5EF] px-3.5 py-3 text-[11px] leading-relaxed text-[#5F6B61]">
          <p className="font-semibold text-[#26352C]">{wellness.source}</p>
          <p className="mt-0.5">{wellness.note}</p>
        </div>
      </section>

      <CSection title="体质倾向分布" hint="检测方 9 项">
        {wellness.physiques?.length ? (
          <div className={`${panel} space-y-3`}>
            {wellness.physiques.map((item) => (
              <div key={item.name}>
                <div className="flex items-baseline justify-between gap-3 text-[12px]">
                  <span className="font-medium">{item.name}</span>
                  <span className="shrink-0 text-[10.5px] text-[#6B7A70]">{item.members} 人 · 最高 {item.highest ?? "—"}</span>
                  <span className="w-12 shrink-0 text-right font-semibold tabular-nums">{item.avg_score ?? "—"}</span>
                </div>
                <div className="mt-1.5 h-1.5 overflow-hidden rounded-full bg-[#F1EEE6]"><div className="h-full rounded-full bg-[#197A3B]" style={{ width: `${Math.min(100, Math.max(2, Number(item.avg_score) || 0))}%` }} /></div>
              </div>
            ))}
            <p className={`text-[10.5px] leading-relaxed ${smallMuted}`}>取每位会员最新一份报告；均值为报告原始分的算术平均，仅作门店服务参考。不同报告版本/量表不可直接比较，不是疾病诊断。</p>
          </div>
        ) : <EmptyState title="暂无体质倾向数据" description="有报告但未返回体质倾向分项。" />}
      </CSection>

      <CSection title="生命体征均值" hint="最新报告">
        <div className="grid grid-cols-3 gap-2">
          {[
            [wellness.vitals.heart_rate_avg != null ? `${wellness.vitals.heart_rate_avg}` : "—", "心率", "次/分", <HeartPulse key="h" className="size-4" />],
            [wellness.vitals.blood_oxygen_avg != null ? `${wellness.vitals.blood_oxygen_avg}` : "—", "血氧", "%", <Activity key="o" className="size-4" />],
            [wellness.vitals.moisture_avg != null ? `${wellness.vitals.moisture_avg}` : "—", "湿气", "报告值", <Sparkles key="m" className="size-4" />],
          ].map(([value, label, unit, icon]) => (
            <div key={String(label)} className={`${panel} flex flex-col items-center px-2 py-4 text-center`}>
              <span className="text-[#197A3B]">{icon}</span>
              <p className="mt-2 text-[23px] font-semibold leading-none tabular-nums">{String(value)}</p>
              <p className="mt-1.5 text-[10.5px] text-[#6B7A70]">{String(label)} · {String(unit)}</p>
            </div>
          ))}
        </div>
      </CSection>

      <CSection title="风险项分布" hint={`${(wellness.risks || []).length} 项 · 检测方原值`}>
        {(wellness.risks || []).length ? (
          <div className={`${panel} space-y-2.5`}>
            {(wellness.risks || []).map((risk) => (
              <div key={risk.name} className="flex items-center justify-between gap-2">
                <span className="min-w-0 flex-1 truncate text-[12px] font-medium text-[#26352C]">{risk.name}</span>
                <span className="shrink-0 text-[10px] text-[#6B7A70]">异常 {risk.abnormal}/{risk.members}</span>
                <div className="flex shrink-0 items-center gap-1">
                  {risk.light ? <Pill tone="gold">轻 {risk.light}</Pill> : null}
                  {risk.medium ? <Pill tone="coral">中 {risk.medium}</Pill> : null}
                  {risk.heavy ? <Pill tone="coral">重 {risk.heavy}</Pill> : null}
                  {risk.normal ? <Pill tone="green">正常 {risk.normal}</Pill> : null}
                </div>
              </div>
            ))}
            <p className={`text-[10.5px] leading-relaxed ${smallMuted}`}>按每位会员最新报告聚合。检测方原始报告：女性通常返回 14 项（含妇科项），男性/无妇科项返回 13 项；本页展示实际返回的全部项，不补造缺失项。正常 / 轻风险 / 中风险 / 重风险为报告原值，仅作服务参考，不是诊断。</p>
          </div>
        ) : <EmptyState title="暂无风险项数据" description="检测方报告没有返回 risk_estimate 风险项。" />}
      </CSection>

      <CSection title="有报告的会员" hint={`${reportMembers.length} 位`}>
        {reportMembers.length ? (
          <div className="space-y-2.5">
            {reportMembers.map((row) => (
              <button key={row.member_id} type="button" onClick={() => onOpenMember?.(String(row.member_id))} className="flex w-full items-center gap-3 rounded-[22px] bg-white px-4 py-3.5 text-left shadow-[0_8px_22px_rgba(24,45,32,0.055)] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#197A3B]">
                <span className="grid size-10 shrink-0 place-items-center rounded-full bg-[#FBF0DE] text-[#8A5A1E]"><FileHeart className="size-[18px]" /></span>
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <p className="text-[13px] font-semibold">{row.member}</p>
                    <span className={`text-[10.5px] ${smallMuted}`}>{row.reported_at ? dayOf(row.reported_at) : "日期未记录"} · {row.reports_count} 份</span>
                  </div>
                  <p className={`mt-1 truncate text-[11px] ${muted}`}>{row.top_physiques?.map((item) => `${item.name} ${item.score ?? "—"}`).join(" · ") || "暂无体质倾向分项"}</p>
                </div>
                <ChevronRight className="size-5 shrink-0 text-[#7C8A7E]" />
              </button>
            ))}
          </div>
        ) : <EmptyState title="暂无有报告的会员" description="本店会员尚未通过检测方报告接口返回报告。" />}
        <div className="flex flex-wrap items-center justify-between gap-2 px-1">
          <p className={`max-w-[270px] text-[11px] leading-relaxed ${smallMuted}`}>点击会员可查看 9 项体质倾向、13/14 项风险、生命体征与检测方原站完整报告；读取报告写审计。</p>
          <LegacyLink compact label="旧版会员与券" />
        </div>
      </CSection>
    </>
  )
}

function GoodsTab({ shelf, inventory, orders, storeId, storeName }: { shelf?: ApiShelf; inventory?: ApiInventory; orders?: ApiPurchaseOrderSummary[]; storeId?: number | string; storeName?: string }) {
  const cart = usePurchaseCart(storeId)
  const [sub, setSub] = useState<GoodsTab>("shelf")
  const [category, setCategory] = useState("全部")
  const [productQuery, setProductQuery] = useState("")
  const [priceList, setPriceList] = useState<ApiPurchasePrices | null>(null)
  const [priceLoading, setPriceLoading] = useState(false)
  const [priceError, setPriceError] = useState("")
  const [priceRefreshKey, setPriceRefreshKey] = useState(0)
  const [localOrders, setLocalOrders] = useState<ApiPurchaseOrderSummary[]>(orders ?? [])
  useEffect(() => {
    let alive = true
    setPriceLoading(true)
    setPriceError("")
    managerApi.purchasePrices()
      .then((data) => {
        if (alive) setPriceList(data)
      })
      .catch((error: unknown) => {
        if (alive) setPriceError(error instanceof Error ? error.message : "货架参考价暂未取到")
      })
      .finally(() => {
        if (alive) setPriceLoading(false)
      })
    return () => {
      alive = false
    }
  }, [priceRefreshKey])
  const products = shelf?.products ?? []
  useEffect(() => {
    setLocalOrders(orders ?? [])
  }, [orders])
  useEffect(() => {
    if (sub !== "orders") return
    let alive = true
    managerApi.orders()
      .then((data) => {
        if (alive) setLocalOrders(data.orders ?? [])
      })
      .catch(() => undefined)
    return () => {
      alive = false
    }
  }, [sub, cart.purchase?.request_id, cart.purchase?.status])
  const priceByCode = useMemo(() => new Map((priceList?.quote?.lines ?? []).map((line) => [line.code, line])), [priceList])
  const priceWarnings = priceList?.quote?.warnings ?? []
  const priceStale = Boolean(priceList?.stale)
  const productNameCounts = useMemo(() => {
    const counts = new Map<string, number>()
    for (const product of products) counts.set(product.name, (counts.get(product.name) ?? 0) + 1)
    return counts
  }, [products])
  const categories = useMemo(() => ["全部", ...Array.from(new Set(products.map((product) => product.category || "未分类")))], [products])
  const normalizedProductQuery = productQuery.trim().toLowerCase()
  const matchedProducts = normalizedProductQuery
    ? products.filter((product) => [product.name, product.code, product.spec, product.unit, product.category].some((value) => (value || "").toLowerCase().includes(normalizedProductQuery)))
    : products
  const shownProducts = category === "全部" ? matchedProducts : matchedProducts.filter((product) => (product.category || "未分类") === category)
  const shelfCategories = (category === "全部" ? categories.filter((item) => item !== "全部") : [category]).filter((item) => shownProducts.some((product) => (product.category || "未分类") === item))
  const orderList = [...(shelf?.orders ?? [])]
  const productByCode = new Map(products.map((product) => [product.code, product]))
  const rows = inventory?.rows ?? []
  const lowCount = rows.filter((row) => row.state === "low" || row.state === "at_threshold").length
  const needsRuleCount = rows.filter((row) => row.state === "needs_rule").length
  const pendingCount = inventory?.rows?.filter((row) => (row.in_transit_packs ?? 0) > 0).length ?? 0

  return (
    <>
      <CTabs
        tabs={[
          { key: "shelf", label: "采购货架" },
          { key: "orders", label: "采购单" },
          { key: "stock", label: "库存盘点" },
        ]}
        value={sub}
        onChange={setSub}
        label="货品视图"
      />
      {sub === "shelf" ? (
        <>
          <section className="relative overflow-hidden rounded-[30px] bg-[#0F5132] p-5 text-white shadow-[0_20px_44px_rgba(15,81,50,0.28)]">
            <div className="pointer-events-none absolute inset-0 bg-[radial-gradient(120%_100%_at_100%_0%,rgba(224,186,116,0.42)_0%,transparent_58%)]" />
            <div className="pointer-events-none absolute -right-4 top-9 flex flex-col gap-2 opacity-25">
              {[0, 1, 2].map((row) => (
                <div key={row} className="flex gap-1.5">
                  {[0, 1, 2].map((col) => <span key={col} className="block h-8 w-8 rounded-[9px] bg-white/80" />)}
                </div>
              ))}
            </div>
            <div className="relative">
              <p className="inline-flex items-center gap-1.5 text-[10.5px] font-semibold tracking-[0.16em] text-[#F4D8A5]"><ShoppingBag className="size-3.5" /> 采购货架 · 本店供货目录</p>
              <h2 className="mt-2 text-[30px] font-semibold leading-[1.15] tracking-[-0.03em]">{products.length} 款<span className="text-[#F4D8A5]"> 可采商品</span></h2>
              <p className="mt-2 max-w-[290px] text-[12px] leading-[1.8] text-white/80">
                {Math.max(0, categories.length - 1)} 个分类 · 真实商品图与规格 · 目录更新于 {timeOf(shelf?.as_of)} · 供货原单 {orderList.length} 张{localOrders.length ? ` · 本店已提交 ${localOrders.length} 张` : ""}{pendingCount ? ` · 在途/待核 ${pendingCount} 个货号` : ""}
              </p>
              <div className="mt-4 flex flex-wrap items-center gap-2 text-[10.5px]">
                <span className="inline-flex items-center gap-1 rounded-full bg-white/12 px-3 py-1.5 text-white/85"><Sparkles className="size-3.5 text-[#F4D8A5]" /> {priceStale ? "实时报价暂不可用 · 展示上次参考价" : "参考价实时询价 · 加入采购车 · 确认下单"}</span>
                {shelf?.stale ? <Pill tone="gold">供货资料更新延迟</Pill> : null}
              </div>
            </div>
          </section>

          <div className="space-y-3">
            <div className="relative">
              <Search className="pointer-events-none absolute left-4 top-1/2 size-4 -translate-y-1/2 text-[#587063]" />
              <input
                value={productQuery}
                onChange={(event) => {
                  setProductQuery(event.target.value)
                  // Searching looks across the whole shelf; reset a previous category filter.
                  if (event.target.value.trim()) setCategory("全部")
                }}
                placeholder="搜索商品名称、编号或规格"
                aria-label="搜索采购货架商品"
                className="h-11 w-full rounded-full border border-[#E5E9E3] bg-white pl-10 pr-4 text-[12.5px] text-[#1F2B24] shadow-[0_6px_18px_rgba(24,45,32,0.04)] outline-none placeholder:text-[#6B7A70] focus-visible:ring-2 focus-visible:ring-[#197A3B]"
              />
            </div>
            <div className="flex flex-wrap gap-2">
              {categories.map((item) => (
                <button
                  key={item}
                  type="button"
                  onClick={() => setCategory(item)}
                  className={`h-9 rounded-full px-3.5 text-[11.5px] font-medium focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#197A3B] ${category === item ? "bg-[#0F5132] text-white shadow-[0_6px_14px_rgba(15,81,50,0.20)]" : "bg-white text-[#445449] shadow-[0_4px_12px_rgba(24,45,32,0.05)]"}`}
                >
                  {item} <span className={`ml-0.5 tabular-nums ${category === item ? "text-white/70" : "text-[#8A978D]"}`}>{item === "全部" ? products.length : products.filter((product) => (product.category || "未分类") === item).length}</span>
                </button>
              ))}
            </div>
          </div>

          <div className="flex flex-wrap items-center justify-between gap-2 rounded-[20px] border border-[#EFE2CB] bg-[#FFF9EE] px-3.5 py-2.5 text-[10.5px] leading-relaxed text-[#7B5B2B]">
            <span className="min-w-0 flex-1">
              {priceLoading && !priceList ? (
                <span className="inline-flex items-center gap-1.5"><LoaderCircle className="size-3.5 animate-spin text-[#8A5A1E]" /> 正在向供货方实时询价 {products.length} 款商品…</span>
              ) : priceError && !priceList ? (
                <>货架参考价暂未取到：{priceError}。不影响加入采购车，采购车会实时报价。</>
              ) : priceList?.quote ? (
                priceStale ? (
                  <>上次成功参考价（按 <b>1 单位</b>）· {timeOf(priceList.quote_updated_at || priceList.generated_at)} · 供货方实时询价暂不可用，仅供参照 · 最终以采购车报价为准</>
                ) : (
                  <>真实供货参考价（按 <b>1 单位</b> 实时询价）· {priceList.cached ? "缓存" : "刚刚"} {timeOf(priceList.generated_at)} 更新{priceWarnings.length ? ` · ${priceWarnings.length} 款供货仓库存不足` : ""} · 最终以采购车报价为准</>
                )
              ) : (
                <>{priceList?.message || "货架参考价暂未取到；价格以采购车实时报价为准。"}</>
              )}
            </span>
            <button type="button" disabled={priceLoading} onClick={() => setPriceRefreshKey((key) => key + 1)} className="inline-flex h-8 shrink-0 items-center gap-1 rounded-full bg-white px-3 text-[10.5px] font-semibold text-[#197A3B] shadow-[0_4px_12px_rgba(24,45,32,0.06)] disabled:opacity-55">
              {priceLoading ? <LoaderCircle className="size-3.5 animate-spin" /> : <RefreshCw className="size-3.5" />} 刷新价格
            </button>
          </div>
          {priceWarnings.length ? (
            <details className="rounded-[20px] border border-[#F0E4D0] bg-[#FFFCF6] px-3.5 py-2.5 text-[10.5px] leading-relaxed text-[#7B5B2B]">
              <summary className="cursor-pointer font-semibold text-[#8A5A1E]">查看供货方 {priceWarnings.length} 条库存提示（{priceStale ? "来自上次成功报价，以采购车实时报价为准" : "以实时报价为准"}）</summary>
              <ul className="mt-2 space-y-1">
                {priceWarnings.map((warning, index) => <li key={index}>· {warning}</li>)}
              </ul>
              <p className="mt-2 text-[9.5px] text-[#8A765A]">同名商品（如小袋与整箱）无法从文字提示唯一对应到具体货号，因此不在卡片上随意标注；请以下单时的采购车报价与供货回执为准。</p>
            </details>
          ) : null}

          {shownProducts.length ? (
            <div className="space-y-4">
              {shelfCategories.map((cat) => {
                const shelfProducts = shownProducts.filter((product) => (product.category || "未分类") === cat)
                const ShelfIcon = cat === "销售类" ? ShoppingBag : cat === "耗材类" ? Package : Sparkles
                const intro = cat === "销售类" ? "零售好物 · 商品图与包装规格" : cat === "耗材类" ? "门店耗材 · 按规格与单位备货" : "未分类商品 · 需人工核对分类"
                return (
                  <section key={cat} className="relative overflow-hidden rounded-[30px] border border-[#EADCC3] bg-gradient-to-b from-[#FFFDF8] via-[#FBF3E4] to-[#F3E4CB] px-3 pb-4 pt-4 shadow-[0_16px_32px_rgba(78,55,24,0.10)]">
                    <div className="pointer-events-none absolute inset-x-8 top-0 h-24 bg-[radial-gradient(70%_100%_at_50%_0%,rgba(255,255,255,0.85)_0%,transparent_70%)]" />
                    <div className="relative mb-3 flex items-center justify-between gap-2 px-1">
                      <div className="flex min-w-0 items-center gap-2.5">
                        <span className="grid size-9 shrink-0 place-items-center rounded-full bg-[#0F5132] text-[#F4D8A5] shadow-[0_6px_12px_rgba(15,81,50,0.22)]"><ShelfIcon className="size-[17px]" /></span>
                        <div className="min-w-0">
                          <p className="text-[15px] font-semibold text-[#2A372D]">{cat} <span className="text-[10.5px] font-medium text-[#8A765A]">· {shelfProducts.length} 款</span></p>
                          <p className="mt-0.5 text-[10px] text-[#8A765A]">{intro}</p>
                        </div>
                      </div>
                      <span className="shrink-0 rounded-full bg-white/70 px-2.5 py-1 text-[9.5px] font-semibold tracking-[0.08em] text-[#8A5A1E]">货架</span>
                    </div>
                    <div className="relative grid grid-cols-2 gap-x-2.5 gap-y-3 min-[460px]:grid-cols-3">
                      {shelfProducts.map((product) => {
                        const priceLine = priceByCode.get(product.code)
                        // Warning text has no SKU code. Only badge a product when its
                        // exact name is unique on the shelf; ambiguous duplicate names
                        // stay in the warning list instead of risking a wrong badge.
                        const stockWarning = productNameCounts.get(product.name) === 1 ? priceWarnings.find((warning) => warning.startsWith(`${product.name}供货仓`)) : undefined
                        return (
                        <article key={product.code} className="group flex min-w-0 flex-col overflow-hidden rounded-[22px] bg-white shadow-[0_9px_20px_rgba(74,54,25,0.10)] ring-1 ring-[#F0E6D4] transition-transform duration-200 active:scale-[0.985]">
                          <div className="relative m-1.5 mb-0 aspect-square overflow-hidden rounded-[17px] bg-gradient-to-br from-[#FAF7F0] via-[#F5EFE4] to-[#EEE5D5]">
                            {product.image ? (
                              <img src={product.image} alt={`${product.name} 商品图`} className="absolute inset-0 size-full object-contain p-1.5 transition-transform duration-300 group-hover:scale-[1.03]" loading="lazy" />
                            ) : (
                              <span className="absolute inset-0 grid place-items-center text-[#B6A588]"><Package className="size-9" strokeWidth={1.2} /></span>
                            )}
                            <span className="absolute left-2 top-2 rounded-full bg-white/85 px-2 py-0.5 text-[9px] font-medium text-[#7B5B2B] shadow-[0_2px_6px_rgba(80,55,20,0.10)] backdrop-blur">{product.unit}</span>
                            {stockWarning ? <span className="absolute bottom-2 left-2 rounded-full bg-[#FFF3D6] px-1.5 py-0.5 text-[8.5px] font-semibold text-[#8A5A1E] shadow-[0_2px_6px_rgba(80,55,20,0.10)]">库存不足</span> : null}
                            {Number(cart.quantities[product.code] || 0) > 0 ? (
                              <span className="absolute right-2 top-2 grid h-5 min-w-5 place-items-center rounded-full bg-[#0F5132] px-1.5 text-[9.5px] font-bold text-white shadow-[0_3px_8px_rgba(15,81,50,0.28)]">×{cart.quantities[product.code]}</span>
                            ) : null}
                            <span className="absolute bottom-2 right-2 rounded-full bg-white/80 px-1.5 py-0.5 text-[8.5px] tabular-nums text-[#8A765A] backdrop-blur">{product.code.replace(/^HXY-/, "")}</span>
                          </div>
                          <div className="flex flex-1 flex-col px-3 pb-3 pt-2.5">
                            <h3 className="line-clamp-2 min-h-[35px] text-[12.5px] font-semibold leading-[1.38] text-[#243027]">{product.name}</h3>
                            <p className="mt-1 truncate text-[10px] text-[#7A6A52]" title={product.spec || undefined}>{product.spec || "规格以包装为准"}</p>
                            <div className="mt-1.5 flex items-baseline gap-1">
                              {priceLine ? (
                                <>
                                  <span className="text-[16px] font-semibold leading-none tabular-nums text-[#B4511F]">{milliMoney(priceLine.unit_price_milli)}</span>
                <span className="text-[9px] text-[#8A765A]">/{priceLine.unit || product.unit} · {priceStale ? "上次参考" : "参考"}</span>
                                </>
                              ) : priceLoading ? (
                                <span className="text-[9.5px] text-[#8A765A]">询价中…</span>
                              ) : (
                                <span className="text-[9.5px] text-[#8A765A]">价格以实时报价为准</span>
                              )}
                            </div>
                            <div className="mt-auto flex items-center justify-between gap-1 border-t border-[#F4EDE0] pt-2 text-[9px] text-[#8A7D68]">
                              <span className="truncate">{product.code}</span><span className="shrink-0">{product.unit}</span>
                            </div>
                            <button
                              type="button"
                              disabled={cart.locked || cart.busy}
                              onClick={() => cart.add(product.code)}
                              className="mt-2 inline-flex h-8 w-full items-center justify-center gap-1 rounded-full bg-[#0F5132] px-2 text-[10.5px] font-semibold text-white shadow-[0_6px_14px_rgba(15,81,50,0.18)] transition-transform active:scale-[0.97] disabled:bg-[#B8C5BC] disabled:shadow-none"
                            >
                              <Plus className="size-3.5" /> {cart.locked ? "采购单处理中" : Number(cart.quantities[product.code] || 0) > 0 ? `已加 ${cart.quantities[product.code]} · 再加` : "加入采购车"}
                            </button>
                          </div>
                        </article>
                        )
                      })}
                    </div>
                    <div className="pointer-events-none relative mt-4 h-2.5 rounded-full bg-gradient-to-r from-[#C9A06A] via-[#F0D8B0] to-[#C89E68] shadow-[0_5px_9px_rgba(90,63,28,0.22)]">
                      <span className="absolute -top-1 left-6 h-1 w-16 rounded-full bg-white/50 blur-[1px]" />
                    </div>
                    <div className="pointer-events-none absolute inset-x-10 bottom-1 h-2 rounded-full bg-[#6F4E22]/15 blur-md" />
                  </section>
                )
              })}
            </div>
          ) : (
            <EmptyState icon={<Package className="size-5" />} title={normalizedProductQuery ? "货架上没有匹配的商品" : "当前分类暂无商品"} description={normalizedProductQuery ? "换一个名称、编号或规格搜索，或清空搜索查看全部货架。" : "切换分类查看本店供货目录。"} />
          )}
          <div className="flex flex-wrap items-center justify-between gap-2">
            <p className={`max-w-[280px] text-[11px] leading-relaxed ${smallMuted}`}>点击商品「加入采购车」→ 在采购车预览实时供货价 → 明确确认下单；金额以实时报价为准，不虚构价格。收货/退货仍在旧版采购单完成。</p>
            <LegacyLink label="去旧版采购单 / 收货" />
          </div>
          <PurchaseCartBar cart={cart} />
        </>
      ) : null}

      {sub === "orders" ? (
        <>
          <CSection title="本店已提交采购单" hint={`${localOrders.length} 张`}>
            {localOrders.length ? (
              <div className="space-y-3">
                {localOrders.map((row) => (
                  <article key={row.request_id} className={`${panel} space-y-3`}>
                    <div className="flex items-start justify-between gap-2">
                      <div className="min-w-0">
                        <p className="text-[13px] font-semibold">#{row.order_no}</p>
                        <p className={`mt-0.5 break-all text-[10px] ${smallMuted}`}>采购请求 {row.request_id}</p>
                      </div>
                      <Pill tone={["PENDING", "CONFIRMED"].includes(row.source_status) ? "gold" : ["RECEIVED", "COMPLETED"].includes(row.source_status) ? "green" : "neutral"}>{orderStatus[row.source_status] ?? row.source_status ?? "待核对"}</Pill>
                    </div>
                    <p className={`text-[11px] leading-relaxed ${muted}`}>可查看本单的真实报价、供货回执、到货批次与收货进度；已提交采购单不会重复下单。</p>
                    <button type="button" onClick={() => void cart.openOrder(row.request_id)} className="inline-flex h-9 w-full items-center justify-center gap-1.5 rounded-full bg-[#0F5132] px-4 text-[11.5px] font-semibold text-white shadow-[0_8px_18px_rgba(15,81,50,0.16)]">查看采购单 / 到货批次</button>
                  </article>
                ))}
              </div>
            ) : (
              <EmptyState icon={<Truck className="size-5" />} title="还没有本店采购车提交的采购单" description="在采购货架加购并确认下单后，会出现在这里；可查看回执、到货批次与收货进度。" />
            )}
          </CSection>
          <CSection title="供货原单（供货方资料）" hint={`${orderList.length} 张`}>
            {orderList.length ? (
              <div className="space-y-3">
                {orderList.map((order) => (
                  <article key={order.number} className={`${panel} space-y-2.5`}>
                    <div className="flex items-start justify-between gap-2">
                      <div>
                        <p className="text-[13px] font-semibold">#{order.number}</p>
                        <p className={`mt-0.5 text-[10.5px] ${smallMuted}`}>更新时间 {timeOf(order.updated_at)}</p>
                      </div>
                      <Pill tone={["PENDING", "CONFIRMED"].includes(order.status) ? "gold" : ["RECEIVED", "COMPLETED"].includes(order.status) ? "green" : "neutral"}>{orderStatus[order.status] ?? order.status}</Pill>
                    </div>
                    {(order.lines ?? []).slice(0, 6).map((line, index) => (
                      <div key={`${line.code}-${index}`} className="flex items-center justify-between gap-3 text-[11.5px]">
                        <span className="min-w-0 flex-1 truncate text-[#26352C]">{line.name || productByCode.get(line.code)?.name || line.code}</span>
                        <span className="shrink-0 tabular-nums text-[#5F6F64]">下单 {line.ordered} · 已发 {line.shipped} {line.unit}</span>
                      </div>
                    ))}
                    {order.lines?.length > 6 ? <p className={`text-[10.5px] ${smallMuted}`}>另有 {order.lines.length - 6} 行，详见旧版采购单。</p> : null}
                  </article>
                ))}
              </div>
            ) : (
              <EmptyState icon={<Truck className="size-5" />} title="供货资料暂无原单" description="供货方资料快照没有返回本店供货原单。" />
            )}
          </CSection>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <p className={`max-w-[280px] text-[11px] leading-relaxed ${smallMuted}`}>「本店已提交采购单」来自采购车真实下单记录；「供货原单」来自供货方资料快照。到货批次与收货在采购单详情内处理；退货/交接可在旧版采购单完成。</p>
            <LegacyLink label="去旧版收货 / 退货" />
          </div>
        </>
      ) : null}

      {sub === "stock" ? (
        <>
          <section className={`${panel} flex items-start justify-between gap-3`}>
            <div>
              <p className="text-[11px] font-semibold tracking-[0.14em] text-[#197A3B]">库存盘点</p>
              <h2 className="mt-1.5 text-[22px] font-semibold tracking-[-0.02em]">{rows.length} 个货号</h2>
              <p className={`mt-1 text-[11.5px] leading-relaxed ${muted}`}>
                截至 {timeOf(inventory?.as_of)} · 需补货/到预警 {lowCount} 项 · 在途 {pendingCount} 项{needsRuleCount ? ` · 未设补货规则 ${needsRuleCount} 项` : ""}
              </p>
            </div>
            <span className="grid size-11 shrink-0 place-items-center rounded-full bg-[#E6F1E9] text-[#197A3B]"><Boxes className="size-[20px]" /></span>
          </section>
          {rows.length ? (
            <div className="space-y-2">
              {rows.map((row) => {
                const product = productByCode.get(row.code)
                return (
                  <div key={row.code} className="flex items-center gap-3 rounded-[20px] bg-white px-4 py-3.5 shadow-[0_6px_18px_rgba(24,45,32,0.04)]">
                    <span className="grid size-9 shrink-0 place-items-center rounded-full bg-[#F4F6F2] text-[#587063]"><Boxes className="size-[16px]" /></span>
                    <div className="min-w-0 flex-1">
                      <p className="truncate text-[12.5px] font-semibold">{product?.name ?? row.code}</p>
                      <p className={`mt-0.5 text-[10.5px] ${smallMuted}`}>{row.code} · 估余 {quantity(row)} {row.estimate ? (product?.unit ?? "") : ""}{row.state === "needs_rule" ? " · 未设规则，暂不能计算补货建议" : ` · 建议 ${row.recommended_packs ?? 0} 包`}{row.in_transit_packs ? ` · 在途 ${row.in_transit_packs}` : ""}</p>
                    </div>
                    <Pill tone={stateTone(row.state)}>{stockState[row.state] ?? row.state ?? "待核对"}</Pill>
                  </div>
                )
              })}
            </div>
          ) : (
            <EmptyState icon={<Receipt className="size-5" />} title="暂无库存数据" description="库存接口没有返回本店货号。" />
          )}
          <div className="flex flex-wrap items-center justify-between gap-2">
            <p className={`max-w-[270px] text-[11px] leading-relaxed ${smallMuted}`}>估余、建议补货量与在途以接口为准；未设规则的货号暂不计算补货预警，请到旧版盘点设置规则；本期不提供手动盘点写入。</p>
            <LegacyLink label="去旧版盘点 / 设规则" />
          </div>
        </>
      ) : null}
      <PurchaseCartSheet cart={cart} products={products} storeName={storeName} />
    </>
  )
}

function StaffTab({ team, daily }: { team?: ApiTeam; daily?: ApiDaily }) {
  const technicians = team?.technicians ?? []
  const summary = team?.summary
  return (
    <>
      <section className={`${panel} flex items-start justify-between gap-3`}>
        <div>
          <p className="text-[11px] font-semibold tracking-[0.14em] text-[#197A3B]">员工 · 今日学习与考核</p>
          <h2 className="mt-1.5 text-[22px] font-semibold tracking-[-0.02em]">{summary?.staff_count ?? technicians.length} 位伙伴</h2>
          <p className={`mt-1 text-[11.5px] leading-relaxed ${muted}`}>在轨 {summary?.on_track ?? 0} · 逾期 {summary?.overdue ?? 0} · 今日晨会 {daily?.completion.has_meeting ? "已录制" : "待录制"}</p>
        </div>
        <span className="grid size-11 shrink-0 place-items-center rounded-full bg-[#E6F1E9] text-[#197A3B]"><GraduationCap className="size-[21px]" /></span>
      </section>
      {technicians.length ? (
        <div className="space-y-3">
          {technicians.map((person) => (
            <div key={person.staff_id} className="flex items-center gap-3.5 rounded-[24px] bg-white p-4 shadow-[0_10px_26px_rgba(24,45,32,0.055)]">
              <span className="grid size-11 shrink-0 place-items-center rounded-full bg-gradient-to-br from-[#F4E6CF] to-[#E8D1AC] text-[14px] font-semibold text-[#6F5224]">{person.name.slice(0, 1)}</span>
              <div className="min-w-0 flex-1">
                <div className="flex flex-wrap items-center gap-2">
                  <p className="text-[14px] font-semibold">{person.name}</p>
                  {(() => {
                    const hasLearning = person.learning != null || person.assessment != null || Boolean(person.due_at)
                    return (
                      <>
                        {hasLearning ? <Pill tone={person.overdue ? "coral" : person.complete ? "green" : "gold"}>{person.overdue ? "逾期" : person.complete ? "已完成" : "进行中"}</Pill> : <Pill tone="neutral">暂无任务</Pill>}
                      </>
                    )
                  })()}
                  {person.role === "manager" ? <Pill tone="neutral">店长</Pill> : null}
                </div>
                <p className={`mt-1 text-[11px] ${smallMuted}`}>
                  {person.learning != null || person.assessment != null || person.due_at
                    ? `今日进度 ${person.progress ?? 0}%${person.due_at ? ` · 截止 ${timeOf(person.due_at)}` : ""}`
                    : "日报未返回学习任务或进度"}
                </p>
              </div>
              <ChevronRight className="size-5 shrink-0 text-[#7C8A7E]" />
            </div>
          ))}
        </div>
      ) : (
        <EmptyState icon={<Users className="size-5" />} title="暂无员工数据" description="当前接口没有返回本店员工进度。" />
      )}
      <div className="flex flex-wrap items-center justify-between gap-2 px-1">
        <p className={`max-w-[270px] text-[11px] leading-relaxed ${smallMuted}`}>日课、周考、带教观察与评估在旧版员工/学习流程；本期只展示日报接口返回的进度。</p>
        <LegacyLink label="去旧版员工 / 学习" />
      </div>
    </>
  )
}
