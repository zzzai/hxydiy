import { useEffect, useState } from "react"
import {
  ArrowRight,
  BadgeCheck,
  CalendarDays,
  ChevronDown,
  ChevronUp,
  CircleAlert,
  ClipboardCheck,
  FileText,
  HeartPulse,
  Info,
  Leaf,
  Lock,
  MessageCircle,
  Phone,
  ShieldCheck,
  Sparkles,
} from "lucide-react"

import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog"
import { CSection, Pill, SoftNote } from "@/components/manager/c/CShell"
import { useCState } from "@/components/manager/c/CSessionState"
import {
  MEMBER_WELLNESS,
  RETURN_SCRIPTS,
  WELLNESS_FLAGGED_TOTAL,
  WELLNESS_LIGHT_TOTAL,
  WELLNESS_MEDIUM_TOTAL,
  WELLNESS_OVERVIEW,
} from "@/components/manager/c/CWellnessData"
import type { MemberWellness, WellnessRiskLevel } from "@/components/manager/c/CWellnessData"
import type { Member } from "@/components/manager/pages/Members"

const LEVEL_CLASS: Record<WellnessRiskLevel, string> = {
  正常: "bg-[#F1F5F0] text-[#7B8A7F]",
  轻风险: "bg-[#FBF0DE] text-[#8F6320]",
  中风险: "bg-[#F3E1C4] text-[#7A541D]",
  待核实: "bg-[#F1ECE4] text-[#7A6F5D] ring-1 ring-inset ring-[#E3D8C8]",
}

const LEVEL_TEXT: Record<WellnessRiskLevel, string> = {
  正常: "正常",
  轻风险: "轻风险",
  中风险: "中风险",
  待核实: "待核实",
}

/* ------------------------------------------------------------------ */
/* Info / consent dialogs                                               */
/* ------------------------------------------------------------------ */

function InfoDialog({
  open,
  onOpenChange,
  mode,
}: {
  open: boolean
  onOpenChange: (open: boolean) => void
  mode: "scope" | "consent"
}) {
  const scope = mode === "scope"
  const title = scope ? "体质检测数据口径" : "服务参考授权"
  const description = scope ? "本页为演示聚合，不是生产统计" : "顾客本人单独授权；未授权不展示任何报告内容"
  const items = scope
    ? [
        "经营层只展示门店聚合：不含姓名、手机号、报告编号、原站链接或完整报告。",
        `可匹配报告 ${WELLNESS_OVERVIEW.reportCount} 份（紫薇）· 两店合计 ${WELLNESS_OVERVIEW.twoStoreTotal} 份（${WELLNESS_OVERVIEW.twoStoreByStore}）· ${WELLNESS_OVERVIEW.asOf} 基线。`,
        "去重检测人数、报告总数与未匹配原因待补；覆盖率留空，不拿报告份数 ÷ 会员数。",
        "14 项提示按报告计、可多项；轻/中为检测方源分级，不是临床紧急程度。4 份含缺失/冲突项的报告未计入正常。",
        "14 项提示为演示聚合；线上顾客接口目前未返回 risk_estimate，正式字段待确认。",
        "设备准确率与阈值未验证；报告提示不是诊断，不能替代医疗评估。",
        "不用于诊断、疗效判断、营销分群、定价或自动触达；个人报告需顾客单独授权。",
      ]
    : [
        "授权后可看：报告日期、14 项风险提示、基于已审核内容的 AI 服务参考摘要；报告原文按独立权限查看。",
        "可见人：本店店长（本演示）；仅用于本店服务参考。",
        "不包含：真实原站链接、图片与真实身份信息（本演示的原文为脱敏样式）；不用于营销、定价、推送；不自动写入偏好、标签或画像。",
        "期限：以该会员当前授权记录为准（有效 / 到期 / 未授权按实际显示）；顾客可在顾客端撤回，撤回/到期后本页立即隐藏报告内容。",
        "授权独立于登录、会员资格与回访授权；不能默认勾选，也不与领券、入会、服务捆绑。",
        "AI 摘要只整理审核过的内容，带来源与版本；不是诊断，也不能替代医生评估。",
      ]

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-h-[90dvh] gap-0 rounded-t-[32px] bg-[#FAF6EE] p-0">
        <DialogHeader className="px-5 pb-2 pt-5">
          <div className="flex items-center gap-2.5">
            <span className="grid size-10 place-items-center rounded-full bg-[#0F5132] text-white">
              {scope ? <Info className="size-[18px]" /> : <ShieldCheck className="size-[18px]" />}
            </span>
            <div>
              <DialogTitle className="text-[18px] font-semibold">{title}</DialogTitle>
              <DialogDescription className="mt-0.5 text-[11px]">{description}</DialogDescription>
            </div>
          </div>
        </DialogHeader>
        <div className="no-scrollbar flex-1 space-y-3 overflow-y-auto px-5 pb-5 pt-2">
          {items.map((text) => (
            <div key={text} className="flex items-start gap-2.5 rounded-2xl bg-white px-3.5 py-3 shadow-[0_6px_18px_rgba(24,45,32,0.04)]">
              <span className="mt-[7px] block size-1.5 shrink-0 rounded-full bg-[#B07A2E]" />
              <p className="text-[11.5px] leading-relaxed text-[#4E5F53]">{text}</p>
            </div>
          ))}
          <p className="px-1 text-[10.5px] leading-relaxed text-[#8A978D]">
            演示界面，不接真实报告、授权或 AI 接口。健康建议与字段解释需检测方/医学内容审核。
          </p>
        </div>
      </DialogContent>
    </Dialog>
  )
}

/* ------------------------------------------------------------------ */
/* 经营 → 体质检测                                                      */
/* ------------------------------------------------------------------ */

const AI_ADVICE = [
  {
    title: "先把分母补齐，再谈覆盖率",
    body: "本店 72 份可匹配报告只是分子。去重人数、报告总数、未匹配原因没补齐前，覆盖率留空，不拿报告份数 ÷ 会员数。",
    evidence: "72 份（一店）· 两店 82 份 · 2026-12-14 基线",
    boundary: "不能据此判断检测覆盖率、检测效果或经营 ROI。",
  },
  {
    title: "复测提醒，留到到店时问",
    body: "提示项里睡眠、疲劳/压力、肩颈出现较多。到店时顺口问一句是否需要安排复测，比电话里提报告更自然；不承诺疗效。",
    evidence: "72 份报告 · 睡眠 16 次 / 疲劳压力 11 次 / 肩颈 9 次（含轻/中，演示聚合）",
    boundary: "报告提示不是诊断；不代表需要治疗；不用于电话营销或推销。",
  },
  {
    title: "会员层先看授权，不急着展示报告",
    body: "经营页只看聚合。会员详情要有单独的“服务参考”授权；没有授权就只显示状态，不展示报告、风险或 AI 摘要。",
    evidence: "当前线上报告仅顾客本人可读；员工报告适配器默认关闭",
    boundary: "新授权完成前，店长端不显示个人报告；授权不得与会员/领券捆绑。",
  },
]

export function WellnessTab() {
  const [showAllRisks, setShowAllRisks] = useState(false)
  const [scopeOpen, setScopeOpen] = useState(false)
  const rows = showAllRisks ? WELLNESS_OVERVIEW.riskRows : WELLNESS_OVERVIEW.riskRows.slice(0, 5)
  const maxTotal = WELLNESS_OVERVIEW.riskRows[0]?.total ?? 1

  return (
    <div className="space-y-6">
      {/* Report-like hero */}
      <section className="relative overflow-hidden rounded-[30px] bg-[linear-gradient(135deg,#EEF5EB_0%,#F8F7EE_46%,#FBEFD9_100%)] p-6 shadow-[0_14px_34px_rgba(24,45,32,0.07)] ring-1 ring-white/70">
        <div className="pointer-events-none absolute -right-16 -top-20 size-56 rounded-full border border-[#C9DDC7]/80" />
        <div className="pointer-events-none absolute -right-4 -top-8 size-36 rounded-full border border-[#C9DDC7]/60" />
        <Leaf className="pointer-events-none absolute right-6 top-8 size-16 rotate-[-18deg] text-[#197A3B]/10" strokeWidth={1.2} />
        <div className="relative">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="inline-flex items-center gap-1.5 rounded-full bg-white/70 px-3 py-1.5 text-[11px] font-semibold text-[#0F5132]">
              <Leaf className="size-3.5" />
              体质检测 · 门店聚合
            </span>
            <span className="rounded-full border border-white/70 bg-white/35 px-2.5 py-1 text-[10px] font-medium text-[#586B5C]">仅聚合 · 非诊断</span>
          </div>
          <p className="mt-5 text-[11px] font-medium tracking-[0.12em] text-[#6E8072]">本店可匹配报告</p>
          <div className="mt-1 flex items-end gap-2 text-[#173B2C]">
            <span className="text-[54px] font-semibold leading-[0.95] tracking-[-0.045em] tabular-nums">{WELLNESS_OVERVIEW.reportCount}</span>
            <span className="mb-2 text-[13px] font-medium text-[#6B7A70]">份</span>
          </div>
          <p className="mt-2 text-[11.5px] leading-relaxed text-[#67766B]">
            {WELLNESS_OVERVIEW.period} · 数据基线 {WELLNESS_OVERVIEW.asOf}
          </p>

          <div className="mt-5 grid grid-cols-2 gap-2.5">
            <div className="rounded-2xl bg-white/60 px-3.5 py-3">
              <p className="text-[10px] text-[#7D8C80]">去重检测人数</p>
              <p className="mt-1 text-[16px] font-semibold tracking-[-0.01em] text-[#3F5245]">待补</p>
              <p className="mt-0.5 text-[9.5px] leading-relaxed text-[#8A978D]">72 份报告 ≠ 72 人</p>
            </div>
            <div className="rounded-2xl bg-white/60 px-3.5 py-3">
              <p className="text-[10px] text-[#7D8C80]">个人消费归属（参考）</p>
              <p className="mt-1 text-[16px] font-semibold tracking-[-0.01em] text-[#3F5245]">{WELLNESS_OVERVIEW.attribution}</p>
              <p className="mt-0.5 text-[9.5px] leading-relaxed text-[#8A978D]">归属有限 · 不做因果/ROI</p>
            </div>
          </div>
          <div className="mt-3 flex items-start gap-1.5 text-[10px] leading-relaxed text-[#7D8C80]">
            <Info className="mt-[1px] size-3 shrink-0" />
            两店合计 82 份（{WELLNESS_OVERVIEW.twoStoreByStore}）；报告来自检测方，不是诊断。
          </div>
        </div>
      </section>

      {/* AI operating advice */}
      <section className="relative overflow-hidden rounded-[28px] bg-gradient-to-br from-[#FBF1E2] via-[#FAEEDB] to-[#F4E3C8] p-5 shadow-[0_14px_34px_rgba(140,98,36,0.10)]">
        <div className="flex items-center justify-between gap-2">
          <span className="inline-flex items-center gap-1.5 rounded-full bg-white/75 px-3 py-1.5 text-[11px] font-semibold text-[#8F6320]">
            <Sparkles className="size-3.5" />
            AI 经营建议
          </span>
          <span className="text-[10.5px] text-[#9A7B4B]">演示聚合 · 请核对</span>
        </div>
        <div className="mt-3.5 space-y-2.5">
          {AI_ADVICE.map((item, index) => (
            <article key={item.title} className="rounded-[20px] bg-white/55 p-4">
              <div className="flex items-start gap-2.5">
                <span className="mt-0.5 grid size-6 shrink-0 place-items-center rounded-full bg-white/85 text-[10.5px] font-semibold text-[#8F6320]">
                  {index + 1}
                </span>
                <div className="min-w-0 flex-1">
                  <h3 className="text-[14px] font-semibold leading-snug tracking-[-0.01em] text-[#3F2C10]">{item.title}</h3>
                  <p className="mt-1 text-[11.5px] leading-relaxed text-[#7A5A2B]">{item.body}</p>
                  <p className="mt-2 text-[10px] leading-relaxed text-[#9A7B4B]">依据：{item.evidence}</p>
                  <p className="mt-1 text-[10px] leading-relaxed text-[#9A7B4B]">边界：{item.boundary}</p>
                </div>
              </div>
            </article>
          ))}
        </div>
        <button
          type="button"
          onClick={() => setScopeOpen(true)}
          className="mt-3.5 inline-flex h-10 items-center gap-1.5 rounded-full bg-[#0F5132] px-4 text-[12px] font-semibold text-white transition-transform active:scale-[0.97] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#197A3B] focus-visible:ring-offset-2"
        >
          查看数据口径
          <ArrowRight className="size-3.5" />
        </button>
        <p className="mt-3 text-[10px] leading-relaxed text-[#9A7B4B]">
          AI 仅阅读聚合；不读个人报告，不做诊断，不自动发起回访/发券，不用于营销或定价。
        </p>
      </section>

      {/* 14 risk aggregation */}
      <CSection
        title="报告提示项"
        hint="72 份 · 演示聚合"
        action={showAllRisks ? "收起" : `全部 ${WELLNESS_OVERVIEW.riskRows.length} 项`}
        onAction={() => setShowAllRisks((value) => !value)}
      >
        <div className="rounded-[26px] bg-white p-5 shadow-[0_10px_26px_rgba(24,45,32,0.055)]">
          <div className="flex items-end justify-between gap-3">
            <div>
              <p className="text-[11px] text-[#8A978D]">本期提示项 · 按报告计、可多项</p>
              <p className="mt-1 flex items-baseline gap-1.5">
                <span className="text-[30px] font-semibold leading-none tracking-[-0.03em] tabular-nums text-[#3F2C10]">{WELLNESS_FLAGGED_TOTAL}</span>
                <span className="text-[11px] text-[#8A978D]">次提示 / 72 份报告</span>
              </p>
            </div>
            <div className="flex shrink-0 items-center gap-2 pb-0.5 text-[10px] text-[#8A978D]">
              <span className="inline-flex items-center gap-1"><span className="size-2 rounded-full bg-[#D8B575]" />轻 {WELLNESS_LIGHT_TOTAL}</span>
              <span className="inline-flex items-center gap-1"><span className="size-2 rounded-full bg-[#B07A2E]" />中 {WELLNESS_MEDIUM_TOTAL}</span>
            </div>
          </div>

          <div className="mt-5 space-y-3.5">
            {rows.map((row) => (
              <div key={row.code}>
                <div className="flex items-baseline justify-between gap-2">
                  <span className="text-[12px] font-medium text-[#35473B]">{row.name}</span>
                  <span className="shrink-0 text-[10.5px] tabular-nums text-[#8A978D]">
                    轻 {row.light} <span className="mx-0.5 text-[#D5CCBC]">·</span> 中 {row.medium}
                  </span>
                </div>
                <div className="mt-1.5 flex h-1.5 overflow-hidden rounded-full bg-[#F3EFE5]" aria-hidden="true">
                  <span className="block h-full rounded-l-full bg-[#D8B575]" style={{ width: `${(row.light / maxTotal) * 100}%` }} />
                  <span className="block h-full rounded-r-full bg-[#B07A2E]" style={{ width: `${(row.medium / maxTotal) * 100}%` }} />
                </div>
              </div>
            ))}
          </div>

          {!showAllRisks ? (
            <button
              type="button"
              onClick={() => setShowAllRisks(true)}
              className="mt-4 inline-flex items-center gap-1 text-[11.5px] font-semibold text-[#197A3B]"
            >
              查看全部 14 项
              <ChevronDown className="size-3.5" />
            </button>
          ) : (
            <button
              type="button"
              onClick={() => setShowAllRisks(false)}
              className="mt-4 inline-flex items-center gap-1 text-[11.5px] font-semibold text-[#197A3B]"
            >
              收起，仅看前 5 项
              <ChevronUp className="size-3.5" />
            </button>
          )}

          <div className="mt-4 rounded-2xl bg-[#FAF7F0] px-3.5 py-3 text-[10.5px] leading-relaxed text-[#7D8C80]">
            另有 {WELLNESS_OVERVIEW.unresolvedReports} 份报告含缺失/冲突项，未计入正常；正常 ≠ 排除疾病。分级为检测方源标签，不代表临床紧急程度。
          </div>
        </div>
      </CSection>

      {/* Data gaps */}
      <CSection title="口径与缺口" action="查看口径" onAction={() => setScopeOpen(true)}>
        <div className="overflow-hidden rounded-[24px] bg-white shadow-[0_10px_26px_rgba(24,45,32,0.055)]">
          {[
            ["待补", "去重检测人数 / 覆盖率", "当前只有 72 份报告，无法确认对应人数；覆盖率留空，不拿报告份数 ÷ 会员数。", "gold"],
            ["待确认", "14 项风险字段", "线上 /me 报告未返回 risk_estimate；本页提示分布为演示聚合，正式字段需后端确认。", "gold"],
            ["未验证", "设备阈值与准确性", "仅检测方源标签，不是诊断，也不用于疗效判断；急症走门店应急流程。", "coral"],
            ["30.0%", "个人消费归属", "两店 30.0% / 24.7%；检测 × 消费/复购只做描述，不做 ROI 或因果。", "neutral"],
          ].map(([label, title, text, tone], index) => (
            <div key={label} className={`flex gap-3 px-4 py-4 ${index > 0 ? "border-t border-[#F3EFE6]" : ""}`}>
              <Pill
                tone={tone as "gold" | "coral" | "neutral"}
                className="mt-0.5 h-fit min-w-[54px] shrink-0 justify-center"
              >
                {label}
              </Pill>
              <div className="min-w-0">
                <p className="text-[12px] font-semibold text-[#35473B]">{title}</p>
                <p className="mt-0.5 text-[11px] leading-relaxed text-[#6B7A70]">{text}</p>
              </div>
            </div>
          ))}
        </div>
      </CSection>

      <SoftNote tone="gold">
        演示聚合，不是经营结论。报告来自检测方，设备有效性未独立验证；不用于诊断、疗效承诺、健康分群、定价或营销。经营层不展示个人报告；会员层必须由顾客单独授权。
      </SoftNote>

      <InfoDialog open={scopeOpen} onOpenChange={setScopeOpen} mode="scope" />
    </div>
  )
}

/* ------------------------------------------------------------------ */
/* 会员 → 体质检测                                                     */
/* ------------------------------------------------------------------ */

function LevelPill({ level }: { level: WellnessRiskLevel }) {
  return (
    <span className={`inline-flex shrink-0 items-center rounded-full px-2 py-0.5 text-[9.5px] font-semibold leading-none ${LEVEL_CLASS[level]}`}>
      {LEVEL_TEXT[level]}
    </span>
  )
}

const RISK_SORT: Record<string, number> = { 中风险: 0, 轻风险: 1, 待核实: 2, 正常: 3 }

function ReportOriginalDialog({
  memberId,
  memberName,
  open,
  onOpenChange,
}: {
  memberId: string
  memberName: string
  open: boolean
  onOpenChange: (open: boolean) => void
}) {
  const report = MEMBER_WELLNESS[memberId]
  if (!report || report.consent !== "active") return null
  const ordered = [...report.risks].sort((a, b) => RISK_SORT[a.level] - RISK_SORT[b.level])
  const flagged = ordered.filter((risk) => risk.level === "轻风险" || risk.level === "中风险").length
  const unresolved = ordered.filter((risk) => risk.level === "待核实").length

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-h-[92dvh] gap-0 rounded-t-[32px] bg-[#F1EBDD] p-0">
        <DialogHeader className="px-5 pb-2 pt-5">
          <div className="flex items-center gap-2.5">
            <span className="grid size-10 place-items-center rounded-full bg-[#0F5132] text-white">
              <FileText className="size-[18px]" />
            </span>
            <div>
              <DialogTitle className="text-[18px] font-semibold">体质检测报告原文</DialogTitle>
              <DialogDescription className="mt-0.5 text-[11px]">
                {memberName} · 检测方报告 · {report.reportDate} · 演示原文
              </DialogDescription>
            </div>
          </div>
        </DialogHeader>

        <div className="no-scrollbar flex-1 overflow-y-auto px-4 pb-4 pt-2">
          <article className="rounded-[24px] bg-[#FFFDF8] px-5 pb-6 pt-6 shadow-[0_16px_36px_rgba(60,48,25,0.12)]">
            <div className="flex items-center justify-between gap-2">
              <p className="text-[9px] font-semibold tracking-[0.16em] text-[#A39882]">检测方报告 · 原文样式</p>
              <span className="rounded-full bg-[#FBF0DE] px-2 py-0.5 text-[9px] font-semibold text-[#8F6320]">演示原文</span>
            </div>
            <h2 className="mt-5 text-[22px] font-semibold leading-tight tracking-[-0.02em] text-[#2B3A30]">体质检测报告</h2>
            <p className="mt-1.5 text-[10.5px] text-[#8A8F80]">报告编号 {report.reportCode} · 报告日期 {report.reportDate}</p>
            <div className="mt-4 grid grid-cols-2 gap-2 rounded-2xl bg-[#FAF7F0] px-3.5 py-3 text-[10px] text-[#6B7A70]">
              <p>受检人：{memberName}（脱敏）</p>
              <p>报告来源：检测方</p>
              <p>门店：紫薇壹号店</p>
              <p>用途：本店服务参考</p>
            </div>
            <div className="my-5 h-px bg-[#E9E1D2]" />

            <div className="flex items-baseline justify-between gap-2">
              <h3 className="text-[15px] font-semibold text-[#2B3A30]">
                风险提示 <span className="ml-1 text-[10px] font-normal text-[#9A9B8A]">14 项</span>
              </h3>
              <span className="text-[9px] text-[#9A9B8A]">检测方原始分级</span>
            </div>
            <p className="mt-1 text-[9.5px] leading-relaxed text-[#9A9B8A]">
              以下保留检测方原始名称与分级；{flagged} 项需留意，{unresolved} 项待核实。原文摘录，不重命名。
            </p>

            <div className="mt-3 space-y-1">
              {ordered.map((risk, index) => {
                const flaggedRow = risk.level === "轻风险" || risk.level === "中风险"
                return (
                  <div
                    key={risk.code}
                    className={`flex items-start gap-2.5 rounded-xl px-2.5 py-2 ${
                      flaggedRow ? "bg-[#FBF3E4]" : risk.level === "待核实" ? "bg-[#F5F0E7]" : ""
                    }`}
                  >
                    <span className="w-5 shrink-0 pt-0.5 text-[9.5px] tabular-nums text-[#B5AEA0]">{String(index + 1).padStart(2, "0")}</span>
                    <div className="min-w-0 flex-1">
                      <p className={`text-[11.5px] leading-tight ${flaggedRow ? "font-semibold text-[#4A3414]" : "text-[#4E5F53]"}`}>{risk.name}</p>
                      {risk.reason ? <p className="mt-0.5 text-[9px] leading-relaxed text-[#8A978D]">{risk.reason}</p> : null}
                    </div>
                    <LevelPill level={risk.level} />
                  </div>
                )
              })}
            </div>

            <div className="mt-5 rounded-2xl bg-[#FAF7F0] px-3.5 py-3 text-[9.5px] leading-relaxed text-[#8A8A7A]">
              本报告为健康风险提示，不作为临床诊断、治疗或用药依据。检测结果受设备、采集条件与个体差异影响；如有不适，请咨询专业医生。报告日期：{report.reportDate}。
            </div>
            <p className="mt-4 text-center text-[9px] text-[#B5AEA0]">— 原文摘录结束 · 演示样式 —</p>
          </article>
          <p className="px-2 pb-2 pt-3 text-[10px] leading-relaxed text-[#8A7E68]">
            演示原文为脱敏样式，不包含真实身份、完整原站图片或真实检测数据。线上原站完整报告仅顾客本人可打开；员工端若正式查看原文，需另行授权、权限与内容评审。
          </p>
        </div>

        <div className="border-t border-[#E9E1D2] bg-[#FAF6EE] p-4">
          <button
            type="button"
            onClick={() => onOpenChange(false)}
            className="flex h-11 w-full items-center justify-center rounded-full bg-[#0F5132] text-[12px] font-semibold text-white transition-transform active:scale-[0.98]"
          >
            返回 14 项风险摘要
          </button>
        </div>
      </DialogContent>
    </Dialog>
  )
}

export function MemberWellnessSection({
  memberId,
  memberName,
  showToast,
}: {
  memberId: string
  memberName: string
  showToast: (message: string) => void
}) {
  const wellness: MemberWellness = MEMBER_WELLNESS[memberId] ?? { consent: "none" }
  const [infoOpen, setInfoOpen] = useState(false)
  const [reportOpen, setReportOpen] = useState(false)
  const [adopted, setAdopted] = useCState(`c-v9-adopted-${memberId}`, false)

  if (wellness.consent !== "active") {
    const expired = wellness.consent === "expired"
    return (
      <>
        <CSection title="体质检测" hint={expired ? "授权已到期" : "未授权"} action="了解授权" onAction={() => setInfoOpen(true)}>
          <div className="rounded-[28px] bg-white p-5 shadow-[0_10px_26px_rgba(24,45,32,0.055)]">
            <div className="flex items-start gap-3.5">
              <span className="grid size-11 shrink-0 place-items-center rounded-full bg-[#F3EEE4] text-[#7A6F5D]">
                <Lock className="size-[19px]" strokeWidth={1.7} />
              </span>
              <div className="min-w-0 flex-1">
                <p className="text-[14px] font-semibold text-[#35473B]">{expired ? "服务参考授权已到期" : "尚未获得服务参考授权"}</p>
                <p className="mt-1 text-[11.5px] leading-relaxed text-[#6B7A70]">
                  {expired
                    ? `授权已于 ${wellness.expiredAt} 到期，报告内容与 AI 摘要已隐藏；需顾客重新授权后才能查看。`
                    : "报告只在顾客本人处可读。若顾客愿意，可在到店时说明用途，由顾客本人单独授权；未授权不展示报告、风险或 AI 摘要。"}
                </p>
                <div className="mt-3 flex items-start gap-2 rounded-2xl bg-[#FAF7F0] px-3.5 py-3 text-[10.5px] leading-relaxed text-[#7D8C80]">
                  <ShieldCheck className="mt-0.5 size-3.5 shrink-0 text-[#197A3B]" />
                  <span>授权独立于登录、会员与回访；不与领券、入会、服务捆绑。不展示“是否做过检测”或任何健康字段。</span>
                </div>
                <button
                  type="button"
                  onClick={() => setInfoOpen(true)}
                  className="mt-3 inline-flex h-10 items-center gap-1.5 rounded-full bg-[#F3EEE4] px-4 text-[11.5px] font-semibold text-[#5E4F38]"
                >
                  了解授权范围
                  <ArrowRight className="size-3.5" />
                </button>
              </div>
            </div>
          </div>
        </CSection>
        <InfoDialog open={infoOpen} onOpenChange={setInfoOpen} mode="consent" />
      </>
    )
  }

  const flagged = wellness.risks.filter((risk) => risk.level === "轻风险" || risk.level === "中风险")
  const unresolved = wellness.risks.filter((risk) => risk.level === "待核实")
  const normalCount = wellness.risks.filter((risk) => risk.level === "正常").length
  const orderedRisks = [...wellness.risks].sort((a, b) => RISK_SORT[a.level] - RISK_SORT[b.level])

  return (
    <>
      <div className="overflow-hidden rounded-[28px] bg-white shadow-[0_12px_30px_rgba(24,45,32,0.06)]">
        <div className="flex items-start justify-between gap-3 px-5 pt-5">
          <div className="flex items-center gap-2.5">
            <span className="grid size-9 place-items-center rounded-[12px] bg-[#E6F1E9] text-[#0F5132]">
              <HeartPulse className="size-[17px]" />
            </span>
            <div>
              <p className="text-[14px] font-semibold tracking-[-0.01em]">检测方报告</p>
              <p className="mt-0.5 flex items-center gap-1.5 text-[10.5px] text-[#8A8F80]">
                <CalendarDays className="size-3" />
                {wellness.reportDate} · {wellness.source}
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={() => setInfoOpen(true)}
            aria-label="授权与用途"
            className="inline-flex shrink-0 items-center gap-1 rounded-full bg-[#E6F1E9] px-2.5 py-1 text-[10px] font-semibold text-[#0F5132]"
          >
            <BadgeCheck className="size-3" />
            已授权
          </button>
        </div>

        {/* 原文入口：用户明确要求的按钮 */}
        <div className="mx-4 mt-4">
          <button
            type="button"
            onClick={() => setReportOpen(true)}
            className="flex h-11 w-full items-center justify-between gap-2 rounded-full bg-[#0F5132] px-4 text-[12px] font-semibold text-white shadow-[0_8px_18px_rgba(15,81,50,0.20)] transition-transform active:scale-[0.985] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#197A3B] focus-visible:ring-offset-2"
          >
            <span className="inline-flex items-center gap-1.5">
              <FileText className="size-4" />
              查看体质检测报告原文
            </span>
            <span className="inline-flex items-center gap-1 text-[10px] font-medium text-white/60">
              演示原文
              <ArrowRight className="size-3.5" />
            </span>
          </button>
        </div>

        {/* AI service reference */}
        <div className="mx-4 mt-4 rounded-[22px] bg-gradient-to-br from-[#FBF3E6] via-[#FAEEDB] to-[#F5E5CB] p-4">
          <div className="flex items-center justify-between gap-2">
            <span className="inline-flex items-center gap-1.5 rounded-full bg-white/70 px-2.5 py-1 text-[10.5px] font-semibold text-[#8F6320]">
              <Sparkles className="size-3" />
              AI 服务参考
            </span>
            <span className="text-[9.5px] text-[#9A7B4B]">AI 整理 · 请核对</span>
          </div>
          <p className="mt-3 text-[10.5px] font-semibold tracking-[0.08em] text-[#9A7B4B]">{wellness.aiRef.kicker}</p>
          <p className="mt-1 text-[15px] font-semibold leading-snug tracking-[-0.01em] text-[#3F2C10]">{wellness.aiRef.lead}</p>
          <div className="mt-3 rounded-2xl bg-white/65 px-3.5 py-3">
            <p className="text-[10px] font-medium text-[#9A7B4B]">自然问一句</p>
            <p className="mt-1 text-[12.5px] leading-relaxed text-[#4A3414]">“{wellness.aiRef.question}”</p>
          </div>
          <p className="mt-2.5 text-[10px] leading-relaxed text-[#8A6E42]">{wellness.aiRef.evidence}</p>
          <p className="mt-1 text-[10px] leading-relaxed text-[#8A6E42]">{wellness.aiRef.boundary}</p>
          <div className="mt-3 flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={() => {
                setAdopted(true)
                showToast("已采用到本次服务参考（演示），不会自动写入偏好/标签")
              }}
              aria-pressed={adopted}
              className={`inline-flex h-9 items-center gap-1.5 rounded-full px-3.5 text-[11px] font-semibold transition-transform active:scale-[0.97] ${
                adopted ? "bg-[#E6F1E9] text-[#0F5132]" : "bg-[#0F5132] text-white"
              }`}
            >
              <ClipboardCheck className="size-3.5" />
              {adopted ? "已采用到本次服务参考" : "采用到本次服务参考"}
            </button>
            <button
              type="button"
              onClick={() => showToast("依据：报告日期、14 项风险提示与审核版服务参考；可点击原文按钮核对")}
              className="inline-flex h-9 items-center gap-1.5 px-2 text-[10.5px] font-medium text-[#8F6320]"
            >
              查看依据
            </button>
          </div>
        </div>

        <div className="px-5 pb-5 pt-5">
          {/* 14 risks only — no nine physique scores */}
          <div className="flex items-baseline justify-between gap-2">
            <h3 className="text-[15px] font-semibold tracking-[-0.01em] text-[#2F4035]">14 项风险提示</h3>
            <span className="text-[9.5px] text-[#A0AAA1]">源名称 / 源分级</span>
          </div>
          <p className="mt-1 text-[10px] leading-relaxed text-[#8A978D]">
            {flagged.length} 项需留意 · {unresolved.length} 项待核实 · {normalCount} 项正常；全部 14 项如下。
          </p>

          <div className="mt-3 space-y-1.5">
            {orderedRisks.map((risk) => {
              const isFlagged = risk.level === "轻风险" || risk.level === "中风险"
              return (
                <div
                  key={risk.code}
                  className={`flex items-start justify-between gap-2 rounded-2xl px-3 py-2.5 ${
                    isFlagged ? "bg-[#FAF4E9]" : risk.level === "待核实" ? "bg-[#F5F1EA]" : "bg-[#F8F9F6]"
                  }`}
                >
                  <div className="min-w-0">
                    <p className={`text-[11.5px] leading-tight ${isFlagged ? "font-semibold text-[#4A3414]" : risk.level === "正常" ? "text-[#7D8C80]" : "text-[#5C5142]"}`}>{risk.name}</p>
                    {risk.reason ? <p className="mt-0.5 text-[9px] leading-relaxed text-[#8A978D]">{risk.reason}</p> : null}
                  </div>
                  <LevelPill level={risk.level} />
                </div>
              )
            })}
          </div>

          <p className="mt-3 rounded-2xl bg-[#FAF7F0] px-3 py-2.5 text-[9.5px] leading-relaxed text-[#7D8C80]">
            报告提示不是诊断，正常不等于排除疾病；分级不代表临床紧急程度。完整原文可点上方按钮查看（演示样式）；线上原站报告仅顾客本人可打开。
          </p>
          <div className="mt-3 flex items-start gap-2 rounded-2xl bg-[#F3F8F4] px-3 py-2.5 text-[9.5px] leading-relaxed text-[#587063]">
            <ShieldCheck className="mt-0.5 size-3.5 shrink-0 text-[#197A3B]" />
            <span>
              授权 {wellness.grantedAt} 至 {wellness.expiresAt} · 仅本店服务参考 · 不用于营销/定价/推送。顾客可撤回；撤回或到期后本区隐藏。
            </span>
          </div>
        </div>
      </div>
      <InfoDialog open={infoOpen} onOpenChange={setInfoOpen} mode="consent" />
      <ReportOriginalDialog memberId={memberId} memberName={memberName} open={reportOpen} onOpenChange={setReportOpen} />
    </>
  )
}

/* ------------------------------------------------------------------ */
/* AI 回访 dialog                                                      */
/* ------------------------------------------------------------------ */

const RETURN_RESULTS: { key: string; label: string; hint?: string }[] = [
  { key: "not_reached", label: "未联系上", hint: "稍后跟进" },
  { key: "awaiting_reply", label: "已联系待回复" },
  { key: "replied", label: "已回复" },
  { key: "closed", label: "无需再联系" },
  { key: "do_not_contact", label: "顾客要求不再联系", hint: "全局停止" },
]

export function CReturnDialog({
  member,
  open,
  onOpenChange,
  showToast,
  onDoNotContact,
}: {
  member: Member | null
  open: boolean
  onOpenChange: (open: boolean) => void
  showToast: (message: string) => void
  onDoNotContact?: (memberId: string) => void
}) {
  const script = member ? RETURN_SCRIPTS[member.id] : null
  const [opening, setOpening] = useState(script?.opening ?? "")
  const [result, setResult] = useState("")

  useEffect(() => {
    if (!open || !member) return
    const next = RETURN_SCRIPTS[member.id]
    if (!next) return
    setOpening(next.opening)
    setResult("")
  }, [open, member])

  if (!member || !script) return null

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-h-[90dvh] gap-0 rounded-t-[32px] bg-[#FAF6EE] p-0">
        <DialogHeader className="px-5 pb-2 pt-5">
          <div className="flex items-center gap-2.5">
            <span className="grid size-10 place-items-center rounded-full bg-[#0F5132] text-white">
              <MessageCircle className="size-[18px]" />
            </span>
            <div>
              <DialogTitle className="text-[18px] font-semibold">AI 回访草稿</DialogTitle>
              <DialogDescription className="mt-0.5 text-[11px]">
                {member.name} · {script.due} · 目标态 · 演示
              </DialogDescription>
            </div>
          </div>
        </DialogHeader>

        <div className="no-scrollbar flex-1 space-y-4 overflow-y-auto px-4 pb-4 pt-2">
          {/* allowed channels */}
          <section className="rounded-[24px] bg-white p-4 shadow-[0_8px_22px_rgba(24,45,32,0.05)]">
            <div className="flex items-center justify-between gap-2">
              <p className="text-[12px] font-semibold text-[#35473B]">获准触达</p>
              <span className="text-[9.5px] text-[#8A978D]">回访联系授权内</span>
            </div>
            <div className="mt-2.5 flex flex-wrap gap-2">
              {script.channels.map((channel) => (
                <span key={channel} className="inline-flex items-center gap-1 rounded-full bg-[#E6F1E9] px-3 py-1.5 text-[11px] font-semibold text-[#0F5132]">
                  {channel === "电话" ? <Phone className="size-3" /> : <Leaf className="size-3" />}
                  {channel}
                </span>
              ))}
              <span className="inline-flex items-center rounded-full border border-dashed border-[#DED6C7] px-3 py-1.5 text-[10px] text-[#A0AAA1]">短信 · 未启用</span>
              <span className="inline-flex items-center rounded-full border border-dashed border-[#DED6C7] px-3 py-1.5 text-[10px] text-[#A0AAA1]">企微外发 · 仅内部</span>
            </div>
            <p className="mt-2.5 text-[10px] leading-relaxed text-[#8A978D]">
              当前回访联系授权只允许“电话 / 到店当面沟通”；AI 不自动拨号、不自动发消息。营销短信未启用。
            </p>
          </section>

          {/* AI draft */}
          <section className="rounded-[24px] bg-gradient-to-br from-[#FBF3E6] via-[#FAEEDB] to-[#F5E5CB] p-4 shadow-[0_10px_26px_rgba(140,98,36,0.10)]">
            <div className="flex items-center justify-between gap-2">
              <span className="inline-flex items-center gap-1.5 text-[11px] font-semibold text-[#8F6320]">
                <Sparkles className="size-3.5" />
                AI 起草 · 可改
              </span>
              <span className="text-[9.5px] text-[#9A7B4B]">只作开场参考</span>
            </div>
            <label htmlFor="c-return-opening" className="mt-3 block text-[10px] font-medium text-[#9A7B4B]">开场参考</label>
            <textarea
              id="c-return-opening"
              value={opening}
              onChange={(event) => setOpening(event.target.value)}
              rows={3}
              className="mt-1.5 w-full resize-none rounded-2xl border-0 bg-white/70 px-3.5 py-3 text-[12px] leading-relaxed text-[#4A3414] outline-none ring-1 ring-white/60 placeholder:text-[#B5A58A] focus:ring-2 focus:ring-[#B07A2E]"
            />
            <p className="mt-2 text-[10px] font-medium text-[#9A7B4B]">问题参考</p>
            <p className="mt-1 rounded-2xl bg-white/65 px-3.5 py-3 text-[11.5px] leading-relaxed text-[#4A3414]">“{script.question}”</p>
            <p className="mt-2.5 text-[10px] leading-relaxed text-[#8A6E42]">依据：{script.evidence}</p>
            <p className="mt-1 text-[10px] leading-relaxed text-[#8A6E42]">
              不引用报告病名、不做诊断或推销；如顾客主动提到健康不适，按门店规范处理，必要时建议专业评估。
            </p>
            <div className="mt-3 flex flex-wrap gap-2">
              <button
                type="button"
                onClick={() => {
                  const text = `${opening}
${script.question}`
                  if (!navigator.clipboard?.writeText) {
                    showToast("当前环境不支持自动复制，请手动选择文字")
                    return
                  }
                  navigator.clipboard
                    .writeText(text)
                    .then(() => showToast("已复制开场草稿，发送/联系前请核对"))
                    .catch(() => showToast("复制失败，请手动选择文字复制"))
                }}
                className="inline-flex h-9 items-center gap-1.5 rounded-full bg-white/80 px-3.5 text-[11px] font-semibold text-[#7A5A2B]"
              >
                <FileText className="size-3.5" />
                复制草稿
              </button>
              <button
                type="button"
                onClick={() => showToast("回访草稿由 AI 生成，需你核对并自行联系")}
                className="inline-flex h-9 items-center gap-1.5 px-2 text-[10.5px] font-medium text-[#8F6320]"
              >
                <Info className="size-3.5" />
                生成说明
              </button>
            </div>
          </section>

          {/* result */}
          <section className="rounded-[24px] bg-white p-4 shadow-[0_8px_22px_rgba(24,45,32,0.05)]">
            <div className="flex items-center justify-between gap-2">
              <p className="text-[12px] font-semibold text-[#35473B]">联系后，记录本次结果</p>
              <span className="text-[9.5px] text-[#8A978D]">由你填写</span>
            </div>
            <div className="mt-2.5 flex flex-wrap gap-2">
              {RETURN_RESULTS.map((item) => {
                const active = result === item.key
                return (
                  <button
                    key={item.key}
                    type="button"
                    aria-pressed={active}
                    onClick={() => setResult(item.key)}
                    className={`inline-flex h-9 items-center gap-1 rounded-full px-3.5 text-[11px] font-medium transition-colors ${
                      active
                        ? "bg-[#0F5132] font-semibold text-white"
                        : item.key === "do_not_contact"
                          ? "bg-[#FAF7F0] text-[#8A6E42]"
                          : "bg-[#F6F2E9] text-[#6B7A70]"
                    }`}
                  >
                    {item.label}
                  </button>
                )
              })}
            </div>
            {result === "do_not_contact" ? (
              <div className="mt-3 flex items-start gap-2 rounded-2xl bg-[#FBF0DE] px-3.5 py-3 text-[10.5px] leading-relaxed text-[#7A5A2B]">
                <CircleAlert className="mt-0.5 size-3.5 shrink-0 text-[#B07A2E]" />
                <span>保存后，本店对该顾客的其他回访与提醒也会停止。AI 不能再换渠道联系。</span>
              </div>
            ) : null}
            <button
              type="button"
              disabled={!result}
              onClick={() => {
                showToast(result === "do_not_contact" ? "已记录：顾客要求不再联系，停止后续回访（演示）" : "已保存回访结果与下次提醒（演示）")
                if (result === "do_not_contact") onDoNotContact?.(member.id)
                onOpenChange(false)
              }}
              className={`mt-3.5 flex h-11 w-full items-center justify-center rounded-full text-[12px] font-semibold transition-opacity ${
                result ? "bg-[#0F5132] text-white" : "bg-[#E9E2D5] text-[#9A9487]"
              }`}
            >
              保存回访结果
            </button>
            <p className="mt-2 text-center text-[9.5px] text-[#9A9F93]">
              本实验室不发送真实短信/企微，也不写入真实回访记录。
            </p>
          </section>

          <div className="flex items-start gap-2 rounded-2xl bg-white/60 px-3.5 py-3 text-[10px] leading-relaxed text-[#7D8C80]">
            <ShieldCheck className="mt-0.5 size-3.5 shrink-0 text-[#197A3B]" />
            <span>回访从当前回访联系授权出发（与服务参考/报告授权分开）；换负责人/授权过期须重新校验。AI 只准备草稿，是否联系、如何联系、结果如何，由人决定并记录。</span>
          </div>
        </div>
      </DialogContent>
    </Dialog>
  )
}
