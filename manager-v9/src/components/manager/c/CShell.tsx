import type { ReactNode } from "react"
import {
  ArrowLeft,
  BarChart3,
  CalendarCheck2,
  LayoutDashboard,
  Leaf,
  Sparkles,
  Store,
  Users,
} from "lucide-react"

export type CPage = "workbench" | "daily" | "live" | "members" | "business"
export type MemberSection = "business" | "followup" | "report"

export type CDetail =
  | { type: "member"; id: string; section?: MemberSection }
  | { type: "meeting" }
  | { type: "inspection"; area?: string }

const NAV_ITEMS: { key: CPage; label: string; icon: typeof LayoutDashboard }[] = [
  { key: "workbench", label: "工作台", icon: LayoutDashboard },
  { key: "daily", label: "日常", icon: CalendarCheck2 },
  { key: "live", label: "现场", icon: Store },
  { key: "members", label: "会员", icon: Users },
  { key: "business", label: "经营", icon: BarChart3 },
]

export function LeafMark({ tone = "solid" }: { tone?: "solid" | "light" }) {
  return (
    <span
      className={`grid size-8 shrink-0 place-items-center rounded-[11px] ${
        tone === "solid" ? "bg-[#0F5132] text-white" : "bg-white/12 text-white"
      }`}
    >
      <Leaf className="size-[17px]" strokeWidth={2} />
    </span>
  )
}

export function CPageHeader({
  eyebrow,
  title,
  meta,
  onAI,
  onAvatar,
  avatarText = "周",
}: {
  eyebrow: string
  title: string
  meta: string
  onAI?: () => void
  onAvatar?: () => void
  avatarText?: string
}) {
  return (
    <header className="px-6 pb-1 pt-5">
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-2">
          <LeafMark />
          <span className="text-[11px] font-medium tracking-[0.16em] text-[#7C8A7E]">{eyebrow}</span>
        </div>
        <div className="flex items-center gap-2">
          {onAI ? (
            <button
              type="button"
              onClick={onAI}
              aria-label="问 AI"
              className="grid size-10 place-items-center rounded-full bg-white text-[#0F5132] shadow-[0_4px_14px_rgba(24,55,38,0.08)] transition-transform active:scale-95 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#197A3B]"
            >
              <Sparkles className="size-[18px]" />
            </button>
          ) : null}
          <button
            type="button"
            onClick={onAvatar}
            aria-label="我的"
            className="grid size-10 place-items-center rounded-full bg-gradient-to-br from-[#F1DFC2] to-[#E3C89F] text-[13px] font-semibold text-[#5A421E] shadow-[0_4px_14px_rgba(90,66,30,0.18)] ring-2 ring-white transition-transform active:scale-95"
          >
            {avatarText}
          </button>
        </div>
      </div>
      <h1 className="mt-4 text-[30px] font-semibold leading-[1.15] tracking-[-0.035em] text-[#1F2B24]">{title}</h1>
      <p className="mt-1.5 text-[13px] leading-relaxed text-[#67766B]">{meta}</p>
    </header>
  )
}

export function CDetailHeader({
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
  onAI?: () => void
}) {
  return (
    <header className="px-5 pb-1 pt-5">
      <div className="flex items-center justify-between">
        <button
          type="button"
          onClick={onBack}
          aria-label="返回"
          className="grid size-10 place-items-center rounded-full bg-white text-[#1F2B24] shadow-[0_4px_14px_rgba(24,55,38,0.08)] transition-transform active:scale-95 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#197A3B]"
        >
          <ArrowLeft className="size-[18px]" />
        </button>
        <div className="flex items-center gap-2">
          <span className="text-[11px] font-medium tracking-[0.16em] text-[#7C8A7E]">{eyebrow}</span>
        </div>
        {onAI ? (
          <button
            type="button"
            onClick={onAI}
            aria-label="问 AI"
            className="grid size-10 place-items-center rounded-full bg-white text-[#0F5132] shadow-[0_4px_14px_rgba(24,55,38,0.08)] transition-transform active:scale-95"
          >
            <Sparkles className="size-[18px]" />
          </button>
        ) : <span className="size-10" aria-hidden="true" />}
      </div>
      <h1 className="mt-4 text-[28px] font-semibold leading-[1.15] tracking-[-0.03em] text-[#1F2B24]">{title}</h1>
      {meta ? <p className="mt-1.5 text-[12.5px] leading-relaxed text-[#67766B]">{meta}</p> : null}
    </header>
  )
}

export function CNav({ active, onNavigate }: { active: CPage; onNavigate: (key: CPage) => void }) {
  return (
    <nav
      aria-label="主导航"
      className="z-30 mx-3 mb-3 shrink-0 rounded-[26px] bg-white/95 p-1.5 shadow-[0_16px_36px_rgba(18,45,29,0.18)] ring-1 ring-white backdrop-blur"
    >
      <div className="flex items-center gap-0.5">
        {NAV_ITEMS.map((item) => {
          const Icon = item.icon
          const isActive = item.key === active
          return (
            <button
              key={item.key}
              type="button"
              onClick={() => onNavigate(item.key)}
              aria-current={isActive ? "page" : undefined}
              className={`flex h-[52px] flex-1 flex-col items-center justify-center gap-0.5 rounded-[20px] text-[10px] font-medium transition-all duration-200 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#197A3B] ${
                isActive
                  ? "bg-[#0F5132] font-semibold text-white shadow-[0_6px_14px_rgba(15,81,50,0.28)]"
                  : "text-[#7B8A7F] active:bg-[#F6F2E8]"
              }`}
            >
              <Icon className="size-[21px]" strokeWidth={isActive ? 2 : 1.7} />
              <span>{item.label}</span>
            </button>
          )
        })}
      </div>
    </nav>
  )
}

export function CSection({
  title,
  hint,
  action,
  onAction,
  children,
}: {
  title: string
  hint?: string
  action?: string
  onAction?: () => void
  children: ReactNode
}) {
  return (
    <section className="space-y-3">
      <div className="flex items-baseline justify-between gap-3 px-1">
        <div className="flex items-baseline gap-2">
          <h2 className="text-[19px] font-semibold tracking-[-0.02em] text-[#1F2B24]">{title}</h2>
          {hint ? <span className="text-[12px] text-[#8A978D]">{hint}</span> : null}
        </div>
        {action ? (
          <button type="button" onClick={onAction} className="shrink-0 text-[12px] font-medium text-[#197A3B]">
            {action}
          </button>
        ) : null}
      </div>
      {children}
    </section>
  )
}

/** 统一分段控件：经营 / 现场 / 货品 / 会员详情共用，保证高度、字号、圆角与选中态一致。 */
export function CTabs<T extends string>({
  tabs,
  value,
  onChange,
  label,
}: {
  tabs: { key: T; label: string }[]
  value: T
  onChange: (value: T) => void
  label: string
}) {
  return (
    <div className="flex rounded-full bg-white p-1.5 shadow-[0_10px_26px_rgba(24,45,32,0.06)]" role="tablist" aria-label={label}>
      {tabs.map((item) => {
        const active = value === item.key
        return (
          <button
            key={item.key}
            type="button"
            role="tab"
            aria-selected={active}
            tabIndex={active ? 0 : -1}
            onClick={() => onChange(item.key)}
            onKeyDown={(event) => {
              if (!["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) return
              event.preventDefault()
              const buttons = Array.from(event.currentTarget.parentElement?.querySelectorAll<HTMLButtonElement>('[role="tab"]') ?? [])
              const currentIndex = buttons.indexOf(event.currentTarget)
              const nextIndex =
                event.key === "Home"
                  ? 0
                  : event.key === "End"
                    ? buttons.length - 1
                    : (currentIndex + (event.key === "ArrowRight" ? 1 : -1) + buttons.length) % buttons.length
              const nextTab = tabs[nextIndex]
              if (!nextTab) return
              onChange(nextTab.key)
              buttons[nextIndex]?.focus()
            }}
            className={`h-10 flex-1 rounded-full text-[12.5px] font-medium transition-all focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#197A3B] ${
              active
                ? "bg-[#0F5132] font-semibold text-white shadow-[0_5px_14px_rgba(15,81,50,0.28)]"
                : "text-[#77857A] hover:text-[#1F2B24]"
            }`}
          >
            {item.label}
          </button>
        )
      })}
    </div>
  )
}

export function Ring({
  value,
  size = 104,
  stroke = 9,
  track = "#EFE8DA",
  color = "#197A3B",
  children,
}: {
  value: number
  size?: number
  stroke?: number
  track?: string
  color?: string
  children?: ReactNode
}) {
  const radius = (size - stroke) / 2
  const circumference = 2 * Math.PI * radius
  return (
    <div className="relative shrink-0" style={{ width: size, height: size }}>
      <svg width={size} height={size} viewBox={`0 0 ${size} ${size}`} aria-hidden="true">
        <circle cx={size / 2} cy={size / 2} r={radius} fill="none" stroke={track} strokeWidth={stroke} />
        <circle
          cx={size / 2}
          cy={size / 2}
          r={radius}
          fill="none"
          stroke={color}
          strokeWidth={stroke}
          strokeLinecap="round"
          strokeDasharray={circumference}
          strokeDashoffset={circumference * (1 - Math.max(0, Math.min(1, value)))}
          transform={`rotate(-90 ${size / 2} ${size / 2})`}
          style={{ transition: "stroke-dashoffset 500ms ease" }}
        />
      </svg>
      <div className="absolute inset-0 grid place-items-center">{children}</div>
    </div>
  )
}

export function Pill({
  children,
  tone = "neutral",
  className = "",
}: {
  children: ReactNode
  tone?: "neutral" | "green" | "gold" | "coral" | "blue" | "dark" | "outline"
  className?: string
}) {
  const tones: Record<string, string> = {
    neutral: "bg-[#F3EEE4] text-[#7A6F5D]",
    green: "bg-[#E6F1E9] text-[#0F5132]",
    gold: "bg-[#FBF0DE] text-[#8F6320]",
    coral: "bg-[#FBEAE3] text-[#B85337]",
    blue: "bg-[#EAF2F9] text-[#2F6B94]",
    dark: "bg-[#0F5132] text-white",
    outline: "border border-[#E3DCCD] bg-white/70 text-[#6B7A70]",
  }
  return (
    <span
      className={`inline-flex items-center gap-1 whitespace-nowrap rounded-full px-2.5 py-1 text-[10.5px] font-medium leading-none ${tones[tone]} ${className}`}
    >
      {children}
    </span>
  )
}

export function SoftNote({
  children,
  tone = "neutral",
}: {
  children: ReactNode
  tone?: "neutral" | "gold"
}) {
  return (
    <div
      className={`flex items-start gap-2 rounded-[20px] px-4 py-3 text-[11px] leading-[1.7] ${
        tone === "gold" ? "bg-[#FBF2E2] text-[#7A5A2B]" : "bg-white/70 text-[#6B7A70]"
      }`}
    >
      <span className="mt-[7px] block size-1.5 shrink-0 rounded-full bg-current opacity-45" />
      <span>{children}</span>
    </div>
  )
}
