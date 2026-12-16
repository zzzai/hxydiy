import { useRef, useState } from "react"
import { ArrowRight, Mic, Sparkles } from "lucide-react"

import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog"

export type CAskAction = "inspection" | "draft" | "goods" | "wellness"

const QUESTIONS = ["今天最该先处理什么？", "张女士今天该回访吗？", "货品能预测采购吗？", "体质检测能看出什么？"]

export function CAIDialog({
  open,
  onOpenChange,
  onAction,
  doNotContact,
}: {
  open: boolean
  onOpenChange: (open: boolean) => void
  onAction: (action: CAskAction) => void
  doNotContact?: Record<string, boolean>
}) {
  const scrollRef = useRef<HTMLDivElement>(null)
  const [activeQuestion, setActiveQuestion] = useState(0)
  const zhangStopped = !!doNotContact?.["zhang"]

  function jumpTo(index: number) {
    setActiveQuestion(index)
    const target = scrollRef.current?.querySelector(`#c-ai-q-${index}`)
    target?.scrollIntoView({ behavior: "smooth", block: "start" })
  }

  function act(action: CAskAction) {
    onOpenChange(false)
    onAction(action)
  }

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-h-[90dvh] gap-0 rounded-t-[32px] bg-[#FAF6EE] p-0">
        <DialogHeader className="border-b-0 px-5 pb-2 pt-5">
          <div className="flex items-center gap-2.5">
            <span className="grid size-10 place-items-center rounded-full bg-[#0F5132] text-white shadow-[0_6px_16px_rgba(15,81,50,0.3)]">
              <Sparkles className="size-[18px]" />
            </span>
            <div>
              <DialogTitle className="text-[17px] font-semibold">问 AI</DialogTitle>
              <DialogDescription className="mt-0.5 text-[11px]">AI 示例 · 演示数据 · 第一版</DialogDescription>
            </div>
          </div>
        </DialogHeader>

        <div ref={scrollRef} className="no-scrollbar flex-1 space-y-5 overflow-y-auto px-4 pb-3 pt-2">
          <div className="no-scrollbar -mx-1 flex gap-2 overflow-x-auto px-1 pb-1">
            {QUESTIONS.map((question, index) => (
              <button
                key={question}
                type="button"
                onClick={() => jumpTo(index)}
                className={`h-9 shrink-0 rounded-full px-3.5 text-[11.5px] font-medium transition-colors ${
                  activeQuestion === index ? "bg-[#0F5132] text-white" : "bg-white text-[#5F6F64] shadow-[0_4px_12px_rgba(24,45,32,0.05)]"
                }`}
              >
                {question}
              </button>
            ))}
          </div>

          <div id="c-ai-q-0" className="space-y-3 scroll-mt-2">
            <div className="ml-auto w-fit max-w-[84%] rounded-[20px] rounded-br-[6px] bg-[#0F5132] px-4 py-2.5 text-[12.5px] leading-relaxed text-white">
              今天最该先处理什么？
            </div>
            <div className="max-w-[94%] rounded-[20px] rounded-bl-[6px] bg-white p-4 shadow-[0_8px_22px_rgba(24,45,32,0.06)]">
              <div className="flex items-start gap-2.5">
                <span className="mt-0.5 grid size-6 shrink-0 place-items-center rounded-full bg-[#E6F1E9] text-[#0F5132]">
                  <Sparkles className="size-3.5" />
                </span>
                <div className="min-w-0 flex-1">
                  <p className="text-[12.5px] leading-relaxed text-[#26352C]">
                    先处理 <b className="font-semibold">足疗区 3 号沙发遗留物</b>。12:30 有预约，复核晚了会影响下一场。
                  </p>
                  <p className="mt-2.5 rounded-2xl bg-[#FAF7F0] px-3.5 py-3 text-[11px] leading-relaxed text-[#6B7A70]">
                    依据：AI 审核座面遗留物（92%）· 疑似水渍（68%）待确认 · 责任人 小周 · 11:00 到期。AI 只标记可见问题，需店长确认。
                  </p>
                  <div className="mt-3 flex flex-wrap items-center gap-2">
                    <button
                      type="button"
                      onClick={() => act("inspection")}
                      className="inline-flex h-10 items-center gap-1.5 rounded-full bg-[#0F5132] px-4 text-[12px] font-semibold text-white"
                    >
                      去巡检
                      <ArrowRight className="size-3.5" />
                    </button>
                    <button
                      type="button"
                      onClick={() => onOpenChange(false)}
                      className="inline-flex h-10 items-center rounded-full bg-[#F3EEE4] px-4 text-[12px] font-semibold text-[#5E4F38]"
                    >
                      稍后
                    </button>
                  </div>
                </div>
              </div>
            </div>
          </div>

          <div id="c-ai-q-1" className="space-y-3 scroll-mt-2">
            <div className="ml-auto w-fit max-w-[84%] rounded-[20px] rounded-br-[6px] bg-[#0F5132] px-4 py-2.5 text-[12.5px] leading-relaxed text-white">
              张女士今天该回访吗？
            </div>
            <div className="max-w-[94%] rounded-[20px] rounded-bl-[6px] bg-white p-4 shadow-[0_8px_22px_rgba(24,45,32,0.06)]">
              <div className="flex items-start gap-2.5">
                <span className="mt-0.5 grid size-6 shrink-0 place-items-center rounded-full bg-[#E6F1E9] text-[#0F5132]">
                  <Sparkles className="size-3.5" />
                </span>
                <div className="min-w-0 flex-1">
                  <p className="text-[12.5px] leading-relaxed text-[#26352C]">
                    {zhangStopped
                      ? "张女士已要求不再联系：不再生成回访建议、草稿或 AI 话术，也不会通过电话 / 到店等任何渠道主动联系。内部服务改进任务可保留，但不对她发起回访。"
                      : "建议本周轻回访，不推高客单。张女士是年卡（年度赠送权益 1 次可用），上次到店 11-16，间隔约 30 天；有已授权服务参考，但报告不决定跟进，只作到店服务参考。"}
                  </p>
                  <p className="mt-2.5 rounded-2xl bg-[#FAF7F0] px-3.5 py-3 text-[11px] leading-relaxed text-[#6B7A70]">
                    {zhangStopped
                      ? "依据：顾客已要求本店不再联系（do_not_contact）；AI 不生成话术、不换渠道、不自动重试。"
                      : "依据：年卡有效 · 年度赠送权益 1 次可用 · 上次到店 11-16 · 到店 8 次 · 偏好 晚间/力度适中 · 获准渠道 电话/到店；AI 草稿不自动发送。"}
                  </p>
                  <div className="mt-3 flex flex-wrap items-center gap-2">
                    {zhangStopped ? (
                      <button
                        type="button"
                        onClick={() => onOpenChange(false)}
                        className="inline-flex h-10 items-center rounded-full bg-[#0F5132] px-4 text-[12px] font-semibold text-white"
                      >
                        知道了
                      </button>
                    ) : (
                      <button
                        type="button"
                        onClick={() => act("draft")}
                        className="inline-flex h-10 items-center gap-1.5 rounded-full bg-[#0F5132] px-4 text-[12px] font-semibold text-white"
                      >
                        生成回访草稿
                      </button>
                    )}
                    <button
                      type="button"
                      onClick={() => onOpenChange(false)}
                      className="inline-flex h-10 items-center rounded-full bg-[#F3EEE4] px-4 text-[12px] font-semibold text-[#5E4F38]"
                    >
                      暂不
                    </button>
                  </div>
                </div>
              </div>
            </div>
          </div>

          <div id="c-ai-q-2" className="space-y-3 scroll-mt-2">
            <div className="ml-auto w-fit max-w-[84%] rounded-[20px] rounded-br-[6px] bg-[#0F5132] px-4 py-2.5 text-[12.5px] leading-relaxed text-white">
              货品能预测采购吗？
            </div>
            <div className="max-w-[94%] rounded-[20px] rounded-bl-[6px] bg-white p-4 shadow-[0_8px_22px_rgba(24,45,32,0.06)]">
              <div className="flex items-start gap-2.5">
                <span className="mt-0.5 grid size-6 shrink-0 place-items-center rounded-full bg-[#E6F1E9] text-[#0F5132]">
                  <Sparkles className="size-3.5" />
                </span>
                <div className="min-w-0 flex-1">
                  <p className="text-[12.5px] leading-relaxed text-[#26352C]">
                    可以。按近 14 天耗用与未来 7 天预约，一次性床单约 3 天后低于安全库存；草本泡包、按摩油也建议本周补货，预计采购 ¥2,124。
                  </p>
                  <p className="mt-2.5 rounded-2xl bg-[#FBF1E2] px-3.5 py-3 text-[11px] leading-relaxed text-[#7A5A2B]">
                    依据：近 14 天耗用 · 这 3 款在途 0（另有 2 张采购单待收货：拖鞋/枕巾）· 本周预约 38 场 · 安全库存 30 / 40 / 12。演示假设数据完整；可直接下单，总部发货或到店自提，不涉及线上付款。
                  </p>
                  <div className="mt-3 flex flex-wrap items-center gap-2">
                    <button
                      type="button"
                      onClick={() => act("goods")}
                      className="inline-flex h-10 items-center gap-1.5 rounded-full bg-[#0F5132] px-4 text-[12px] font-semibold text-white"
                    >
                      看补货建议
                      <ArrowRight className="size-3.5" />
                    </button>
                  </div>
                </div>
              </div>
            </div>
          </div>

          <div id="c-ai-q-3" className="space-y-3 scroll-mt-2">
            <div className="ml-auto w-fit max-w-[84%] rounded-[20px] rounded-br-[6px] bg-[#0F5132] px-4 py-2.5 text-[12.5px] leading-relaxed text-white">
              体质检测能看出什么？
            </div>
            <div className="max-w-[94%] rounded-[20px] rounded-bl-[6px] bg-white p-4 shadow-[0_8px_22px_rgba(24,45,32,0.06)]">
              <div className="flex items-start gap-2.5">
                <span className="mt-0.5 grid size-6 shrink-0 place-items-center rounded-full bg-[#E6F1E9] text-[#0F5132]">
                  <Sparkles className="size-3.5" />
                </span>
                <div className="min-w-0 flex-1">
                  <p className="text-[12.5px] leading-relaxed text-[#26352C]">
                    先看报告覆盖，不下健康结论。本店 72 份可匹配报告，但去重人数和覆盖率分母仍待补；提示项中睡眠、疲劳/压力、肩颈出现较多。报告提示不是诊断。
                  </p>
                  <p className="mt-2.5 rounded-2xl bg-[#FBF1E2] px-3.5 py-3 text-[11px] leading-relaxed text-[#7A5A2B]">
                    依据：72 份报告（两店 82，2026-12-14 基线）· 经营层只看聚合 · 个人报告需顾客单独授权 · 消费归属 30.0%/24.7%，不做因果或 ROI。
                  </p>
                  <div className="mt-3 flex flex-wrap items-center gap-2">
                    <button
                      type="button"
                      onClick={() => act("wellness")}
                      className="inline-flex h-10 items-center gap-1.5 rounded-full bg-[#0F5132] px-4 text-[12px] font-semibold text-white"
                    >
                      看体质检测
                      <ArrowRight className="size-3.5" />
                    </button>
                    <button
                      type="button"
                      onClick={() => onOpenChange(false)}
                      className="inline-flex h-10 items-center rounded-full bg-[#F3EEE4] px-4 text-[12px] font-semibold text-[#5E4F38]"
                    >
                      稍后
                    </button>
                  </div>
                </div>
              </div>
            </div>
          </div>

          <p className="px-2 pb-1 text-center text-[10.5px] text-[#9A8F7C]">AI 可能出错，请核对原始记录；当前为固定示例，未调用模型。</p>
        </div>

        <div className="mx-4 mb-4 flex items-center gap-2 rounded-full border border-[#EDE4D4] bg-white px-4 py-2.5 text-[12px] text-[#8A978D] shadow-[0_8px_22px_rgba(24,45,32,0.05)]">
          <span className="flex-1">继续问…</span>
          <span className="grid size-8 place-items-center rounded-full bg-[#0F5132] text-white">
            <Mic className="size-4" />
          </span>
        </div>
      </DialogContent>
    </Dialog>
  )
}
