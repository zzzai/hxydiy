import { useMemo, useState } from "react"
import {
  ArrowRight,
  CalendarClock,
  CalendarDays,
  CheckCircle2,
  ChevronRight,
  CircleAlert,
  ClipboardCheck,
  Clock3,
  FileText,
  MessageCircle,
  ReceiptText,
  Search,
  ShieldCheck,
  Sparkles,
  UserRound,
  Wallet,
} from "lucide-react"

import { CPageHeader, CDetailHeader, CSection, CTabs, SoftNote, type MemberSection } from "@/components/manager/c/CShell"
import { MEMBER_STORY } from "@/components/manager/c/CMemberStory"
import { MemberWellnessSection } from "@/components/manager/c/CWellness"
import { RETURN_SCRIPTS } from "@/components/manager/c/CWellnessData"
import { MEMBERS } from "@/components/manager/pages/Members"
import type { Member } from "@/components/manager/pages/Members"

const FILTERS = ["全部", "待回访", "卡到期", "沉睡"] as const
const FILTER_COUNTS: Record<(typeof FILTERS)[number], number> = { 全部: 153, 待回访: 12, 卡到期: 5, 沉睡: 9 }

const AVATAR: Record<string, string> = {
  zhang: "bg-gradient-to-br from-[#F4E6CF] to-[#E8D1AC] text-[#7A5A26]",
  zhao: "bg-gradient-to-br from-[#DCEFE2] to-[#BFE0CC] text-[#0F5132]",
  wang: "bg-gradient-to-br from-[#E3ECF6] to-[#C9DCF0] text-[#2F5C7E]",
}

const TAG_TONE: Record<Member["tags"][number]["tone"], string> = {
  green: "bg-[#E6F1E9] text-[#0F5132]",
  warn: "bg-[#FBF0DE] text-[#8F6320]",
  danger: "bg-[#FBEAE3] text-[#B85337]",
}

const CARD_TONE: Record<string, string> = {
  annual: "bg-[#E6F1E9] text-[#0F5132]",
  stored: "bg-[#FBF0DE] text-[#8F6320]",
}

const METHOD_TONE: Record<string, string> = {
  年卡会员价: "bg-[#E6F1E9] text-[#0F5132]",
  年卡权益: "bg-[#E6F1E9] text-[#0F5132]",
  储值卡: "bg-[#FBF0DE] text-[#8F6320]",
  到店付: "bg-[#F3EEE4] text-[#7A6F5D]",
}

export function CMembers({
  onAI,
  showToast,
  onOpenMember,
  doNotContact,
}: {
  onAI: () => void
  showToast: (message: string) => void
  onOpenMember: (id: string, section?: MemberSection) => void
  doNotContact: Record<string, boolean>
}) {
  const [filter, setFilter] = useState<(typeof FILTERS)[number]>("全部")
  const list = useMemo(() => (filter === "全部" ? MEMBERS : MEMBERS.filter((member) => member.filter === filter)), [filter])
  const greetings = [
    { id: "zhang", initial: "张", name: "张女士", reason: "30 天未到店，年卡年度权益可用；上次体验不错，轻回访就好", avatar: "bg-white/80 text-[#7A5A26]" },
    { id: "zhao", initial: "赵", name: "赵敏", reason: "会员卡 12-22 到期，余额 ¥5,200，提前提醒", avatar: "bg-white/80 text-[#0F5132]" },
  ].filter((item) => !doNotContact[item.id])

  return (
    <>
      <CPageHeader
        eyebrow="顾客"
        title="会员"
        meta="本店 153 位会员 · 脱敏演示"
        onAI={onAI}
        onAvatar={() => showToast("我的：个人资料 / 权限（演示）")}
      />
      <div className="flex-1 space-y-6 px-5 pb-5 pt-5">
        <section className="relative overflow-hidden rounded-[28px] bg-gradient-to-br from-[#FBF1E2] via-[#FAEEDB] to-[#F4E3C8] p-5 shadow-[0_14px_34px_rgba(140,98,36,0.10)]">
          <div className="pointer-events-none absolute -right-12 -top-16 size-44 rounded-full border border-white/50" />
          <div className="relative flex items-center justify-between">
            <span className="inline-flex items-center gap-1.5 rounded-full bg-white/70 px-3 py-1.5 text-[11px] font-semibold text-[#8F6320]">
              <Sparkles className="size-3.5" />
              今天可以问候的人
            </span>
            <span className="text-[10.5px] text-[#9A7B4B]">AI 建议 · 演示</span>
          </div>
          <div className="relative mt-4 space-y-2.5">
            {greetings.length === 0 ? (
              <p className="rounded-2xl bg-white/65 px-3.5 py-3 text-[11.5px] leading-relaxed text-[#8A6E42]">
                当前没有新的问候建议；已按顾客要求停止联系的会员不会出现在这里。
              </p>
            ) : null}
            {greetings.map((item) => (
              <button
                key={item.id}
                type="button"
                onClick={() => onOpenMember(item.id, "followup")}
                className="flex w-full items-center gap-3 rounded-2xl bg-white/65 px-3 py-3 text-left transition-colors hover:bg-white/85"
              >
                <span className={`grid size-10 shrink-0 place-items-center rounded-full text-[14px] font-semibold ${item.avatar}`}>{item.initial}</span>
                <span className="min-w-0 flex-1">
                  <span className="block text-[13.5px] font-semibold text-[#4A3414]">{item.name}</span>
                  <span className="mt-0.5 block text-[11.5px] leading-relaxed text-[#8A6E42]">{item.reason}</span>
                </span>
                <ArrowRight className="size-4 shrink-0 text-[#B07A2E]" />
              </button>
            ))}
          </div>
        </section>

        <div className="space-y-3">
          <button
            type="button"
            onClick={() => showToast("搜索：手机号 / 卡号 / 姓名（本店权限内）")}
            className="flex h-12 w-full items-center gap-2.5 rounded-full bg-white px-4 text-[12.5px] text-[#8A978D] shadow-[0_8px_22px_rgba(24,45,32,0.05)]"
          >
            <Search className="size-[17px] text-[#8A978D]" />
            手机号 / 卡号 / 姓名（本店）
          </button>

          <div className="no-scrollbar -mx-5 flex gap-2 overflow-x-auto px-5 pb-1">
            {FILTERS.map((item) => {
              const active = filter === item
              return (
                <button
                  key={item}
                  type="button"
                  onClick={() => setFilter(item)}
                  aria-pressed={active}
                  className={`inline-flex h-9 shrink-0 items-center gap-1.5 rounded-full px-3.5 text-[12px] font-medium transition-colors ${
                    active ? "bg-[#0F5132] text-white shadow-[0_5px_12px_rgba(15,81,50,0.22)]" : "bg-white text-[#77857A]"
                  }`}
                >
                  {item}
                  <span className={`text-[10.5px] ${active ? "text-white/65" : "text-[#A3AEA5]"}`}>{FILTER_COUNTS[item]}</span>
                </button>
              )
            })}
          </div>
        </div>

        <CSection title="本店会员" hint={`${list.length} 位示例`}>
          <div className="space-y-3">
            {list.length === 0 ? (
              <div className="rounded-[24px] bg-white px-4 py-8 text-center text-[12px] text-[#8A978D]">当前筛选下没有示例会员</div>
            ) : (
              list.map((member) => (
                <button
                  key={member.id}
                  type="button"
                  onClick={() => onOpenMember(member.id)}
                  className="flex w-full items-center gap-3.5 rounded-[24px] bg-white p-4 text-left shadow-[0_10px_26px_rgba(24,45,32,0.055)] transition-transform active:scale-[0.985] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#197A3B]"
                >
                  <span className={`grid size-[46px] shrink-0 place-items-center rounded-full text-[16px] font-semibold ${AVATAR[member.id] ?? "bg-[#EFE8DA] text-[#7A6F5D]"}`}>
                    {member.initial}
                  </span>
                  <span className="min-w-0 flex-1">
                    <span className="flex items-center gap-1.5">
                      <span className="text-[15.5px] font-semibold tracking-[-0.01em]">{member.name}</span>
                      <span className="rounded-full bg-[#FBF0DE] px-2 py-0.5 text-[9.5px] font-semibold text-[#8F6320]">{member.card}</span>
                    </span>
                    <span className="mt-1 block text-[11.5px] leading-relaxed text-[#6B7A70]">
                      上次到店 {member.lastVisit} · 到店 {member.visits} · 周期{member.cycle}
                    </span>
                    <span className="mt-0.5 block text-[10.5px] font-medium text-[#64796B]">
                      {MEMBER_STORY[member.id]?.card.summary ?? member.card}
                    </span>
                    <span className="mt-2 flex flex-wrap gap-1.5">
                      {member.tags.map((tag) => (
                        <span key={tag.label} className={`rounded-full px-2 py-0.5 text-[9.5px] font-medium ${TAG_TONE[tag.tone]}`}>
                          {tag.label}
                        </span>
                      ))}
                    </span>
                  </span>
                  <ChevronRight className="size-5 shrink-0 text-[#C4CEC6]" />
                </button>
              ))
            )}
          </div>
        </CSection>

        <SoftNote>
          <span className="inline-flex items-center gap-1 font-medium">
            <ShieldCheck className="size-3.5 text-[#197A3B]" />
            关于顾客信息
          </span>
          <br />
          默认聚合优先；敏感身体记录不在列表展示；详情按授权与门店范围；体测风险不是医学诊断；不做自动营销或歧视性定价。
        </SoftNote>

        <SoftNote tone="gold">
          <b className="font-semibold">数据现状：</b>个人消费明确归属 30.0% / 24.7%（两店，2026-12-14），团购身份样本不足；顾客级 AI 判断受限，缺失数据不补猜。
        </SoftNote>
      </div>
    </>
  )
}

export function CMemberUnavailable({
  onBack,
  onAI,
}: {
  onBack: () => void
  onAI: () => void
}) {
  return (
    <>
      <CDetailHeader eyebrow="会员" title="会员资料不可用" meta="未找到该会员，或本店暂无查看权限" onBack={onBack} onAI={onAI} />
      <div className="flex-1 px-5 pb-7 pt-5">
        <div className="rounded-[28px] bg-white p-6 shadow-[0_12px_30px_rgba(24,45,32,0.06)]">
          <span className="grid size-11 place-items-center rounded-full bg-[#F3EEE4] text-[#7A6F5D]">
            <CircleAlert className="size-[19px]" />
          </span>
          <h2 className="mt-4 text-[19px] font-semibold tracking-[-0.02em]">请从会员列表重新进入</h2>
          <p className="mt-1.5 text-[12px] leading-relaxed text-[#6B7A70]">
            会员 ID 不存在、已失效或不在当前门店范围。本页不会展示其他会员的会员卡、消费、画像或 AI 判断。
          </p>
          <button
            type="button"
            onClick={onBack}
            className="mt-4 inline-flex h-11 items-center gap-1.5 rounded-full bg-[#0F5132] px-5 text-[12.5px] font-semibold text-white"
          >
            返回上一页
          </button>
        </div>
      </div>
    </>
  )
}

export function CMemberDetail({
  member,
  onBack,
  onAI,
  onAskAI,
  showToast,
  onOpenReturnDraft,
  initialSection = "business",
  doNotContact = false,
}: {
  member: Member
  onBack: () => void
  onAI: () => void
  onAskAI: () => void
  showToast: (message: string) => void
  onOpenReturnDraft: () => void
  initialSection?: MemberSection
  doNotContact?: boolean
}) {
  const [section, setSection] = useState<MemberSection>(initialSection)
  const story = MEMBER_STORY[member.id]
  const script = RETURN_SCRIPTS[member.id]
  if (!story || !script) return <CMemberUnavailable onBack={onBack} onAI={onAI} />
  const TABS: { key: MemberSection; label: string }[] = [
    { key: "business", label: "会员与消费" },
    { key: "followup", label: "跟进与 AI" },
    { key: "report", label: "体质报告" },
  ]

  return (
    <>
      <CDetailHeader
        eyebrow="会员"
        title={member.name}
        meta={`${story.card.typeLabel} · ${story.card.planName} · 演示`}
        onBack={onBack}
        onAI={onAI}
      />
      <div className="flex-1 space-y-4 px-5 pb-7 pt-4">
        {/* Compact identity header */}
        <section className="relative overflow-hidden rounded-[28px] bg-[#0F5132] p-5 text-white shadow-[0_18px_40px_rgba(15,81,50,0.26)]">
          <div className="pointer-events-none absolute inset-0 bg-[radial-gradient(120%_90%_at_100%_0%,rgba(224,186,116,0.32)_0%,transparent_56%)]" />
          <div className="pointer-events-none absolute -right-12 -top-14 size-44 rounded-full border border-white/10" />
          <div className="relative flex items-center gap-3.5">
            <span className={`grid size-[58px] shrink-0 place-items-center rounded-full text-[21px] font-semibold ${AVATAR[member.id] ?? "bg-white/15 text-white"}`}>
              {member.initial}
            </span>
            <div className="min-w-0">
              <div className="flex flex-wrap items-center gap-2">
                <h2 className="text-[23px] font-semibold leading-tight tracking-[-0.02em]">{member.name}</h2>
                <span className="rounded-full bg-white/15 px-2 py-0.5 text-[10px] font-medium text-white/90">{story.card.typeLabel}</span>
              </div>
              <p className="mt-1 text-[11.5px] text-white/65">{story.card.planName} · {story.card.expiry}</p>
              <div className="mt-2.5 flex flex-wrap gap-1.5 text-[10px] text-white/75">
                <span className="rounded-full bg-white/10 px-2.5 py-1">最近到店 {member.lastVisit}</span>
                <span className="rounded-full bg-white/10 px-2.5 py-1">到店 {member.visits}</span>
                <span className="rounded-full bg-white/10 px-2.5 py-1">{member.stage}</span>
              </div>
            </div>
          </div>
        </section>

        {/* Section tabs: page is intentionally short; three focused views */}
        <CTabs tabs={TABS} value={section} onChange={setSection} label="会员详情分段" />

        {section === "business" ? (
          <div className="space-y-5">
            <CSection title="会员卡与余额" hint={story.card.planName}>
              <div className="rounded-[26px] bg-white p-5 shadow-[0_10px_26px_rgba(24,45,32,0.055)]">
                <div className="flex items-start justify-between gap-3">
                  <div className="min-w-0">
                    <p className="text-[10.5px] text-[#8A978D]">会员类型</p>
                    <div className="mt-1.5 flex flex-wrap items-center gap-2">
                      <p className="text-[23px] font-semibold leading-none tracking-[-0.02em]">{story.card.typeLabel}</p>
                      <span className={`rounded-full px-2.5 py-1 text-[10px] font-semibold ${CARD_TONE[story.card.kind]}`}>{story.card.planName}</span>
                    </div>
                    <p className="mt-2 flex items-center gap-1.5 text-[10.5px] text-[#8A978D]">
                      <CalendarDays className="size-3" />
                      {story.card.expiry}
                    </p>
                  </div>
                  <div className="shrink-0 text-right">
                    <p className="text-[10px] text-[#8A978D]">{story.card.primary.label}</p>
                    <p className="mt-1 text-[24px] font-semibold leading-none tracking-[-0.03em] tabular-nums">{story.card.primary.value}</p>
                  </div>
                </div>
                <div className="mt-4 grid grid-cols-3 gap-2 rounded-[20px] bg-[#FAF7F0] p-3">
                  {story.card.metrics.map((metric) => (
                    <div key={metric.label} className="text-center">
                      <p className="text-[9.5px] text-[#8A978D]">{metric.label}</p>
                      <p className="mt-1 text-[14px] font-semibold leading-none tabular-nums">{metric.value}</p>
                      {metric.hint ? <p className="mt-1 text-[9px] text-[#B0A99B]">{metric.hint}</p> : null}
                    </div>
                  ))}
                </div>
                <div className="mt-3 flex items-start gap-2 rounded-2xl bg-[#F3F8F4] px-3.5 py-3 text-[10px] leading-relaxed text-[#587063]">
                  <Wallet className="mt-0.5 size-3.5 shrink-0 text-[#197A3B]" />
                  <span>{story.card.note}</span>
                </div>
              </div>
            </CSection>

            <CSection title="消费记录" hint={`近 ${story.consumption.length} 笔 · 演示`} action="查看全部" onAction={() => showToast("全部消费记录（演示）")}>
              <div className="rounded-[26px] bg-white p-4 shadow-[0_10px_26px_rgba(24,45,32,0.055)]">
                <div className="space-y-3.5">
                  {story.consumption.map((item, index) => (
                    <div key={`${item.date}-${item.title}`} className={`flex items-start gap-3 ${index > 0 ? "border-t border-[#F3EFE6] pt-3.5" : ""}`}>
                      <div className="w-[38px] shrink-0 pt-0.5">
                        <p className="text-[11.5px] font-semibold tabular-nums text-[#4E5F53]">{item.date}</p>
                      </div>
                      <div className="min-w-0 flex-1">
                        <p className="text-[12.5px] font-medium leading-snug text-[#35473B]">{item.title}</p>
                        <p className="mt-0.5 text-[10.5px] leading-relaxed text-[#8A978D]">{item.detail}</p>
                        <span className={`mt-1.5 inline-flex rounded-full px-2 py-0.5 text-[9px] font-medium ${METHOD_TONE[item.method]}`}>{item.method}</span>
                      </div>
                      <p className={`shrink-0 pt-0.5 text-right text-[12px] font-semibold tabular-nums ${item.amount.startsWith("−") || item.amount.startsWith("-") ? "text-[#8F6320]" : "text-[#197A3B]"}`}>{item.amount}</p>
                    </div>
                  ))}
                </div>
                <p className="mt-3.5 flex items-start gap-1.5 text-[9.5px] leading-relaxed text-[#9A9F93]">
                  <ReceiptText className="mt-[1px] size-3 shrink-0" />
                  仅展示近 3 笔；金额 / 次数 / 余额以会员卡与消费流水为准（演示）。不展示其他顾客消费。
                </p>
              </div>
            </CSection>

            <CSection title="已确认偏好" hint={member.preferencePending ? "含 1 项待确认" : undefined}>
              <div className="rounded-[24px] bg-white p-4 shadow-[0_10px_26px_rgba(24,45,32,0.055)]">
                <div className="flex flex-wrap gap-2">
                  {member.preferences.map((item) => (
                    <span key={item} className="rounded-full bg-[#E6F1E9] px-3 py-1.5 text-[11.5px] font-medium text-[#0F5132]">
                      {item}
                    </span>
                  ))}
                </div>
                {member.preferencePending ? (
                  <div className="mt-3 flex items-start gap-2 rounded-2xl bg-[#FBF0DE] px-3.5 py-3 text-[10.5px] leading-relaxed text-[#7A5A2B]">
                    <CircleAlert className="mt-0.5 size-3.5 shrink-0 text-[#B07A2E]" />
                    <span>{member.preferencePending}；未确认前只作参考，不当事实使用。</span>
                  </div>
                ) : null}
                <p className="mt-3 text-[10px] leading-relaxed text-[#8A978D]">仅展示本店、已授权字段；画像更正走顾客确认流程，店长端不直接修改。</p>
              </div>
            </CSection>

            <CSection title="服务记录与反馈" hint={`${member.timeline.length} 次`}>
              <div className="rounded-[24px] bg-white p-4 shadow-[0_10px_26px_rgba(24,45,32,0.055)]">
                <ol className="space-y-3.5">
                  {member.timeline.map((item, index) => (
                    <li key={item.date + item.title} className={`flex items-start gap-3 ${index > 0 ? "border-t border-[#F3EFE6] pt-3.5" : ""}`}>
                      <span className="w-[40px] shrink-0 pt-0.5 text-[11px] font-semibold tabular-nums text-[#6B7A70]">{item.date}</span>
                      <div className="min-w-0 flex-1">
                        <p className="text-[12.5px] font-medium leading-snug text-[#35473B]">{item.title}</p>
                        <p className="mt-0.5 text-[10px] text-[#8A978D]">技师 {item.staff}</p>
                        {item.note ? <p className="mt-1.5 rounded-xl bg-[#FAF7F0] px-3 py-2 text-[10.5px] leading-relaxed text-[#6B7A70]">“{item.note}”</p> : null}
                      </div>
                    </li>
                  ))}
                </ol>
              </div>
            </CSection>
          </div>
        ) : null}

        {section === "followup" ? (
          <div className="space-y-5">
            {doNotContact ? (
              <section className="rounded-[28px] bg-white p-5 shadow-[0_10px_26px_rgba(24,45,32,0.055)]">
                <div className="flex items-start gap-3">
                  <span className="grid size-11 shrink-0 place-items-center rounded-full bg-[#F3EEE4] text-[#7A6F5D]">
                    <ShieldCheck className="size-[19px]" />
                  </span>
                  <div className="min-w-0">
                    <div className="flex flex-wrap items-center gap-2">
                      <h2 className="text-[18px] font-semibold tracking-[-0.01em]">已按顾客要求停止联系</h2>
                      <span className="rounded-full bg-[#F3EEE4] px-2.5 py-1 text-[10px] font-semibold text-[#7A6F5D]">停止回访</span>
                    </div>
                    <p className="mt-1.5 text-[11.5px] leading-relaxed text-[#6B7A70]">
                      不再生成回访草稿、提醒或 AI 话术；电话、到店、企微等任何渠道都不再主动联系。
                    </p>
                    <p className="mt-2 rounded-2xl bg-[#FAF7F0] px-3.5 py-3 text-[10.5px] leading-relaxed text-[#7A5A2B]">
                      顾客主动到店或来电时，可由店长人工接待；不恢复自动回访。服务记录与报告授权（如仍有效）仍可查看。
                    </p>
                  </div>
                </div>
              </section>
            ) : (
            <section className="relative overflow-hidden rounded-[28px] bg-gradient-to-br from-[#FBF1E2] via-[#FAEEDB] to-[#F4E3C8] p-5 shadow-[0_14px_34px_rgba(140,98,36,0.10)]">
              <div className="flex items-center justify-between gap-2">
                <span className="inline-flex items-center gap-1.5 rounded-full bg-white/70 px-3 py-1.5 text-[11px] font-semibold text-[#8F6320]">
                  <Sparkles className="size-3.5" />
                  AI 会员判断
                </span>
                <span className="text-[10.5px] text-[#9A7B4B]">目标态 · 演示</span>
              </div>
              <div className="mt-3.5 flex items-start justify-between gap-2">
                <div className="min-w-0">
                  <p className="text-[10.5px] font-medium tracking-[0.08em] text-[#9A7B4B]">是否需要跟进</p>
                  <h2 className="mt-1 text-[19px] font-semibold leading-snug tracking-[-0.02em] text-[#3F2C10]">{story.followup.decision}</h2>
                </div>
                <span className="inline-flex shrink-0 items-center gap-1 rounded-full bg-[#0F5132] px-2.5 py-1.5 text-[10px] font-semibold text-white">
                  <CheckCircle2 className="size-3" />
                  {story.followup.need}
                </span>
              </div>
              <p className="mt-1.5 text-[10.5px] leading-relaxed text-[#8A6E42]">
                先按规则看卡到期、到店间隔、剩余权益与回访约定，再由 AI 解释并起草话术；已授权报告只作到店服务参考，不决定是否跟进，也不是诊断。
              </p>

              <div className="mt-4">
                <p className="text-[10.5px] font-semibold tracking-[0.08em] text-[#9A7B4B]">AI 分析</p>
                <div className="mt-2 space-y-2">
                  {story.followup.points.map((point) => (
                    <div key={point.label} className="rounded-2xl bg-white/55 px-3.5 py-3">
                      <p className="text-[10px] font-semibold text-[#8F6320]">{point.label}</p>
                      <p className="mt-1 text-[11.5px] leading-relaxed text-[#5C4420]">{point.text}</p>
                    </div>
                  ))}
                </div>
              </div>

              <div className="mt-3.5 rounded-2xl bg-white/55 px-3.5 py-3.5">
                <p className="text-[10.5px] font-semibold tracking-[0.08em] text-[#9A7B4B]">跟进策略</p>
                <dl className="mt-2.5 space-y-2 text-[11px] leading-relaxed">
                  {[
                    ["时机", story.followup.strategy.timing],
                    ["渠道", story.followup.strategy.channel],
                    ["做法", story.followup.strategy.approach],
                    ["不要做", story.followup.strategy.avoid],
                  ].map(([label, text]) => (
                    <div key={label} className="flex gap-2.5">
                      <dt className="w-[38px] shrink-0 text-[10px] text-[#9A7B4B]">{label}</dt>
                      <dd className="min-w-0 flex-1 text-[#5C4420]">{text}</dd>
                    </div>
                  ))}
                </dl>
              </div>

              <div className="mt-3.5 rounded-[22px] bg-white/75 p-4">
                <div className="flex items-center justify-between gap-2">
                  <p className="text-[10.5px] font-semibold tracking-[0.08em] text-[#9A7B4B]">AI 话术 · 开场参考</p>
                  <span className="text-[9.5px] text-[#9A7B4B]">可用 · 可改</span>
                </div>
                <p className="mt-2 text-[12px] leading-relaxed text-[#4A3414]">“{script.opening}”</p>
                <p className="mt-2 text-[11px] leading-relaxed text-[#7A5A2B]">接着问：“{script.question}”</p>
                <div className="mt-3 flex flex-wrap items-center gap-2">
                  <button
                    type="button"
                    onClick={onOpenReturnDraft}
                    className="inline-flex h-10 items-center gap-1.5 rounded-full bg-[#0F5132] px-4 text-[11.5px] font-semibold text-white transition-transform active:scale-[0.97] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#197A3B]"
                  >
                    <MessageCircle className="size-3.5" />
                    打开 AI 回访草稿
                  </button>
              <button
                type="button"
                onClick={() => {
                  const text = `${script.opening}
${script.question}`
                  if (!navigator.clipboard?.writeText) {
                    showToast("当前环境不支持自动复制，请手动选择文字")
                    return
                  }
                  navigator.clipboard
                    .writeText(text)
                    .then(() => showToast("已复制开场话术，发送/联系前请核对"))
                    .catch(() => showToast("复制失败，请手动选择文字复制"))
                }}
                className="inline-flex h-10 items-center gap-1.5 rounded-full bg-white/70 px-4 text-[11.5px] font-semibold text-[#7A5A2B]"
              >
                    <ClipboardCheck className="size-3.5" />
                    复制话术
                  </button>
                  <button type="button" onClick={onAskAI} className="inline-flex h-10 items-center gap-1.5 px-2 text-[11px] font-medium text-[#8F6320]">
                    <Sparkles className="size-3.5" />
                    问 AI 更多
                  </button>
                </div>
                <p className="mt-2.5 text-[9.5px] leading-relaxed text-[#9A7B4B]">
                  话术只用服务事实与偏好；不报报告病名、不承诺疗效。获准渠道：电话 / 到店当面沟通；不自动发送或拨号。
                </p>
              </div>

              <p className="mt-3 rounded-2xl bg-white/60 px-3.5 py-3 text-[10px] leading-relaxed text-[#8A6E42]">{story.followup.evidence}</p>
              <div className="mt-2.5 flex items-start gap-2 text-[9.5px] leading-relaxed text-[#9A7B4B]">
                <CircleAlert className="mt-0.5 size-3 shrink-0" />
                <span>是否跟进由到期、权益、到店节奏与服务约定决定；报告风险不触发跟进。若顾客要求不再联系，立即停止所有回访且不生成话术。AI 判断只是演示辅助，请核对原始记录与顾客当下感受；不用于歧视性定价、健康营销或自动处罚。</span>
              </div>
            </section>
            )}

            <CSection title="隐私与授权">
              <div className="space-y-4 rounded-[24px] bg-white p-5 shadow-[0_10px_26px_rgba(24,45,32,0.055)]">
                {[
                  { icon: ShieldCheck, text: "体测风险字段只作服务提示，不是医学诊断；AI 不据此推断疾病、不做疗效承诺。" },
                  { icon: CalendarClock, text: "数据更新 10:47 · 来源：到店记录 / 会员卡 / 服务参考 / 检测方报告（仅授权后）。访问与导出留痕审计。" },
                  { icon: FileText, text: "敏感身体记录、完整手机号、健康报告全文默认不进列表、不默认送入模型。" },
                  { icon: Wallet, text: "会员卡类型、储值/次数余额与消费记录为演示；金额、次数与有效期以会员卡和消费流水为准。AI 判断与话术不自动执行。" },
                ].map(({ icon: Icon, text }) => (
                  <div key={text} className="flex items-start gap-2.5">
                    <span className="grid size-8 shrink-0 place-items-center rounded-full bg-[#F3EEE4] text-[#7A6F5D]">
                      <Icon className="size-4" />
                    </span>
                    <p className="pt-1 text-[11.5px] leading-relaxed text-[#6B7A70]">{text}</p>
                  </div>
                ))}
              </div>
            </CSection>

            <div className="grid grid-cols-2 gap-3">
              <button
                type="button"
                onClick={() => showToast("回访记录（演示）")}
                className="inline-flex h-12 items-center justify-center gap-2 rounded-full bg-white text-[12.5px] font-semibold text-[#3F5245] shadow-[0_8px_22px_rgba(24,45,32,0.06)]"
              >
                <Clock3 className="size-4 text-[#197A3B]" />
                回访记录
              </button>
              <button
                type="button"
                onClick={() => showToast("查看授权记录（演示）")}
                className="inline-flex h-12 items-center justify-center gap-2 rounded-full bg-white text-[12.5px] font-semibold text-[#3F5245] shadow-[0_8px_22px_rgba(24,45,32,0.06)]"
              >
                <UserRound className="size-4 text-[#197A3B]" />
                授权记录
              </button>
            </div>

            <SoftNote>
              演示数据 · 仅用于验证信息层级与交互。真实会员数据须通过现有会员 / 画像接口按门店权限读取，本实验室未接后端。
            </SoftNote>
          </div>
        ) : null}

        {section === "report" ? (
          <div className="space-y-5">
            <MemberWellnessSection memberId={member.id} memberName={member.name} showToast={showToast} />
          </div>
        ) : null}
      </div>
    </>
  )
}
