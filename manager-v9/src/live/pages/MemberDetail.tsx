import { ChevronRight, Clock3, CreditCard, PhoneCall, ReceiptText, ShieldAlert, ShieldCheck, Sparkles } from "lucide-react"
import { useEffect, useState } from "react"

import { CDetailHeader, CSection, CTabs, Pill, SoftNote } from "@/components/manager/c/CShell"
import type { MemberSection } from "@/components/manager/c/CShell"
import { managerApi, type ApiFollowups, type ApiInsightItem, type ApiMemberProfile } from "../api"
import { cardLabel, memberName, stageText } from "./Members"
import { dayOf, EmptyState, ErrorState, LegacyLink, money, muted, panel, smallMuted, timeOf } from "../ui"

const TABS: { key: MemberSection; label: string }[] = [
  { key: "business", label: "会员与消费" },
  { key: "followup", label: "跟进与回访" },
  { key: "report", label: "体质报告" },
]

export function LiveMemberDetail({
  memberId,
  insight,
  followups,
  initialSection = "business",
  onBack,
}: {
  memberId: string
  insight?: ApiInsightItem
  followups?: ApiFollowups
  initialSection?: MemberSection
  onBack: () => void
}) {
  const [section, setSection] = useState<MemberSection>(initialSection)
  const [profile, setProfile] = useState<ApiMemberProfile | null>(null)
  const [profileError, setProfileError] = useState("")
  const [loading, setLoading] = useState(true)
  const [reloadKey, setReloadKey] = useState(0)

  useEffect(() => {
    let alive = true
    setLoading(true)
    setProfileError("")
    managerApi
      .profile(memberId)
      .then((data) => {
        if (alive) setProfile(data)
      })
      .catch((error: unknown) => {
        if (alive) setProfileError(error instanceof Error ? error.message : "会员消费记录读取失败")
      })
      .finally(() => {
        if (alive) setLoading(false)
      })
    return () => {
      alive = false
    }
  }, [memberId, reloadKey])

  const displayName = insight ? memberName(insight) : `顾客 ${memberId}`
  const nameChar = displayName.startsWith("顾客") ? "顾" : displayName.slice(0, 1) || "顾"
  const items = profile?.items ?? []
  const totalCents = items.reduce((sum, item) => sum + (Number(item.settled_cents) || 0), 0)
  const memberFollowups = (followups?.items ?? []).filter((item) => String(item.member_id ?? "") === String(memberId) || String(item.id) === String(memberId))

  return (
    <>
      <CDetailHeader
        eyebrow={`会员 · 编号 ${memberId}`}
        title={displayName}
        meta={`${insight?.cards?.map((card) => cardLabel[card] ?? card).join(" / ") || "会员卡类型未返回"} · ${insight ? stageText(insight.stage) : "会员洞察"}`}
        onBack={onBack}
      />
      <div className="flex-1 space-y-6 px-5 pb-5 pt-4">
        <section className={`${panel} flex items-center gap-4`}>
          <span className="grid size-14 shrink-0 place-items-center rounded-full bg-gradient-to-br from-[#F4E6CF] to-[#E8D1AC] text-[18px] font-semibold text-[#6F5224]">
            {nameChar}
          </span>
          <div className="min-w-0 flex-1">
            <div className="flex flex-wrap items-center gap-2">
              <p className="text-[18px] font-semibold">{displayName}</p>
              {insight?.cards?.map((card) => (
                <Pill key={card} tone={card === "annual" ? "gold" : "green"}>{cardLabel[card] ?? card}</Pill>
              ))}
            </div>
            <p className={`mt-1 text-[12px] leading-relaxed ${muted}`}>
              到店 {insight?.visit_days ?? profile?.visit_days ?? 0} 天 · 最近到店 {insight?.latest || "暂无记录"}
            </p>
            <p className={`mt-0.5 text-[11px] ${smallMuted}`}>
              手机号、卡余额、权益等敏感字段本期不在此页展示；不推算、不用演示值替代。
            </p>
          </div>
        </section>

        <CTabs tabs={TABS} value={section} onChange={setSection} label="会员详情分段" />

        {section === "business" ? (
          <>
            <CSection title="本店消费记录" hint={profile ? `${profile.since} 至 ${profile.through}` : undefined}>
              {loading ? (
                <div className={`${panel} py-7 text-center text-[12px] ${muted}`}>正在读取本店消费记录…</div>
              ) : profileError ? (
                <ErrorState message={profileError} onRetry={() => setReloadKey((key) => key + 1)} />
              ) : items.length ? (
                <>
                  <div className={`${panel} flex items-center gap-5`}>
                    <div>
                      <p className="text-[11px] text-[#6B7A70]">本店累计消费</p>
                      <p className="mt-1 text-[26px] font-semibold leading-none tracking-[-0.03em] tabular-nums">{money(totalCents)}</p>
                    </div>
                    <div className="h-9 w-px bg-[#EEF1EC]" />
                    <div>
                      <p className="text-[11px] text-[#6B7A70]">本店到店</p>
                      <p className="mt-1 text-[26px] font-semibold leading-none tracking-[-0.03em] tabular-nums">{profile?.visit_days ?? 0} 天</p>
                    </div>
                  </div>
                  <div className="overflow-hidden rounded-[26px] bg-white shadow-[0_10px_26px_rgba(24,45,32,0.055)]">
                    {items.map((item, index) => (
                      <div key={`${item.occurred_at}-${index}`}>
                        {index > 0 ? <div className="mx-4 h-px bg-[#F2EFE7]" /> : null}
                        <div className="flex items-start gap-3.5 px-4 py-4">
                          <span className="grid size-10 shrink-0 place-items-center rounded-full bg-[#E6F1E9] text-[#197A3B]">
                            <ReceiptText className="size-[18px]" />
                          </span>
                          <div className="min-w-0 flex-1">
                            <div className="flex items-start justify-between gap-3">
                              <p className="text-[13px] font-semibold leading-snug">{item.projects?.map((project) => `${project.name}${project.quantity > 1 ? ` ×${project.quantity}` : ""}`).join("、") || "服务消费"}</p>
                              <span className="shrink-0 text-[14px] font-semibold tabular-nums">{money(item.settled_cents)}</span>
                            </div>
                            <p className={`mt-1 text-[11px] ${smallMuted}`}>{dayOf(item.occurred_at)} · {timeOf(item.occurred_at, false)} · 本店消费</p>
                          </div>
                        </div>
                      </div>
                    ))}
                  </div>
                </>
              ) : (
                <EmptyState icon={<ReceiptText className="size-5" />} title="近 90 天没有本店消费记录" description="会员资料存在，但本店消费记录接口返回 0 条；不用演示消费填充。" />
              )}
            </CSection>

            <CSection title="会员卡与余额">
              <div className={`${panel} flex items-start gap-3`}>
                <span className="grid size-10 shrink-0 place-items-center rounded-full bg-[#FBF0DE] text-[#8A5A1E]">
                  <CreditCard className="size-[18px]" />
                </span>
                <div>
                  <p className="text-[13px] font-semibold">仅展示接口已返回的卡类型</p>
                  <p className={`mt-1 text-[11.5px] leading-relaxed ${muted}`}>
                    {insight?.cards?.length ? `当前标签：${insight.cards.map((card) => cardLabel[card] ?? card).join("、")}。` : "当前接口未返回会员卡标签。"}
                    储值余额、权益次数、到期日等字段本期未在店长端接口返回，不显示推算值或假金额。
                  </p>
                  <LegacyLink compact label="查看旧版会员与券" />
                </div>
              </div>
            </CSection>
          </>
        ) : null}

        {section === "followup" ? (
          <>
            <CSection title="回访任务" hint={`${memberFollowups.length} 件`}>
              {memberFollowups.length ? (
                <div className="space-y-3">
                  {memberFollowups.map((item) => (
                    <div key={String(item.id)} className={`${panel} flex items-center gap-3`}>
                      <span className="grid size-10 shrink-0 place-items-center rounded-full bg-[#E6F1E9] text-[#197A3B]">
                        <PhoneCall className="size-[18px]" />
                      </span>
                      <div className="min-w-0 flex-1">
                        <p className="text-[13px] font-semibold">{String(item.title ?? "会员回访")}</p>
                        <p className={`mt-1 text-[11px] ${smallMuted}`}>{String(item.status ?? "待处理")}{item.due_at ? ` · 到期 ${dayOf(String(item.due_at))}` : ""}</p>
                      </div>
                    </div>
                  ))}
                </div>
              ) : (
                <EmptyState icon={<PhoneCall className="size-5" />} title="当前没有待回访任务" description="本店的回访任务列表为空。回访授权、电话联系与 AI 开场草稿仍在旧版会员跟进流程中，可安全处理。" action={<LegacyLink label="去旧版跟进" />} />
              )}
            </CSection>
            <SoftNote tone="gold">
              <span className="inline-flex items-center gap-1 font-semibold">
                <Sparkles className="size-3.5" /> AI 回访边界
              </span>
              <br />
              AI 只起草开场参考，不自动发送、不自动拨号；发送前必须由店长核对。顾客要求不再联系时必须立即停止，且不换渠道重试。
            </SoftNote>
          </>
        ) : null}

        {section === "report" ? (
          <>
            <EmptyState
              icon={<ShieldAlert className="size-5" />}
              title="会员体质报告暂未对店长端开放"
              description="本期没有接入店长查看会员 14 项风险/报告原文的授权与接口；不会用演示报告或推测数据填充。该模块需单独同意、字段契约、内容与安全评审后再开放。"
            />
            <SoftNote tone="gold">
              <span className="inline-flex items-center gap-1 font-semibold">
                <ShieldCheck className="size-3.5" /> 健康数据边界
              </span>
              <br />
              报告属于敏感个人信息。服务参考授权 ≠ 回访联系授权 ≠ 原文查看权限；顾客本人报告查看也不能复用到店长端。未获独立授权前，健康内容不进入电话话术、营销或定价。
            </SoftNote>
            <div className="flex justify-end px-1">
              <LegacyLink compact label="旧版会员资料（不含报告）" />
            </div>
          </>
        ) : null}

        <div className="flex items-center gap-1.5 px-1 text-[11px] text-[#6B7A70]">
          <Clock3 className="size-3.5" /> 消费窗口 {profile ? `${profile.since} 至 ${profile.through}` : "读取中"} · 数据以会员接口为准
        </div>
      </div>
    </>
  )
}
