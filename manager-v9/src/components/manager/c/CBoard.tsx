import { ArrowRight, CheckCircle2, Sparkles } from "lucide-react"

import { CApp } from "@/components/manager/c/CApp"
import { PhoneFrame } from "@/components/manager/ManagerApp"
import type { CDetail, CPage } from "@/components/manager/c/CShell"

type Preview = {
  number: string
  title: string
  desc: string
  page: CPage
  detail?: CDetail
  businessTab?: "revenue" | "wellness" | "goods" | "staff"
}

const MAIN_PREVIEWS: Preview[] = [
  { number: "01", title: "工作台", desc: "今日重点 · 一句话", page: "workbench" },
  { number: "02", title: "日常", desc: "进度环 · 每日节奏", page: "daily" },
  { number: "03", title: "现场", desc: "店里的此刻", page: "live" },
  { number: "04", title: "会员", desc: "今天可以问候的人", page: "members" },
  { number: "05", title: "经营", desc: "营收 · 货品 · 员工", page: "business", businessTab: "revenue" },
  { number: "06", title: "经营 · 体质检测", desc: "聚合 · AI 经营建议", page: "business", businessTab: "wellness" },
]

const DETAIL_PREVIEWS: Preview[] = [
  { number: "07", title: "会员详情 · 已授权", desc: "会员卡 · 消费 · 跟进", page: "members", detail: { type: "member", id: "zhang", section: "business" } },
  { number: "08", title: "会员详情 · 未授权", desc: "不展示任何报告内容", page: "members", detail: { type: "member", id: "zhao" } },
  { number: "09", title: "会员详情 · 体质报告", desc: "14 项风险 · 报告原文", page: "members", detail: { type: "member", id: "zhang", section: "report" } },
  { number: "10", title: "晨会详情", desc: "录音 · 摘要 · 决议", page: "daily", detail: { type: "meeting" } },
  { number: "11", title: "区域巡检", desc: "12 个拍摄点 · AI 审核", page: "daily", detail: { type: "inspection" } },
]

const PRINCIPLES = [
  { title: "暖底 + 祖母绿", desc: "奶油底 #FAF6EE 托住深绿主视觉，金色只做提醒与温度。" },
  { title: "一页一个主角", desc: "大标题、留白、一句人话，不再用后台表格腔。" },
  { title: "大圆角软阴影", desc: "26–30px 卡片、无边框、胶囊按钮与悬浮导航。" },
  { title: "有节奏的图形", desc: "进度环、声波、轻量面积图、头像堆叠，都是为阅读服务。" },
]

export function CBoard({ set = "main" }: { set?: "main" | "details" }) {
  const isDetails = set === "details"
  const previews = isDetails ? DETAIL_PREVIEWS : MAIN_PREVIEWS

  return (
    <main className="c-canvas">
      <div className="mx-auto max-w-[1380px] px-8 pb-16 pt-12">
        <header className="flex flex-col gap-8 lg:flex-row lg:items-end lg:justify-between">
          <div>
            <div className="flex items-center gap-2">
              <span className="grid size-8 place-items-center rounded-[11px] bg-[#0F5132] text-[11px] font-semibold text-white">悦</span>
              <p className="text-[10px] font-semibold uppercase tracking-[0.2em] text-[#887a63]">
                HXY-DIY · Store Manager · First Version UI Baseline
              </p>
            </div>
            <h1 className="mt-6 text-[42px] font-semibold leading-[1.12] tracking-[-0.04em] text-[#173b2c]">
              用做 C 端产品的审美，
              <br />
              做店长端。
            </h1>
            <p className="mt-4 max-w-[700px] text-[13.5px] leading-[1.85] text-[#5f6a5d]">
              同一批真实业务：门店现场、服务位、选单、评价、每日巡检、会员与经营。第一版 UI 基线已统一五个一级入口、子 Tab、弹层与状态。
              换一种更像消费级产品的表达——
              <span className="font-semibold text-[#2c4639]">大标题、暖底、深祖母绿、大圆角、软阴影、悬浮胶囊导航、进度环与轻图表</span>。
              演示数据与规划能力均明确标注，不冒充线上现状。
            </p>
            <p className="mt-3 text-[12px] text-[#7d8577]">
              对照上一版（B 端工作台方向）：
              <a className="ml-1 font-medium text-[#0F5132] underline underline-offset-4" href="?view=board">?view=board</a>
              {isDetails ? (
                <span className="ml-3">
                  五个主页面见 <a className="font-medium text-[#0F5132] underline underline-offset-4" href="?lab=c&view=board">?lab=c&amp;view=board</a>
                </span>
              ) : (
                <span className="ml-3">
                  五个详情预览见{" "}
                  <a className="font-medium text-[#0F5132] underline underline-offset-4" href="?lab=c&view=board&set=details">
                    ?lab=c&amp;view=board&amp;set=details
                  </a>
                </span>
              )}
            </p>
          </div>
          <div className="flex flex-wrap gap-2 lg:max-w-[340px] lg:justify-end">
            {["暖奶油底", "深祖母绿", "金色点题", "悬浮胶囊导航", "体质检测聚合", "第一版 UI 基线"].map((chip) => (
              <span key={chip} className="rounded-full border border-[#d8cdb8] bg-white/50 px-3 py-1.5 text-[11px] text-[#5f6a5d]">
                {chip}
              </span>
            ))}
          </div>
        </header>

        <div className="mt-12 flex flex-wrap items-start justify-center gap-x-8 gap-y-12">
          {previews.map((preview) => (
            <section key={preview.number} className="flex w-full max-w-[410px] flex-col items-center">
              <div className="mb-3 flex w-full items-baseline justify-between px-1">
                <div className="flex items-baseline gap-2">
                  <span className="text-[11px] font-semibold tracking-[0.12em] text-[#9a8c74]">{preview.number}</span>
                  <h2 className="text-[17px] font-semibold tracking-[-0.01em] text-[#173b2c]">{preview.title}</h2>
                </div>
                <span className="text-[10px] tracking-[0.06em] text-[#8a8474]">{preview.desc}</span>
              </div>
              <PhoneFrame>
                <CApp initialPage={preview.page} initialDetail={preview.detail ?? null} initialBusinessTab={preview.businessTab} />
              </PhoneFrame>
            </section>
          ))}
        </div>

        <div className="mt-14 grid gap-4 md:grid-cols-4">
          {PRINCIPLES.map((item) => (
            <div key={item.title} className="rounded-[22px] border border-[#ddd2bd] bg-white/45 p-5">
              <p className="text-[12.5px] font-semibold text-[#244636]">{item.title}</p>
              <p className="mt-1.5 text-[11px] leading-relaxed text-[#6c7468]">{item.desc}</p>
            </div>
          ))}
        </div>

        <div className="mt-6 grid gap-4 rounded-[24px] border border-[#ddd2bd] bg-white/45 p-5 text-[11px] leading-relaxed text-[#5f6a5d] md:grid-cols-3">
          <div className="flex gap-2">
            <CheckCircle2 className="mt-0.5 size-4 shrink-0 text-[#197A3B]" />
            <p>
              <b className="font-semibold text-[#244636]">第一版基线：</b>统一 5 个一级入口与 4 类分段控件；会员详情 3 个分段；14 项风险优先；AI 审核/回访开场/服务反馈/学习教练为已有能力，其余为演示。
            </p>
          </div>
          <div className="flex gap-2">
            <Sparkles className="mt-0.5 size-4 shrink-0 text-[#B07A2E]" />
            <p>
              <b className="font-semibold text-[#244636]">AI 边界：</b>线上已有巡检 AI 审核、回访 AI 开场、服务反馈整理、学习 AI 教练；本基线中的体质检测聚合/服务参考为演示。14 项风险来自 V17–V25 预览语义；不诊断、不营销、不自动触达。
            </p>
          </div>
          <div className="flex gap-2">
            <ArrowRight className="mt-0.5 size-4 shrink-0 text-[#197A3B]" />
            <p>
              <b className="font-semibold text-[#244636]">边界：</b>不做开单、排钟、核销、开卡、当班、排班、考勤；成本 / 财务未接入不估利润；货品按“数据完整”假设演示，仅假想场景；采购无需审批，直接下单，总部发货或到店自提。
            </p>
          </div>
        </div>

        <div className="mt-6 flex flex-wrap items-center gap-2 text-[11px] text-[#7d8577]">
          <span>{isDetails ? "第一版店长端 · 5 个详情预览" : "第一版店长端 · 6 个主预览"}</span>
          <ArrowRight className="size-3" />
          <span>{isDetails ? "会员详情（已授权 / 未授权 / 体质报告）/ 晨会详情 / 巡检详情" : "工作台 / 日常 / 现场 / 会员 / 经营 / 体质检测"}</span>
          <span className="ml-auto rounded-full bg-white/55 px-3 py-1">现有 Ant Design 店长端不变；本基线用于第一版开发</span>
        </div>
      </div>
    </main>
  )
}
