import { useEffect, useRef, useState } from "react"
import { createPortal } from "react-dom"

import { CAIDialog, type CAskAction } from "@/components/manager/c/CAIDialog"
import { CBusiness, type BusinessTab } from "@/components/manager/c/CBusiness"
import { CDaily } from "@/components/manager/c/CDaily"
import { CInspectionDetail, CMeetingDetail } from "@/components/manager/c/CDetails"
import { CLive } from "@/components/manager/c/CLive"
import { CMemberDetail, CMemberUnavailable, CMembers } from "@/components/manager/c/CMembers"
import { CNav, type CDetail, type CPage } from "@/components/manager/c/CShell"
import { useCState } from "@/components/manager/c/CSessionState"
import { CReturnDialog } from "@/components/manager/c/CWellness"
import { CWorkbench } from "@/components/manager/c/CWorkbench"
import { MEMBERS } from "@/components/manager/pages/Members"

const BUSINESS_TABS: BusinessTab[] = ["revenue", "wellness", "goods", "staff"]

export function CApp({
  initialPage = "workbench",
  initialDetail = null,
  initialAI = false,
  initialBusinessTab = "revenue",
  full = false,
}: {
  initialPage?: CPage
  initialDetail?: CDetail | null
  initialAI?: boolean
  initialBusinessTab?: string
  full?: boolean
}) {
  const [page, setPage] = useState<CPage>(initialPage)
  const [detail, setDetail] = useState<CDetail | null>(initialDetail)
  const [aiOpen, setAiOpen] = useState(initialAI)
  const [businessTab, setBusinessTab] = useState<BusinessTab>(
    BUSINESS_TABS.includes(initialBusinessTab as BusinessTab) ? (initialBusinessTab as BusinessTab) : "revenue"
  )
  const [returnDraftMemberId, setReturnDraftMemberId] = useState<string | null>(null)
  const [doNotContact, setDoNotContact] = useCState<Record<string, boolean>>("c-v9-dnc", {})
  const [toast, setToast] = useState<string | null>(null)
  const scrollRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    scrollRef.current?.scrollTo({ top: 0 })
  }, [page, detail])

  function showToast(message: string) {
    setToast(message)
    window.setTimeout(() => setToast((current) => (current === message ? null : current)), 1900)
  }

  function onNavigate(key: CPage) {
    setDetail(null)
    setPage(key)
    if (key === "business") setBusinessTab("revenue")
  }

  function openDetail(next: CDetail) {
    setDetail(next)
  }

  function openReturnDraft(memberId: string) {
    if (doNotContact[memberId]) {
      showToast("该顾客已要求不再联系，不生成回访草稿")
      return
    }
    setReturnDraftMemberId(memberId)
  }

  function handleAskAction(action: CAskAction) {
    if (action === "inspection") {
      openDetail({ type: "inspection", area: "foot_area" })
      return
    }
    if (action === "wellness") {
      setDetail(null)
      setPage("business")
      setBusinessTab("wellness")
      return
    }
    if (action === "draft") {
      openReturnDraft("zhang")
      return
    }
    if (action === "goods") {
      setDetail(null)
      setPage("business")
      setBusinessTab("goods")
      return
    }
  }

  const currentMember = detail?.type === "member" ? MEMBERS.find((member) => member.id === detail.id) ?? null : null

  return (
    <div
      className={`c-app relative flex min-h-0 flex-col ${
        full ? "c-app-full" : "h-[100dvh] overflow-hidden sm:h-[844px]"
      }`}
    >
      <div ref={scrollRef} className="c-scroll no-scrollbar flex-1 overflow-y-auto">
        {detail?.type === "member" ? (
          currentMember ? (
            <CMemberDetail
              member={currentMember}
              onBack={() => setDetail(null)}
              onAI={() => setAiOpen(true)}
              onAskAI={() => setAiOpen(true)}
              showToast={showToast}
              onOpenReturnDraft={() => openReturnDraft(currentMember.id)}
              initialSection={detail.section}
              doNotContact={!!doNotContact[currentMember.id]}
            />
          ) : (
            <CMemberUnavailable onBack={() => setDetail(null)} onAI={() => setAiOpen(true)} />
          )
        ) : null}
        {detail?.type === "meeting" ? (
          <CMeetingDetail onBack={() => setDetail(null)} onAI={() => setAiOpen(true)} showToast={showToast} />
        ) : null}
        {detail?.type === "inspection" ? (
          <CInspectionDetail onBack={() => setDetail(null)} onAI={() => setAiOpen(true)} showToast={showToast} initialArea={detail.area} />
        ) : null}

        {!detail && page === "workbench" ? (
          <CWorkbench
            onNavigate={onNavigate}
            onAI={() => setAiOpen(true)}
            onOpenMember={(id, section) => openDetail({ type: "member", id, section })}
            onOpenMeeting={() => openDetail({ type: "meeting" })}
            onOpenInspection={() => openDetail({ type: "inspection", area: "foot_area" })}
            showToast={showToast}
            doNotContact={doNotContact}
          />
        ) : null}
        {!detail && page === "daily" ? (
          <CDaily
            onAI={() => setAiOpen(true)}
            onOpenMeeting={() => openDetail({ type: "meeting" })}
            onOpenInspection={(area) => openDetail({ type: "inspection", area })}
            onAvatar={() => showToast("我的：个人资料 / 权限（演示）")}
          />
        ) : null}
        {!detail && page === "live" ? <CLive onAI={() => setAiOpen(true)} showToast={showToast} /> : null}
        {!detail && page === "members" ? (
          <CMembers
            onAI={() => setAiOpen(true)}
            showToast={showToast}
            onOpenMember={(id, section) => openDetail({ type: "member", id, section })}
            doNotContact={doNotContact}
          />
        ) : null}
        {!detail && page === "business" ? (
          <CBusiness defaultTab={businessTab} onTabChange={setBusinessTab} onAI={() => setAiOpen(true)} showToast={showToast} />
        ) : null}
      </div>

      {detail ? null : <CNav active={page} onNavigate={onNavigate} />}

      {toast
        ? createPortal(
            <div className="pointer-events-none fixed left-1/2 top-1/2 z-[200] w-max max-w-[80vw] -translate-x-1/2 -translate-y-1/2 rounded-full bg-[#0F5132]/95 px-5 py-3 text-center text-[12px] text-white shadow-[0_16px_36px_rgba(15,81,50,0.35)]">
              {toast}
            </div>,
            document.body
          )
        : null}

      <CReturnDialog
        member={returnDraftMemberId ? MEMBERS.find((member) => member.id === returnDraftMemberId) ?? null : null}
        open={!!returnDraftMemberId}
        onOpenChange={(open) => {
          if (!open) setReturnDraftMemberId(null)
        }}
        showToast={showToast}
        onDoNotContact={(memberId) => setDoNotContact((current) => ({ ...current, [memberId]: true }))}
      />

      <CAIDialog open={aiOpen} onOpenChange={setAiOpen} onAction={handleAskAction} doNotContact={doNotContact} />
    </div>
  )
}
