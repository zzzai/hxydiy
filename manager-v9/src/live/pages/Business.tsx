import { ArrowRight, BarChart3, Boxes, ChevronRight, Clock3, GraduationCap, Package, Receipt, ShieldAlert, Sparkles, Truck, Users } from "lucide-react"
import { useMemo, useState } from "react"

import { CPageHeader, CSection, CTabs, Pill } from "@/components/manager/c/CShell"
import type { ApiDaily, ApiInsights, ApiInventory, ApiInventoryRow, ApiShelf, ApiSupplyOrder, ApiTeam, ApiToday, ApiWorkbench } from "../api"
import { cnDate, EmptyState, LegacyLink, muted, panel, shortStoreName, smallMuted, timeOf } from "../ui"

type BusinessTab = "revenue" | "wellness" | "goods" | "staff"
type GoodsTab = "shelf" | "orders" | "stock"

export const orderStatus: Record<string, string> = {
  PENDING: "待确认",
  CONFIRMED: "已确认",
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
  insights,
  shelf,
  inventory,
  orders,
  team,
  daily,
  staffName,
  onAvatar,
}: {
  today?: ApiToday
  workbench?: ApiWorkbench
  insights?: ApiInsights
  shelf?: ApiShelf
  inventory?: ApiInventory
  orders?: ApiSupplyOrder[]
  team?: ApiTeam
  daily?: ApiDaily
  staffName: string
  onAvatar: () => void
}) {
  const [tab, setTab] = useState<BusinessTab>("revenue")
  const storeName = shortStoreName(today?.store_name)
  const staffChar = staffName.slice(0, 1) || "店"
  return (
    <>
      <CPageHeader
        eyebrow={cnDate(today?.business_date)}
        title="经营"
        meta={`${storeName} · 营收 / 体质检测 / 货品 / 员工 · 数据截至 ${timeOf(today?.as_of, false)}`}
        onAvatar={onAvatar}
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
        {tab === "revenue" ? <RevenueTab workbench={workbench} insights={insights} /> : null}
        {tab === "wellness" ? <WellnessUnavailable /> : null}
        {tab === "goods" ? <GoodsTab shelf={shelf} inventory={inventory} orders={orders} /> : null}
        {tab === "staff" ? <StaffTab team={team} daily={daily} /> : null}
        <div className="flex flex-wrap items-center justify-between gap-2 px-1 text-[11px] text-[#6B7A70]">
          <span className="inline-flex items-center gap-1.5"><Clock3 className="size-3.5" /> 数据截至 {timeOf(today?.as_of, false)} · 本店实时接口</span>
          <LegacyLink compact />
        </div>
      </div>
    </>
  )
}

function RevenueTab({ workbench, insights }: { workbench?: ApiWorkbench; insights?: ApiInsights }) {
  const summary = workbench?.summary
  const outcomes = insights?.outcomes as
    | {
        identified?: number
        repeat_visitors?: number
        return_7?: { eligible?: number; returned?: number }
        return_30?: { eligible?: number; returned?: number }
        partial?: boolean
      }
    | undefined
  const metrics = [
    ["今日选单", summary?.today_orders ?? 0],
    ["待服务", summary?.waiting_service ?? 0],
    ["服务中", summary?.in_service ?? 0],
    ["今日完成", summary?.completed_today ?? 0],
    ["待结账", summary?.pending_checkout ?? 0],
    ["异常关注", summary?.attention ?? 0],
  ] as const
  return (
    <>
      <section className={`${panel} space-y-4`}>
        <div className="flex items-start justify-between gap-3">
          <div>
            <p className="text-[11px] font-semibold tracking-[0.14em] text-[#197A3B]">今日经营概览</p>
            <h2 className="mt-1.5 text-[23px] font-semibold tracking-[-0.02em]">门店此刻的订单与服务</h2>
            <p className={`mt-1 text-[11.5px] leading-relaxed ${muted}`}>来自本店工作台实时接口；不含推算金额。</p>
          </div>
          <span className="grid size-10 shrink-0 place-items-center rounded-full bg-[#E6F1E9] text-[#197A3B]"><BarChart3 className="size-[19px]" /></span>
        </div>
        <div className="grid grid-cols-3 gap-2">
          {metrics.map(([label, value]) => (
            <div key={label} className="rounded-2xl bg-[#F7F5EF] px-3 py-3.5 text-center">
              <p className="text-[24px] font-semibold leading-none tracking-[-0.03em] tabular-nums">{value}</p>
              <p className="mt-2 text-[11px] text-[#5F6F64]">{label}</p>
            </div>
          ))}
        </div>
      </section>

      <CSection title="会员洞察" hint={insights ? `${insights.total} 位 · ${insights.coverage.start} 至 ${insights.coverage.through}` : undefined}>
        <div className={`${panel} space-y-4`}>
          <div className="grid grid-cols-3 gap-2">
            {[
              [insights?.total ?? 0, "可识别会员"],
              [outcomes?.identified ?? 0, "已识别"],
              [outcomes?.repeat_visitors ?? 0, "回头客"],
            ].map(([value, label]) => (
              <div key={String(label)} className="text-center">
                <p className="text-[25px] font-semibold leading-none tabular-nums">{String(value)}</p>
                <p className="mt-2 text-[11px] text-[#6B7A70]">{String(label)}</p>
              </div>
            ))}
          </div>
          <p className={`text-[11.5px] leading-relaxed ${muted}`}>
            会员洞察周期 {insights?.coverage.start ?? "—"} 至 {insights?.coverage.through ?? "—"}，
            {outcomes?.partial ? "数据尚未完整；" : "覆盖完整；"}7 日回访 {outcomes?.return_7?.returned ?? 0}/{outcomes?.return_7?.eligible ?? 0}（符合条件）。
          </p>
        </div>
      </CSection>

      <section className="rounded-[26px] border border-[#EFE4CF] bg-[#FFF9EE] px-4 py-4 text-[12px] leading-relaxed text-[#5F4B2A]">
        <p className="inline-flex items-center gap-1.5 font-semibold"><ShieldAlert className="size-4" /> 营收财务口径暂未接入</p>
        <p className="mt-1.5">本店日实收、客单价、项目结构、成本、同比/环比等财务统计，本期店长接口没有返回，因此本页不展示任何金额或百分比。请用旧版门店经营概览查看现有财务口径；不会用演示金额填充。</p>
        <LegacyLink compact label="去旧版经营/门店" />
      </section>
    </>
  )
}

function WellnessUnavailable() {
  return (
    <>
      <EmptyState
        icon={<ShieldAlert className="size-5" />}
        title="体质检测经营看板暂未开放"
        description="本期没有可用的店长端体质检测聚合接口与授权读模型；不展示 72/82、30.0%/24.7% 等演示聚合，也不会用会员报告推算经营数据。"
      />
      <section className="rounded-[26px] border border-[#EFE4CF] bg-[#FFF9EE] px-4 py-4 text-[12px] leading-relaxed text-[#5F4B2A]">
        <p className="inline-flex items-center gap-1.5 font-semibold"><Sparkles className="size-4" /> 开放前置</p>
        <p className="mt-1.5">需要：聚合读模型与覆盖分母、服务参考授权、14 项风险字段契约、法务/内容/安全评审与访问审计。开放前不进入电话话术、营销或定价。</p>
      </section>
    </>
  )
}

function GoodsTab({ shelf, inventory, orders, }: { shelf?: ApiShelf; inventory?: ApiInventory; orders?: ApiSupplyOrder[] }) {
  const [sub, setSub] = useState<GoodsTab>("shelf")
  const [category, setCategory] = useState("全部")
  const products = shelf?.products ?? []
  const categories = useMemo(() => ["全部", ...Array.from(new Set(products.map((product) => product.category || "未分类")))], [products])
  const shownProducts = category === "全部" ? products : products.filter((product) => (product.category || "未分类") === category)
  const orderList = [...(shelf?.orders ?? [])]
  for (const order of orders ?? []) if (!orderList.some((item) => item.number === order.number)) orderList.push(order)
  const productByCode = new Map(products.map((product) => [product.code, product]))
  const rows = inventory?.rows ?? []
  const lowCount = rows.filter((row) => row.state === "low" || row.state === "at_threshold").length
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
          <section className={`${panel} flex items-start justify-between gap-3`}>
            <div>
              <p className="text-[11px] font-semibold tracking-[0.14em] text-[#197A3B]">本店供货目录</p>
              <h2 className="mt-1.5 text-[22px] font-semibold tracking-[-0.02em]">{products.length} 款可采商品</h2>
              <p className={`mt-1 text-[11.5px] leading-relaxed ${muted}`}>
                目录更新于 {timeOf(shelf?.as_of)} · 采购单 {orderList.length} 张 · 在途/待核 {pendingCount} 个货号
              </p>
              {shelf?.stale ? <p className="mt-2"><Pill tone="gold">供货资料更新延迟</Pill></p> : null}
            </div>
            <span className="grid size-11 shrink-0 place-items-center rounded-full bg-[#FBF0DE] text-[#8A5A1E]"><Boxes className="size-[20px]" /></span>
          </section>
          <div className="flex flex-wrap gap-2">
            {categories.map((item) => (
              <button
                key={item}
                type="button"
                onClick={() => setCategory(item)}
                className={`h-9 rounded-full px-3.5 text-[11.5px] font-medium focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#197A3B] ${category === item ? "bg-[#0F5132] text-white" : "bg-white text-[#445449] shadow-[0_4px_12px_rgba(24,45,32,0.05)]"}`}
              >
                {item} {item === "全部" ? products.length : products.filter((product) => (product.category || "未分类") === item).length}
              </button>
            ))}
          </div>
          {shownProducts.length ? (
            <div className="overflow-hidden rounded-[26px] bg-white shadow-[0_10px_26px_rgba(24,45,32,0.055)]">
              {shownProducts.map((product, index) => (
                <div key={product.code}>
                  {index > 0 ? <div className="mx-4 h-px bg-[#F2EFE7]" /> : null}
                  <div className="flex items-center gap-3 px-4 py-3">
                    {product.image ? <img src={product.image} alt="" className="size-10 shrink-0 rounded-xl bg-[#F4F3EE] object-cover" loading="lazy" /> : <span className="grid size-10 shrink-0 place-items-center rounded-xl bg-[#F4F3EE] text-[#8A978D]"><Package className="size-[18px]" /></span>}
                    <div className="min-w-0 flex-1">
                      <p className="truncate text-[13px] font-semibold">{product.name}</p>
                      <p className={`mt-0.5 text-[10.5px] ${smallMuted}`}>{product.code} · {product.unit}{product.spec ? ` · ${product.spec}` : ""}</p>
                    </div>
                    <span className="shrink-0 rounded-full bg-[#F4F6F2] px-2 py-1 text-[10px] text-[#536158]">{product.category || "未分类"}</span>
                  </div>
                </div>
              ))}
            </div>
          ) : (
            <EmptyState icon={<Package className="size-5" />} title="当前分类暂无商品" description="切换分类查看本店供货目录。" />
          )}
          <div className="flex flex-wrap items-center justify-between gap-2">
            <p className={`max-w-[270px] text-[11px] leading-relaxed ${smallMuted}`}>价格、起订量、采购车与下单在旧版采购货架；本期新 UI 先展示真实目录。</p>
            <LegacyLink label="去旧版采购 / 下单" />
          </div>
        </>
      ) : null}

      {sub === "orders" ? (
        <>
          <CSection title="本店采购单" hint={`${orderList.length} 张`}>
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
              <EmptyState icon={<Truck className="size-5" />} title="暂无采购单" description="当前接口没有返回本店采购/采购中订单。" />
            )}
          </CSection>
          <div className="flex justify-end"><LegacyLink label="去旧版收货 / 退货" /></div>
        </>
      ) : null}

      {sub === "stock" ? (
        <>
          <section className={`${panel} flex items-start justify-between gap-3`}>
            <div>
              <p className="text-[11px] font-semibold tracking-[0.14em] text-[#197A3B]">库存盘点</p>
              <h2 className="mt-1.5 text-[22px] font-semibold tracking-[-0.02em]">{rows.length} 个货号</h2>
              <p className={`mt-1 text-[11.5px] leading-relaxed ${muted}`}>
                截至 {timeOf(inventory?.as_of)} · 需补货/到预警 {lowCount} 项 · 在途 {pendingCount} 项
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
                      <p className={`mt-0.5 text-[10.5px] ${smallMuted}`}>{row.code} · 估余 {quantity(row)} {row.estimate ? (product?.unit ?? "") : ""} · 建议 {row.recommended_packs ?? 0} 包{row.in_transit_packs ? ` · 在途 ${row.in_transit_packs}` : ""}</p>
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
            <p className={`max-w-[270px] text-[11px] leading-relaxed ${smallMuted}`}>估余、建议补货量与在途以接口为准；本期不提供手动盘点写入。</p>
            <LegacyLink label="去旧版盘点 / 设规则" />
          </div>
        </>
      ) : null}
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
                  <Pill tone={person.overdue ? "coral" : person.complete ? "green" : "gold"}>{person.overdue ? "逾期" : person.complete ? "已完成" : "进行中"}</Pill>
                  {person.role === "manager" ? <Pill tone="neutral">店长</Pill> : null}
                </div>
                <p className={`mt-1 text-[11px] ${smallMuted}`}>今日进度 {person.progress ?? 0}%{person.due_at ? ` · 截止 ${timeOf(person.due_at)}` : ""}</p>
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
