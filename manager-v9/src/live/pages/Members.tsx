import { Bot, ChevronRight, Clock3, LoaderCircle, RefreshCw, Search, ShieldCheck, Sparkles, UserRound, Wallet } from "lucide-react"
import { useEffect, useMemo, useState } from "react"

import { CPageHeader, CSection, CTabs, Pill } from "@/components/manager/c/CShell"
import { managerApi, type ApiAiMemberSegments, type ApiMemberDirectory } from "../api"
import { cnDate, EmptyState, LegacyLink, money, muted, panel, shortStoreName, smallMuted, timeOf } from "../ui"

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
  const [segments, setSegments] = useState<ApiAiMemberSegments | null>(null)
  const [segLoading, setSegLoading] = useState(false)
  const [segError, setSegError] = useState("")
  const [segRefreshKey, setSegRefreshKey] = useState(0)
  const [segmentKey, setSegmentKey] = useState<string | null>(null)
  const items = directory?.items ?? []
  useEffect(() => {
    let alive = true
    setSegLoading(true)
    setSegError("")
    managerApi.aiSegments(segRefreshKey > 0)
      .then((data) => {
        if (!alive) return
        setSegments(data)
        setSegmentKey((current) => (current && data.segments.some((segment) => segment.key === current) ? current : null))
      })
      .catch((error: unknown) => {
        if (!alive) return
        setSegError(error instanceof Error ? error.message : "AI 智能分层暂时不可用")
      })
      .finally(() => {
        if (alive) setSegLoading(false)
      })
    return () => {
      alive = false
    }
  }, [segRefreshKey])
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
  const segmentMemberIds = useMemo(() => new Set((segments?.segments.find((segment) => segment.key === segmentKey)?.member_ids ?? []).map(String)), [segments, segmentKey])
  const shown = (normalizedQuery
    ? filtered.filter((item) => [item.member, item.phone, String(item.id)].some((value) => (value || "").toLowerCase().includes(normalizedQuery)))
    : filtered).filter((item) => !segmentKey || segmentMemberIds.has(String(item.id)))
  const segmentOf = useMemo(() => {
    const map: Record<string, { key: string; name: string }> = {}
    for (const segment of segments?.segments ?? []) for (const id of segment.member_ids ?? []) map[String(id)] = { key: segment.key, name: segment.name }
    return map
  }, [segments])
  const memberById = useMemo(() => Object.fromEntries(items.map((item) => [String(item.id), item])), [items])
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

        <CSection title="AI 智能分层与 AI 跟进策略" hint={segments ? `${segments.segments.length} 个分层 · 覆盖 ${segments.assigned_count}/${segments.total_members}` : "DeepSeek · 基于本店真实会员数据"}>
          {segLoading && !segments ? (
            <div className={`${panel} flex items-start gap-3 text-[12px] leading-relaxed text-[#5F6B61]`}>
              <LoaderCircle className="mt-0.5 size-4 shrink-0 animate-spin text-[#197A3B]" />
              <span>AI 正在读取本店 {items.length} 位会员的余额、消费、到店与会员阶段，生成互斥分层和每层跟进策略…（约 10–20 秒，不会发消息或写会员标签）</span>
            </div>
          ) : null}
          {segError && !segments ? (
            <div className={`${panel} space-y-2 text-[12px] leading-relaxed text-[#7A4A3B]`}>
              <p className="font-semibold text-[#A9482F]">AI 智能分层暂未成功</p>
              <p>{segError}</p>
              <button type="button" onClick={() => setSegRefreshKey((key) => key + 1)} className="inline-flex h-9 items-center gap-1.5 rounded-full bg-[#0F5132] px-4 text-[11.5px] font-semibold text-white">重新生成</button>
              <p className="text-[10.5px] text-[#6B7A70]">下方规则阶段和会员数据仍可正常使用；AI 失败不影响真实档案查看。</p>
            </div>
          ) : null}
          {segments ? (
            <div className="space-y-4">
              <div className="rounded-[26px] border border-[#EADFC8] bg-[#FFF9EE] p-4">
                <div className="flex items-start justify-between gap-2">
                  <div className="min-w-0 flex-1">
                    <p className="inline-flex items-center gap-1.5 text-[10.5px] font-semibold tracking-[0.1em] text-[#8A5A1E]"><Sparkles className="size-3.5" /> AI 判断 · 仅作经营/服务参考</p>
                    <h3 className="mt-1.5 text-[19px] font-semibold leading-snug tracking-[-0.02em] text-[#3F2C10]">{segments.headline}</h3>
                    <p className="mt-2 text-[12px] leading-[1.8] text-[#5C4420]">{segments.summary}</p>
                  </div>
                </div>
                <div className="mt-3 flex flex-wrap items-center gap-2 text-[10.5px] text-[#8A6E42]">
                  <Pill tone={segments.coverage_complete ? "green" : "gold"}>{segments.coverage_complete ? `完整覆盖 ${segments.assigned_count}/${segments.total_members}` : `覆盖 ${segments.assigned_count}/${segments.total_members} · 有缺口`}</Pill>
                  <span>{timeOf(segments.generated_at)} 生成 · {segments.provider}{segments.cached ? " · 缓存" : ""}</span>
                  <button type="button" disabled={segLoading} onClick={() => setSegRefreshKey((key) => key + 1)} className="ml-auto inline-flex h-8 items-center gap-1 rounded-full bg-white px-3 text-[10.5px] font-semibold text-[#197A3B] shadow-[0_4px_12px_rgba(24,45,32,0.06)] disabled:opacity-55">
                    {segLoading ? <LoaderCircle className="size-3.5 animate-spin" /> : <RefreshCw className="size-3.5" />} 重新生成
                  </button>
                </div>
                {segments.next_focus ? <p className="mt-3 rounded-2xl bg-white/70 px-3.5 py-2.5 text-[12px] leading-relaxed text-[#4A3414]"><b>下一步先做：</b>{segments.next_focus}</p> : null}
                {segments.missing_member_ids?.length ? <p className="mt-2 text-[11px] leading-relaxed text-[#A9482F]">AI 未覆盖：{segments.missing_member_ids.map((id) => `会员 ${id}`).join("、")}，已放入「待人工确认」，不自动触达。</p> : null}
              </div>

              <div className="space-y-3">
                {segments.segments.map((segment) => (
                  <article key={segment.key} className="rounded-[24px] bg-white p-4 shadow-[0_10px_26px_rgba(24,45,32,0.055)]">
                    <div className="flex items-start justify-between gap-3">
                      <div className="min-w-0 flex-1">
                        <div className="flex flex-wrap items-center gap-2">
                          <h4 className="text-[15px] font-semibold text-[#1F2B24]">{segment.name}</h4>
                          <Pill tone={segment.priority === "high" ? "coral" : segment.priority === "medium" ? "gold" : "neutral"}>{segment.priority === "high" ? "高优先" : segment.priority === "medium" ? "中优先" : "低优先"}</Pill>
                          <Pill tone={segment.follow_up.should_follow_up === "建议跟进" ? "gold" : segment.follow_up.should_follow_up === "先观察" ? "green" : "neutral"}>{segment.follow_up.should_follow_up}</Pill>
                        </div>
                        <p className="mt-1 text-[11px] leading-relaxed text-[#6B7A70]">{segment.count} 位 · {segment.description}</p>
                      </div>
                      <button type="button" onClick={() => setSegmentKey((current) => (current === segment.key ? null : segment.key))} className={`h-8 shrink-0 rounded-full px-3 text-[10.5px] font-semibold ${segmentKey === segment.key ? "bg-[#0F5132] text-white" : "bg-[#F4F6F2] text-[#197A3B]"}`}>{segmentKey === segment.key ? "取消筛选" : "只看本层"}</button>
                    </div>
                    <div className="mt-2.5 flex flex-wrap gap-1.5">
                      {segment.member_ids.map((id) => {
                        const row = memberById[String(id)]
                        return (
                          <button key={id} type="button" onClick={() => onOpenMember(String(id))} className="inline-flex items-center gap-1 rounded-full bg-[#F7F5EF] px-2.5 py-1 text-[10.5px] text-[#3F5147]">
                            {row?.member || `会员 ${id}`}
                            {row ? <span className="text-[#6B7A70]">· 余额 {money(row.balance_cents)}</span> : null}
                          </button>
                        )
                      })}
                    </div>
                    {segment.evidence ? <p className="mt-2.5 rounded-2xl bg-[#F7F5EF] px-3.5 py-2.5 text-[11px] leading-relaxed text-[#5F6B61]"><b>数据依据：</b>{segment.evidence}</p> : null}
                    <div className="mt-2.5 rounded-2xl bg-[#FFF9EE] px-3.5 py-3">
                      <div className="flex items-center gap-1.5 text-[10.5px] font-semibold tracking-[0.08em] text-[#8A5A1E]"><Bot className="size-3.5" /> AI 跟进策略</div>
                      <dl className="mt-2 space-y-1.5 text-[11.5px] leading-relaxed">
                        {[
                          ["时机", segment.follow_up.timing],
                          ["渠道", segment.follow_up.channel],
                          ["做法", segment.follow_up.approach],
                          ["不要做", segment.follow_up.avoid],
                        ].map(([label, value]) => (
                          <div key={label} className="flex gap-2.5">
                            <dt className="w-[46px] shrink-0 text-[10px] text-[#9A7B4B]">{label}</dt>
                            <dd className="min-w-0 flex-1 text-[#5C4420]">{value || "—"}</dd>
                          </div>
                        ))}
                      </dl>
                    </div>
                  </article>
                ))}
              </div>

              {segments.cautions?.length || segments.data_gaps?.length ? (
                <div className="space-y-1 rounded-2xl bg-[#FCFAF5] px-3.5 py-3 text-[11px] leading-relaxed text-[#6B5A3D]">
                  {segments.cautions?.map((line) => <p key={line}>· {line}</p>)}
                  {segments.data_gaps?.map((line) => <p key={line}>· 数据缺口：{line}</p>)}
                </div>
              ) : null}
              <p className={`text-[10.5px] leading-relaxed ${smallMuted}`}>{segments.disclaimer}</p>
            </div>
          ) : null}
        </CSection>

        <CSection title="会员列表" hint={`${shown.length} / ${items.length} 位`}>
          {segments?.segments?.length ? (
            <div className="flex flex-wrap items-center gap-1.5">
              <span className="inline-flex items-center gap-1 text-[10.5px] font-semibold text-[#6B7A70]"><Sparkles className="size-3.5 text-[#8A5A1E]" /> AI 分层筛选</span>
              <button type="button" onClick={() => setSegmentKey(null)} className={`h-8 rounded-full px-3 text-[10.5px] font-medium ${segmentKey === null ? "bg-[#0F5132] text-white" : "bg-white text-[#445449] ring-1 ring-[#E5E9E3]"}`}>全部</button>
              {segments.segments.map((segment) => (
                <button key={segment.key} type="button" onClick={() => setSegmentKey((current) => (current === segment.key ? null : segment.key))} className={`h-8 rounded-full px-3 text-[10.5px] font-medium ${segmentKey === segment.key ? "bg-[#0F5132] text-white" : "bg-white text-[#445449] ring-1 ring-[#E5E9E3]"}`}>{segment.name} {segment.count}</button>
              ))}
            </div>
          ) : null}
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
