import { ChevronDown, ChevronRight, ChevronUp, Clock3, Layers3, LoaderCircle, RefreshCw, Search, ShieldCheck, UserRound, Wallet } from "lucide-react"
import { useEffect, useMemo, useRef, useState } from "react"

import { CPageHeader, CSection, Pill } from "@/components/manager/c/CShell"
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

const SEGMENT_COLORS = ["#0F5132", "#B7791F", "#B45331", "#2F6B8A", "#6B7C3A", "#7B6A56", "#8B5E83", "#3F7F6B"]
const PRIORITY_TEXT: Record<string, string> = { high: "优先处理", medium: "安排跟进", low: "保持观察" }
const PRIORITY_TONE: Record<string, "coral" | "gold" | "neutral"> = { high: "coral", medium: "gold", low: "neutral" }
const FOLLOW_TONE: Record<string, "gold" | "green" | "neutral"> = { 建议跟进: "gold", 先观察: "green", 暂不联系: "neutral" }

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
  const [segmentKey, setSegmentKey] = useState<string | null>(null)
  const [openSegment, setOpenSegment] = useState<string | null>(null)
  const [query, setQuery] = useState("")
  const [segments, setSegments] = useState<ApiAiMemberSegments | null>(null)
  const [segLoading, setSegLoading] = useState(false)
  const [segError, setSegError] = useState("")
  const [segRefreshKey, setSegRefreshKey] = useState(0)
  const memberListRef = useRef<HTMLDivElement>(null)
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
        setOpenSegment((current) => (current && data.segments.some((segment) => segment.key === current) ? current : (data.segments.find((segment) => segment.priority === "high")?.key ?? data.segments[0]?.key ?? null)))
      })
      .catch((error: unknown) => {
        if (!alive) return
        setSegError(error instanceof Error ? error.message : "会员分层暂时没有整理出来")
      })
      .finally(() => {
        if (alive) setSegLoading(false)
      })
    return () => {
      alive = false
    }
  }, [segRefreshKey])

  const segmentList = segments?.segments ?? []
  const colorOf = (key: string) => {
    const index = segmentList.findIndex((segment) => segment.key === key)
    return SEGMENT_COLORS[(index < 0 ? 0 : index) % SEGMENT_COLORS.length]
  }
  const segmentOf = useMemo(() => {
    const map: Record<string, { key: string; name: string; color: string; action: string }> = {}
    for (const segment of segmentList) for (const id of segment.member_ids ?? []) map[String(id)] = { key: segment.key, name: segment.name, color: colorOf(segment.key), action: segment.follow_up.should_follow_up }
    return map
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [segments])
  const memberById = useMemo(() => Object.fromEntries(items.map((item) => [String(item.id), item])), [items])

  const followed = segmentList.filter((segment) => segment.follow_up.should_follow_up === "建议跟进").reduce((sum, segment) => sum + segment.count, 0)
  const observed = segmentList.filter((segment) => segment.follow_up.should_follow_up === "先观察").reduce((sum, segment) => sum + segment.count, 0)
  const stopped = segmentList.filter((segment) => segment.follow_up.should_follow_up === "暂不联系").reduce((sum, segment) => sum + segment.count, 0)

  const chosenSegment = segmentList.find((segment) => segment.key === segmentKey) ?? null
  const segmentMemberIds = new Set((chosenSegment?.member_ids ?? []).map(String))
  const normalizedQuery = query.trim().toLowerCase()
  const shown = items
    .filter((item) => !segmentKey || segmentMemberIds.has(String(item.id)))
    .filter((item) => !normalizedQuery || [item.member, item.phone, String(item.id)].some((value) => (value || "").toLowerCase().includes(normalizedQuery)))
  const balanceTotal = items.reduce((sum, item) => sum + item.balance_cents, 0)
  const consumptionTotal = items.reduce((sum, item) => sum + item.total_settled_cents, 0)
  const storedCount = items.filter((item) => item.cards.some((card) => card.card_type === "stored")).length
  const annualCount = items.filter((item) => item.cards.some((card) => card.card_type === "annual")).length
  const bothCardCount = items.filter((item) => item.cards.some((card) => card.card_type === "stored") && item.cards.some((card) => card.card_type === "annual")).length
  const staffChar = staffName.slice(0, 1) || "店"

  function viewSegmentMembers(key: string | null) {
    setSegmentKey(key)
    setOpenSegment(null)
    window.setTimeout(() => memberListRef.current?.scrollIntoView({ behavior: "smooth", block: "start" }), 80)
  }

  return (
    <>
      <CPageHeader
        eyebrow={cnDate(businessDate)}
        title="会员"
        meta={`${shortStoreName(storeName)} · 全量会员 · 数据截至 ${timeOf(directory?.as_of, false)}`}
        onAvatar={onAvatar}
        onAI={onAI}
        avatarText={staffChar}
      />
      <div className="flex-1 space-y-6 px-5 pb-5 pt-5">
        <section className="relative overflow-hidden rounded-[30px] bg-[#0F5132] p-5 text-white shadow-[0_20px_44px_rgba(15,81,50,0.30)]">
          <div className="pointer-events-none absolute inset-0 bg-[radial-gradient(120%_90%_at_100%_0%,rgba(224,186,116,0.38)_0%,transparent_56%)]" />
          <div className="relative">
            <p className="text-[10.5px] font-semibold tracking-[0.14em] text-[#F4D8A5]">本店全量会员 · 顾客已同意 · 向{audience === "staff" ? "本店店员" : "本店服务人员"}开放</p>
            <div className="mt-2 flex items-end justify-between gap-3">
              <h2 className="text-[30px] font-semibold leading-[1.16] tracking-[-0.03em]">{directory?.total ?? "—"} 位<span className="text-[#F4D8A5]"> 会员</span></h2>
              {segmentList.length ? <span className="mb-0.5 inline-flex items-center gap-1 rounded-full bg-white/12 px-3 py-1.5 text-[11px] font-semibold text-white/90"><Layers3 className="size-3.5 text-[#F4D8A5]" /> {segmentList.length} 个分层</span> : null}
            </div>
            <p className="mt-2 max-w-[310px] text-[11.5px] leading-[1.8] text-white/80">年卡 {annualCount} 位 · 储值卡 {storedCount} 位{bothCardCount ? `（${bothCardCount} 位双卡）` : ""} · 先看本周该联系谁，再看每位会员的完整档案。</p>
            {segmentList.length ? (
              <div className="mt-4 grid grid-cols-3 gap-2">
                {[
                  [followed, "建议跟进", "text-[#F4D8A5]"],
                  [observed, "先观察", "text-white"],
                  [stopped, "暂不联系", "text-white/70"],
                ].map(([value, label, color]) => (
                  <div key={String(label)} className="rounded-2xl bg-white/12 px-3 py-2.5">
                    <p className={`text-[22px] font-semibold leading-none tabular-nums ${color}`}>{String(value)}<span className="ml-0.5 text-[10px] font-normal text-white/70"> 位</span></p>
                    <p className="mt-1.5 text-[10px] text-white/70">{String(label)}</p>
                  </div>
                ))}
              </div>
            ) : (
              <div className="mt-4 grid grid-cols-2 gap-2">
                <div className="rounded-2xl bg-white/12 px-3.5 py-3"><p className="text-[10.5px] text-white/70">会员卡余额合计</p><p className="mt-1 text-[22px] font-semibold leading-none tabular-nums">{money(balanceTotal)}</p></div>
                <div className="rounded-2xl bg-white/12 px-3.5 py-3"><p className="text-[10.5px] text-white/70">会员消费合计</p><p className="mt-1 text-[22px] font-semibold leading-none tabular-nums">{money(consumptionTotal)}</p></div>
              </div>
            )}
            <div className="mt-3 flex flex-wrap gap-x-4 gap-y-1 text-[10px] text-white/65">
              <span>会员卡余额 {money(balanceTotal)}</span><span>会员消费 {money(consumptionTotal)}</span>
              {directory?.coverage ? <span>消费覆盖 {directory.coverage.start} 至 {directory.coverage.through}</span> : null}
            </div>
          </div>
        </section>

        <section className="space-y-3">
          <div className="flex items-end justify-between gap-3 px-1">
            <div>
              <p className="inline-flex items-center gap-1.5 text-[10.5px] font-semibold tracking-[0.14em] text-[#197A3B]"><Layers3 className="size-3.5" /> 会员经营</p>
              <h2 className="mt-1 text-[23px] font-semibold tracking-[-0.025em] text-[#1F2B24]">会员分层</h2>
              <p className={`mt-1 text-[11.5px] leading-relaxed ${muted}`}>按余额、到店、消费与卡类型分组；先看本周优先动作，再点开每层安排联络。</p>
            </div>
            <button type="button" disabled={segLoading} onClick={() => setSegRefreshKey((key) => key + 1)} className="inline-flex h-9 shrink-0 items-center gap-1.5 rounded-full bg-white px-3.5 text-[11px] font-semibold text-[#197A3B] shadow-[0_6px_18px_rgba(24,45,32,0.06)] disabled:opacity-55">
              {segLoading ? <LoaderCircle className="size-3.5 animate-spin" /> : <RefreshCw className="size-3.5" />} {segLoading ? "整理中…" : "重新整理"}
            </button>
          </div>

          {segLoading && !segments ? (
            <div className={`${panel} flex items-start gap-3 text-[12px] leading-relaxed text-[#5F6B61]`}>
              <LoaderCircle className="mt-0.5 size-4 shrink-0 animate-spin text-[#197A3B]" />
              <span>正在整理本店 {items.length} 位会员的余额、消费、到店与卡类型，整理分层与本周跟进重点…</span>
            </div>
          ) : null}
          {segError && !segments ? (
            <div className={`${panel} space-y-2 text-[12px] leading-relaxed text-[#7A4A3B]`}>
              <p className="font-semibold text-[#A9482F]">会员分层暂时没有整理出来</p>
              <p>{segError}</p>
              <button type="button" onClick={() => setSegRefreshKey((key) => key + 1)} className="inline-flex h-9 items-center rounded-full bg-[#0F5132] px-4 text-[11.5px] font-semibold text-white">重新整理</button>
              <p className={`text-[10.5px] ${smallMuted}`}>下方会员档案与搜索仍可正常使用。</p>
            </div>
          ) : null}

          {segments && segmentList.length ? (
            <>
              <div className="rounded-[26px] bg-white p-4 shadow-[0_12px_28px_rgba(24,45,32,0.06)]">
                <div className="flex items-start justify-between gap-3">
                  <div className="min-w-0 flex-1">
                    <h3 className="text-[17px] font-semibold leading-snug tracking-[-0.015em] text-[#1F2B24]">{segments.headline}</h3>
                    <p className="mt-1.5 text-[11.5px] leading-[1.8] text-[#536158]">{segments.summary}</p>
                  </div>
                </div>
                <div className="mt-3.5 flex h-2.5 w-full overflow-hidden rounded-full bg-[#F0EEE7]">
                  {segmentList.map((segment) => (
                    <button
                      key={segment.key}
                      type="button"
                      title={`${segment.name} ${segment.count} 位`}
                      onClick={() => { setSegmentKey(segment.key); setOpenSegment(segment.key) }}
                      className="h-full min-w-[5px] border-r border-white/70 last:border-r-0"
                      style={{ width: `${Math.max(4, (segment.count / Math.max(1, segments.total_members)) * 100)}%`, background: colorOf(segment.key) }}
                    />
                  ))}
                </div>
                <div className="mt-2 flex flex-wrap gap-x-3.5 gap-y-1.5">
                  {segmentList.map((segment) => (
                    <button key={segment.key} type="button" onClick={() => { setSegmentKey(segment.key); setOpenSegment(segment.key) }} className="inline-flex items-center gap-1.5 text-[10.5px] text-[#536158]">
                      <span className="size-2 rounded-full" style={{ background: colorOf(segment.key) }} />{segment.name} <b className="tabular-nums text-[#1F2B24]">{segment.count}</b>
                    </button>
                  ))}
                </div>
                {segments.next_focus ? (
                  <div className="mt-3.5 flex items-start gap-2 rounded-[18px] bg-[#F4F8F3] px-3.5 py-3">
                    <span className="mt-[3px] grid size-5 shrink-0 place-items-center rounded-full bg-[#0F5132] text-[11px] font-bold text-white">1</span>
                    <p className="min-w-0 flex-1 text-[11.5px] leading-relaxed text-[#26352C]"><b className="text-[#14553A]">本周先做：</b>{segments.next_focus}</p>
                  </div>
                ) : null}
                <p className={`mt-2.5 flex items-center gap-1 text-[10px] ${smallMuted}`}><Clock3 className="size-3" /> {timeOf(segments.generated_at)} 更新 · 共 {segments.assigned_count}/{segments.total_members} 位已分层{segments.coverage_complete ? "" : " · 其余待人工确认"}</p>
              </div>

              <div className="space-y-2.5">
                {segmentList.map((segment) => {
                  const color = colorOf(segment.key)
                  const opened = openSegment === segment.key
                  const firstMembers = segment.member_ids.slice(0, 4)
                  const moreCount = segment.member_ids.length - firstMembers.length
                  return (
                    <article key={segment.key} className="overflow-hidden rounded-[22px] bg-white shadow-[0_8px_22px_rgba(24,45,32,0.055)]" style={{ borderLeft: `4px solid ${color}` }}>
                      <div className="flex items-start gap-2 px-4 pb-1.5 pt-3.5">
                        <button type="button" aria-expanded={opened} onClick={() => setOpenSegment(opened ? null : segment.key)} className="min-w-0 flex-1 text-left">
                          <span className="flex flex-wrap items-center gap-2">
                            <span className="text-[15px] font-semibold text-[#1F2B24]">{segment.name}</span>
                            <span className="inline-flex items-baseline gap-1 rounded-full bg-[#F7F5EF] px-2.5 py-0.5 text-[12px] font-semibold tabular-nums text-[#1F2B24]"><span style={{ color }}>{segment.count}</span><span className="text-[9.5px] font-normal text-[#6B7A70]"> 位</span></span>
                            <Pill tone={FOLLOW_TONE[segment.follow_up.should_follow_up] ?? "neutral"}>{segment.follow_up.should_follow_up}</Pill>
                          </span>
                          <span className="mt-1 block text-[11.5px] leading-relaxed text-[#4B5C50]">{segment.description}</span>
                          <span className="mt-2 flex flex-wrap items-center gap-x-3 gap-y-1 text-[10.5px]">
                            <span className="font-semibold text-[#8A5A1E]">{PRIORITY_TEXT[segment.priority] ?? "安排跟进"}</span>
                            {segment.follow_up.timing ? <span className="text-[#536158]">时机：{segment.follow_up.timing}</span> : null}
                            {segment.follow_up.channel ? <span className="text-[#536158]">渠道：{segment.follow_up.channel}</span> : null}
                          </span>
                        </button>
                        <button type="button" aria-label={opened ? "收起分层详情" : "展开分层详情"} onClick={() => setOpenSegment(opened ? null : segment.key)} className="mt-0.5 grid size-7 shrink-0 place-items-center rounded-full bg-[#F7F5EF] text-[#536158]">
                          {opened ? <ChevronUp className="size-4" /> : <ChevronDown className="size-4" />}
                        </button>
                      </div>
                      <div className="flex flex-wrap items-center gap-1.5 px-4 pb-3.5">
                        {firstMembers.map((id) => (
                          <button key={id} type="button" onClick={() => onOpenMember(String(id))} className="rounded-full bg-[#F7F5EF] px-2.5 py-1 text-[10px] text-[#3F5147]">
                            {memberById[String(id)]?.member || `会员 ${id}`}{memberById[String(id)] ? ` · 余额 ${money(memberById[String(id)]!.balance_cents)}` : ""}
                          </button>
                        ))}
                        {moreCount > 0 ? <button type="button" onClick={() => setOpenSegment(segment.key)} className="text-[10px] font-medium text-[#197A3B]">+{moreCount} 位 · 展开查看</button> : null}
                      </div>
                      {opened ? (
                        <div className="mx-4 mb-4 space-y-3 rounded-[18px] bg-[#FCFAF5] px-3.5 py-3">
                          <div>
                            <p className="text-[10px] font-semibold tracking-[0.08em] text-[#8A5A1E]">跟进策略</p>
                            <dl className="mt-1.5 space-y-1.5 text-[11.5px] leading-relaxed">
                              {[
                                ["时机", segment.follow_up.timing],
                                ["渠道", segment.follow_up.channel],
                                ["做法", segment.follow_up.approach],
                                ["不要做", segment.follow_up.avoid],
                              ].map(([label, value]) => (
                                <div key={label} className="flex gap-2.5"><dt className="w-[42px] shrink-0 text-[10px] text-[#9A7B4B]">{label}</dt><dd className="min-w-0 flex-1 text-[#5C4420]">{value || "—"}</dd></div>
                              ))}
                            </dl>
                          </div>
                          {segment.evidence ? <p className="rounded-xl bg-white/80 px-3 py-2 text-[10.5px] leading-relaxed text-[#5F6B61]"><b>分层依据：</b>{segment.evidence}</p> : null}
                          <div className="flex flex-wrap gap-1.5">
                            {segment.member_ids.map((id) => (
                              <button key={id} type="button" onClick={() => onOpenMember(String(id))} className="rounded-full bg-white px-2.5 py-1 text-[10.5px] text-[#3F5147] ring-1 ring-[#EDE7DA]">
                                {memberById[String(id)]?.member || `会员 ${id}`}
                              </button>
                            ))}
                          </div>
                          <div className="flex gap-2">
                            <button type="button" onClick={() => viewSegmentMembers(segmentKey === segment.key ? null : segment.key)} className={`h-9 flex-1 rounded-full px-3 text-[11px] font-semibold ${segmentKey === segment.key ? "bg-[#0F5132] text-white" : "bg-white text-[#197A3B] ring-1 ring-[#DCE8DF]"}`}>{segmentKey === segment.key ? "取消只看本层" : `只看这 ${segment.count} 位会员`}</button>
                          </div>
                        </div>
                      ) : null}
                    </article>
                  )
                })}
              </div>

              {segments.cautions?.length || segments.data_gaps?.length || segments.missing_member_ids?.length ? (
                <details className="rounded-[20px] border border-[#EFE7D8] bg-[#FFFCF6] px-3.5 py-2.5 text-[10.5px] leading-relaxed text-[#7B6A52]">
                  <summary className="cursor-pointer font-semibold text-[#8A6E42]">分层口径与数据说明</summary>
                  <div className="mt-2 space-y-1">
                    {segments.missing_member_ids?.length ? <p>· 待人工确认会员：{segments.missing_member_ids.map((id) => `会员 ${id}`).join("、")}（不会自动触达）</p> : null}
                    {segments.cautions?.map((line) => <p key={line}>· {line}</p>)}
                    {segments.data_gaps?.map((line) => <p key={line}>· 数据缺口：{line}</p>)}
                    <p>· 分层依据本店会员余额、消费、到店与卡类型整理；健康报告仅作服务参考，不决定是否跟进。请人工核对后联系，不自动外发。</p>
                  </div>
                </details>
              ) : null}
            </>
          ) : segments && !segmentList.length ? (
            <div className={`${panel} text-[12px] leading-relaxed ${muted}`}>本店暂无可分层的会员。</div>
          ) : null}
        </section>

        <div ref={memberListRef} className="scroll-mt-4">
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
          {segmentList.length ? (
            <div className="flex flex-wrap items-center gap-1.5">
              <button type="button" onClick={() => setSegmentKey(null)} className={`h-8 rounded-full px-3 text-[10.5px] font-medium ${segmentKey === null ? "bg-[#0F5132] text-white" : "bg-white text-[#445449] ring-1 ring-[#E5E9E3]"}`}>全部会员</button>
              {segmentList.map((segment) => (
                <button key={segment.key} type="button" onClick={() => setSegmentKey((current) => (current === segment.key ? null : segment.key))} className={`inline-flex h-8 items-center gap-1.5 rounded-full px-3 text-[10.5px] font-medium ${segmentKey === segment.key ? "bg-[#0F5132] text-white" : "bg-white text-[#445449] ring-1 ring-[#E5E9E3]"}`}>
                  <span className="size-1.5 rounded-full" style={{ background: colorOf(segment.key) }} />{segment.name} {segment.count}
                </button>
              ))}
              {chosenSegment ? <span className={`ml-auto text-[10px] ${smallMuted}`}>当前：{chosenSegment.name}</span> : null}
            </div>
          ) : null}
          {shown.length ? (
            <div className="space-y-3">
              {shown.map((item) => {
                const seg = segmentOf[String(item.id)]
                return (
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
                        <span className="mt-1.5 flex flex-wrap items-center gap-1.5">
                          {seg ? <span className="inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-[10.5px] font-semibold" style={{ background: `${seg.color}12`, color: seg.color }}><span className="size-1.5 rounded-full" style={{ background: seg.color }} />{seg.name}</span> : <span className={`rounded-full bg-[#F7F5EF] px-2.5 py-1 text-[10.5px] text-[#6B7A70]`}>待分层</span>}
                          <span className={`text-[11px] ${muted}`}>到店 {item.visit_days} 天 · 最近 {item.latest || "暂无消费记录"}</span>
                        </span>
                        <span className={`mt-1 block text-[10.5px] ${smallMuted}`}>编号 {item.id} · {item.phone_masked} · 生命周期 {item.stage_label}</span>
                      </span>
                      <ChevronRight className="size-5 shrink-0 text-[#7C8A7E]" />
                    </div>
                    <div className="mt-3 flex flex-wrap items-center gap-x-4 gap-y-1 border-t border-[#F2EFE7] pt-3 text-[11px]">
                      <span className="inline-flex items-center gap-1 font-semibold text-[#26352C]"><Wallet className="size-3.5 text-[#8A5A1E]" /> 余额 {money(item.balance_cents)}</span>
                      <span className="inline-flex items-center gap-1 text-[#4B5C50]">消费 {money(item.total_settled_cents)} · {item.bills} 笔</span>
                    </div>
                  </button>
                )
              })}
            </div>
          ) : (
            <EmptyState icon={<UserRound className="size-5" />} title="没有符合条件的会员" description="尝试切换分层或清空搜索；不会用演示会员填充。" />
          )}
          <div className="flex flex-wrap items-center justify-between gap-2 px-1">
            <p className={`text-[11px] leading-relaxed ${smallMuted}`}>查看会员详情、体质报告与会员分析已留审计；仅限本店、为服务目的使用，不得用于营销骚扰或差别定价。</p>
            {showLegacy ? <LegacyLink compact label="旧版会员与券" /> : null}
          </div>
        </CSection>
        </div>

        <div className="rounded-[24px] border border-[#D7E7DC] bg-[#F6FBF7] px-4 py-3.5 text-[11.5px] leading-relaxed text-[#34513F]">
          <p className="inline-flex items-center gap-1 font-semibold"><ShieldCheck className="size-3.5 text-[#197A3B]" /> 数据授权</p>
          <p className="mt-1">已获顾客同意，本店服务人员（店长/店员）可查看本店会员数据（含手机号、会员卡、余额、消费记录、偏好/服务记录、体质检测报告与会员分析）。查看会员详情、体质报告与会员分析均写入审计日志，会员名册、营收与体质概览读取也会留痕；仅限本店、不允许导出外传，不用于推送或新增诊断。</p>
        </div>

        <div className="flex items-center gap-1.5 px-1 text-[11px] text-[#6B7A70]">
          <Clock3 className="size-3.5" /> 数据截至 {timeOf(directory?.as_of, false)} · 本店全量会员接口
        </div>
      </div>
    </>
  )
}
