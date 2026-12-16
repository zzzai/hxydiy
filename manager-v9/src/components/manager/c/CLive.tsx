import { useState } from "react"
import { Clock3, MapPin, Star } from "lucide-react"

import { CPageHeader, CSection, CTabs, Pill } from "@/components/manager/c/CShell"
import { useCState } from "@/components/manager/c/CSessionState"

type LiveTab = "positions" | "selections" | "reviews"

const TABS: { key: LiveTab; label: string }[] = [
  { key: "positions", label: "服务位" },
  { key: "selections", label: "选单" },
  { key: "reviews", label: "评价" },
]

type Position = {
  name: string
  state: string
  tone: "waiting" | "cleaning" | "idle"
  project: string
  staff?: string
  note?: string
}

const POSITIONS: Position[] = [
  { name: "2 号房", state: "待服务", tone: "waiting", project: "足部精修", staff: "小周", note: "顾客已到店" },
  { name: "3 号沙发", state: "待清洁", tone: "cleaning", project: "上一单已结束", note: "请保持现场" },
  { name: "5 号房", state: "待服务", tone: "waiting", project: "采耳", note: "顾客待到店" },
  { name: "6 号沙发", state: "空闲", tone: "idle", project: "可接待" },
  { name: "7 号房", state: "空闲", tone: "idle", project: "可接待" },
  { name: "4 号沙发", state: "空闲", tone: "idle", project: "可接待" },
]

const TONE: Record<string, { card: string; state: string; dot: string }> = {
  waiting: { card: "bg-[#FBF0DE]", state: "text-[#B07A2E]", dot: "bg-[#C08A3E]" },
  cleaning: { card: "bg-[#EBF2F8]", state: "text-[#2F6B94]", dot: "bg-[#3E7CA6]" },
  idle: { card: "bg-white", state: "text-[#8A978D]", dot: "bg-[#C9D2CA]" },
}

export function CLive({
  onAI,
  showToast,
}: {
  onAI: () => void
  showToast: (message: string) => void
}) {
  const [tab, setTab] = useState<LiveTab>("positions")
  const [reviewHandled, setReviewHandled] = useCState("c-v9-live-review-zhao-1211", false)

  return (
    <>
      <CPageHeader
        eyebrow="紫薇壹号店"
        title="店里此刻"
        meta="8 沙发 · 7 房间 · 数据实时（演示）"
        onAI={onAI}
        onAvatar={() => showToast("我的：个人资料 / 权限（演示）")}
      />
      <div className="flex-1 space-y-5 px-5 pb-5 pt-5">
        <CTabs tabs={TABS} value={tab} onChange={setTab} label="现场视图" />

        {tab === "positions" ? (
          <div className="space-y-4">
            <div className="flex items-center justify-between px-1">
              <div className="flex items-center gap-2">
                <span className="size-2 rounded-full bg-[#C08A3E]" />
                <span className="text-[12.5px] font-medium text-[#3F5245]">待服务 2 · 待清洁 1 · 空闲 3</span>
              </div>
              <span className="text-[11px] text-[#8A978D]">服务位</span>
            </div>

            <div className="grid grid-cols-2 gap-3">
              {POSITIONS.map((position) => {
                const tone = TONE[position.tone]
                return (
                  <button
                    key={position.name}
                    type="button"
                    onClick={() => showToast(`查看 ${position.name} · ${position.state}（演示）`)}
                    className={`min-h-[122px] rounded-[24px] p-4 text-left shadow-[0_8px_22px_rgba(24,45,32,0.05)] transition-transform active:scale-[0.98] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#197A3B] ${tone.card}`}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-[15px] font-semibold tracking-[-0.01em] text-[#1F2B24]">{position.name}</span>
                      <span className={`inline-flex items-center gap-1 text-[10.5px] font-semibold ${tone.state}`}>
                        <span className={`size-1.5 rounded-full ${tone.dot}`} />
                        {position.state}
                      </span>
                    </div>
                    <p className="mt-3 text-[12.5px] font-medium leading-snug text-[#3F5245]">{position.project}</p>
                    {position.staff ? <p className="mt-1 text-[11px] text-[#6B7A70]">技师 {position.staff}</p> : null}
                    {position.note ? <p className="mt-2 text-[10.5px] text-[#7A887D]">{position.note}</p> : null}
                  </button>
                )
              })}
            </div>

            <div className="flex items-center gap-1.5 px-1 text-[11px] text-[#8A978D]">
              <MapPin className="size-3.5 text-[#197A3B]" />
              示例 6 个重点服务位；门店完整配置 8 沙发 · 7 房间，位置以门店配置为准
            </div>
          </div>
        ) : null}

        {tab === "selections" ? (
          <div className="space-y-3.5">
            <CSection title="顾客选单" hint="2 单待服务">
              <div className="space-y-3">
                {[
                  { room: "2 号房", project: "足部精修", guest: "王女士 · 年卡", status: "已到店", tone: "gold" as const, initial: "王" },
                  { room: "5 号房", project: "采耳", guest: "李先生 · 散客", status: "待到店", tone: "neutral" as const, initial: "李" },
                ].map((item) => (
                  <button
                    key={item.room + item.project}
                    type="button"
                    onClick={() => showToast(`查看选单：${item.room} · ${item.project}（演示）`)}
                    className="flex w-full items-center gap-3.5 rounded-[24px] bg-white p-4 text-left shadow-[0_10px_26px_rgba(24,45,32,0.055)] transition-transform active:scale-[0.985]"
                  >
                    <span className="grid size-11 shrink-0 place-items-center rounded-full bg-gradient-to-br from-[#E6F1E9] to-[#D6E8DD] text-[15px] font-semibold text-[#0F5132]">
                      {item.initial}
                    </span>
                    <span className="min-w-0 flex-1">
                      <span className="block text-[14.5px] font-semibold">{item.room} · {item.project}</span>
                      <span className="mt-0.5 block text-[11.5px] text-[#6B7A70]">{item.guest}</span>
                    </span>
                    <Pill tone={item.tone}>{item.status}</Pill>
                  </button>
                ))}
              </div>
            </CSection>
            <p className="px-1 text-[11px] leading-relaxed text-[#8A978D]">顾客选单与履约服务分开：尚未履约的选择，不当作已完成服务。</p>
          </div>
        ) : null}

        {tab === "reviews" ? (
          <div className="space-y-3.5">
            <div className="rounded-[26px] bg-white p-5 shadow-[0_10px_26px_rgba(24,45,32,0.055)]">
              <div className="flex items-center justify-between gap-3">
                <span className="text-[11px] font-medium tracking-[0.08em] text-[#8A978D]">顾客评价 · {reviewHandled ? "已记录跟进" : "1 条待跟进"}</span>
                <Pill tone={reviewHandled ? "green" : "gold"}>{reviewHandled ? "继续观察" : "待跟进"}</Pill>
              </div>
              <div className="mt-3 flex items-center gap-0.5" aria-label="4 星评价">
                {[0, 1, 2, 3].map((index) => (
                  <Star key={index} className="size-4 fill-[#D8A24C] text-[#D8A24C]" />
                ))}
                <Star className="size-4 text-[#E3D9C6]" />
              </div>
              <p className="mt-3 text-[16px] font-semibold leading-relaxed tracking-[-0.01em]">“安排的说明还需要再清楚一点。”</p>
              <div className="mt-4 flex items-center gap-2">
                <span className="grid size-8 place-items-center rounded-full bg-[#F6E8D2] text-[12px] font-semibold text-[#7A5A26]">赵</span>
                <div>
                  <p className="text-[12px] font-medium">赵敏</p>
                  <p className="text-[10.5px] text-[#8A978D]">2 号房 · 12-11（足部精修）</p>
                </div>
              </div>
              <div className="mt-4 flex items-start gap-2 rounded-2xl bg-[#FFF8EC] px-3.5 py-3 text-[11px] leading-relaxed text-[#7A5A2B]">
                <Clock3 className="mt-0.5 size-3.5 shrink-0 text-[#B07A2E]" />
                已读不等于解决：记录跟进后仍会显示“继续观察”，直到现场结果确认。
              </div>
              <button
                type="button"
                onClick={() => {
                  setReviewHandled(true)
                  showToast("已记录跟进（演示）· 继续观察到现场确认")
                }}
                disabled={reviewHandled}
                className={`mt-4 inline-flex h-11 items-center gap-1.5 rounded-full px-5 text-[12.5px] font-semibold transition-transform active:scale-[0.97] ${
                  reviewHandled ? "bg-[#E6F1E9] text-[#0F5132]" : "bg-[#0F5132] text-white"
                }`}
              >
                {reviewHandled ? "已记录 · 继续观察" : "记录跟进"}
              </button>
            </div>
          </div>
        ) : null}
      </div>
    </>
  )
}
