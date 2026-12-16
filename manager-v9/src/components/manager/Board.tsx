import { ArrowRight, CheckCircle2, ShieldCheck, Sparkles } from "lucide-react"

import { ManagerApp, PhoneFrame, type Detail, type PageKey } from "@/components/manager/ManagerApp"

type Preview = {
  number: string
  title: string
  desc: string
  page: PageKey
  detail?: Detail
}

const MAIN_PREVIEWS: Preview[] = [
  { number: "01", title: "工作台", desc: "AI 值班台", page: "workbench" },
  { number: "02", title: "日常", desc: "巡检 + 会议", page: "daily" },
  { number: "03", title: "现场", desc: "现有能力保留", page: "live" },
  { number: "04", title: "会员", desc: "顾客 · 人", page: "members" },
  { number: "05", title: "经营", desc: "营收 / 货品 / 员工", page: "business" },
]

const DETAIL_PREVIEWS: Preview[] = [
  { number: "06", title: "会员详情", desc: "服务时间线 · 授权", page: "members", detail: { type: "member", id: "zhang" } },
  { number: "07", title: "会议详情", desc: "录音 · 摘要 · 决议", page: "daily", detail: { type: "meeting" } },
  { number: "08", title: "巡检详情", desc: "现拍 · 检查项 · 整改", page: "daily", detail: { type: "inspection" } },
]

function PreviewGrid({ previews }: { previews: Preview[] }) {
  return (
    <div className="grid items-start justify-items-center gap-x-8 gap-y-12 xl:grid-cols-3">
      {previews.map((preview) => (
        <section key={preview.number} className="flex w-full max-w-[410px] flex-col items-center">
          <div className="mb-3 flex w-full items-baseline justify-between px-1">
            <div className="flex items-baseline gap-2">
              <span className="text-[11px] font-semibold tracking-[0.12em] text-[#6a8375]">{preview.number}</span>
              <h2 className="text-[17px] font-semibold tracking-[-0.01em] text-[#173e30]">{preview.title}</h2>
            </div>
            <span className="text-[10px] tracking-[0.06em] text-[#6c8177]">{preview.desc}</span>
          </div>
          <PhoneFrame>
            <ManagerApp initialPage={preview.page} initialDetail={preview.detail ?? null} />
          </PhoneFrame>
        </section>
      ))}
    </div>
  )
}

export function Board({ set = "main" }: { set?: "main" | "details" }) {
  const isDetails = set === "details"
  const previews = isDetails ? DETAIL_PREVIEWS : MAIN_PREVIEWS

  return (
    <main className="lab-canvas">
      <div className="mx-auto max-w-[1380px] px-8 pb-16 pt-12">
        <header className="flex flex-col gap-8 lg:flex-row lg:items-end lg:justify-between">
          <div>
            <div className="flex items-center gap-2">
              <span className="grid size-8 place-items-center rounded-[10px] bg-primary text-[15px] font-semibold text-white">悦</span>
              <p className="text-[10px] font-semibold uppercase tracking-[0.2em] text-[#5b7568]">
                {isDetails ? "HXY-DIY · Store Manager Lab · Detail Views" : "HXY-DIY · Store Manager Lab"}
              </p>
            </div>
            <h1 className="mt-6 text-[40px] font-semibold leading-[1.15] tracking-[-0.035em] text-[#123d33]">
              {isDetails ? "会员 · 会议 · 巡检 详情" : "荷小悦 · 店长端"}
            </h1>
            <p className="mt-4 max-w-[700px] text-[13px] leading-[1.85] text-[#5a7164]">
              {isDetails ? (
                <>
                  从列表点进去后的三张详情页：会员可回到<strong className="font-semibold text-[#1f4737]"> 服务时间线、已确认偏好、授权说明</strong>；
                  会议可看录音、AI 摘要与决议转任务；巡检可看现拍、检查项与整改闭环。全部为演示数据与目标态。
                </>
              ) : (
                <>
                  目标态设计实验室 02。五个一级入口全部可点：
                  <strong className="font-semibold text-[#1f4737]"> 工作台 / 日常 / 现场 / 会员 / 经营</strong>
                  ，现场内可切换服务位、服务单、选单、评价；经营内分营收、货品、员工。保留门店现场、订单只读、评价与每日必做。
                </>
              )}
            </p>
            {!isDetails ? (
              <p className="mt-2 text-[12px] text-[#6a8173]">
                详情页见：<a className="font-medium text-primary underline underline-offset-4" href="?view=board&set=details">?view=board&amp;set=details</a>
              </p>
            ) : (
              <p className="mt-2 text-[12px] text-[#6a8173]">
                五个主页面见：<a className="font-medium text-primary underline underline-offset-4" href="?view=board">?view=board</a>
              </p>
            )}
          </div>
          <div className="flex flex-wrap gap-2 lg:justify-end">
            <span className="inline-flex items-center gap-1.5 rounded-full border border-[#c9d9cf] bg-white/45 px-3 py-1.5 text-[11px] text-[#405c4d]">
              <span className="size-1.5 rounded-full bg-[#197A3B]" /> 现有业务
            </span>
            <span className="inline-flex items-center gap-1.5 rounded-full border border-[#c9d9cf] bg-white/45 px-3 py-1.5 text-[11px] text-[#405c4d]">
              <span className="size-1.5 rounded-full bg-[#8A5200]" /> AI 目标能力
            </span>
            <span className="inline-flex items-center gap-1.5 rounded-full border border-[#c9d9cf] bg-white/45 px-3 py-1.5 text-[11px] text-[#405c4d]">
              目标态预览 · 演示数据
            </span>
          </div>
        </header>

        <div className="mt-12">
          <PreviewGrid previews={previews} />
        </div>

        <div className="mt-14 grid gap-4 rounded-2xl border border-[#cfded4] bg-white/45 p-5 text-[11px] leading-relaxed text-[#50685b] md:grid-cols-3">
          <div className="flex gap-2">
            <ShieldCheck className="mt-0.5 size-4 shrink-0 text-primary" />
            <p>
              <b className="font-semibold text-[#244f40]">保留现有：</b>门店现场、服务位、服务单、顾客选单、评价、每日必做、订单只读。
            </p>
          </div>
          <div className="flex gap-2">
            <Sparkles className="mt-0.5 size-4 shrink-0 text-[#8A5200]" />
            <p>
              <b className="font-semibold text-[#244f40]">AI 是目标态：</b>AI 简报/问 AI/会议录音/巡检照片判断均为规划能力；当前生产无已上线 AI 决策闭环，V9 的 AI 为固定样例。
            </p>
          </div>
          <div className="flex gap-2">
            <CheckCircle2 className="mt-0.5 size-4 shrink-0 text-primary" />
            <p>
              <b className="font-semibold text-[#244f40]">不做：</b>开单、排钟、核销、开卡、当班、排班、考勤；货品不显示假库存/假盘点；成本/财务未接入不估算利润。
            </p>
          </div>
        </div>

        <div className="mt-6 flex flex-wrap items-center gap-2 text-[11px] text-[#62796c]">
          <span>{isDetails ? "本轮：3 个详情页" : "本轮：5 个一级入口"}</span>
          <ArrowRight className="size-3" />
          <span>{isDetails ? "会员详情 / 会议详情 / 巡检详情" : "会员 / 经营（营收 · 货品 · 员工）"}</span>
          <span className="ml-auto rounded-full bg-white/50 px-2.5 py-1">Ant Design 店长端已存在，本实验室用于视觉方向验证</span>
        </div>
      </div>
    </main>
  )
}
