import { Board } from "@/components/manager/Board"
import { ManagerApp, PhoneFrame, type Detail, type PageKey } from "@/components/manager/ManagerApp"
import { CApp } from "@/components/manager/c/CApp"
import { CBoard } from "@/components/manager/c/CBoard"
import type { CDetail, CPage, MemberSection } from "@/components/manager/c/CShell"

const PAGES: PageKey[] = ["workbench", "daily", "live", "members", "business"]
const C_PAGES: CPage[] = ["workbench", "daily", "live", "members", "business"]

function readDetail(params: URLSearchParams): Detail | null {
  const detail = params.get("detail")
  if (detail === "meeting" || detail === "inspection") return { type: detail }
  const member = params.get("member")
  if (member) return { type: "member", id: member }
  return null
}

function readCDetail(params: URLSearchParams): CDetail | null {
  const detail = params.get("detail")
  if (detail === "inspection") return { type: "inspection", area: params.get("area") ?? undefined }
  if (detail === "meeting") return { type: "meeting" }
  const member = params.get("member")
  if (member) {
    const section = params.get("section")
    return {
      type: "member",
      id: member,
      section: section === "business" || section === "followup" || section === "report" ? (section as MemberSection) : undefined,
    }
  }
  return null
}

function App() {
  const params = new URLSearchParams(window.location.search)
  const lab = params.get("lab")

  if (lab === "c") {
    if (params.get("view") === "board") {
      return <CBoard set={params.get("set") === "details" ? "details" : "main"} />
    }
    const requested = params.get("page") as CPage | null
    const page = requested && C_PAGES.includes(requested) ? requested : "workbench"
    return (
      <main className="c-canvas flex min-h-dvh items-center justify-center px-0 py-0 sm:px-6 sm:py-10">
        <PhoneFrame>
          <CApp
            initialPage={page}
            initialDetail={readCDetail(params)}
            initialAI={params.get("ai") === "1"}
            initialBusinessTab={params.get("tab") ?? undefined}
            full={params.get("full") === "1"}
          />
        </PhoneFrame>
      </main>
    )
  }

  if (params.get("view") === "board") {
    return <Board set={params.get("set") === "details" ? "details" : "main"} />
  }

  const requested = params.get("page") as PageKey | null
  const page = requested && PAGES.includes(requested) ? requested : "workbench"
  const initialAI = params.get("ai") === "1"

  return (
    <main className="lab-canvas flex min-h-dvh items-center justify-center px-0 py-0 sm:px-6 sm:py-10">
      <PhoneFrame>
        <ManagerApp initialPage={page} initialDetail={readDetail(params)} initialAI={initialAI} />
      </PhoneFrame>
    </main>
  )
}

export default App
