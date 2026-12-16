import { ChevronRight, Clock3, ShieldCheck, UserRound } from "lucide-react"
import { useMemo, useState } from "react"
import type { ReactNode } from "react"

import { CPageHeader, CSection, CTabs, Pill } from "@/components/manager/c/CShell"
import type { ApiInsights } from "../api"
import { cnDate, EmptyState, LegacyLink, muted, panel, shortStoreName, smallMuted, timeOf } from "../ui"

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
  insights,
  staffName,
  storeName,
  businessDate,
  onAvatar,
  onOpenMember,
}: {
  insights?: ApiInsights
  staffName: string
  storeName?: string
  businessDate?: string
  onAvatar: () => void
  onOpenMember: (id: string) => void
}) {
  const [filter, setFilter] = useState<StageFilter>("all")
  const items = insights?.items ?? []
  const counts = useMemo(
    () => ({
      all: items.length,
      returning: items.filter((item) => item.stage === "returning").length,
      first_visible: items.filter((item) => item.stage === "first_visible").length,
      card_only: items.filter((item) => item.stage === "card_only").length,
    }),
    [items]
  )
  const shown = filter === "all" ? items : items.filter((item) => item.stage === filter)
  const outcomes = insights?.outcomes as
    | { identified?: number; repeat_visitors?: number; return_7?: { eligible?: number; returned?: number }; partial?: boolean }
    | undefined
  const identified = outcomes?.identified ?? items.filter((item) => item.stage !== "card_only").length
  const repeat = outcomes?.repeat_visitors ?? items.filter((item) => item.stage === "returning").length
  const coverage = insights?.coverage
  const staffChar = staffName.slice(0, 1) || "店"

  return (
    <>
      <CPageHeader
        eyebrow={cnDate(businessDate)}
        title="会员"
        meta={`${shortStoreName(storeName)} · 会员洞察 · 数据截至 ${timeOf(insights?.as_of, false)}`}
        onAvatar={onAvatar}
        avatarText={staffChar}
      />
      <div className="flex-1 space-y-7 px-5 pb-5 pt-5">
        <section className="relative overflow-hidden rounded-[30px] bg-[#0F5132] p-6 text-white shadow-[0_20px_44px_rgba(15,81,50,0.30)]">
          <div className="pointer-events-none absolute inset-0 bg-[radial-gradient(120%_90%_at_100%_0%,rgba(224,186,116,0.38)_0%,transparent_56%)]" />
          <div className="relative">
            <p className="text-[11px] font-semibold tracking-[0.14em] text-[#F4D8A5]">会员洞察 · 本店</p>
            <h2 className="mt-2 text-[30px] font-semibold leading-[1.2] tracking-[-0.03em]">
              共 {insights?.total ?? "—"} 位<span className="text-[#F4D8A5]">可识别会员</span>
            </h2>
            <p className="mt-2 max-w-[315px] text-[12.5px] leading-[1.8] text-white/75">
              已识别 {identified} 位 · 回头客 {repeat} 位。会员卡与消费按当前门店读取；未识别会员仅显示顾客编号，不展示手机号。
            </p>
            <div className="mt-4 flex flex-wrap gap-2 text-[11px] text-white/80">
              <span className="rounded-full bg-white/12 px-3 py-1.5">覆盖 {coverage ? `${coverage.start} 至 ${coverage.through}` : "当前周期"}</span>
              <span className="rounded-full bg-white/12 px-3 py-1.5">{outcomes?.partial ? "周期未完整" : "周期完整"}</span>
            </div>
          </div>
        </section>

        <CSection title="会员列表" hint={`本页 ${items.length} 位${insights?.total && insights.total > items.length ? ` / 共 ${insights.total}` : ""}`}>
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
                  className="flex w-full items-center gap-3.5 rounded-[24px] bg-white p-4 text-left shadow-[0_10px_26px_rgba(24,45,32,0.055)] transition-transform active:scale-[0.985] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#197A3B]"
                >
                  <span className="grid size-12 shrink-0 place-items-center rounded-full bg-gradient-to-br from-[#F4E6CF] to-[#E8D1AC] text-[15px] font-semibold text-[#6F5224]">
                    {memberName(item).startsWith("顾客") ? "顾" : memberName(item).slice(0, 1) || <UserRound className="size-5" />}
                  </span>
                  <span className="min-w-0 flex-1">
                    <span className="flex flex-wrap items-center gap-2">
                      <span className="text-[15px] font-semibold leading-snug">{memberName(item)}</span>
                      {item.cards?.map((card) => (
                        <Pill key={card} tone={card === "annual" ? "gold" : "green"}>{cardLabel[card] ?? card}</Pill>
                      ))}
                    </span>
                    <span className={`mt-1 block text-[11.5px] leading-relaxed ${muted}`}>
                      {stageText(item.stage)} · 到店 {item.visit_days ?? 0} 天 · 最近 {item.latest || "暂无到店记录"}
                    </span>
                    <span className={`mt-0.5 block text-[11px] ${smallMuted}`}>
                      编号 {item.id} · 策略 {item.strategy === "observe" ? "观察" : item.strategy}
                    </span>
                  </span>
                  <ChevronRight className="size-5 shrink-0 text-[#7C8A7E]" />
                </button>
              ))}
            </div>
          ) : (
            <EmptyState icon={<UserRound className="size-5" />} title="这个阶段暂无会员" description="切换其他阶段查看本店会员洞察；不会用演示会员填充。" />
          )}
          <div className="flex flex-wrap items-center justify-between gap-2 px-1">
            <p className={`text-[11px] leading-relaxed ${smallMuted}`}>会员洞察为店长经营参考，不用于诊断、营销骚扰或差别定价。</p>
            <LegacyLink compact label="旧版会员与券" />
          </div>
        </CSection>

        <SoftNoteLocal>
          <span className="inline-flex items-center gap-1 font-semibold">
            <ShieldCheck className="size-3.5" /> 数据口径
          </span>
          <br />
          本页只展示当前门店的会员洞察与消费记录；未识别会员以“顾客 编号”显示。没有返回的余额/权益字段不做推算，也不显示为 ¥0。
        </SoftNoteLocal>

        <div className="flex items-center gap-1.5 px-1 text-[11px] text-[#6B7A70]">
          <Clock3 className="size-3.5" /> 数据截至 {timeOf(insights?.as_of, false)} · 本店实时接口
        </div>
      </div>
    </>
  )
}

function SoftNoteLocal({ children }: { children: ReactNode }) {
  return <div className="rounded-[24px] border border-[#EFE4CF] bg-[#FFF9EE] px-4 py-3.5 text-[11.5px] leading-relaxed text-[#6B512B]">{children}</div>
}
