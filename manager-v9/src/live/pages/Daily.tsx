import { ArrowRight, Camera, Check, ChevronRight, Clock3, Mic, Play, ShieldCheck, Sparkles } from "lucide-react"

import { CPageHeader, CSection, Pill, Ring, SoftNote } from "@/components/manager/c/CShell"
import { legacyRecordingsHref, type ApiDaily, type ApiToday } from "../api"
import { cnDate, LegacyLink, muted, openLegacyPath, panel, shortStoreName, smallMuted, Tag, timeOf } from "../ui"

export function LiveDaily({
  today,
  daily,
  staffName,
  onAvatar,
  onOpenInspection,
  onAI,
}: {
  today?: ApiToday
  daily?: ApiDaily
  staffName: string
  onAvatar: () => void
  onAI?: () => void
  onOpenInspection: (area: string) => void
}) {
  const areas = daily?.areas ?? today?.areas.map((area) => ({ key: area.key, label: area.label, done: !!today.checklist.find((item) => item.key === area.key && item.photographed), photos: [] })) ?? []
  const done = daily?.completion.areas_done ?? areas.filter((area) => area.done).length
  const total = daily?.completion.areas_total ?? areas.length
  const publicAreas = areas.filter((area) => !area.key.startsWith("spa_"))
  const spaAreas = areas.filter((area) => area.key.startsWith("spa_"))
  const publicDone = publicAreas.filter((area) => area.done).length
  const spaDone = spaAreas.filter((area) => area.done).length
  const next = areas.find((area) => !area.done)
  const issues = daily?.open_issues ?? []
  const issueByArea = new Map(issues.map((issue) => [issue.area, issue]))
  const meetings = daily?.meetings ?? []
  const meeting = meetings[0]
  const storeName = shortStoreName(today?.store_name)
  const staffChar = staffName.slice(0, 1) || "店"
  const remaining = Math.max(total - done, 0)

  return (
    <>
      <CPageHeader
        eyebrow={cnDate(today?.business_date)}
        title="日常"
        meta={`${storeName} · 巡检与晨会 · 数据截至 ${timeOf(today?.as_of, false)}`}
        onAvatar={onAvatar}
        onAI={onAI}
        avatarText={staffChar}
      />
      <div className="flex-1 space-y-7 px-5 pb-5 pt-5">
        <section className="flex items-center gap-5 rounded-[30px] bg-white p-6 shadow-[0_14px_34px_rgba(24,45,32,0.07)]">
          <Ring value={total ? done / total : 0} size={110} stroke={9}>
            <div className="text-center">
              <div className="text-[27px] font-semibold leading-none tracking-[-0.03em] tabular-nums">
                {done}
                <span className="text-[14px] font-medium text-[#6B7A70]">/{total}</span>
              </div>
              <div className="mt-1 text-[10px] text-[#6B7A70]">已巡检</div>
            </div>
          </Ring>
          <div className="min-w-0 flex-1">
            <p className="text-[11px] font-semibold tracking-[0.12em] text-[#197A3B]">今日巡检与晨会</p>
            <h2 className="mt-1.5 text-[21px] font-semibold tracking-[-0.02em]">
              {remaining ? `还有 ${remaining} 个区域` : `${total} 个区域已完成`}
            </h2>
            <p className={`mt-1 text-[12px] leading-relaxed ${muted}`}>{next ? `下一处 · ${next.label}` : issues.length ? `所有区域都已拍照；${issues.length} 项待整改/补拍见下方` : "所有区域都已拍照；暂无待处理复核问题。"}</p>
            <button
              type="button"
              onClick={() => (next ? onOpenInspection(next.key) : areas[0] && onOpenInspection(areas[0].key))}
              className="mt-3.5 inline-flex h-10 items-center gap-1.5 rounded-full bg-[#0F5132] px-4 text-[12px] font-semibold text-white transition-transform active:scale-[0.97] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#197A3B] focus-visible:ring-offset-2"
            >
              {next ? "继续巡检" : "查看巡检"}
              <ArrowRight className="size-3.5" />
            </button>
          </div>
        </section>

        <CSection title="区域巡检" hint={`${total} 个区域`}>
          <div className={panel}>
            <div className="space-y-4">
              <div>
                <div className="flex items-baseline justify-between gap-2">
                  <p className="text-[13px] font-semibold">公共区域</p>
                  <span className="text-[11px] tabular-nums text-[#6B7A70]">{publicDone} / {publicAreas.length}</span>
                </div>
                <div className="mt-2 h-1.5 overflow-hidden rounded-full bg-[#F1EEE6]">
                  <div className="h-full rounded-full bg-[#197A3B]" style={{ width: `${publicAreas.length ? (publicDone / publicAreas.length) * 100 : 0}%` }} />
                </div>
                <p className={`mt-1.5 text-[11px] leading-relaxed ${smallMuted}`}>
                  {publicAreas.length ? publicAreas.map((area) => `${area.label}${area.done ? " ✓" : ""}`).join(" · ") : "读取区域清单"}
                </p>
              </div>
              <div>
                <div className="flex items-baseline justify-between gap-2">
                  <p className="text-[13px] font-semibold">SPA 房</p>
                  <span className="text-[11px] tabular-nums text-[#6B7A70]">{spaDone} / {spaAreas.length}</span>
                </div>
                <div className="mt-2 h-1.5 overflow-hidden rounded-full bg-[#F1EEE6]">
                  <div className="h-full rounded-full bg-[#C08A3E]" style={{ width: `${spaAreas.length ? (spaDone / spaAreas.length) * 100 : 0}%` }} />
                </div>
                <p className={`mt-1.5 text-[11px] leading-relaxed ${smallMuted}`}>
                  {spaAreas.length ? spaAreas.map((area) => `${area.label}${area.done ? " ✓" : ""}`).join(" · ") : "读取 SPA 房间清单"}
                </p>
              </div>
            </div>

            <div className="mt-4 flex items-start gap-2 rounded-2xl bg-[#F3F8F4] px-3.5 py-3 text-[11px] leading-relaxed text-[#3F5B4B]">
              <Sparkles className="mt-0.5 size-3.5 shrink-0 text-[#197A3B]" />
              <span>
                {daily?.inspection_ai_enabled
                  ? `每处 1–${daily.max_photos_per_area || 3} 张现拍照片；拍完自动提交照片复核（通过 / 需整改 / 需补拍），店长可复核。`
                  : "今日照片复核未开启；当前仅记录巡检照片与整改结果。"}
              </span>
            </div>

            <div className="mt-4 grid grid-cols-2 gap-2">
              {areas.map((area) => {
                const issue = issueByArea.get(area.key)
                return (
                  <button
                    key={area.key}
                    type="button"
                    onClick={() => onOpenInspection(area.key)}
                    className={`flex min-h-[46px] items-center justify-between gap-2 rounded-2xl px-3.5 py-2.5 text-left text-[12px] font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#197A3B] ${
                      issue ? "bg-[#FBF0DE] text-[#6F4A17]" : area.done ? "bg-[#EEF6F0] text-[#14553A]" : "bg-[#F7F6F1] text-[#3D4A41]"
                    }`}
                  >
                    <span className="truncate">{area.label}</span>
                    {issue ? (
                      <Tag tone="gold">{issue.status === "retake" ? "补拍" : "整改"}</Tag>
                    ) : area.done ? (
                      <Check className="size-4 shrink-0 text-[#197A3B]" />
                    ) : (
                      <ChevronRight className="size-4 shrink-0 text-[#6B7A70]" />
                    )}
                  </button>
                )
              })}
            </div>

            {issues.length ? (
              <div className="mt-4 rounded-2xl border border-[#F0E2CA] bg-[#FFFBF4] px-3.5 py-3">
                <p className="text-[11px] font-semibold text-[#8A5A1E]">待处理 {issues.length} 项</p>
                <div className="mt-2 space-y-2">
                  {issues.slice(0, 3).map((issue) => (
                    <button key={issue.id} type="button" onClick={() => onOpenInspection(issue.area)} className="flex w-full items-center justify-between gap-2 text-left">
                      <span className="min-w-0 flex-1 truncate text-[12px] font-medium text-[#4A3414]">
                        {issue.label} · {issue.status === "retake" ? "需补拍" : "需整改"}
                      </span>
                      <ChevronRight className="size-4 shrink-0 text-[#8A5A1E]" />
                    </button>
                  ))}
                </div>
              </div>
            ) : null}

            <div className="mt-4 flex flex-wrap items-center justify-between gap-2">
              <p className={`text-[11px] leading-relaxed ${smallMuted}`}>巡检清单、照片与复核状态均来自本店今日接口。</p>
              <LegacyLink compact label="去旧版拍照/复核" />
            </div>
          </div>
        </CSection>

        <CSection title="晨会录音" hint={meeting ? "已录制" : "今天待录制"}>
          <a
            href={legacyRecordingsHref()}
            onClick={(event) => {
              if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey || event.button !== 0) return
              event.preventDefault()
              openLegacyPath(legacyRecordingsHref())
            }}
            className="relative block w-full overflow-hidden rounded-[28px] bg-gradient-to-br from-[#FBF1E2] via-[#F8E9D3] to-[#F2DDBE] p-5 text-left shadow-[0_14px_34px_rgba(140,98,36,0.12)] transition-transform active:scale-[0.99] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#B07A2E]"
          >
            <div className="pointer-events-none absolute -right-10 -top-14 size-44 rounded-full border border-white/50" />
            <div className="relative flex items-start justify-between gap-3">
              <div className="flex items-center gap-2.5">
                <span className="grid size-10 place-items-center rounded-full bg-white/80 text-[#8F6320]">
                  <Mic className="size-[19px]" />
                </span>
                <div>
                  <h3 className="text-[15px] font-semibold text-[#4A3414]">晨会录音</h3>
                  <p className="mt-0.5 text-[11px] text-[#6F552C]">
                    {meeting ? (meeting.title || "今日晨会") : "今天还没有录音"}
                  </p>
                </div>
              </div>
              <Pill tone="gold" className="bg-white/70">{meeting ? "已录制" : "待录制"}</Pill>
            </div>
            <div className="relative mt-4 flex items-center gap-3 rounded-2xl bg-white/55 px-3 py-3">
              <span className="grid size-9 shrink-0 place-items-center rounded-full bg-[#0F5132] text-white">
                <Play className="ml-0.5 size-3.5 fill-current" />
              </span>
              <p className="text-[12px] leading-relaxed text-[#5A4525]">
                {meeting ? "查看今日晨会记录、转写与确认事项。" : "进入会议录音室开始录制；录音、转写与归档由现有会议流程处理。"}
              </p>
            </div>
            <div className="relative mt-3.5 flex items-center justify-between">
              <span className="text-[12px] text-[#5A4525]">店长与授权人可查看 · 会议摘要需店长确认</span>
              <span className="inline-flex shrink-0 items-center gap-1 text-[12px] font-semibold text-[#0F5132]">
                查看记录 <ArrowRight className="size-3.5" />
              </span>
            </div>
            <div className="relative mt-3 flex items-center gap-1.5 text-[11px] text-[#6F552C]">
              <ShieldCheck className="size-3.5" />
              录音、转写和归档沿用现有会议流程。
            </div>
          </a>
        </CSection>

        <SoftNote tone="gold">
          <span className="inline-flex items-center gap-1 font-semibold">
            <Sparkles className="size-3.5" />
            一个小闭环
          </span>
          <br />
          巡检发现问题 → 晨会形成决议 → 决议转任务 → 责任人处理 → 复核关闭。照片复核只标记可见问题，店长确认后才进入整改。
        </SoftNote>

        <div className="flex flex-wrap items-center justify-between gap-2 px-1 text-[11px] text-[#6B7A70]">
          <span className="inline-flex items-center gap-1.5">
            <Clock3 className="size-3.5" /> 数据截至 {timeOf(today?.as_of, false)} · 拍摄清单 {total} 个区域
          </span>
          <LegacyLink compact />
        </div>
      </div>
    </>
  )
}
