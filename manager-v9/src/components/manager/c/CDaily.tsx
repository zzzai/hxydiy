import { ArrowRight, Clock3, Mic, Play, ShieldCheck, Sparkles } from "lucide-react"

import { CPageHeader, CSection, Pill, Ring, SoftNote } from "@/components/manager/c/CShell"
import { DONE_AREAS, INSPECTION_AREAS, PUBLIC_AREAS, SPA_AREAS } from "@/components/manager/c/CInspectionAreas"

const WAVE = [10, 22, 34, 16, 28, 18, 40, 24, 14, 30, 44, 18, 26, 36, 16, 10, 30, 24, 42, 20, 14, 34, 26, 16, 28, 38, 20, 12, 24, 32]

const PUBLIC_DONE = PUBLIC_AREAS.filter((area) => area.done).length
const SPA_DONE = SPA_AREAS.filter((area) => area.done).length

export function CDaily({
  onAI,
  onAvatar,
  onOpenMeeting,
  onOpenInspection,
}: {
  onAI: () => void
  onAvatar: () => void
  onOpenMeeting: () => void
  onOpenInspection: (area?: string) => void
}) {
  return (
    <>
      <CPageHeader
        eyebrow="12月16日 · 周三"
        title="日常"
        meta="紫薇壹号店 · 巡检与晨会"
        onAI={onAI}
        onAvatar={onAvatar}
      />
      <div className="flex-1 space-y-7 px-5 pb-5 pt-5">
        <section className="flex items-center gap-5 rounded-[30px] bg-white p-6 shadow-[0_14px_34px_rgba(24,45,32,0.07)]">
          <Ring value={DONE_AREAS / INSPECTION_AREAS.length} size={110} stroke={9}>
            <div className="text-center">
              <div className="text-[27px] font-semibold leading-none tracking-[-0.03em] tabular-nums">
                {DONE_AREAS}<span className="text-[14px] font-medium text-[#8A978D]">/{INSPECTION_AREAS.length}</span>
              </div>
              <div className="mt-1 text-[10px] text-[#8A978D]">已巡检</div>
            </div>
          </Ring>
          <div className="min-w-0 flex-1">
            <p className="text-[11px] font-semibold tracking-[0.12em] text-[#197A3B]">今日巡检与晨会</p>
            <h2 className="mt-1.5 text-[21px] font-semibold tracking-[-0.02em]">还有 10 个区域</h2>
            <p className="mt-1 text-[12px] leading-relaxed text-[#6B7A70]">下一处 · 打水房</p>
            <button
              type="button"
              onClick={() => onOpenInspection("water_room")}
              className="mt-3.5 inline-flex h-10 items-center gap-1.5 rounded-full bg-[#0F5132] px-4 text-[12px] font-semibold text-white transition-transform active:scale-[0.97] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#197A3B] focus-visible:ring-offset-2"
            >
              继续巡检
              <ArrowRight className="size-3.5" />
            </button>
          </div>
        </section>

        <CSection title="区域巡检" hint="12 个区域">
          <div className="rounded-[24px] bg-white p-5 shadow-[0_10px_26px_rgba(24,45,32,0.055)]">
            <div className="space-y-4">
              <div>
                <div className="flex items-baseline justify-between gap-2">
                  <p className="text-[13px] font-semibold">公共区域</p>
                  <span className="text-[11px] tabular-nums text-[#8A978D]">{PUBLIC_DONE} / {PUBLIC_AREAS.length}</span>
                </div>
                <div className="mt-2 h-1.5 overflow-hidden rounded-full bg-[#F1EEE6]">
                  <div className="h-full rounded-full bg-[#197A3B]" style={{ width: `${(PUBLIC_DONE / PUBLIC_AREAS.length) * 100}%` }} />
                </div>
                <p className="mt-1.5 text-[10.5px] leading-relaxed text-[#8A978D]">卫生间已通过 · 足疗区需整改</p>
              </div>
              <div>
                <div className="flex items-baseline justify-between gap-2">
                  <p className="text-[13px] font-semibold">SPA 房</p>
                  <span className="text-[11px] tabular-nums text-[#8A978D]">{SPA_DONE} / {SPA_AREAS.length}</span>
                </div>
                <div className="mt-2 h-1.5 overflow-hidden rounded-full bg-[#F1EEE6]">
                  <div className="h-full rounded-full bg-[#C08A3E]" style={{ width: `${(SPA_DONE / SPA_AREAS.length) * 100}%` }} />
                </div>
                <p className="mt-1.5 text-[10.5px] leading-relaxed text-[#8A978D]">SPA 房 1–4 待拍照（名称以门店配置为准）</p>
              </div>
            </div>

            <div className="mt-4 flex items-start gap-2 rounded-2xl bg-[#F3F8F4] px-3.5 py-3 text-[11px] leading-relaxed text-[#587063]">
              <Sparkles className="mt-0.5 size-3.5 shrink-0 text-[#197A3B]" />
              <span>每处 1~3 张现拍照片；拍完自动送 AI 审核（通过 / 需整改 / 需补拍），店长可复核。</span>
            </div>

            <div className="mt-4 flex items-center justify-between gap-2">
              <p className="text-[10.5px] leading-relaxed text-[#8A978D]">拍摄清单：公共区域 8 个 + SPA 房 4 间；每处 1~3 张</p>
              <button
                type="button"
                onClick={() => onOpenInspection()}
                className="inline-flex shrink-0 items-center gap-1 text-[12px] font-semibold text-[#197A3B]"
              >
                全部区域 <ArrowRight className="size-3.5" />
              </button>
            </div>
          </div>
        </CSection>

        <CSection title="晨会录音" hint="今天 09:30">
          <button
            type="button"
            onClick={onOpenMeeting}
            className="relative w-full overflow-hidden rounded-[28px] bg-gradient-to-br from-[#FBF1E2] via-[#F8E9D3] to-[#F2DDBE] p-5 text-left shadow-[0_14px_34px_rgba(140,98,36,0.12)] transition-transform active:scale-[0.99] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#B07A2E]"
          >
            <div className="pointer-events-none absolute -right-10 -top-14 size-44 rounded-full border border-white/50" />
            <div className="relative flex items-start justify-between gap-3">
              <div className="flex items-center gap-2.5">
                <span className="grid size-10 place-items-center rounded-full bg-white/80 text-[#8F6320]">
                  <Mic className="size-[19px]" />
                </span>
                <div>
                  <h3 className="text-[15px] font-semibold text-[#4A3414]">晨会录音</h3>
                  <p className="mt-0.5 text-[11px] text-[#8A6E42]">今日晨会 · 4 人 · 25:00</p>
                </div>
              </div>
              <Pill tone="gold" className="bg-white/70">目标态 · 演示</Pill>
            </div>
            <div className="relative mt-4 flex items-center gap-3 rounded-2xl bg-white/55 px-3 py-3">
              <span className="grid size-9 shrink-0 place-items-center rounded-full bg-[#0F5132] text-white">
                <Play className="ml-0.5 size-3.5 fill-current" />
              </span>
              <span className="flex h-8 flex-1 items-end gap-[3px] overflow-hidden">
                {WAVE.map((height, index) => (
                  <span
                    key={index}
                    className={`block w-[3px] rounded-full ${index < 14 ? "bg-[#B07A2E]" : "bg-[#DCC39C]"}`}
                    style={{ height: `${Math.min(height, 30)}px` }}
                  />
                ))}
              </span>
            </div>
            <div className="relative mt-3.5 flex items-center justify-between">
              <span className="text-[12px] text-[#7A5A2B]">3 条决议 · 2 项待跟进</span>
              <span className="inline-flex items-center gap-1 text-[12px] font-semibold text-[#0F5132]">
                查看记录 <ArrowRight className="size-3.5" />
              </span>
            </div>
            <div className="relative mt-3 flex items-center gap-1.5 text-[10.5px] text-[#8A6E42]">
              <ShieldCheck className="size-3.5" />
              录音已加密，仅店长与授权人可查看 · AI 摘要需店长确认
            </div>
          </button>
        </CSection>

        <SoftNote tone="gold">
          <span className="inline-flex items-center gap-1 font-semibold">
            <Sparkles className="size-3.5" />
            一个小闭环
          </span>
          <br />
          巡检发现问题 → 晨会形成决议 → 决议转任务 → 责任人处理 → 复核关闭。AI 审核只是发现，店长确认后才进入整改。
        </SoftNote>

        <div className="flex items-center gap-2 px-1 text-[11px] text-[#8A978D]">
          <Clock3 className="size-3.5" />
          数据截至 10:47 · 拍摄清单 12 个区域 · 演示数据
        </div>
      </div>
    </>
  )
}
