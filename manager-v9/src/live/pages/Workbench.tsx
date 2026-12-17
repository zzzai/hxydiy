import { ArrowRight, Camera, CheckCircle2, ChevronRight, Clock3, ListChecks, Mic, ShieldCheck } from "lucide-react"

import { CPageHeader, CSection, Pill } from "@/components/manager/c/CShell"
import { legacyRecordingsHref, type ApiDaily, type ApiToday, type ApiWorkbench } from "../api"
import { cnDate, LegacyLink, openLegacyPath, panel, shortStoreName, smallMuted, Tag, timeOf } from "../ui"

function issueTitle(today: ApiToday | undefined): { label: string; title: string; body: string; area: string } | null {
  const issue = today?.issues?.[0]
  if (issue) {
    return {
      label: issue.label,
      title: `先处理${issue.label}的问题`,
      body: issue.action || issue.evidence || issue.location || "打开巡检详情查看复核建议，处理后再拍照复核。",
      area: issue.area,
    }
  }
  return null
}

export function LiveWorkbench({
  today,
  workbench,
  daily,
  staffName,
  onNavigate,
  onOpenInspection,
  onOpenMember,
  onAvatar,
  onAI,
}: {
  today?: ApiToday
  workbench?: ApiWorkbench
  daily?: ApiDaily
  staffName: string
  onNavigate: (key: "daily" | "live" | "members" | "business") => void
  onOpenInspection: (area?: string) => void
  onOpenMember: (id: string) => void
  onAvatar: () => void
  onAI?: () => void
}) {
  const top = issueTitle(today)
  const total = daily?.completion.areas_total ?? today?.areas.length ?? 0
  const done = daily?.completion.areas_done ?? 0
  const remaining = Math.max(total - done, 0)
  const nextArea = daily?.areas.find((area) => !area.done) ?? today?.areas.find((area) => today.checklist.find((item) => item.key === area.key && !item.photographed))
  const issues = today?.issues ?? []
  const summary = workbench?.summary
  const followups = today?.followups ?? []
  const followupCount = followups.length
  const meetings = daily?.meetings ?? []
  const meeting = meetings[0]
  const storeName = shortStoreName(today?.store_name)
  const staffChar = staffName.slice(0, 1) || "店"

  return (
    <>
      <CPageHeader
        eyebrow={cnDate(today?.business_date)}
        title={`${greetingSafe()}，${staffChar}店长`}
        meta={`${storeName} · 数据截至 ${timeOf(today?.as_of, false)}`}
        onAvatar={onAvatar}
        onAI={onAI}
        avatarText={staffChar}
      />
      <div className="flex-1 space-y-7 px-5 pb-5 pt-5">
        <section className="relative overflow-hidden rounded-[30px] bg-[#0F5132] p-6 text-white shadow-[0_20px_44px_rgba(15,81,50,0.30)]">
          <div className="pointer-events-none absolute inset-0 bg-[radial-gradient(120%_90%_at_100%_0%,rgba(224,186,116,0.38)_0%,transparent_56%)]" />
          <div className="pointer-events-none absolute -right-16 -top-20 size-60 rounded-full border border-white/10" />
          <div className="pointer-events-none absolute -right-8 -top-12 size-40 rounded-full border border-white/[0.07]" />
          <div className="relative">
            <div className="flex items-center justify-between gap-2">
              <span className="inline-flex items-center gap-1.5 rounded-full bg-white/15 px-3 py-1.5 text-[11px] font-medium text-white/95">
                <ShieldCheck className="size-3.5" />
                {issues.length ? "优先处理 · 巡检整改" : "今日 · 巡检与经营"}
              </span>
              <span className="text-[11px] text-white/70">{timeOf(today?.as_of, false)} 更新</span>
            </div>
            <h2 className="mt-5 text-[30px] font-semibold leading-[1.22] tracking-[-0.035em]">
              {top ? (
                <>
                  先处理<span className="text-[#F4D8A5]">{top.label}</span>的问题
                </>
              ) : remaining > 0 ? (
                <>
                  还有 <span className="text-[#F4D8A5]">{remaining}</span> 个区域待巡检
                </>
              ) : (
                "今天的关键事项已清"
              )}
            </h2>
            <p className="mt-2 max-w-[315px] text-[13px] leading-[1.8] text-white/75">
              {top
                ? top.body
                : remaining > 0
                  ? `下一个区域：${nextArea?.label ?? "区域巡检"}。拍完照会自动提交照片复核，店长确认后进入整改。`
                  : "今日巡检与主要待办已完成；可在下方查看经营概览。"}
            </p>
            <div className="mt-5 flex flex-wrap items-center gap-3">
              <button
                type="button"
                onClick={() => (top ? onOpenInspection(top.area) : onNavigate("daily"))}
                className="inline-flex h-12 items-center gap-1.5 rounded-full bg-white px-6 text-[14px] font-semibold text-[#0F5132] shadow-[0_10px_22px_rgba(0,0,0,0.18)] transition-transform active:scale-[0.97] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-white focus-visible:ring-offset-2 focus-visible:ring-offset-[#0F5132]"
              >
                {top ? "去处理" : "查看日常"}
                <ArrowRight className="size-4" />
              </button>
              <button
                type="button"
                onClick={() => onNavigate("daily")}
                className="inline-flex h-12 items-center rounded-full px-3 text-[13px] font-medium text-white/85 underline-offset-4 hover:underline"
              >
                今日巡检与晨会
              </button>
            </div>
            <div className="mt-4 flex flex-wrap gap-x-4 gap-y-1 text-[11px] text-white/65">
              <span>已巡检 {done}/{total}</span>
              <span>待处理 {issues.length} 项</span>
              <span>今日会员回访 {followupCount} 件</span>
              {daily?.inspection_ai_enabled ? <span>照片复核已开启</span> : null}
            </div>
          </div>
        </section>

        <CSection title="接下来" hint={`${remaining + followupCount + (meeting ? 0 : 1)} 件`}>
          <div className="space-y-3">
            <button
              type="button"
              onClick={() => (nextArea ? onOpenInspection(nextArea.key) : onNavigate("daily"))}
              className="flex w-full items-center gap-3.5 rounded-[24px] bg-white p-4 text-left shadow-[0_10px_26px_rgba(24,45,32,0.055)] transition-transform active:scale-[0.985] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#197A3B]"
            >
              <span className="grid size-12 shrink-0 place-items-center rounded-full bg-gradient-to-br from-[#F4E6CF] to-[#E8D1AC] text-[#7A5A26]">
                <Camera className="size-[21px]" strokeWidth={1.8} />
              </span>
              <span className="min-w-0 flex-1">
                <span className="flex items-center gap-1.5 text-[11px] font-medium text-[#8A5A1E]">
                  <span className="size-1.5 rounded-full bg-[#C08A3E]" /> 巡检 · {remaining ? "待拍" : issues.length ? "待整改" : "已清"}
                </span>
                <span className="mt-1 block text-[15px] font-semibold leading-snug">
                  {nextArea ? `接着巡检 · ${nextArea.label}` : issues.length ? `巡检已拍完 · ${issues.length} 项待处理` : "今日区域巡检已完成"}
                </span>
                <span className="mt-0.5 block text-[12px] leading-relaxed text-[#6B7A70]">
                  {daily ? `已巡检 ${done}/${total} 个区域${issues.length ? ` · ${issues.length} 项待整改/补拍` : ""}` : "读取今日巡检进度"}
                </span>
              </span>
              <ChevronRight className="size-5 shrink-0 text-[#7C8A7E]" />
            </button>

            <button
              type="button"
              onClick={() => {
                if (followups.length) onOpenMember(String(followups[0].member_id ?? followups[0].id))
                else onNavigate("members")
              }}
              className="flex w-full items-center gap-3.5 rounded-[24px] bg-white p-4 text-left shadow-[0_10px_26px_rgba(24,45,32,0.055)] transition-transform active:scale-[0.985] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#197A3B]"
            >
              <span className="grid size-12 shrink-0 place-items-center rounded-full bg-[#E6F1E9] text-[#197A3B]">
                <ListChecks className="size-[22px]" strokeWidth={1.8} />
              </span>
              <span className="min-w-0 flex-1">
                <span className="flex items-center gap-1.5 text-[11px] font-medium text-[#197A3B]">
                  <span className="size-1.5 rounded-full bg-[#2F8A58]" /> 会员 · 跟进
                </span>
                <span className="mt-1 block text-[15px] font-semibold leading-snug">
                  {followupCount ? `${followupCount} 位会员待回访` : "今天暂无会员回访任务"}
                </span>
                <span className="mt-0.5 block text-[12px] leading-relaxed text-[#6B7A70]">
                  {followupCount ? "打开会员详情记录跟进结果；不自动外发。" : "可查看会员洞察或从旧版发起；现场评价待回访请到「现场」查看。"}
                </span>
              </span>
              <ChevronRight className="size-5 shrink-0 text-[#7C8A7E]" />
            </button>

            <a
              href={legacyRecordingsHref()}
              onClick={(event) => {
                if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey || event.button !== 0) return
                event.preventDefault()
                openLegacyPath(legacyRecordingsHref())
              }}
              className="flex w-full items-center gap-3.5 rounded-[24px] bg-white p-4 text-left shadow-[0_10px_26px_rgba(24,45,32,0.055)] transition-transform active:scale-[0.985] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#197A3B]"
            >
              <span className="grid size-12 shrink-0 place-items-center rounded-full bg-[#FBF0DE] text-[#8A5A1E]">
                <Mic className="size-[22px]" strokeWidth={1.8} />
              </span>
              <span className="min-w-0 flex-1">
                <span className="flex items-center gap-1.5 text-[11px] font-medium text-[#8A5A1E]">
                  <span className="size-1.5 rounded-full bg-[#C08A3E]" /> 晨会 · {meeting ? "已录制" : "待录制"}
                </span>
                <span className="mt-1 block text-[15px] font-semibold leading-snug">
                  {meeting ? "查看今日晨会记录" : "今天还没有晨会录音"}
                </span>
                <span className="mt-0.5 block text-[12px] leading-relaxed text-[#6B7A70]">
                  {meeting ? "会议纪要与确认事项以旧版记录页为准。" : "进入会议录音室开始录制；仅店长与授权人可查看。"}
                </span>
              </span>
              <ChevronRight className="size-5 shrink-0 text-[#7C8A7E]" />
            </a>
          </div>
        </CSection>

        <CSection title="店里的此刻" action="去现场 →" onAction={() => onNavigate("live")}>
          <div className={panel}>
            <div className="grid grid-cols-3 gap-2">
              {[
                [summary?.waiting_service ?? 0, "待服务", "text-[#8A5A1E]"],
                [summary?.in_service ?? 0, "服务中", "text-[#1F2B24]"],
                [summary?.completed_today ?? 0, "今日完成", "text-[#1F2B24]"],
              ].map(([value, label, tone]) => (
                <div key={String(label)} className="text-center">
                  <p className={`text-[27px] font-semibold leading-none tracking-[-0.03em] tabular-nums ${tone}`}>{String(value)}</p>
                  <p className="mt-2 text-[11px] text-[#6B7A70]">{String(label)}</p>
                </div>
              ))}
            </div>
            <div className="mt-4 flex flex-wrap items-center justify-between gap-2 border-t border-[#F2EFE7] pt-3.5 text-[11px] text-[#5F6F64]">
              <span>今日选单 {summary?.today_orders ?? 0} · 未分配 {summary?.unassigned_service ?? 0}</span>
              <span>待结账 {summary?.pending_checkout ?? 0} · 异常 {summary?.attention ?? 0}</span>
            </div>
          </div>
        </CSection>

        <CSection title="巡检待处理" hint={issues.length ? `前 ${Math.min(3, issues.length)} 项` : undefined} action={issues.length ? `查看全部 ${issues.length} 项 →` : undefined} onAction={() => onNavigate("daily")}>
          {issues.length ? (
            <div className="overflow-hidden rounded-[26px] bg-white shadow-[0_10px_26px_rgba(24,45,32,0.055)]">
              {issues.slice(0, 3).map((issue, index) => (
                <div key={`${issue.id}-${issue.area}`}>
                  {index > 0 ? <div className="mx-4 h-px bg-[#F2EFE7]" /> : null}
                  <button
                    type="button"
                    onClick={() => onOpenInspection(issue.area)}
                    className="flex w-full items-center gap-3.5 px-4 py-4 text-left transition-colors hover:bg-[#FCFAF5] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-[#197A3B]"
                  >
                    <span className="grid size-10 shrink-0 place-items-center rounded-full bg-[#FBEAE3] text-[#A9482F]">
                      {issue.status === "retake" ? <Camera className="size-[18px]" /> : <CheckCircle2 className="size-[18px]" />}
                    </span>
                    <span className="min-w-0 flex-1">
                      <span className="flex flex-wrap items-center gap-2 text-[14px] font-semibold">
                        {issue.label}
                        <Pill tone="gold">{issue.status === "retake" ? "需补拍" : issue.status === "fix" ? "需整改" : "待复核"}</Pill>
                      </span>
                      <span className={`mt-0.5 block text-[11.5px] leading-relaxed ${mutedSafe()}`}>
                        {issue.action || issue.evidence || issue.location || "点开查看复核依据与处理建议"}
                      </span>
                    </span>
                    <ChevronRight className="size-5 shrink-0 text-[#7C8A7E]" />
                  </button>
                </div>
              ))}
            </div>
          ) : (
            <div className={`${panel} flex items-center gap-3`}>
              <span className="grid size-10 shrink-0 place-items-center rounded-full bg-[#E6F1E9] text-[#197A3B]">
                <CheckCircle2 className="size-[18px]" />
              </span>
              <div>
                <p className="text-[13.5px] font-semibold">当前没有待处理的巡检问题</p>
                <p className={`mt-0.5 ${smallMuted}`}>照片复核发现会在这里提示；点开可看依据与处理建议，整改/补拍沿用旧版流程。</p>
              </div>
            </div>
          )}
        </CSection>

        <div className="flex flex-wrap items-center justify-between gap-2 px-1 text-[11px] text-[#6B7A70]">
          <span className="inline-flex items-center gap-1.5">
            <Clock3 className="size-3.5" /> 数据截至 {timeOf(today?.as_of, false)} · 本店实时接口
          </span>
          <LegacyLink compact label="旧版完整功能" />
        </div>
      </div>
    </>
  )
}

function mutedSafe() {
  return "text-[#6B7A70]"
}

function greetingSafe() {
  const hour = Number(new Intl.DateTimeFormat("en-GB", { timeZone: "Asia/Shanghai", hour: "2-digit", hourCycle: "h23" }).format(new Date()))
  if (hour < 5) return "夜深了"
  if (hour < 11) return "早上好"
  if (hour < 14) return "中午好"
  if (hour < 18) return "下午好"
  return "晚上好"
}
