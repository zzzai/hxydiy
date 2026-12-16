import {
  ArrowRight,
  CheckCircle2,
  ChevronRight,
  Clock3,
  MessageCircle,
  Mic,
  ShieldCheck,
  Sparkles,
} from "lucide-react"

import { CPageHeader, CSection } from "@/components/manager/c/CShell"
import type { CPage, MemberSection } from "@/components/manager/c/CShell"

export function CWorkbench({
  onNavigate,
  onAI,
  onOpenMember,
  onOpenMeeting,
  onOpenInspection,
  showToast,
  doNotContact,
}: {
  onNavigate: (key: CPage) => void
  onAI: () => void
  onOpenMember: (id: string, section?: MemberSection) => void
  onOpenMeeting: () => void
  onOpenInspection: () => void
  showToast: (message: string) => void
  doNotContact: Record<string, boolean>
}) {
  const zhangStopped = !!doNotContact["zhang"]

  return (
    <>
      <CPageHeader
        eyebrow="12月16日 · 周三"
        title="早上好，周店长"
        meta="紫薇壹号店 · 演示数据 · 数据截至 10:47"
        onAI={onAI}
        onAvatar={() => showToast("我的：个人资料 / 权限（演示）")}
      />
      <div className="flex-1 space-y-7 px-5 pb-5 pt-5">
        <section className="relative overflow-hidden rounded-[30px] bg-[#0F5132] p-6 text-white shadow-[0_20px_44px_rgba(15,81,50,0.30)]">
          <div className="pointer-events-none absolute inset-0 bg-[radial-gradient(120%_90%_at_100%_0%,rgba(224,186,116,0.38)_0%,transparent_56%)]" />
          <div className="pointer-events-none absolute -right-16 -top-20 size-60 rounded-full border border-white/10" />
          <div className="pointer-events-none absolute -right-8 -top-12 size-40 rounded-full border border-white/[0.07]" />
          <div className="relative">
            <div className="flex items-center justify-between">
              <span className="inline-flex items-center gap-1.5 rounded-full bg-white/15 px-3 py-1.5 text-[11px] font-medium text-white/95">
                <Sparkles className="size-3.5" />
                AI 今日重点
              </span>
              <span className="text-[11px] text-white/55">演示数据 · 10:47 更新</span>
            </div>
            <h2 className="mt-5 text-[32px] font-semibold leading-[1.22] tracking-[-0.035em]">
              先复核 <span className="text-[#F4D8A5]">3 号沙发</span>
            </h2>
            <p className="mt-1.5 text-[15px] text-white/75">再迎接 12:30 的预约</p>
            <div className="mt-4 inline-flex items-center gap-1.5 rounded-full bg-white/10 px-3 py-1.5 text-[12px] text-white/90">
              <Clock3 className="size-3.5 text-[#F4D8A5]" />
              距 12:30 预约还有 1 小时 43 分
            </div>
            <p className="mt-4 max-w-[300px] text-[12.5px] leading-[1.8] text-white/65">
              巡检发现 2 项异常，晨会形成 3 条决议、2 项待跟进。足疗区 3 号沙发有遗留物，今天 11:00 前要复核。
            </p>
            <div className="mt-5 flex items-center gap-5">
              <button
                type="button"
                onClick={onOpenInspection}
                className="inline-flex h-12 items-center gap-1.5 rounded-full bg-white px-6 text-[14px] font-semibold text-[#0F5132] shadow-[0_10px_22px_rgba(0,0,0,0.18)] transition-transform active:scale-[0.97] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-white focus-visible:ring-offset-2 focus-visible:ring-offset-[#0F5132]"
              >
                去处理
                <ArrowRight className="size-4" />
              </button>
              <button type="button" onClick={onAI} className="text-[13px] font-medium text-white/85 underline-offset-4 hover:underline">
                问问 AI
              </button>
            </div>
          </div>
        </section>

        <CSection title="接下来" hint={zhangStopped ? "还有 1 件" : "还有 2 件"}>
          <div className="space-y-3">
            {zhangStopped ? (
              <div className="flex w-full items-start gap-3.5 rounded-[24px] bg-white p-4 shadow-[0_10px_26px_rgba(24,45,32,0.055)]">
                <span className="grid size-12 shrink-0 place-items-center rounded-full bg-[#F3EEE4] text-[#7A6F5D]">
                  <ShieldCheck className="size-[20px]" />
                </span>
                <span className="min-w-0 flex-1">
                  <span className="flex items-center gap-1.5 text-[11px] font-medium text-[#7A6F5D]">
                    <span className="size-1.5 rounded-full bg-[#B5AEA0]" />
                    会员 · 已停止联系
                  </span>
                  <span className="mt-1 block text-[14px] font-semibold leading-snug">张女士已要求不再联系</span>
                  <span className="mt-0.5 block text-[11.5px] leading-relaxed text-[#6B7A70]">不生成回访草稿或提醒；其他服务记录仍可查看。</span>
                </span>
              </div>
            ) : (
              <button
                type="button"
                onClick={() => onOpenMember("zhang", "followup")}
                className="flex w-full items-center gap-3.5 rounded-[24px] bg-white p-4 text-left shadow-[0_10px_26px_rgba(24,45,32,0.055)] transition-transform active:scale-[0.985] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#197A3B]"
              >
                <span className="grid size-12 shrink-0 place-items-center rounded-full bg-gradient-to-br from-[#F4E6CF] to-[#E8D1AC] text-[17px] font-semibold text-[#7A5A26]">
                  张
                </span>
                <span className="min-w-0 flex-1">
                  <span className="flex items-center gap-1.5 text-[11px] font-medium text-[#B07A2E]">
                    <span className="size-1.5 rounded-full bg-[#C08A3E]" />
                    会员 · 30 天未到店
                  </span>
                  <span className="mt-1 block text-[15px] font-semibold leading-snug">给张女士一个轻回访</span>
                  <span className="mt-0.5 block text-[12px] leading-relaxed text-[#6B7A70]">年卡年度权益可用；上次体验不错，轻回访就好，不推高客单。</span>
                </span>
                <ChevronRight className="size-5 shrink-0 text-[#C4CEC6]" />
              </button>
            )}

            <button
              type="button"
              onClick={onOpenMeeting}
              className="flex w-full items-center gap-3.5 rounded-[24px] bg-white p-4 text-left shadow-[0_10px_26px_rgba(24,45,32,0.055)] transition-transform active:scale-[0.985] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#197A3B]"
            >
              <span className="grid size-12 shrink-0 place-items-center rounded-full bg-[#E6F1E9] text-[#197A3B]">
                <Mic className="size-[22px]" strokeWidth={1.8} />
              </span>
              <span className="min-w-0 flex-1">
                <span className="flex items-center gap-1.5 text-[11px] font-medium text-[#197A3B]">
                  <span className="size-1.5 rounded-full bg-[#2F8A58]" />
                  晨会 · 决议待转任务
                </span>
                <span className="mt-1 block text-[15px] font-semibold leading-snug">抖音团购到店话术统一</span>
                <span className="mt-0.5 block text-[12px] leading-relaxed text-[#6B7A70]">今早晨会定下来的，交给前台小陈，今天 17:00 前。</span>
              </span>
              <ChevronRight className="size-5 shrink-0 text-[#C4CEC6]" />
            </button>
          </div>
        </CSection>

        <CSection
          title="店里的此刻"
          action="去现场 →"
          onAction={() => onNavigate("live")}
        >
          <div className="rounded-[26px] bg-white p-5 shadow-[0_10px_26px_rgba(24,45,32,0.055)]">
            <div className="grid grid-cols-3 gap-2">
              {[
                ["6", "今日选单", "text-[#1F2B24]"],
                ["2", "待服务", "text-[#B07A2E]"],
                ["2", "已完成", "text-[#1F2B24]"],
              ].map(([value, label, tone]) => (
                <div key={label} className="text-center">
                  <p className={`text-[27px] font-semibold leading-none tracking-[-0.03em] tabular-nums ${tone}`}>{value}</p>
                  <p className="mt-2 text-[11px] text-[#8A978D]">{label}</p>
                </div>
              ))}
            </div>
            <div className="mt-4 flex items-center justify-between gap-2 border-t border-[#F2EFE7] pt-3.5 text-[11px] text-[#7A887D]">
              <span>服务位状态以现场为准</span>
              <span>8 沙发 · 7 房间</span>
            </div>
          </div>
        </CSection>

        <CSection title="需要跟进" hint="2 件">
          <div className="overflow-hidden rounded-[26px] bg-white shadow-[0_10px_26px_rgba(24,45,32,0.055)]">
            <button
              type="button"
              onClick={() => showToast("回应顾客反馈（演示）")}
              className="flex w-full items-center gap-3.5 px-4 py-4 text-left transition-colors hover:bg-[#FCFAF5]"
            >
              <span className="grid size-10 shrink-0 place-items-center rounded-full bg-[#FBEAE3] text-[#B85337]">
                <MessageCircle className="size-[18px]" />
              </span>
              <span className="min-w-0 flex-1">
                <span className="flex items-center gap-2 text-[14px] font-semibold">
                  回应顾客反馈
                  <span className="rounded-full bg-[#FBEAE3] px-1.5 py-0.5 text-[10px] font-semibold text-[#B85337]">1</span>
                </span>
                <span className="mt-0.5 block text-[11.5px] text-[#6B7A70]">等待安排的说明需要跟进</span>
              </span>
              <ChevronRight className="size-5 shrink-0 text-[#C4CEC6]" />
            </button>
            <div className="mx-4 h-px bg-[#F2EFE7]" />
            <button
              type="button"
              onClick={onOpenInspection}
              className="flex w-full items-center gap-3.5 px-4 py-4 text-left transition-colors hover:bg-[#FCFAF5]"
            >
              <span className="grid size-10 shrink-0 place-items-center rounded-full bg-[#E6F1E9] text-[#197A3B]">
                <CheckCircle2 className="size-[18px]" />
              </span>
              <span className="min-w-0 flex-1">
                <span className="flex items-center gap-2 text-[14px] font-semibold">
                  复核巡检发现
                  <span className="rounded-full bg-[#E6F1E9] px-1.5 py-0.5 text-[10px] font-semibold text-[#197A3B]">2</span>
                </span>
                <span className="mt-0.5 block text-[11.5px] text-[#6B7A70]">足疗区 AI 审核 2 项，待店长确认</span>
              </span>
              <ChevronRight className="size-5 shrink-0 text-[#C4CEC6]" />
            </button>
          </div>
        </CSection>
      </div>
    </>
  )
}
