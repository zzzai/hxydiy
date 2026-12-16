import { useEffect, useState } from "react"
import {
  ArrowRight,
  CalendarDays,
  Camera,
  Check,
  ChevronRight,
  CircleAlert,
  FileText,
  Mic,
  Pause,
  Play,
  RotateCcw,
  ShieldCheck,
  Sparkles,
} from "lucide-react"

import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { CDetailHeader, Pill, SoftNote } from "@/components/manager/c/CShell"
import { useCState } from "@/components/manager/c/CSessionState"
import { AREA_TONE, DONE_AREAS, INSPECTION_AREAS, PUBLIC_AREAS, SPA_AREAS } from "@/components/manager/c/CInspectionAreas"

const WAVE = [10, 22, 34, 16, 28, 18, 40, 24, 14, 30, 44, 18, 26, 36, 16, 10, 30, 24, 42, 20, 14, 34, 26, 16, 28, 38, 20, 12, 24, 32, 18, 26]

function formatTime(totalSeconds: number) {
  const minutes = Math.floor(totalSeconds / 60)
  const seconds = totalSeconds % 60
  return `${String(minutes).padStart(2, "0")}:${String(seconds).padStart(2, "0")}`
}

const DECISIONS = [
  { no: "1", title: "足疗区 · 3 号沙发整改", owner: "小周", due: "今天 11:00", status: "已转任务" as const },
  { no: "2", title: "抖音团购到店话术统一", owner: "前台小陈", due: "今天 17:00", status: "待转任务" as const },
  { no: "3", title: "新人小唐 · 肩颈手法复训", owner: "林老师", due: "今天 15:00", status: "待转任务" as const },
]

const FOLLOW_UPS = [
  { title: "服务区收纳复查", note: "昨日遗留 · 责任人 小林 · 待复查" },
  { title: "会员卡到期提醒名单整理", note: "责任人 小陈 · 今天 17:00 前" },
]

const TRANSCRIPT = [
  { time: "00:12", speaker: "店长", text: "12-11 的评价里提到“安排说明不够清楚”，今天前台要统一到店话术。" },
  { time: "04:38", speaker: "前台小陈", text: "抖音团购顾客到店后，先确认项目时长再安排服务位。" },
  { time: "11:20", speaker: "店长", text: "足疗区 3 号沙发遗留物今天 11 点前复核，小周负责；12:30 有预约。" },
]

export function CMeetingDetail({
  onBack,
  onAI,
  showToast,
}: {
  onBack: () => void
  onAI: () => void
  showToast: (message: string) => void
}) {
  const duration = 1500
  const [playing, setPlaying] = useState(false)
  const [seconds, setSeconds] = useState(0)
  const [confirmed, setConfirmed] = useState(false)
  const [decisions, setDecisions] = useCState("c-v9-meeting-decisions-1216", DECISIONS)

  useEffect(() => {
    if (!playing) return
    const timer = window.setInterval(() => {
      setSeconds((current) => {
        if (current >= duration) {
          setPlaying(false)
          return duration
        }
        return current + 1
      })
    }, 1000)
    return () => window.clearInterval(timer)
  }, [playing])

  const progress = Math.min(1, seconds / duration)

  return (
    <>
      <CDetailHeader
        eyebrow="日常 / 晨会"
        title="晨会"
        meta="紫薇壹号店 · 12月16日 09:30–09:55 · 店长主持 · 4 人"
        onBack={onBack}
        onAI={onAI}
      />
      <div className="flex-1 space-y-6 px-5 pb-7 pt-5">
        <section className="relative overflow-hidden rounded-[30px] bg-[#0F5132] p-6 text-white shadow-[0_20px_44px_rgba(15,81,50,0.28)]">
          <div className="pointer-events-none absolute inset-0 bg-[radial-gradient(120%_90%_at_100%_0%,rgba(224,186,116,0.34)_0%,transparent_56%)]" />
          <div className="pointer-events-none absolute -right-16 -top-20 size-60 rounded-full border border-white/10" />
          <div className="relative">
            <div className="flex items-center justify-between">
              <span className="inline-flex items-center gap-1.5 rounded-full bg-white/15 px-3 py-1.5 text-[11px] font-medium text-white/95">
                <Mic className="size-3.5" />
                晨会录音
              </span>
              <span className="rounded-full bg-white/10 px-2.5 py-1 text-[10px] text-white/65">目标态 · 演示</span>
            </div>
            <h2 className="mt-4 text-[24px] font-semibold leading-tight tracking-[-0.02em]">12月16日 晨会</h2>
            <p className="mt-1 text-[12px] text-white/60">25:00 · 4 人参加 · 店长主持</p>

            <div className="mt-5 flex items-center gap-3.5 rounded-2xl bg-white/10 px-3.5 py-3.5">
              <button
                type="button"
                onClick={() => setPlaying((current) => !current)}
                aria-label={playing ? "暂停录音" : "播放录音"}
                className="grid size-11 shrink-0 place-items-center rounded-full bg-white text-[#0F5132] shadow-[0_8px_18px_rgba(0,0,0,0.2)] transition-transform active:scale-95 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-white focus-visible:ring-offset-2 focus-visible:ring-offset-[#0F5132]"
              >
                {playing ? <Pause className="size-4 fill-current" /> : <Play className="ml-0.5 size-4 fill-current" />}
              </button>
              <span className="flex h-9 flex-1 items-end gap-[3px] overflow-hidden">
                {WAVE.map((height, index) => (
                  <span
                    key={index}
                    className={`block w-[3px] rounded-full transition-colors duration-300 ${index / WAVE.length <= progress ? "bg-[#F4D8A5]" : "bg-white/25"}`}
                    style={{ height: `${Math.min(height, 32)}px` }}
                  />
                ))}
              </span>
              <span className="shrink-0 text-[11px] tabular-nums text-white/70">{formatTime(seconds)} / 25:00</span>
            </div>

            <div className="mt-4 flex items-center gap-2 text-[10.5px] text-white/55">
              <ShieldCheck className="size-3.5 shrink-0 text-[#F4D8A5]" />
              录音已加密保存；仅店长与授权人可查看。演示播放器，未接真实录音 / 转写服务。
            </div>
          </div>
        </section>

        <section className="relative overflow-hidden rounded-[28px] bg-gradient-to-br from-[#FBF1E2] via-[#FAEEDB] to-[#F4E3C8] p-5 shadow-[0_14px_34px_rgba(140,98,36,0.10)]">
          <div className="flex items-center justify-between">
            <span className="inline-flex items-center gap-1.5 rounded-full bg-white/70 px-3 py-1.5 text-[11px] font-semibold text-[#8F6320]">
              <Sparkles className="size-3.5" />
              AI 会议摘要
            </span>
            <span className="text-[10.5px] text-[#9A7B4B]">{confirmed ? "已确认" : "需店长确认"}</span>
          </div>
          <p className="mt-3.5 text-[13px] leading-[1.8] text-[#4A3414]">
            昨日客诉已闭环；今日重点：足疗区 3 号沙发整改复核、抖音团购到店话术统一、新人小唐肩颈复训；2 项待跟进。
          </p>
          <p className="mt-3 rounded-2xl bg-white/60 px-3.5 py-3 text-[11px] leading-relaxed text-[#8A6E42]">
            依据：录音转写 00:12–11:20 · 今日晨会议程 · 足疗区 3 号沙发 12:30 预约
          </p>
          <div className="mt-4 flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={() => {
                setConfirmed(true)
                showToast("摘要已确认（演示），转为正式会议记录")
              }}
              className={`inline-flex h-11 items-center gap-1.5 rounded-full px-5 text-[12.5px] font-semibold transition-transform active:scale-[0.97] ${
                confirmed ? "bg-white/75 text-[#7A5A2B]" : "bg-[#0F5132] text-white"
              }`}
            >
              {confirmed ? (
                <>
                  <Check className="size-4" />
                  已确认
                </>
              ) : (
                "确认摘要"
              )}
            </button>
            <button
              type="button"
              onClick={() => showToast("重新生成摘要（演示）")}
              className="inline-flex h-11 items-center px-3 text-[12px] font-medium text-[#8F6320]"
            >
              重新生成
            </button>
          </div>
          <p className="mt-2.5 text-[10.5px] leading-relaxed text-[#9A7B4B]">
            AI 摘要需店长确认后才成为正式会议记录；未确认前只作参考。
          </p>
        </section>

        <section className="space-y-3">
          <div className="flex items-baseline justify-between gap-3 px-1">
            <h2 className="text-[19px] font-semibold tracking-[-0.02em]">
              晨会决议 <span className="ml-1 text-[12px] font-normal text-[#8A978D]">3 条</span>
            </h2>
            <button type="button" onClick={() => showToast("查看完整纪要（演示）")} className="text-[12px] font-medium text-[#197A3B]">
              纪要 ›
            </button>
          </div>
          <div className="space-y-3">
            {decisions.map((decision) => (
              <div key={decision.no} className="rounded-[24px] bg-white p-4 shadow-[0_10px_26px_rgba(24,45,32,0.055)]">
                <div className="flex items-start gap-3">
                  <span className="grid size-7 shrink-0 place-items-center rounded-full bg-[#E6F1E9] text-[11px] font-semibold text-[#0F5132]">
                    {decision.no}
                  </span>
                  <div className="min-w-0 flex-1">
                    <p className="text-[14px] font-semibold leading-snug">{decision.title}</p>
                    <div className="mt-2 flex items-center gap-2">
                      <span className="grid size-6 place-items-center rounded-full bg-[#F3EEE4] text-[10px] font-semibold text-[#7A6F5D]">
                        {decision.owner.slice(0, 1)}
                      </span>
                      <span className="text-[11px] text-[#6B7A70]">
                        {decision.owner} · {decision.due}
                      </span>
                    </div>
                  </div>
                  {decision.status === "已转任务" ? (
                    <button
                      type="button"
                      onClick={() => showToast(`查看任务：${decision.title}`)}
                      className="mt-0.5 inline-flex shrink-0 items-center gap-1 text-[11px] font-semibold text-[#197A3B]"
                    >
                      已转任务 <ChevronRight className="size-3.5" />
                    </button>
                  ) : (
                    <button
                      type="button"
                      onClick={() => {
                        setDecisions((current) =>
                          current.map((item) => (item.no === decision.no ? { ...item, status: "已转任务" as const } : item))
                        )
                        showToast(`已转任务（演示）：${decision.title}`)
                      }}
                      className="mt-0.5 inline-flex h-9 shrink-0 items-center gap-1.5 rounded-full bg-[#0F5132] px-3.5 text-[11px] font-semibold text-white transition-transform active:scale-[0.97]"
                    >
                      转任务
                      <ArrowRight className="size-3.5" />
                    </button>
                  )}
                </div>
              </div>
            ))}
          </div>
          <p className="px-1 text-[11px] text-[#8A978D]">没有责任人和时限不算决议；转任务复用团队任务对象，不复制。</p>
        </section>

        <section className="space-y-3">
          <div className="flex items-baseline gap-2 px-1">
            <h2 className="text-[19px] font-semibold tracking-[-0.02em]">待跟进</h2>
            <span className="text-[12px] text-[#8A978D]">2 条</span>
          </div>
          <div className="overflow-hidden rounded-[24px] bg-white shadow-[0_10px_26px_rgba(24,45,32,0.055)]">
            {FOLLOW_UPS.map((item, index) => (
              <div key={item.title} className={`flex items-center gap-3 px-4 py-4 ${index > 0 ? "border-t border-[#F3EFE6]" : ""}`}>
                <span className="size-2 shrink-0 rounded-full bg-[#D8A24C]" />
                <div className="min-w-0 flex-1">
                  <p className="text-[12.5px] font-semibold">{item.title}</p>
                  <p className="mt-0.5 text-[11px] text-[#8A978D]">{item.note}</p>
                </div>
                <ChevronRight className="size-5 shrink-0 text-[#C4CEC6]" />
              </div>
            ))}
          </div>
          <p className="px-1 text-[11px] text-[#8A978D]">未关闭事项下次会议继续带出，不随会议结束清空。</p>
        </section>

        <section className="space-y-3">
          <h2 className="px-1 text-[19px] font-semibold tracking-[-0.02em]">转写摘录</h2>
          <div className="space-y-4 rounded-[24px] bg-white p-5 shadow-[0_10px_26px_rgba(24,45,32,0.055)]">
            {TRANSCRIPT.map((line) => (
              <div key={line.time} className="flex gap-3">
                <span className="shrink-0 rounded-full bg-[#F3EEE4] px-2 py-0.5 text-[10px] tabular-nums text-[#7A6F5D]">{line.time}</span>
                <p className="text-[12px] leading-relaxed text-[#3F5245]">
                  <span className="mr-1.5 font-semibold">{line.speaker}</span>
                  {line.text}
                </p>
              </div>
            ))}
            <div className="flex items-center gap-2 rounded-2xl bg-[#FAF7F0] px-3.5 py-3 text-[11px] text-[#8A978D]">
              <FileText className="size-3.5 shrink-0 text-[#197A3B]" />
              转写摘录 · 演示文本，未接真实语音转写
            </div>
          </div>
        </section>

        <SoftNote tone="gold">
          <b className="font-semibold">边界：</b>线上已有晨会录音、转写与会议约定；AI 摘要与决议转任务为演示能力，需店长确认后采用。本页不宣称 AI 决议已上线。
        </SoftNote>
      </div>
    </>
  )
}

type WaterState = "pending" | "confirmed" | "false"
type InspectionFilter = "all" | "missing" | "done"

const VERDICT_LABEL: Record<string, string> = { pass: "通过", fix: "需整改", retake: "需补拍" }

function ServicePhotoMock() {
  return (
    <div className="relative h-[194px] overflow-hidden rounded-[24px] bg-gradient-to-b from-[#F0F4EF] to-[#DDE8E1]">
      <div className="absolute inset-x-0 bottom-0 h-[78px] bg-[#C9B99D]" />
      <div className="absolute left-[11%] right-[11%] top-[84px] h-[84px] rounded-[16px] bg-[#F7F3EA] shadow-[0_12px_20px_rgba(60,50,30,0.16)]" />
      <div className="absolute left-[17%] top-[91px] h-[30px] w-[25%] rounded-[10px] bg-white shadow-sm" />
      <div className="absolute left-[45%] top-[103px] h-[26px] w-[22%] rounded-[8px] bg-[#D8C5A2]" />
      <div className="absolute bottom-[24px] right-[20%] h-[16px] w-[24%] rounded-full bg-[#7FA6B5]/45 blur-[2px]" />

      <div className="absolute left-[42%] top-[95px] h-[42px] w-[28%] rounded-[8px] border-2 border-[#E6B667] bg-[#E6B667]/10">
        <span className="absolute -top-[20px] left-0 whitespace-nowrap rounded-md bg-[#0F5132] px-1.5 py-0.5 text-[8.5px] font-semibold text-white">
          遗留物 92%
        </span>
      </div>
      <div className="absolute bottom-[14px] right-[15%] h-[36px] w-[31%] rounded-[8px] border-2 border-[#E6B667]/80">
        <span className="absolute -top-[20px] left-0 whitespace-nowrap rounded-md bg-[#0F5132]/85 px-1.5 py-0.5 text-[8.5px] font-semibold text-white">
          疑似水渍 68%
        </span>
      </div>

      <div className="absolute left-3 top-3 rounded-full bg-black/35 px-2.5 py-1 text-[9.5px] text-white">
        现场照片 · 足疗区 · 3 号沙发 · 示意非实景
      </div>
      <div className="absolute right-3 top-3 rounded-full bg-white/85 px-2 py-1 text-[9px] font-medium text-[#0F5132]">
        AI 已标注
      </div>
    </div>
  )
}

function SimplePhotoMock({ label }: { label: string }) {
  return (
    <div className="relative grid h-[134px] place-items-center overflow-hidden rounded-[24px] bg-gradient-to-br from-[#EDF4F7] via-[#E4EEF2] to-[#D6E4EA]">
      <span className="grid size-12 place-items-center rounded-full bg-white/70 text-[#2F6B94]">
        <Camera className="size-5" strokeWidth={1.7} />
      </span>
      <div className="absolute left-3 top-3 rounded-full bg-black/35 px-2.5 py-1 text-[9.5px] text-white">
        现场照片 · {label} · 示意非实景
      </div>
    </div>
  )
}

function InspectionAreaCard({
  area,
  onOpen,
}: {
  area: (typeof INSPECTION_AREAS)[number]
  onOpen: (key: string) => void
}) {
  return (
    <button
      type="button"
      onClick={() => onOpen(area.key)}
      className={`rounded-[22px] p-3.5 text-left shadow-[0_8px_22px_rgba(24,45,32,0.05)] transition-transform active:scale-[0.98] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#197A3B] ${
        area.done ? "bg-white" : "bg-white/85"
      }`}
    >
      <div className="flex items-start justify-between gap-2">
        <div className="flex items-center gap-2.5">
          <span
            className={`grid size-9 shrink-0 place-items-center rounded-[12px] text-[13px] font-semibold ${AREA_TONE[area.tone]} ${
              area.done ? "" : "opacity-45"
            }`}
          >
            {area.char}
          </span>
          <span className="text-[14px] font-semibold leading-tight tracking-[-0.01em]">{area.label}</span>
        </div>
        {area.done ? (
          <span className="grid size-6 shrink-0 place-items-center rounded-full bg-[#E6F1E9] text-[#197A3B]">
            <Check className="size-3.5" strokeWidth={2.6} />
          </span>
        ) : (
          <Camera className="mt-0.5 size-[17px] shrink-0 text-[#B5AEA0]" />
        )}
      </div>
      <div className="mt-3.5 flex items-center justify-between gap-2">
        <span className="text-[10.5px] text-[#8A978D]">{area.done ? "已拍 · 10:42" : "待拍"}</span>
        {area.verdict ? (
          <Pill tone={area.verdict === "pass" ? "green" : "gold"}>{VERDICT_LABEL[area.verdict]}</Pill>
        ) : null}
      </div>
    </button>
  )
}

export function CInspectionDetail({
  onBack,
  onAI,
  showToast,
  initialArea,
}: {
  onBack: () => void
  onAI: () => void
  showToast: (message: string) => void
  initialArea?: string
}) {
  const [filter, setFilter] = useState<InspectionFilter>("all")
  const [sheetKey, setSheetKey] = useState<string | null>(
    initialArea && INSPECTION_AREAS.some((item) => item.key === initialArea) ? initialArea : null
  )
  const [water, setWater] = useState<WaterState>("pending")

  const sheetArea = sheetKey ? INSPECTION_AREAS.find((item) => item.key === sheetKey) ?? null : null
  const visible = INSPECTION_AREAS.filter((area) => (filter === "all" ? true : filter === "done" ? area.done : !area.done))
  const publicAreas = visible.filter((area) => area.group === "public")
  const spaAreas = visible.filter((area) => area.group === "spa")
  const publicDone = PUBLIC_AREAS.filter((area) => area.done).length
  const spaDone = SPA_AREAS.filter((area) => area.done).length
  const missing = INSPECTION_AREAS.filter((area) => !area.done).length
  const showWaterIssue = water !== "false"
  const issueCount = showWaterIssue ? 2 : 1

  return (
    <>
      <CDetailHeader
        eyebrow="日常 / 区域巡检"
        title="区域巡检"
        meta="紫薇壹号店 · 12月16日 · 12 个拍摄点 · 每处 1~3 张"
        onBack={onBack}
        onAI={onAI}
      />
      <div className="flex-1 space-y-5 px-5 pb-7 pt-5">
        <section className="rounded-[28px] bg-white p-5 shadow-[0_14px_34px_rgba(24,45,32,0.07)]">
          <div className="flex items-start justify-between gap-3">
            <div>
              <h2 className="text-[16px] font-semibold tracking-[-0.01em]">拍摄进度</h2>
              <p className="mt-1 flex items-center gap-1.5 text-[11px] text-[#8A978D]">
                <CalendarDays className="size-3.5" />
                2026-12-16
              </p>
            </div>
            <div className="text-right">
              <p className="text-[28px] font-semibold leading-none tracking-[-0.03em] tabular-nums">
                {DONE_AREAS}<span className="text-[15px] font-medium text-[#8A978D]"> / {INSPECTION_AREAS.length}</span>
              </p>
            </div>
          </div>
          <div className="mt-4 h-2 overflow-hidden rounded-full bg-[#EFE8DA]">
            <div className="h-full rounded-full bg-[#197A3B]" style={{ width: `${(DONE_AREAS / INSPECTION_AREAS.length) * 100}%` }} />
          </div>
          <p className="mt-2.5 text-[10.5px] leading-relaxed text-[#8A978D]">
            照片与晨会录音保留 90 天；全部 12 个区域 + 晨会录音后可提交。
          </p>
        </section>

        <div className="flex gap-2" role="group" aria-label="筛选拍摄点">
          {(
            [
              ["all", "全部", INSPECTION_AREAS.length],
              ["missing", "待拍", missing],
              ["done", "已拍", DONE_AREAS],
            ] as [InspectionFilter, string, number][]
          ).map(([key, label, count]) => {
            const active = filter === key
            return (
              <button
                key={key}
                type="button"
                aria-pressed={active}
                onClick={() => setFilter(key)}
                className={`inline-flex h-10 flex-1 items-center justify-center gap-1.5 rounded-full text-[12.5px] font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#197A3B] ${
                  active ? "bg-[#0F5132] font-semibold text-white shadow-[0_6px_16px_rgba(15,81,50,0.22)]" : "bg-white text-[#77857A]"
                }`}
              >
                {label}
                <span className={`text-[10.5px] tabular-nums ${active ? "text-white/65" : "text-[#A3AEA5]"}`}>{count}</span>
              </button>
            )
          })}
        </div>

        {publicAreas.length > 0 ? (
          <section className="space-y-2.5">
            <div className="flex items-baseline justify-between px-1">
              <h2 className="text-[19px] font-semibold tracking-[-0.02em]">公共区域</h2>
              <span className="text-[11px] tabular-nums text-[#8A978D]">已拍 {publicDone} / {PUBLIC_AREAS.length}</span>
            </div>
            <div className="grid grid-cols-2 gap-3">
              {publicAreas.map((area) => (
                <InspectionAreaCard key={area.key} area={area} onOpen={setSheetKey} />
              ))}
            </div>
          </section>
        ) : null}

        {spaAreas.length > 0 ? (
          <section className="space-y-2.5">
            <div className="flex items-baseline justify-between px-1">
              <h2 className="text-[19px] font-semibold tracking-[-0.02em]">SPA 房</h2>
              <span className="text-[11px] tabular-nums text-[#8A978D]">已拍 {spaDone} / {SPA_AREAS.length} 间</span>
            </div>
            <div className="grid grid-cols-2 gap-3">
              {spaAreas.map((area) => (
                <InspectionAreaCard key={area.key} area={area} onOpen={setSheetKey} />
              ))}
            </div>
            <p className="px-1 text-[10.5px] leading-relaxed text-[#8A978D]">SPA 房 1–4 为演示占位名称；线上区域名称以门店配置为准。</p>
          </section>
        ) : null}

        {visible.length === 0 ? (
          <div className="rounded-[24px] bg-white px-4 py-8 text-center text-[12px] text-[#8A978D]">当前筛选下没有拍摄点</div>
        ) : null}

        <section className="space-y-3">
          <div className="flex items-baseline justify-between px-1">
            <h2 className="text-[19px] font-semibold tracking-[-0.02em]">
              AI 审核发现 <span className="ml-1 text-[12px] font-normal text-[#8A978D]">{issueCount} 项</span>
            </h2>
            <button type="button" onClick={() => showToast("整改记录（演示）")} className="text-[12px] font-medium text-[#197A3B]">
              整改记录 ›
            </button>
          </div>
          <div className="space-y-3">
            <button
              type="button"
              onClick={() => setSheetKey("foot_area")}
              className="flex w-full items-start gap-3.5 rounded-[24px] bg-white p-4 text-left shadow-[0_10px_26px_rgba(24,45,32,0.055)] transition-transform active:scale-[0.99]"
            >
              <span className="grid size-10 shrink-0 place-items-center rounded-full bg-[#FBEAE3] text-[#B85337]">
                <CircleAlert className="size-[18px]" />
              </span>
              <span className="min-w-0 flex-1">
                <span className="block text-[13.5px] font-semibold leading-snug">足疗区 · 3 号沙发座面有遗留物</span>
                <span className="mt-1 block text-[11px] text-[#6B7A70]">AI 审核 · 需整改 · 责任人 小周 · 11:00 到期</span>
                <span className="mt-2.5 inline-flex items-center gap-1 rounded-full bg-[#FBF0DE] px-2.5 py-1 text-[10px] font-medium text-[#8F6320]">
                  <span className="size-1.5 rounded-full bg-[#C08A3E]" />
                  待整改
                </span>
              </span>
              <span className="inline-flex h-9 shrink-0 items-center rounded-full bg-[#F3EEE4] px-3.5 text-[11.5px] font-semibold text-[#5E4F38]">查看</span>
            </button>

            {showWaterIssue ? (
              <button
                type="button"
                onClick={() => setSheetKey("foot_area")}
                className="flex w-full items-start gap-3.5 rounded-[24px] bg-white p-4 text-left shadow-[0_10px_26px_rgba(24,45,32,0.055)] transition-transform active:scale-[0.99]"
              >
                <span className="grid size-10 shrink-0 place-items-center rounded-full bg-[#FBF0DE] text-[#B07A2E]">
                  <CircleAlert className="size-[18px]" />
                </span>
                <span className="min-w-0 flex-1">
                  <span className="block text-[13.5px] font-semibold leading-snug">足疗区 · 3 号沙发脚边疑似水渍</span>
                  <span className="mt-1 block text-[11px] text-[#6B7A70]">
                    AI 审核 · {water === "confirmed" ? "需整改" : "需店长复核"} · 责任人 小周 · 11:30 到期
                  </span>
                  <span className="mt-2.5 inline-flex items-center gap-1 rounded-full bg-[#FBF0DE] px-2.5 py-1 text-[10px] font-medium text-[#8F6320]">
                    <span className="size-1.5 rounded-full bg-[#C08A3E]" />
                    {water === "confirmed" ? "待整改" : "待确认"}
                  </span>
                </span>
                <span className="inline-flex h-9 shrink-0 items-center rounded-full bg-[#F3EEE4] px-3.5 text-[11.5px] font-semibold text-[#5E4F38]">查看</span>
              </button>
            ) : null}
          </div>
          <div className="flex flex-wrap items-center gap-x-1.5 gap-y-1 px-1 text-[10.5px] text-[#8A978D]">
            <span>待整改</span>
            <ArrowRight className="size-3" />
            <span>已整改待复查</span>
            <ArrowRight className="size-3" />
            <span>已关闭 / 退回</span>
          </div>
          <p className="px-1 text-[11px] leading-relaxed text-[#8A978D]">
            处理中不自动关闭；关闭必须有复查说明；照片类问题补整改后证据；跨日未关闭继续保留，并指定接手人。
          </p>
        </section>

        <button
          type="button"
          disabled
          className="flex h-12 w-full items-center justify-center rounded-full bg-[#E7E0D2] text-[12.5px] font-semibold text-[#8A978D]"
        >
          完成 12 个区域照片和晨会录音后可提交
        </button>

        <SoftNote tone="gold">
          <b className="font-semibold">参考现有线上店长端：</b>「区域巡检」12 个拍摄点（公共区域 8 个 + SPA 房 4 间）、每处 1~3 张、拍摄进度、AI 审核（通过 / 需整改 / 需补拍）、晨会录音、完成后提交，照片和录音保留 90 天。公共区域名称来自线上页面截图（卫生间、打水房、收银台、休息区、足疗区、煮药区、仓库、淋浴间）；SPA 房名称与拍摄要点为演示占位，实际以接口 / 门店配置为准。AI 审核只标记可见问题与构图不足，不判断消毒、气味、温度、服务意识、专业手法或健康；店长确认后才生成整改；演示画面非实景，未接真实 AI / 相机 / 后端。
        </SoftNote>
      </div>

      <Dialog open={!!sheetArea} onOpenChange={(open) => { if (!open) setSheetKey(null) }}>
        <DialogContent className="max-h-[90dvh] gap-0 rounded-t-[32px] bg-[#FAF6EE] p-0">
          <DialogHeader className="border-b-0 px-5 pb-2 pt-5">
            <div>
              <DialogTitle className="text-[19px] font-semibold">{sheetArea ? sheetArea.focusTitle : "区域巡检"}</DialogTitle>
              <DialogDescription className="mt-1 text-[11.5px]">
                现场拍照 · 每处 1~3 张 · AI 审核（目标态 · 演示）
              </DialogDescription>
            </div>
          </DialogHeader>
          {sheetArea ? (
            <div className="no-scrollbar flex-1 space-y-4 overflow-y-auto px-4 pb-4">
              <p className="rounded-2xl bg-white px-4 py-3 text-[12px] leading-relaxed text-[#4E5F53]">
                <span className="font-semibold">拍摄要点：</span>
                {sheetArea.focus}
              </p>

              {sheetArea.key === "foot_area" ? (
                <>
                  <ServicePhotoMock />
                  <section className="relative overflow-hidden rounded-[28px] bg-gradient-to-br from-[#FBF1E2] via-[#FAEEDB] to-[#F4E3C8] p-5 shadow-[0_14px_34px_rgba(140,98,36,0.10)]">
                    <div className="flex items-center justify-between gap-2">
                      <span className="inline-flex items-center gap-1.5 rounded-full bg-white/75 px-3 py-1.5 text-[11px] font-semibold text-[#8F6320]">
                        <Sparkles className="size-3.5" />
                        AI 审核 · 需整改
                      </span>
                      <span className="text-[10.5px] text-[#9A7B4B]">目标态 · 演示</span>
                    </div>
                    <div className="mt-3.5 space-y-2 text-[12px] leading-relaxed text-[#4A3414]">
                      <p><span className="font-semibold">发现：</span>3 号沙发座面有遗留物；脚边地面疑似水渍（68%）。</p>
                      <p><span className="font-semibold">建议：</span>清理遗留物后补拍复查；疑似水渍需店长现场确认。</p>
                    </div>
                    <div className="mt-3 rounded-2xl bg-white/65 px-3.5 py-3 text-[11px] leading-relaxed text-[#8A6E42]">
                      依据：照片标注位置与置信度（遗留物 92%）· 仅标记可见问题，不判断消毒、气味、温度、服务意识、手法或健康。
                    </div>
                    {water === "pending" ? (
                      <div className="mt-4 flex flex-wrap items-center gap-2">
                        <button
                          type="button"
                          onClick={() => {
                            setWater("confirmed")
                            showToast("已确认 1 项异常，生成整改（演示）")
                          }}
                          className="inline-flex h-10 items-center gap-1.5 rounded-full bg-[#0F5132] px-4 text-[12px] font-semibold text-white transition-transform active:scale-[0.97]"
                        >
                          <Check className="size-4" />
                          确认有问题
                        </button>
                        <button
                          type="button"
                          onClick={() => {
                            setWater("false")
                            showToast("已标记误报，保留人工记录（演示）")
                          }}
                          className="inline-flex h-10 items-center rounded-full bg-white/70 px-4 text-[12px] font-semibold text-[#7A5A2B]"
                        >
                          标记误报
                        </button>
                        <button
                          type="button"
                          onClick={() => showToast("重拍足疗区 3 号沙发（演示）")}
                          className="inline-flex h-10 items-center gap-1.5 px-2 text-[11.5px] font-medium text-[#8F6320]"
                        >
                          <RotateCcw className="size-3.5" />
                          重拍这处
                        </button>
                      </div>
                    ) : (
                      <div className="mt-4 flex items-center gap-2">
                        <Pill tone={water === "confirmed" ? "green" : "neutral"}>{water === "confirmed" ? "已确认 · 待整改" : "已排除 · 留痕"}</Pill>
                        <button
                          type="button"
                          onClick={() => showToast("重拍足疗区 3 号沙发（演示）")}
                          className="inline-flex h-9 items-center gap-1.5 rounded-full bg-white/70 px-3.5 text-[11.5px] font-semibold text-[#7A5A2B]"
                        >
                          <RotateCcw className="size-3.5" />
                          重拍这处
                        </button>
                      </div>
                    )}
                  </section>
                </>
              ) : sheetArea.done ? (
                <>
                  <SimplePhotoMock label={sheetArea.label} />
                  <section className="rounded-[28px] bg-white p-5 shadow-[0_10px_26px_rgba(24,45,32,0.055)]">
                    <div className="flex items-center gap-2">
                      <span className="grid size-8 place-items-center rounded-full bg-[#E6F1E9] text-[#197A3B]">
                        <Sparkles className="size-4" />
                      </span>
                      <p className="text-[13px] font-semibold">AI 审核 · 通过</p>
                      <Pill tone="green" className="ml-auto">通过</Pill>
                    </div>
                    <p className="mt-2.5 text-[11.5px] leading-relaxed text-[#6B7A70]">
                      台面、镜面与地面未见明显问题。AI 审核只做辅助，店长仍可重拍或人工记录。
                    </p>
                    <button
                      type="button"
                      onClick={() => showToast(`重拍${sheetArea.label}（演示）`)}
                      className="mt-3 inline-flex h-10 items-center gap-1.5 rounded-full bg-[#F3EEE4] px-4 text-[12px] font-semibold text-[#5E4F38]"
                    >
                      <RotateCcw className="size-3.5" />
                      重拍这处
                    </button>
                  </section>
                </>
              ) : (
                <>
                  <div className="rounded-[24px] border border-dashed border-[#D8CDB8] bg-white/70 p-6 text-center">
                    <span className="mx-auto grid size-14 place-items-center rounded-full bg-[#E6F1E9] text-[#197A3B]">
                      <Camera className="size-6" strokeWidth={1.7} />
                    </span>
                    <p className="mt-3 text-[14px] font-semibold">到达这个位置后拍照上传</p>
                    <p className="mt-1 text-[11.5px] leading-relaxed text-[#6B7A70]">
                      每处 1~3 张现场照片；拍完自动送 AI 审核，可重拍替换。
                    </p>
                    <button
                      type="button"
                      onClick={() => showToast(`打开相机 · ${sheetArea.label}（演示）`)}
                      className="mt-4 inline-flex h-11 items-center gap-1.5 rounded-full bg-[#0F5132] px-5 text-[12.5px] font-semibold text-white transition-transform active:scale-[0.97]"
                    >
                      <Camera className="size-4" />
                      打开相机，现场拍摄
                    </button>
                  </div>
                  <div className="rounded-[24px] bg-white p-5 shadow-[0_10px_26px_rgba(24,45,32,0.055)]">
                    <div className="flex items-center gap-2">
                      <span className="grid size-8 place-items-center rounded-full bg-[#E6F1E9] text-[#197A3B]">
                        <Sparkles className="size-4" />
                      </span>
                      <p className="text-[13px] font-semibold">拍照后，AI 自动审核</p>
                    </div>
                    <div className="mt-3 flex flex-wrap gap-1.5">
                      <Pill tone="green">通过</Pill>
                      <Pill tone="gold">需整改</Pill>
                      <Pill tone="coral">需补拍</Pill>
                    </div>
                    <p className="mt-3 text-[11px] leading-relaxed text-[#8A978D]">
                      AI 不判断气味、消毒、手法、服务意识或健康问题；疑似与构图不足需人工复核。
                    </p>
                  </div>
                </>
              )}
            </div>
          ) : null}
        </DialogContent>
      </Dialog>
    </>
  )
}
