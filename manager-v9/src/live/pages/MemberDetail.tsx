import {
  Activity,
  ArrowUpRight,
  Bot,
  ChevronRight,
  Clock3,
  CreditCard,
  FileHeart,
  HeartPulse,
  ListChecks,
  LoaderCircle,
  MessageCircle,
  Phone,
  ReceiptText,
  RefreshCw,
  ShieldCheck,
  Sparkles,
  Star,
  Wallet,
} from "lucide-react"
import { useEffect, useState } from "react"

import { CDetailHeader, CSection, CTabs, Pill, SoftNote } from "@/components/manager/c/CShell"
import type { MemberSection } from "@/components/manager/c/CShell"
import {
  managerApi,
  type ApiAiMemberAnalysis,
  type ApiInsights,
  type ApiMemberRecord,
  type ApiTcmDetail,
  type ApiTcmList,
} from "../api"
import { dayOf, EmptyState, ErrorState, money, muted, panel, smallMuted, timeOf } from "../ui"
import { cardLabel } from "./Members"

const TABS: { key: MemberSection; label: string }[] = [
  { key: "business", label: "会员与消费" },
  { key: "followup", label: "跟进与 AI" },
  { key: "report", label: "体质报告" },
]

const BENEFIT_STATUS: Record<string, string> = { available: "可使用", used: "已使用", revoked: "已撤回", expired: "已过期" }
const TASK_STATUS: Record<string, string> = { pending: "待处理", assigned: "已分配", scheduled: "待回访", completed: "已完成", cancelled: "已取消", stopped: "已停止" }

function readable(value: unknown): string {
  if (value === null || value === undefined) return "—"
  if (typeof value === "string" || typeof value === "number" || typeof value === "boolean") return String(value)
  try {
    return JSON.stringify(value)
  } catch {
    return "已记录"
  }
}

function preferenceEntries(record: ApiMemberRecord): Array<{ label: string; value: string }> {
  const entries: Array<{ label: string; value: string }> = []
  for (const row of record.preferences) {
    const value = row.profile_value
    if (value && typeof value === "object" && !Array.isArray(value)) {
      for (const [key, item] of Object.entries(value as Record<string, unknown>)) {
        entries.push({ label: key, value: readable(item) })
      }
    } else {
      entries.push({ label: row.profile_value_key || row.profile_code, value: readable(value) })
    }
  }
  return entries
}

export function LiveMemberDetail({
  memberId,
  initialSection = "business",
  onBack,
  onAI,
}: {
  memberId: string
  initialSection?: MemberSection
  onBack: () => void
  onAI?: () => void
}) {
  const [section, setSection] = useState<MemberSection>(initialSection)
  const [record, setRecord] = useState<ApiMemberRecord | null>(null)
  const [tcmList, setTcmList] = useState<ApiTcmList | null>(null)
  const [tcmDetail, setTcmDetail] = useState<ApiTcmDetail | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState("")
  const [reloadKey, setReloadKey] = useState(0)
  const [reportLoading, setReportLoading] = useState(false)
  const [reportError, setReportError] = useState("")
  const [ai, setAi] = useState<ApiAiMemberAnalysis | null>(null)
  const [aiLoading, setAiLoading] = useState(false)
  const [aiError, setAiError] = useState("")
  const [copied, setCopied] = useState(false)
  const [phoneVisible, setPhoneVisible] = useState(true)

  useEffect(() => {
    let alive = true
    setLoading(true)
    setError("")
    Promise.allSettled([managerApi.memberRecords(memberId), managerApi.tcmList(memberId)]).then(([recordResult, tcmResult]) => {
      if (!alive) return
      if (recordResult.status === "fulfilled") setRecord(recordResult.value)
      else setError(recordResult.reason instanceof Error ? recordResult.reason.message : "会员档案读取失败")
      if (tcmResult.status === "fulfilled") setTcmList(tcmResult.value)
      else setTcmList({ available: false, member_id: Number(memberId), items: [], reason: "体质检测报告暂时没有读到" })
      setLoading(false)
    })
    return () => {
      alive = false
    }
  }, [memberId, reloadKey])

  useEffect(() => {
    if (section !== "report") return
    const firstId = tcmList?.items?.[0]?.report_id
    if (!firstId) return
    if (tcmDetail?.report_id === firstId) return
    void loadReport(firstId)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [section, tcmList])

  async function loadReport(reportId: string) {
    setReportLoading(true)
    setReportError("")
    try {
      setTcmDetail(await managerApi.tcmDetail(memberId, reportId))
    } catch (err) {
      setTcmDetail(null)
      setReportError(err instanceof Error ? err.message : "报告读取失败")
    } finally {
      setReportLoading(false)
    }
  }

  async function generateAnalysis() {
    if (aiLoading) return
    setAiLoading(true)
    setAiError("")
    try {
      setAi(await managerApi.aiMember(memberId, true))
      setCopied(false)
    } catch (err) {
      setAiError(err instanceof Error ? err.message : "AI 会员分析暂时不可用")
    } finally {
      setAiLoading(false)
    }
  }

  async function copyScript() {
    if (!ai?.followup_script) return
    try {
      await navigator.clipboard.writeText(ai.followup_script)
      setCopied(true)
      window.setTimeout(() => setCopied(false), 1800)
    } catch {
      setCopied(false)
    }
  }

  if (loading) {
    return (
      <>
        <CDetailHeader eyebrow={`会员 · 编号 ${memberId}`} title="正在读取会员全量档案…" onBack={onBack} onAI={onAI} />
        <div className="flex items-center gap-3 px-5 py-8 text-[12.5px] text-[#5F6B61]">
          <LoaderCircle className="size-5 animate-spin text-[#197A3B]" /> 正在读取会员卡、余额、消费、偏好、反馈与体质报告…
        </div>
      </>
    )
  }
  if (error || !record) {
    return (
      <>
        <CDetailHeader eyebrow={`会员 · 编号 ${memberId}`} title="会员档案暂不可用" onBack={onBack} onAI={onAI} />
        <div className="px-5 py-5">
          <ErrorState message={error || "本店没有该会员的档案"} onRetry={() => setReloadKey((key) => key + 1)} />
        </div>
      </>
    )
  }

  const member = record.member
  const nameChar = member.member.startsWith("顾客") ? "顾" : member.member.slice(0, 1) || "顾"
  const totalBalance = record.cards.reduce((sum, card) => sum + card.balance_cents, 0)
  const prefEntries = preferenceEntries(record)
  const script = ai?.followup_script || ""

  return (
    <>
      <CDetailHeader
        eyebrow={`会员 · 编号 ${memberId}`}
        title={member.member}
        meta={`${record.cards.map((card) => card.card_type_label).join(" / ") || "未持卡"} · ${member.do_not_contact ? "已要求不再联系" : "本店会员"} · 全量数据视图`}
        onBack={onBack}
        onAI={onAI}
      />
      <div className="flex-1 space-y-6 px-5 pb-5 pt-4">
        <section className={`${panel} space-y-4`}>
          <div className="flex items-center gap-4">
            <span className="grid size-14 shrink-0 place-items-center rounded-full bg-gradient-to-br from-[#F4E6CF] to-[#E8D1AC] text-[18px] font-semibold text-[#6F5224]">{nameChar}</span>
            <div className="min-w-0 flex-1">
              <div className="flex flex-wrap items-center gap-2">
                <p className="text-[18px] font-semibold">{member.member}</p>
                {record.cards.map((card) => <Pill key={card.id} tone={card.card_type === "annual" ? "gold" : "green"}>{card.card_type_label}</Pill>)}
                {member.do_not_contact ? <Pill tone="coral">不再联系</Pill> : null}
              </div>
              <p className={`mt-1 text-[12px] leading-relaxed ${muted}`}>编号 {member.id} · 到店 {record.consumption.visit_days} 天 · 累计 {record.consumption.total_bills} 笔消费</p>
            </div>
          </div>
          <div className="grid grid-cols-2 gap-2">
            <div className="rounded-2xl bg-[#F7F5EF] px-3.5 py-3">
              <p className="flex items-center gap-1.5 text-[10.5px] text-[#6B7A70]"><Wallet className="size-3.5 text-[#8A5A1E]" /> 会员卡余额</p>
              <p className="mt-1 text-[22px] font-semibold leading-none tabular-nums">{money(totalBalance)}</p>
            </div>
            <div className="rounded-2xl bg-[#F7F5EF] px-3.5 py-3">
              <p className="flex items-center gap-1.5 text-[10.5px] text-[#6B7A70]"><ReceiptText className="size-3.5 text-[#197A3B]" /> 本店累计消费</p>
              <p className="mt-1 text-[22px] font-semibold leading-none tabular-nums">{money(record.consumption.total_settled_cents)}</p>
            </div>
          </div>
          <div className="space-y-2 rounded-2xl bg-[#FCFAF5] px-3.5 py-3 text-[11.5px] leading-relaxed">
            <p className="flex flex-wrap items-center gap-2">
              <Phone className="size-3.5 shrink-0 text-[#197A3B]" />
              <span className="font-semibold tracking-[0.04em]">手机号</span>
              {member.phone ? (
                <>
                  <button type="button" onClick={() => setPhoneVisible((value) => !value)} className="font-semibold tabular-nums text-[#1F2B24] underline decoration-dotted underline-offset-4">
                    {phoneVisible ? member.phone : member.phone_masked}
                  </button>
                  <span className="text-[10px] text-[#6B7A70]">{phoneVisible ? "点击隐藏" : "点击显示完整号码"}</span>
                </>
              ) : <span className="text-[#6B7A70]">未登记</span>}
            </p>
            <p className={`${smallMuted}`}>会员类型 {member.member_type || "—"} · 到期 {member.member_expire_at ? dayOf(member.member_expire_at) : "—"} · 注册 {member.created_at ? dayOf(member.created_at) : "—"}</p>
            {member.do_not_contact ? (
              <p className="text-[#A9482F]">顾客已要求不再联系{member.do_not_contact_since ? `（${dayOf(member.do_not_contact_since)}）` : ""}；不得电话/到店回访或生成触达话术。</p>
            ) : null}
          </div>
        </section>

        <CTabs tabs={TABS} value={section} onChange={setSection} label="会员详情分段" />

        {section === "business" ? (
          <>
            <CSection title="会员卡与余额" hint={`${record.cards.length} 张`}>
              {record.cards.length ? (
                <div className="space-y-3">
                  {record.cards.map((card) => (
                    <article key={card.id} className={`${panel} space-y-3`}>
                      <div className="flex items-start justify-between gap-3">
                        <div className="flex items-center gap-2.5">
                          <span className="grid size-10 place-items-center rounded-full bg-[#FBF0DE] text-[#8A5A1E]"><CreditCard className="size-[18px]" /></span>
                          <div>
                            <p className="text-[14px] font-semibold">{card.card_type_label}</p>
                            <p className={`mt-0.5 text-[10.5px] ${smallMuted}`}>开卡 {card.started_at ? dayOf(card.started_at) : "—"} · 到期 {card.expires_at ? dayOf(card.expires_at) : "长期/无到期日"}</p>
                          </div>
                        </div>
                        <Pill tone={card.status === "active" ? "green" : "neutral"}>{card.status_label}</Pill>
                      </div>
                      <div className="flex items-end justify-between gap-3 rounded-2xl bg-[#F7F5EF] px-3.5 py-3">
                        <div>
                          <p className="text-[10.5px] text-[#6B7A70]">卡内余额</p>
                          <p className="mt-1 text-[24px] font-semibold leading-none tabular-nums">{money(card.balance_cents)}</p>
                        </div>
                        {card.snapshot ? (
                          <div className="text-right text-[10.5px] leading-relaxed text-[#5F6F64]">
                            <p>本金 {money(card.snapshot.principal_cents)}</p>
                            <p>赠送 {money(card.snapshot.bonus_cents)}</p>
                            <p>快照 {card.snapshot.observed_at ? dayOf(card.snapshot.observed_at) : "—"}</p>
                          </div>
                        ) : <span className="text-[10.5px] text-[#6B7A70]">暂无余额快照</span>}
                      </div>
                    </article>
                  ))}
                </div>
              ) : <EmptyState title="暂无会员卡" description="本店没有该会员的会员卡记录。" />}
            </CSection>

            <CSection title="权益记录" hint={`${record.benefits.length} 条`}>
              {record.benefits.length ? (
                <div className={`${panel} space-y-2`}>
                  {record.benefits.map((benefit) => (
                    <div key={benefit.id} className="flex items-center justify-between gap-3 text-[12px]">
                      <div>
                        <p className="font-semibold">{benefit.benefit_type}</p>
                        <p className={`mt-0.5 text-[10.5px] ${smallMuted}`}>周期 {benefit.membership_started_at ? dayOf(benefit.membership_started_at) : "—"} 至 {benefit.membership_expires_at ? dayOf(benefit.membership_expires_at) : "—"}{benefit.used_at ? ` · 使用 ${dayOf(benefit.used_at)}` : ""}</p>
                      </div>
                      <Pill tone={benefit.status === "available" ? "green" : "neutral"}>{BENEFIT_STATUS[benefit.status] ?? benefit.status}</Pill>
                    </div>
                  ))}
                </div>
              ) : (
                <div className={`${panel} text-[12px] leading-relaxed ${muted}`}>当前接口没有该会员的年度赠送权益/权益核销记录；不推算权益次数。</div>
              )}
            </CSection>

            <CSection title="消费记录" hint={`${record.consumption.total_bills} 笔`}>
              {record.consumption.items.length ? (
                <div className="overflow-hidden rounded-[26px] bg-white shadow-[0_10px_26px_rgba(24,45,32,0.055)]">
                  {record.consumption.items.map((item, index) => (
                    <div key={item.id}>
                      {index > 0 ? <div className="mx-4 h-px bg-[#F2EFE7]" /> : null}
                      <div className="px-4 py-4">
                        <div className="flex items-start gap-3.5">
                          <span className="grid size-10 shrink-0 place-items-center rounded-full bg-[#E6F1E9] text-[#197A3B]"><ReceiptText className="size-[18px]" /></span>
                          <div className="min-w-0 flex-1">
                            <div className="flex items-start justify-between gap-3">
                              <p className="text-[13px] font-semibold leading-snug">{item.projects.map((project) => `${project.name}${project.quantity && project.quantity > 1 ? ` ×${project.quantity}` : ""}`).join("、") || "服务消费"}</p>
                              <span className="shrink-0 text-[14px] font-semibold tabular-nums">{money(item.settled_cents)}</span>
                            </div>
                            <p className={`mt-1 text-[11px] ${smallMuted}`}>{dayOf(item.occurred_at)} · {timeOf(item.occurred_at, false)} · 门店标价 {money(item.store_price_cents)}</p>
                            <div className="mt-2 flex flex-wrap gap-1.5 text-[10px] text-[#536158]">
                              {item.payment?.principal_cents ? <span className="rounded-full bg-[#F3F6F2] px-2 py-1">本金 {money(item.payment.principal_cents)}</span> : null}
                              {item.payment?.bonus_cents ? <span className="rounded-full bg-[#F3F6F2] px-2 py-1">赠送 {money(item.payment.bonus_cents)}</span> : null}
                              {item.payment?.cash_cents ? <span className="rounded-full bg-[#F3F6F2] px-2 py-1">现金 {money(item.payment.cash_cents)}</span> : null}
                              {item.payment?.coupon_cents ? <span className="rounded-full bg-[#F3F6F2] px-2 py-1">券 {money(item.payment.coupon_cents)}</span> : null}
                              {item.payment?.discount_cents ? <span className="rounded-full bg-[#F3F6F2] px-2 py-1">优惠 {money(item.payment.discount_cents)}</span> : null}
                              {item.payment?.other_cents ? <span className="rounded-full bg-[#F3F6F2] px-2 py-1">其他 {money(item.payment.other_cents)}</span> : null}
                            </div>
                          </div>
                        </div>
                      </div>
                    </div>
                  ))}
                </div>
              ) : <EmptyState icon={<ReceiptText className="size-5" />} title="暂无本店消费记录" description="本店消费接口返回 0 条。" />}
            </CSection>

            <CSection title="充值记录" hint={`${record.recharges.length} 条`}>
              {record.recharges.length ? (
                <div className={`${panel} space-y-2.5`}>
                  {record.recharges.map((row) => (
                    <div key={row.id} className="flex items-center justify-between gap-3 text-[12px]">
                      <span>{dayOf(row.created_at)} · 充值 {money(row.amount_cents)}{row.gift_cents ? ` · 赠送 ${money(row.gift_cents)}` : ""}</span>
                      <Pill tone={row.status === "paid" || row.status === "success" ? "green" : "neutral"}>{row.status}</Pill>
                    </div>
                  ))}
                </div>
              ) : <div className={`${panel} text-[12px] ${muted}`}>当前接口没有该会员在 DIY 的充值记录。</div>}
            </CSection>

            <CSection title="已确认偏好与画像" hint={`${record.preferences.length + record.profile_records.length} 条`}>
              {prefEntries.length || record.profile_records.length ? (
                <div className="space-y-3">
                  {prefEntries.length ? (
                    <div className={`${panel} flex flex-wrap gap-2`}>
                      {prefEntries.map((entry, index) => <span key={`${entry.label}-${index}`} className="rounded-full bg-[#EEF6F0] px-3 py-1.5 text-[11.5px] text-[#2F4D3D]">{entry.label}：{entry.value}</span>)}
                    </div>
                  ) : null}
                  {record.profile_records.map((row) => (
                    <div key={row.id} className={`${panel} space-y-1.5 text-[12px] leading-relaxed`}>
                      <div className="flex flex-wrap items-center gap-2">
                        <Pill tone={row.customer_confirmed ? "green" : "gold"}>{row.customer_confirmed ? "顾客已确认" : "员工记录 · 未经确认"}</Pill>
                        <span className={`text-[10.5px] ${smallMuted}`}>{dayOf(row.created_at)}{row.source ? ` · ${row.source}` : ""}</span>
                      </div>
                      {row.note ? <p className="text-[#26352C]">{row.note}</p> : null}
                      {!row.note && row.profile ? <p className="text-[#26352C]">{readable(row.profile)}</p> : null}
                    </div>
                  ))}
                  {!prefEntries.length && !record.profile_records.length ? <div className={`${panel} text-[12px] ${muted}`}>暂无已确认偏好</div> : null}
                </div>
              ) : (
                <EmptyState title="暂无已确认偏好/画像" description="本店画像接口返回 0 条；不推算顾客偏好，不把员工观察当已确认事实。" />
              )}
            </CSection>

            <CSection title="服务记录" hint={`${record.service_records.length} 条`}>
              {record.service_records.length ? (
                <div className="space-y-3">
                  {record.service_records.map((row) => (
                    <div key={row.id} className={`${panel} text-[12px]`}>
                      <div className="flex items-center justify-between gap-2"><p className="font-semibold">{dayOf(row.created_at)} · {row.status}</p><span className="tabular-nums">{money(row.store_total_cents)}</span></div>
                      <p className={`mt-1 text-[11px] ${smallMuted}`}>选单编号 {row.id}</p>
                    </div>
                  ))}
                </div>
              ) : <EmptyState title="暂无已提交选单/服务记录" description="当前本店选单记录里没有该会员的有效项目选单；历史草稿为空不展示。" />}
            </CSection>

            <CSection title="顾客评价与反馈" hint={`${record.feedback.length} 条`}>
              {record.feedback.length ? (
                <div className="space-y-3">
                  {record.feedback.map((row) => (
                    <article key={`${row.type}-${row.id}`} className={`${panel} space-y-2`}>
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="flex items-center gap-1">
                          <span className="text-[12px] font-semibold">{row.type}</span>
                          {row.rating ? Array.from({ length: Math.min(5, Math.max(0, row.rating)) }).map((_, index) => <Star key={index} className="size-3 fill-[#D4A24E] text-[#D4A24E]" />) : null}
                        </div>
                        <span className={`text-[10.5px] ${smallMuted}`}>{dayOf(row.created_at)} · {row.follow_up_status === "open" ? "待跟进" : "已处理"}</span>
                      </div>
                      {row.note ? <p className="text-[12.5px] leading-relaxed text-[#26352C]">{row.note}</p> : null}
                      {row.tags?.length ? <div className="flex flex-wrap gap-1.5">{row.tags.map((tag) => <span key={tag} className="rounded-full bg-[#F4F6F2] px-2 py-1 text-[10.5px] text-[#536158]">{tag}</span>)}</div> : null}
                      {row.follow_up_note ? <p className={`text-[11px] ${smallMuted}`}>跟进记录：{row.follow_up_note}</p> : null}
                    </article>
                  ))}
                </div>
              ) : <EmptyState title="暂无该会员的评价/反馈" description="本店评价与到店反馈接口没有返回该会员的记录。" />}
            </CSection>
          </>
        ) : null}

        {section === "followup" ? (
          <>
            {member.do_not_contact ? (
              <section className="rounded-[24px] border border-[#F1D7C9] bg-[#FFF7F2] px-4 py-4 text-[12px] leading-relaxed text-[#7A4A3B]">
                <p className="inline-flex items-center gap-1.5 font-semibold text-[#A9482F]"><ShieldCheck className="size-4" /> 顾客已要求不再联系</p>
                <p className="mt-1.5">禁止电话/到店回访，AI 也不生成回访话术；仅保留内部服务记录查看。若需恢复联系，必须由顾客主动重新授权。</p>
              </section>
            ) : null}

            <CSection title="回访任务" hint={`${record.followups.length} 条`}>
              {record.followups.length ? (
                <div className="space-y-2.5">
                  {record.followups.map((task) => (
                    <div key={task.id} className={`${panel} flex items-center gap-3 text-[12px]`}>
                      <span className="grid size-9 shrink-0 place-items-center rounded-full bg-[#E6F1E9] text-[#197A3B]"><ListChecks className="size-[17px]" /></span>
                      <div className="min-w-0 flex-1">
                        <p className="font-semibold">{task.reason || "会员回访"}</p>
                        <p className={`mt-0.5 text-[10.5px] ${smallMuted}`}>{TASK_STATUS[task.status] ?? task.status} · 渠道 {task.channel}{task.due_at ? ` · 到期 ${dayOf(task.due_at)}` : ""}</p>
                      </div>
                    </div>
                  ))}
                </div>
              ) : <div className={`${panel} text-[12px] leading-relaxed ${muted}`}>本店当前没有该会员的回访任务。仍可生成本页 AI 服务分析作为参考；实际触达需先有有效回访授权与任务。</div>}
            </CSection>

            <CSection title="AI 会员分析" hint="DeepSeek · 实时生成">
              <div className={`${panel} space-y-3`}>
                <div className="flex items-start gap-3">
                  <span className="grid size-11 shrink-0 place-items-center rounded-full bg-[#0F5132] text-white"><Sparkles className="size-[19px]" /></span>
                  <div className="min-w-0 flex-1">
                    <p className="text-[14px] font-semibold">基于会员卡/余额、消费、偏好、反馈、9 项体质倾向与 13/14 项风险的 AI 分析</p>
                    <p className={`mt-1 text-[11.5px] leading-relaxed ${muted}`}>服务参考，不做医疗诊断；不会向模型发送手机号或姓名，会员以“会员{record.member.id}”称呼。生成会写入审计。</p>
                  </div>
                </div>
                <button
                  type="button"
                  onClick={() => void generateAnalysis()}
                  disabled={aiLoading}
                  className="inline-flex h-11 w-full items-center justify-center gap-1.5 rounded-full bg-[#0F5132] px-5 text-[12.5px] font-semibold text-white shadow-[0_10px_22px_rgba(15,81,50,0.2)] disabled:opacity-55"
                >
                  {aiLoading ? <LoaderCircle className="size-4 animate-spin" /> : ai ? <RefreshCw className="size-4" /> : <Bot className="size-4" />}
                  {aiLoading ? "AI 正在分析会员数据…" : ai ? "重新生成 AI 分析" : "生成 AI 会员分析"}
                </button>
                {aiError ? (
                  <div className="rounded-2xl border border-[#F1D7C9] bg-[#FFF7F2] px-3.5 py-3 text-[12px] text-[#7A4A3B]">
                    <p className="font-semibold text-[#A9482F]">AI 分析没有成功</p><p className="mt-1">{aiError}</p>
                    <button type="button" onClick={() => void generateAnalysis()} className="mt-2 text-[12px] font-semibold text-[#197A3B]">重试</button>
                  </div>
                ) : null}
                {ai ? (
                  <div className="space-y-3">
                    <div className="flex flex-wrap items-center gap-2">
                      <Pill tone={ai.priority === "high" ? "coral" : ai.priority === "medium" ? "gold" : "green"}>{ai.priority_label}</Pill>
                      {ai.segment ? <Pill tone="dark">AI 分层 · {ai.segment}</Pill> : null}
                      <span className={`text-[10.5px] ${smallMuted}`}>{timeOf(ai.generated_at)} 生成 · {ai.provider}{ai.cached ? " · 缓存" : ""}</span>
                    </div>
                    <p className="text-[13px] leading-[1.8] text-[#26352C]">{ai.summary}</p>
                    {ai.reasons?.length ? (
                      <div>
                        <p className="text-[10.5px] font-semibold tracking-[0.08em] text-[#6B7A70]">数据依据</p>
                        <ul className="mt-1.5 space-y-1 text-[12px] leading-relaxed text-[#3F5147]">{ai.reasons.map((line) => <li key={line}>· {line}</li>)}</ul>
                      </div>
                    ) : null}
                    {ai.next_action ? (
                      <div className="rounded-2xl bg-[#F4F8F3] px-3.5 py-3">
                        <p className="text-[10.5px] font-semibold tracking-[0.08em] text-[#197A3B]">建议下一步</p>
                        <p className="mt-1 text-[12.5px] leading-relaxed text-[#26352C]">{ai.next_action}</p>
                      </div>
                    ) : null}
                    {ai.follow_up ? (
                      <div className="rounded-2xl bg-[#FFF9EE] px-3.5 py-3">
                        <div className="flex items-center justify-between gap-2">
                          <p className="text-[10.5px] font-semibold tracking-[0.08em] text-[#8A5A1E]">AI 跟进策略</p>
                          <Pill tone={ai.follow_up.should_follow_up === "建议跟进" ? "gold" : ai.follow_up.should_follow_up === "先观察" ? "green" : "neutral"}>{ai.follow_up.should_follow_up || "先观察"}</Pill>
                        </div>
                        <dl className="mt-2.5 space-y-2 text-[12px] leading-relaxed">
                          {[
                            ["时机", ai.follow_up.timing],
                            ["渠道", ai.follow_up.channel],
                            ["做法", ai.follow_up.approach],
                            ["不要做", ai.follow_up.avoid],
                          ].map(([label, value]) => (
                            <div key={label} className="flex gap-2.5">
                              <dt className="w-[46px] shrink-0 text-[10.5px] text-[#9A7B4B]">{label}</dt>
                              <dd className="min-w-0 flex-1 text-[#5C4420]">{value || "—"}</dd>
                            </div>
                          ))}
                        </dl>
                        <p className="mt-2 text-[10px] leading-relaxed text-[#8A6E42]">由 AI 基于本店真实数据生成；是否跟进先看到店间隔、余额/权益、会员阶段与联系授权，报告只作到店服务参考，不决定是否跟进。</p>
                      </div>
                    ) : null}
                    {ai.suggested_services?.length ? (
                      <div>
                        <p className="text-[10.5px] font-semibold tracking-[0.08em] text-[#6B7A70]">服务参考（非医疗建议）</p>
                        <div className="mt-1.5 flex flex-wrap gap-1.5">{ai.suggested_services.map((item) => <span key={item} className="rounded-full bg-[#FBF0DE] px-2.5 py-1 text-[11px] text-[#6F4A17]">{item}</span>)}</div>
                      </div>
                    ) : null}
                    {script ? (
                      <div className="rounded-2xl border border-[#DCE8DF] bg-white px-3.5 py-3">
                        <div className="flex items-center justify-between gap-2">
                          <p className="text-[10.5px] font-semibold tracking-[0.08em] text-[#197A3B]">AI 回访参考话术（需服务人员核对后使用）</p>
                          <button type="button" onClick={() => void copyScript()} className="shrink-0 text-[11px] font-semibold text-[#197A3B]">{copied ? "已复制" : "复制"}</button>
                        </div>
                        <p className="mt-2 text-[12.5px] leading-relaxed text-[#26352C]">{script}</p>
                      </div>
                    ) : null}
                    {ai.cautions?.length || ai.data_gaps?.length ? (
                      <div className="space-y-1 rounded-2xl bg-[#FCFAF5] px-3.5 py-3 text-[11px] leading-relaxed text-[#6B5A3D]">
                        {ai.cautions?.map((line) => <p key={line}>· {line}</p>)}
                        {ai.data_gaps?.map((line) => <p key={line}>· 数据缺口：{line}</p>)}
                      </div>
                    ) : null}
                    <p className={`text-[10.5px] leading-relaxed ${smallMuted}`}>{ai.disclaimer}</p>
                  </div>
                ) : (!aiLoading ? (
                  <div className="rounded-2xl bg-[#F7F5EF] px-3.5 py-3 text-[11.5px] leading-relaxed text-[#5F6B61]">
                    点击生成后，AI 会基于本页真实数据分析；结果仅供服务参考，不会自动发送、不会创建任务或修改会员数据。
                  </div>
                ) : null)}
              </div>
            </CSection>
          </>
        ) : null}

        {section === "report" ? (
          <>
            <section className="rounded-[24px] border border-[#DCE8DF] bg-[#F6FBF7] px-4 py-3.5 text-[11.5px] leading-relaxed text-[#34513F]">
              <p className="inline-flex items-center gap-1 font-semibold"><ShieldCheck className="size-3.5 text-[#197A3B]" /> 已获顾客同意 · 向本店店长及店员开放查看体质检测报告</p>
              <p className="mt-1">报告来自检测方只读接口（真实数据）：<b>9 项体质倾向 + 13/14 项风险（按报告实际返回）+ 心率/血氧/湿气</b>。风险值为报告原值：正常 / 轻风险 / 中风险 / 重风险；13 项报告不补造缺失项。报告仅作服务参考，不是诊断。</p>
            </section>

            {tcmList?.available === false ? (
              <EmptyState icon={<FileHeart className="size-5" />} title="体质检测报告暂时不可用" description={tcmList.reason || "检测方报告服务暂不可用。"} />
            ) : !tcmList?.items?.length ? (
              <EmptyState icon={<FileHeart className="size-5" />} title="该会员暂无体质检测报告" description={tcmList?.reason || "检测方只读接口没有返回报告；不用演示报告填充。"} />
            ) : (
              <>
                <CSection title="检测报告" hint={`${tcmList.items.length} 份`}>
                  <div className="space-y-2">
                    {tcmList.items.map((item) => (
                      <button
                        key={item.report_id}
                        type="button"
                        onClick={() => void loadReport(item.report_id)}
                        className={`flex w-full items-center justify-between gap-3 rounded-[20px] bg-white px-4 py-3.5 text-left shadow-[0_6px_18px_rgba(24,45,32,0.04)] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#197A3B] ${tcmDetail?.report_id === item.report_id ? "ring-2 ring-[#197A3B]" : ""}`}
                      >
                        <span className="flex items-center gap-3">
                          <span className="grid size-9 place-items-center rounded-full bg-[#FBF0DE] text-[#8A5A1E]"><FileHeart className="size-[17px]" /></span>
                          <span>
                            <span className="block text-[13px] font-semibold">{item.title || "检测报告"}</span>
                            <span className={`mt-0.5 block text-[10.5px] ${smallMuted}`}>{item.reported_at ? dayOf(item.reported_at) : "日期未记录"} · {item.report_id}</span>
                          </span>
                        </span>
                        <ChevronRight className="size-4 shrink-0 text-[#7C8A7E]" />
                      </button>
                    ))}
                  </div>
                </CSection>

                {reportLoading ? (
                  <div className={`${panel} flex items-center gap-2 text-[12px] ${muted}`}><LoaderCircle className="size-4 animate-spin" /> 正在读取报告详情…</div>
                ) : reportError ? (
                  <ErrorState message={reportError} onRetry={() => { const id = tcmDetail?.report_id || tcmList.items[0]?.report_id; if (id) void loadReport(id) }} />
                ) : tcmDetail ? (
                  <>
                    <CSection title="体质倾向（检测方 9 项）" hint={tcmDetail.reported_at ? dayOf(tcmDetail.reported_at) : undefined}>
                      <div className={`${panel} space-y-3`}>
                        {(tcmDetail.physiques || []).map((item) => (
                          <div key={item.name}>
                            <div className="flex items-baseline justify-between gap-3">
                              <span className="text-[12.5px] font-medium">{item.name}</span>
                              <span className="text-[12px] font-semibold tabular-nums">{item.score ?? "—"}</span>
                            </div>
                            <div className="mt-1.5 h-1.5 overflow-hidden rounded-full bg-[#F1EEE6]">
                              <div className="h-full rounded-full bg-[#197A3B]" style={{ width: `${Math.min(100, Math.max(0, Number(item.score) || 0))}%` }} />
                            </div>
                          </div>
                        ))}
                        {!(tcmDetail.physiques || []).length ? <p className={`text-[12px] ${muted}`}>报告没有返回体质倾向分项。</p> : null}
                        <p className={`text-[10.5px] leading-relaxed ${smallMuted}`}>分数为检测方报告原始值；不同版本量表不可直接比较，也不作为疾病诊断。</p>
                      </div>
                    </CSection>

                    <CSection title="生命体征">
                      <div className="grid grid-cols-3 gap-2">
                        {[
                          [tcmDetail.heart_rate != null ? `${tcmDetail.heart_rate}` : "—", "心率", "次/分", <HeartPulse key="h" className="size-4" />],
                          [tcmDetail.blood_oxygen != null ? `${tcmDetail.blood_oxygen}` : "—", "血氧", "%", <Activity key="o" className="size-4" />],
                          [tcmDetail.moisture != null ? `${tcmDetail.moisture}` : "—", "湿气", "报告值", <Sparkles key="m" className="size-4" />],
                        ].map(([value, label, unit, icon]) => (
                          <div key={String(label)} className={`${panel} flex flex-col items-center px-2 py-4 text-center`}>
                            <span className="text-[#197A3B]">{icon}</span>
                            <p className="mt-2 text-[23px] font-semibold leading-none tabular-nums">{String(value)}</p>
                            <p className="mt-1.5 text-[10.5px] text-[#6B7A70]">{String(label)} · {String(unit)}</p>
                          </div>
                        ))}
                      </div>
                    </CSection>

                    <CSection title="风险提示（检测方原值）" hint={`${(tcmDetail.risk_estimate || []).length} 项 · 异常 ${(tcmDetail.risk_estimate || []).filter((item) => item.value !== "正常").length} 项`}>
                      {(tcmDetail.risk_estimate || []).length ? (
                        <div className={`${panel} space-y-2`}>
                          {[...(tcmDetail.risk_estimate || [])].sort((a, b) => Number(a.value === "正常") - Number(b.value === "正常")).map((risk) => (
                            <div key={`${risk.code}-${risk.name}`} className="flex items-center justify-between gap-3 rounded-2xl bg-[#FCFAF5] px-3.5 py-2.5">
                              <div className="min-w-0 flex-1">
                                <p className="text-[12.5px] font-medium text-[#26352C]">{risk.name}</p>
                                {risk.value_desp && risk.value_desp !== risk.value ? <p className={`mt-0.5 text-[10.5px] ${smallMuted}`}>{risk.value_desp}</p> : null}
                              </div>
                              <Pill tone={risk.value === "正常" ? "green" : risk.value.includes("轻") ? "gold" : "coral"}>{risk.value || "待核对"}</Pill>
                            </div>
                          ))}
                          {(tcmDetail.risk_estimate || []).length < 14 ? (
                            <p className={`text-[10.5px] leading-relaxed ${smallMuted}`}>本报告由检测方返回 {(tcmDetail.risk_estimate || []).length} 项风险（未含妇科项，通常为男性报告）；不补造第 14 项。</p>
                          ) : (
                            <p className={`text-[10.5px] leading-relaxed ${smallMuted}`}>本报告由检测方返回 14 项风险（含女性妇科炎症项）。</p>
                          )}
                          <p className={`text-[10.5px] leading-relaxed ${smallMuted}`}>风险分级为检测方原值，仅作服务参考；不是医学诊断，不据此做治疗、用药或营销承诺。原站报告可在下方打开。</p>
                        </div>
                      ) : (
                        <div className={`${panel} text-[12px] leading-relaxed ${muted}`}>该报告没有返回 risk_estimate 风险项；不补造 14 项风险，可打开原站完整报告查看。</div>
                      )}
                    </CSection>

                    <section className={`${panel} space-y-3`}>
                      <div className="flex items-start gap-3">
                        <span className="grid size-10 shrink-0 place-items-center rounded-full bg-[#FBF0DE] text-[#8A5A1E]"><FileHeart className="size-[18px]" /></span>
                        <div className="min-w-0 flex-1">
                          <p className="text-[13.5px] font-semibold">检测方原站完整报告</p>
                          <p className={`mt-1 text-[11.5px] leading-relaxed ${muted}`}>报告编号 {tcmDetail.report_id}。已获顾客同意，向本店服务人员开放；打开原站会离开当前页面，原站内容以其展示为准。</p>
                        </div>
                      </div>
                      {tcmDetail.original_report_url ? (
                        <a
                          href={tcmDetail.original_report_url}
                          target="_blank"
                          rel="noreferrer noopener"
                          className="inline-flex h-11 w-full items-center justify-center gap-1.5 rounded-full bg-[#0F5132] px-5 text-[12.5px] font-semibold text-white shadow-[0_10px_22px_rgba(15,81,50,0.2)]"
                        >
                          打开检测方原站报告 <ArrowUpRight className="size-4" />
                        </a>
                      ) : <p className={`text-[12px] ${muted}`}>该报告没有可用的原站链接。</p>}
                      {tcmDetail.notice ? <p className={`text-[10.5px] leading-relaxed ${smallMuted}`}>{tcmDetail.notice}</p> : null}
                    </section>
                  </>
                ) : null}
              </>
            )}
            <div className="flex justify-end"><button type="button" onClick={() => setSection("followup")} className="inline-flex h-11 items-center gap-1.5 rounded-full bg-white px-5 text-[12px] font-semibold text-[#197A3B] shadow-[0_8px_22px_rgba(24,45,32,0.06)]">用 AI 解读这份报告 <Bot className="size-4" /></button></div>
          </>
        ) : null}

        <SoftNote tone="gold">
          <span className="inline-flex items-center gap-1 font-semibold"><ShieldCheck className="size-3.5" /> 数据授权与边界</span>
          <br />
          本页读取范围仅限当前登录员工所属门店的会员；已获顾客同意，本店店长及店员（仅限本店、为服务目的）可查看手机号、完整档案、体质报告与 AI 服务参考，读取与 AI 使用均写审计。AI 结果为服务参考，不是诊断；不得用于营销骚扰、差别定价、推送或转给无关人员。
        </SoftNote>

        <div className="flex items-center gap-1.5 px-1 text-[11px] text-[#6B7A70]">
          <Clock3 className="size-3.5" /> 全量档案截至 {timeOf(record.as_of, false)} · 数据以本店接口为准
        </div>
      </div>
    </>
  )
}
