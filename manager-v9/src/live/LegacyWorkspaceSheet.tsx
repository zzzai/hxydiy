import { ArrowLeft, ExternalLink, ShieldCheck } from "lucide-react"
import { useEffect } from "react"

/**
 * Full write workspace inside v9. It embeds the existing production manager
 * flows (camera/review/submit, meeting recordings, follow-up results, supply
 * purchase/inventory, vouchers/learning) with the same origin, session,
 * store scope and audit as before. Closing returns to the refreshed v9 data.
 */
export function LegacyWorkspaceSheet({ open, onClose, path = "/technician/store?legacy=1" }: { open: boolean; onClose: () => void; path?: string }) {
  useEffect(() => {
    if (!open) return
    // The embedded legacy page also has a WeCom-session departure cleanup on
    // pagehide. Mark this as an internal v9 <-> legacy handoff while the
    // iframe is open, and only drop the marker after the iframe has unloaded.
    try {
      window.sessionStorage.setItem("hxy_manager_v9_handoff", "1")
    } catch {
      // sessionStorage unavailable: the embedded-window guard in the legacy
      // shell still preserves the verified WeCom session.
    }
    return () => {
      window.setTimeout(() => {
        try {
          window.sessionStorage.removeItem("hxy_manager_v9_handoff")
        } catch {
          // ignore storage access errors
        }
      }, 1200)
    }
  }, [open])
  if (!open) return null
  return (
    <div className="fixed inset-0 z-[90] flex flex-col bg-[#F6F3EC]" role="dialog" aria-modal="true" aria-label="全部写操作工作台">
      <div className="flex shrink-0 items-center gap-2 border-b border-[#E5E9E3] bg-white px-3 py-2.5">
        <button
          type="button"
          onClick={onClose}
          className="inline-flex h-10 shrink-0 items-center gap-1.5 rounded-full bg-[#0F5132] px-3.5 text-[12px] font-semibold text-white shadow-[0_8px_18px_rgba(15,81,50,0.18)] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#197A3B]"
        >
          <ArrowLeft className="size-4" /> 返回 v9
        </button>
        <div className="min-w-0 flex-1">
          <p className="truncate text-[13px] font-semibold text-[#1F2B24]">全部功能 · 完整写操作</p>
          <p className="mt-0.5 truncate text-[10px] leading-relaxed text-[#6B7A70]">巡检拍照/复核 · 晨会录音 · 回访结果 · 采购/库存 · 券/学习</p>
        </div>
        <a
          href={path}
          target="_blank"
          rel="noreferrer"
          aria-label="在新窗口打开旧版完整功能"
          className="grid size-10 shrink-0 place-items-center rounded-full bg-[#F4F6F2] text-[#197A3B]"
        >
          <ExternalLink className="size-4" />
        </a>
      </div>
      <div className="relative min-h-0 flex-1 bg-white">
        <iframe
          src={path}
          title="旧版完整功能：巡检拍照、晨会录音、回访结果、采购、库存、券与学习"
          className="absolute inset-0 size-full border-0"
          allow="camera; microphone"
        />
      </div>
      <div className="flex shrink-0 items-start gap-1.5 bg-[#FCFAF5] px-3 py-2 text-[10px] leading-relaxed text-[#6B7A70]">
        <ShieldCheck className="mt-0.5 size-3.5 shrink-0 text-[#197A3B]" />
        写操作由旧版完整流程执行，沿用原有本店权限、校验与审计；不会自动发消息、改价或伪造记录。关闭后自动刷新 v9。
      </div>
    </div>
  )
}
