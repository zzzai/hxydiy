import { ChevronRight, Clock3, Search, ShieldCheck, UserRound, Wallet } from "lucide-react"
import { useMemo, useState } from "react"

import { CPageHeader, CSection, CTabs, Pill } from "@/components/manager/c/CShell"
import type { ApiMemberDirectory } from "../api"
import { cnDate, EmptyState, LegacyLink, money, muted, shortStoreName, smallMuted, timeOf } from "../ui"

type StageFilter = "all" | "returning" | "first_visible" | "card_only"

export const stageLabel: Record<string, string> = {
  returning: "回头客",
  first_visible: "首次到店",
  card_only: "仅持卡",
  new: "新会员",
  dormant: "沉睡",
}

export const cardLabel: Record<string, string> = {
  annual: "年卡",
  stored: "储值卡",
}

export function stageText(value: string): string {
  return stageLabel[value] ?? value ?? "待识别"
}

export function memberName(item: { member?: string; id: number | string }): string {
  return item.member || `顾客 ${item.id}`
}

export function LiveMembers({
  directory,
  staffName,
  storeName,
  businessDate,
  onAvatar,
  onOpenMember,
  onAI,
  audience = "manager",
  showLegacy = true,
}: {
  directory?: ApiMemberDirectory
  staffName: string
  storeName?: string
  businessDate?: string
  onAvatar: () => void
  onOpenMember: (id: string) => void
  onAI?: () => void
  audience?: "manager" | "staff"
  showLegacy?: boolean
}) {
  const [filter, setFilter] = useState<StageFilter>("all")
  const [query, setQuery] = useState("")
  const items = directory?.items ?? []
  const counts = useMemo(
    () => ({
      all: items.length,
      returning: items.filter((item) => item.stage === "returning").length,
      first_visible: items.filter((item) => item.stage === "first_visible").length,
      card_only: items.filter((item) => item.stage === "card_only").length,
    }),
    [items]
  )
  const filtered = filter === "all" ? items : items.filter((item) => item.stage === filter)
  const normalizedQuery = query.trim().toLowerCase()
  const shown = normalizedQuery
    ? filtered.filter((item) => [item.member, item.phone, String(item.id)].some((value) => (value || "").toLowerCase().includes(normalizedQuery)))
    : filtered
  const balanceTotal = items.reduce((sum, item) => sum + item.balance_cents, 0)
  const consumptionTotal = items.reduce((sum, item) => sum + item.total_settled_cents, 0)
  const storedCount = items.filter((item) => item.cards.some((card) => card.card_type === "stored")).length
  const annualCount = items.filter((item) => item.cards.some((card) => card.card_type === "annual")).length
  const staffChar = staffName.slice(0, 1) || "店"

  return (
    <>
      <CPageHeader
        eyebrow={cnDate(businessDate)}
        title="会员"
        meta={`${shortStoreName(storeName)} · 全量会员数据 · 数据截至 ${timeOf(directory?.as_of, false)}`}
        onAvatar={onAvatar}
        onAI={onAI}
        avatarText={staffChar}
      />
      <div className="flex-1 space-y-7 px-5 pb-5 pt-5">
        <section className="relative overflow-hidden rounded-[30px] bg-[#0F5132] p-6 text-white shadow-[0_20px_44px_rgba(15,81,50,0.30)]">
          <div className="pointer-events-none absolute inset-0 bg-[radial-gradient(120%_90%_at_100%_0%,rgba(224,186,116,0.38)_0%,transparent_56%)]" />
          <div className="relative">
            <p className="text-[11px] font-semibold tracking-[0.14em] text-[#F4D8A5]">本店全量会员 · 顾客已同意 · 向店员开放</p>
            <h2 className="mt-2 text-[30px] font-semibold leading-[1.2] tracking-[-0.03em]">
              {directory?.total ?? "—"} 位<span className="text-[#F4D8A5]">持卡会员</span>
            </h2>
            <p className="mt-2 max-w-[315px] text-[12.5px] leading-[1.8] text-white/80">
              年卡 {annualCount} 位 · 储值卡 {storedCount} 位。手机号、会员卡、余额、消费、偏好、报告与 AI 分析均已对{audience === "staff" ? "本店店员" : "本店服务人员（店长/店员）"}开放；读取留审计。
            </p>
            <div className="mt-4 grid grid-cols-2 gap-2">
              <div className="rounded-2xl bg-white/12 px-3.5 py-3">
                <p className="text-[10.5px] text-white/70">会员卡余额合计</p>
                <p className="mt-1 text-[22px] font-semibold leading-none tabular-nums">{money(balanceTotal)}</p>
              </div>
              <div className="rounded-2xl bg-white/12 px-3.5 py-3">
                <p className="text-[10.5px] text-white/70">会员消费合计</p>
                <p className="mt-1 text-[22px] font-semibold leading-none tabular-nums">{money(consumptionTotal)}</p>
              </div>
            </div>
            {directory?.coverage ? (
              <p className="mt-3 text-[10.5px] text-white/65">消费覆盖 {directory.coverage.start} 至 {directory.coverage.through}{directory.coverage.complete === false ? "（周期未完整）" : ""}</p>
            ) : null}
          </div>
        </section>

        <CSection title="会员列表" hint={`${shown.length} / ${items.length} 位`}>
          <div className="relative">
            <Search className="pointer-events-none absolute left-4 top-1/2 size-4 -translate-y-1/2 text-[#587063]" />
            <input
              value={query}
              onChange={(event) => setQuery(event.target.value)}
              placeholder="搜索会员编号、姓名或手机号"
              aria-label="搜索会员"
              className="h-11 w-full rounded-full border border-[#E5E9E3] bg-white pl-10 pr-4 text-[12.5px] text-[#1F2B24] shadow-[0_6px_18px_rgba(24,45,32,0.04)] outline-none placeholder:text-[#6B7A70] focus-visible:ring-2 focus-visible:ring-[#197A3B]"
            />
          </div>
          <CTabs
            tabs={[
              { key: "all", label: `全部 ${counts.all}` },
              { key: "returning", label: `回头客 ${counts.returning}` },
              { key: "first_visible", label: `首次到店 ${counts.first_visible}` },
              { key: "card_only", label: `仅持卡 ${counts.card_only}` },
            ]}
            value={filter}
            onChange={setFilter}
            label="会员阶段筛选"
          />
          {shown.length ? (
            <div className="space-y-3">
              {shown.map((item) => (
                <button
                  key={item.id}
                  type="button"
                  onClick={() => onOpenMember(String(item.id))}
                  className="w-full rounded-[24px] bg-white p-4 text-left shadow-[0_10px_26px_rgba(24,45,32,0.055)] transition-transform active:scale-[0.985] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#197A3B]"
                >
                  <div className="flex items-center gap-3.5">
                    <span className="grid size-12 shrink-0 place-items-center rounded-full bg-gradient-to-br from-[#F4E6CF] to-[#E8D1AC] text-[15px] font-semibold text-[#6F5224]">
                      {item.member.startsWith("顾客") ? "顾" : item.member.slice(0, 1) || <UserRound className="size-5" />}
                    </span>
                    <span className="min-w-0 flex-1">
                      <span className="flex flex-wrap items-center gap-2">
                        <span className="text-[15px] font-semibold leading-snug">{item.member}</span>
                        {item.cards.map((card) => <Pill key={card.id} tone={card.card_type === "annual" ? "gold" : "green"}>{card.label}</Pill>)}
                        {item.do_not_contact ? <Pill tone="coral">不再联系</Pill> : null}
                      </span>
                      <span className={`mt-1 block text-[11.5px] leading-relaxed ${muted}`}>
                        {item.stage_label} · 到店 {item.visit_days} 天 · 最近 {item.latest || "暂无消费记录"}
                      </span>
                      <span className={`mt-0.5 block text-[11px] ${smallMuted}`}>
                        编号 {item.id} · {item.phone_masked} · 策略 {item.strategy_label}
                      </span>
                    </span>
                    <ChevronRight className="size-5 shrink-0 text-[#7C8A7E]" />
                  </div>
                  <div className="mt-3 flex flex-wrap items-center gap-x-4 gap-y-1 border-t border-[#F2EFE7] pt-3 text-[11px]">
                    <span className="inline-flex items-center gap-1 font-semibold text-[#26352C]"><Wallet className="size-3.5 text-[#8A5A1E]" /> 余额 {money(item.balance_cents)}</span>
                    <span className="inline-flex items-center gap-1 text-[#4B5C50]">消费 {money(item.total_settled_cents)} · {item.bills} 笔</span>
                  </div>
                </button>
              ))}
            </div>
          ) : (
            <EmptyState icon={<UserRound className="size-5" />} title="没有符合条件的会员" description="尝试切换阶段或清空搜索；不会用演示会员填充。" />
          )}
          <div className="flex flex-wrap items-center justify-between gap-2 px-1">
            <p className={`text-[11px] leading-relaxed ${smallMuted}`}>读取本店会员全量档案已留审计；不得用于营销骚扰、差别定价或与门店服务无关的用途。</p>
            {showLegacy ? <LegacyLink compact label="旧版会员与券" /> : null}
          </div>
        </CSection>

        <div className="rounded-[24px] border border-[#D7E7DC] bg-[#F6FBF7] px-4 py-3.5 text-[11.5px] leading-relaxed text-[#34513F]">
          <p className="inline-flex items-center gap-1 font-semibold"><ShieldCheck className="size-3.5 text-[#197A3B]" /> 数据授权</p>
          <p className="mt-1">已获顾客同意，本店服务人员（店长/店员）可查看本店会员数据（含手机号、会员卡、余额、消费记录、偏好/服务记录、体质检测报告与 AI 服务参考）。所有访问仅限本店并写入审计日志；不跨店、不允许导出外传，不用于推送或新增诊断。</p>
        </div>

        <div className="flex items-center gap-1.5 px-1 text-[11px] text-[#6B7A70]">
          <Clock3 className="size-3.5" /> 数据截至 {timeOf(directory?.as_of, false)} · 本店全量会员接口
        </div>
      </div>
    </>
  )
}
