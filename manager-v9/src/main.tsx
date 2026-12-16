import { StrictMode } from "react"
import { createRoot } from "react-dom/client"
import "./index.css"
import { LiveApp } from "./live/LiveApp"

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <div className="min-h-[100dvh] bg-[#e7eee9]">
      <div className="mx-auto h-[100dvh] w-full max-w-[480px] overflow-hidden bg-[#FAF6EE] shadow-[0_0_60px_rgba(15,40,28,0.12)]">
        <LiveApp />
      </div>
    </div>
  </StrictMode>,
)
