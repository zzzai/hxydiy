import { ArrowUp, Bot, LoaderCircle, ShieldCheck, Sparkles, X } from "lucide-react"
import { useEffect, useRef, useState } from "react"

import { managerApi, type ApiAiAsk, type ApiSignals } from "./api"

const PRESETS = ["今天最该先处理什么？", "哪些会员最值得优先跟进？", "货品和库存有什么风险？", "体质检测情况怎么样？"]

export function LiveAskSheet({
  open,
  onClose,
  signals,
}: {
  open: boolean
  onClose: () => void
  signals?: ApiSignals
}) {
  const [question, setQuestion] = useState("")
  const [loading, setLoading] = useState(false)
  const [result, setResult] = useState<ApiAiAsk | null>(null)
  const [error, setError] = useState("")
  const inputRef = useRef<HTMLTextAreaElement>(null)

  useEffect(() => {
    if (!open) return
    setResult(null)
    setError("")
    window.setTimeout(() => inputRef.current?.focus(), 80)
  }, [open])

  if (!open) return null

  async function run(nextQuestion: string) {
    const trimmed = nextQuestion.trim()
    if (!trimmed || loading) return
    setQuestion(trimmed)
    setLoading(true)
    setError("")
    setResult(null)
    try {
      setResult(await managerApi.aiAsk(trimmed, signals))
    } catch (err) {
      setError(err instanceof Error ? err.message : "AI 分析暂时不可用，请稍后重试")
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="fixed inset-0 z-[160] flex items-end justify-center bg-[#0A1914]/45 backdrop-blur-[2px]" role="dialog" aria-modal="true" aria-label="问 AI">
      <button type="button" aria-label="关闭" className="absolute inset-0 cursor-default" onClick={onClose} />
      <div className="relative flex max-h-[91dvh] w-full max-w-[480px] flex-col overflow-hidden rounded-t-[28px] bg-[#FAF6EE] shadow-[0_-18px_50px_rgba(15,40,28,0.24)]">
        <div className="flex shrink-0 items-center justify-between gap-3 border-b border-[#ECE6D8] bg-white/70 px-5 py-4">
          <div className="flex items-center gap-2.5">
            <span className="grid size-10 place-items-center rounded-full bg-[#0F5132] text-white shadow-[0_8px_18px_rgba(15,81,50,0.24)]">
              <Sparkles className="size-[18px]" />
            </span>
            <div>
              <h2 className="text-[16px] font-semibold tracking-[-0.01em]">问 AI · 门店分析助手</h2>
              <p className="mt-0.5 text-[11px] text-[#6B7A70]">基于本店实时数据 · DeepSeek 生成 · 请核对后使用</p>
            </div>
          </div>
          <button type="button" aria-label="关闭" onClick={onClose} className="grid size-10 place-items-center rounded-full bg-white text-[#26352C] shadow-[0_4px_14px_rgba(24,55,38,0.08)]">
            <X className="size-4" />
          </button>
        </div>

        <div className="min-h-0 flex-1 space-y-4 overflow-y-auto px-5 py-4">
          <div className="flex flex-wrap gap-2">
            {PRESETS.map((preset) => (
              <button
                key={preset}
                type="button"
                disabled={loading}
                onClick={() => void run(preset)}
                className="rounded-full border border-[#DCE8DF] bg-white px-3.5 py-2 text-left text-[11.5px] font-medium text-[#2F4D3D] shadow-[0_4px_12px_rgba(24,45,32,0.04)] transition-colors hover:bg-[#F4FAF6] disabled:opacity-50"
              >
                {preset}
              </button>
            ))}
          </div>

          {loading ? (
            <div className="flex items-center gap-3 rounded-[22px] bg-white px-4 py-4 shadow-[0_8px_22px_rgba(24,45,32,0.055)]">
              <LoaderCircle className="size-5 animate-spin text-[#197A3B]" />
              <div>
                <p className="text-[13px] font-semibold">正在读取本店数据并分析…</p>
                <p className="mt-0.5 text-[11px] text-[#6B7A70]">真实 AI 生成通常需要几秒；请勿重复提交。</p>
              </div>
            </div>
          ) : null}

          {error ? (
            <div className="rounded-[22px] border border-[#F1D7C9] bg-[#FFF7F2] px-4 py-3.5">
              <p className="text-[13px] font-semibold text-[#A9482F]">分析没有成功</p>
              <p className="mt-1 text-[12px] leading-relaxed text-[#7A4A3B]">{error}</p>
              <button type="button" onClick={() => void run(question)} className="mt-2 text-[12px] font-semibold text-[#197A3B]">重试</button>
            </div>
          ) : null}

          {result ? (
            <article className="overflow-hidden rounded-[24px] bg-white shadow-[0_12px_30px_rgba(24,45,32,0.075)]">
              <div className="border-b border-[#F1EEE6] px-4 py-3.5">
                <p className="flex items-center gap-1.5 text-[11px] font-semibold tracking-[0.08em] text-[#197A3B]"><Bot className="size-4" /> AI 回答</p>
                <p className="mt-2 text-[13px] leading-[1.85] text-[#26352C]">{result.answer}</p>
              </div>
              {result.sources?.length ? (
                <div className="px-4 py-3">
                  <p className="text-[10.5px] font-semibold tracking-[0.08em] text-[#6B7A70]">数据来源</p>
                  <div className="mt-1.5 flex flex-wrap gap-1.5">
                    {result.sources.map((source) => <span key={source} className="rounded-full bg-[#F1F6F3] px-2.5 py-1 text-[10.5px] text-[#3F5B4B]">{source}</span>)}
                  </div>
                </div>
              ) : null}
              {result.cautions?.length || result.data_gaps?.length ? (
                <div className="space-y-1 border-t border-[#F1EEE6] bg-[#FCFAF5] px-4 py-3 text-[11px] leading-relaxed text-[#6B5A3D]">
                  {result.cautions?.map((line) => <p key={line}>· {line}</p>)}
                  {result.data_gaps?.map((line) => <p key={line}>· 数据缺口：{line}</p>)}
                </div>
              ) : null}
              <div className="flex flex-wrap items-center justify-between gap-2 border-t border-[#F1EEE6] px-4 py-2.5">
                <span className="text-[10px] text-[#6B7A70]">{result.disclaimer}</span>
                <span className="shrink-0 text-[10px] text-[#6B7A70]">{result.provider}{result.cached ? " · 缓存" : ""}</span>
              </div>
            </article>
          ) : null}

          {!result && !loading && !error ? (
            <div className="rounded-[22px] bg-white/70 px-4 py-3.5 text-[11.5px] leading-relaxed text-[#5F6B61]">
              <p className="flex items-center gap-1.5 font-semibold text-[#26352C]"><ShieldCheck className="size-4 text-[#197A3B]" /> AI 能做什么</p>
              <p className="mt-1.5">读取本店实时会员、消费、会员卡余额、体质检测（9 项体质倾向 + 按报告 13/14 项风险 + 生命体征）、巡检、货品与员工数据，给出经营/服务参考；不会编造数据，不做医疗诊断，也不自动执行任何操作。</p>
            </div>
          ) : null}
        </div>

        <div className="shrink-0 border-t border-[#ECE6D8] bg-white/80 px-5 pb-[max(16px,env(safe-area-inset-bottom))] pt-3">
          <div className="flex items-end gap-2 rounded-[22px] border border-[#E5E9E3] bg-white p-2 shadow-[0_8px_22px_rgba(24,45,32,0.055)]">
            <textarea
              ref={inputRef}
              value={question}
              onChange={(event) => setQuestion(event.target.value)}
              onKeyDown={(event) => {
                if (event.key === "Enter" && !event.shiftKey) {
                  event.preventDefault()
                  void run(question)
                }
              }}
              rows={1}
              maxLength={300}
              placeholder="问本店数据：今天先做什么、哪个会员值得跟进、货品风险…"
              className="max-h-24 min-h-[40px] flex-1 resize-none bg-transparent px-2 py-2 text-[13px] leading-relaxed text-[#1F2B24] outline-none placeholder:text-[#7B887D]"
            />
            <button
              type="button"
              aria-label="发送问题"
              disabled={loading || !question.trim()}
              onClick={() => void run(question)}
              className="grid size-10 shrink-0 place-items-center rounded-full bg-[#0F5132] text-white transition-transform active:scale-95 disabled:opacity-40"
            >
              {loading ? <LoaderCircle className="size-4 animate-spin" /> : <ArrowUp className="size-4" />}
            </button>
          </div>
          <p className="mt-2 text-center text-[10px] leading-relaxed text-[#6B7A70]">AI 基于本店数据生成，仅供经营/服务参考；不是医疗诊断，不自动外发或写库。</p>
        </div>
      </div>
    </div>
  )
}
