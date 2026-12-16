import type { ReactNode } from "react"
import { ArrowLeft, MoreHorizontal, Sparkles } from "lucide-react"

import { Button } from "@/components/ui/button"

export function BrandMark() {
  return (
    <div className="flex size-8 shrink-0 items-center justify-center rounded-[10px] bg-primary text-[15px] font-semibold text-white shadow-[0_4px_10px_rgba(25,122,59,0.22)]">
      悦
    </div>
  )
}

export function TopBar({
  eyebrow,
  title,
  meta,
  onAI,
  onMore,
}: {
  eyebrow: string
  title: string
  meta: string
  onAI: () => void
  onMore: () => void
}) {
  return (
    <header className="sticky top-0 z-20 flex items-start justify-between gap-3 border-b border-border bg-white px-5 pb-4 pt-4">
      <div className="min-w-0">
        <div className="flex items-center gap-2">
          <BrandMark />
          <div className="min-w-0">
            <p className="text-[10px] font-semibold uppercase tracking-[0.18em] text-primary">{eyebrow}</p>
            <h1 className="truncate text-[23px] font-semibold leading-tight tracking-[-0.02em]">{title}</h1>
          </div>
        </div>
        <p className="mt-2 text-[12px] text-muted-foreground">{meta}</p>
      </div>
      <div className="flex shrink-0 items-center gap-1.5 pt-1">
        <Button variant="ghost" size="icon-sm" onClick={onAI} aria-label="问 AI">
          <Sparkles />
        </Button>
        <Button variant="ghost" size="icon-sm" onClick={onMore} aria-label="更多">
          <MoreHorizontal />
        </Button>
        <div className="ml-0.5 grid size-8 place-items-center rounded-full bg-secondary text-[11px] font-semibold text-secondary-foreground">
          周
        </div>
      </div>
    </header>
  )
}

export function DetailTopBar({
  eyebrow,
  title,
  meta,
  onBack,
  onAI,
}: {
  eyebrow: string
  title: string
  meta?: string
  onBack: () => void
  onAI: () => void
}) {
  return (
    <header className="sticky top-0 z-20 flex items-start gap-2 border-b border-border bg-white px-4 pb-4 pt-4">
      <Button variant="ghost" size="icon" onClick={onBack} aria-label="返回" className="-ml-1 mt-0.5 shrink-0">
        <ArrowLeft />
      </Button>
      <div className="min-w-0 flex-1">
        <p className="text-[10px] font-semibold uppercase tracking-[0.18em] text-primary">{eyebrow}</p>
        <h1 className="mt-0.5 truncate text-[22px] font-semibold leading-tight tracking-[-0.02em]">{title}</h1>
        {meta ? <p className="mt-1.5 text-[11px] leading-relaxed text-muted-foreground">{meta}</p> : null}
      </div>
      <Button variant="ghost" size="icon-sm" onClick={onAI} aria-label="问 AI" className="mt-0.5 shrink-0">
        <Sparkles />
      </Button>
    </header>
  )
}

export function SectionTitle({
  children,
  count,
  action,
  onAction,
}: {
  children: ReactNode
  count?: number
  action?: string
  onAction?: () => void
}) {
  const label = (
    <>
      {children}
      {count !== undefined ? <span className="ml-1.5 text-[11px] font-normal text-muted-foreground">{count}</span> : null}
    </>
  )
  return (
    <div className="flex items-center justify-between gap-3 px-0.5">
      <h2 className="text-[15px] font-semibold tracking-[-0.01em]">{label}</h2>
      {action ? (
        onAction ? (
          <button type="button" onClick={onAction} className="text-[12px] font-medium text-primary">
            {action}
          </button>
        ) : (
          <span className="text-[12px] font-medium text-primary">{action}</span>
        )
      ) : null}
    </div>
  )
}

export function Note({
  children,
  tone = "neutral",
}: {
  children: ReactNode
  tone?: "neutral" | "gap" | "ai"
}) {
  const styles = {
    neutral: "border-border bg-[#F7FAF8] text-muted-foreground",
    gap: "border-[#E8D9BD] bg-[#FFFBF4] text-[#725323]",
    ai: "border-[#D7E8DC] bg-[#F3FAF6] text-[#395246]",
  }[tone]
  return (
    <div className={`flex items-start gap-2 rounded-2xl border px-4 py-3 text-[11px] leading-relaxed ${styles}`}>
      <span className="mt-1 block size-1.5 shrink-0 rounded-full bg-current opacity-50" />
      <span>{children}</span>
    </div>
  )
}
