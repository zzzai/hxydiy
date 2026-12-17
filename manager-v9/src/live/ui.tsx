import type { ReactNode } from "react"
import { ArrowUpRight, RefreshCw } from "lucide-react"

import { legacyHref } from "./api"

export const panel = "rounded-[26px] bg-white p-5 shadow-[0_10px_26px_rgba(24,45,32,0.055)]"
export const muted = "text-[#6B7A70]"
export const smallMuted = "text-[11px] leading-relaxed text-[#6B7A70]"

export function shortStoreName(name?: string): string {
  if (!name) return "本店"
  return name.replace(/^荷小悦[·\-—]草本泡脚（/, "").replace(/）$/, "").replace(/^荷小悦[·\-—]/, "")
}

export function cnDate(date: string | undefined): string {
  if (!date) return ""
  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(date)
  if (!match) return date
  const parsed = new Date(`${date}T00:00:00+08:00`)
  if (Number.isNaN(parsed.getTime())) return date
  const weekday = new Intl.DateTimeFormat("zh-CN", { timeZone: "Asia/Shanghai", weekday: "short" }).format(parsed)
  return `${Number(match[2])}月${Number(match[3])}日 · ${weekday}`
}

export function timeOf(iso: string | undefined | null, withDate = true): string {
  if (!iso) return "未记录"
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return iso
  return new Intl.DateTimeFormat("zh-CN", {
    timeZone: "Asia/Shanghai",
    ...(withDate ? { month: "2-digit", day: "2-digit" } : {}),
    hour: "2-digit",
    minute: "2-digit",
    hourCycle: "h23",
  }).format(d)
}

export function dayOf(iso: string | undefined | null): string {
  if (!iso) return "未记录"
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return iso
  return new Intl.DateTimeFormat("zh-CN", { timeZone: "Asia/Shanghai", year: "numeric", month: "2-digit", day: "2-digit" }).format(d)
}

export function money(cents: number | undefined | null): string {
  if (cents === null || cents === undefined) return "—"
  return `¥${(cents / 100).toLocaleString("zh-CN", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`
}

export function greeting(): string {
  const hour = Number(new Intl.DateTimeFormat("en-GB", { timeZone: "Asia/Shanghai", hour: "2-digit", hourCycle: "h23" }).format(new Date()))
  if (hour < 5) return "夜深了"
  if (hour < 11) return "早上好"
  if (hour < 14) return "中午好"
  if (hour < 18) return "下午好"
  return "晚上好"
}

export function openLegacyPath(path: string): void {
  const requested = new CustomEvent("hxy:open-legacy-workspace", { cancelable: true, detail: { path } })
  if (window.dispatchEvent(requested)) window.location.assign(path)
}

export function openLegacyWorkspace(): void {
  openLegacyPath(legacyHref())
}

export function LegacyLink({ label = "旧版完整功能", compact = false }: { label?: string; compact?: boolean }) {
  return (
    <a
      href={legacyHref()}
      onClick={(event) => {
        if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey || event.button !== 0) return
        // All existing legacy write links open the in-v9 full write workspace
        // when the v9 shell is mounted; otherwise fall back to normal navigation.
        event.preventDefault()
        openLegacyWorkspace()
      }}
      className={`inline-flex items-center gap-1 rounded-full ${
        compact ? "px-2 py-1 text-[11px]" : "px-3 py-1.5 text-[12px]"
      } font-medium text-[#197A3B] underline-offset-4 hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#197A3B]`}
    >
      {label}
      <ArrowUpRight className="size-3.5" aria-hidden="true" />
    </a>
  )
}

export function EmptyState({
  icon,
  title,
  description,
  children,
  action,
}: {
  icon?: ReactNode
  title: string
  description?: string
  children?: ReactNode
  action?: ReactNode
}) {
  return (
    <div className={`${panel} flex flex-col items-center px-5 py-8 text-center`}>
      {icon ? <div className="mb-3 grid size-12 place-items-center rounded-full bg-[#F1F6F3] text-[#587063]">{icon}</div> : null}
      <p className="text-[14px] font-semibold text-[#1F2B24]">{title}</p>
      {description ? <p className={`mt-1.5 max-w-[300px] text-[12px] leading-relaxed ${muted}`}>{description}</p> : null}
      {children ? <div className="mt-3">{children}</div> : null}
      {action ? <div className="mt-3">{action}</div> : null}
    </div>
  )
}

export function ErrorState({ message, onRetry }: { message: string; onRetry: () => void }) {
  return (
    <div className={`${panel} flex flex-col items-center px-5 py-8 text-center`}>
      <p className="text-[14px] font-semibold text-[#1F2B24]">数据暂时没读到</p>
      <p className="mt-1.5 max-w-[300px] text-[12px] leading-relaxed text-[#6B7A70]">{message}</p>
      <button
        type="button"
        onClick={onRetry}
        className="mt-4 inline-flex h-10 items-center gap-1.5 rounded-full bg-[#0F5132] px-4 text-[12px] font-semibold text-white"
      >
        <RefreshCw className="size-3.5" /> 重试
      </button>
    </div>
  )
}

export function Skeleton({ label = "正在读取本店数据…" }: { label?: string }) {
  return (
    <div className="flex min-h-[100dvh] flex-col items-center justify-center gap-3 bg-[#FAF6EE] px-6 text-center">
      <span className="size-8 animate-spin rounded-full border-2 border-[#DCE9DF] border-t-[#0F5132]" aria-hidden="true" />
      <p className="text-[13px] text-[#536158]">{label}</p>
    </div>
  )
}

export function Tag({ children, tone = "green" }: { children: ReactNode; tone?: "green" | "gold" | "muted" | "red" }) {
  const tones: Record<string, string> = {
    green: "bg-[#E6F1E9] text-[#197A3B]",
    gold: "bg-[#FBF0DE] text-[#8A5A1E]",
    muted: "bg-[#F1F4F1] text-[#5F6F64]",
    red: "bg-[#FBEAE3] text-[#A9482F]",
  }
  return <span className={`inline-flex items-center rounded-full px-2 py-0.5 text-[10.5px] font-medium ${tones[tone]}`}>{children}</span>
}
