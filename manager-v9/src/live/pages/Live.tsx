import { ArrowRight, ChevronRight, Clock3, MessageCircle, Star } from "lucide-react"
import { useEffect, useState } from "react"

import { CPageHeader, CSection, Pill } from "@/components/manager/c/CShell"
import { managerApi, type ApiFeedback, type ApiFeedbackItem, type ApiPosition, type ApiPositionMap, type ApiToday, type ApiWorkbench } from "../api"
import { cnDate, EmptyState, LegacyLink, muted, openLegacyWorkspace, panel, shortStoreName, smallMuted, timeOf } from "../ui"

const stateText: Record<string, string> = {
  available: "空闲",
  held: "已保留",
  waiting_service: "待服务",
  in_service: "服务中",
  post_service_present: "服务后停留",
  cleaning: "清洁中",
  released: "已释放",
  unavailable: "不可用",
}

function stateTone(state: string): "green" | "gold" | "neutral" | "coral" {
  if (state === "available") return "green"
  if (state === "waiting_service" || state === "in_service" || state === "post_service_present") return "gold"
  if (state === "unavailable") return "coral"
  return "neutral"
}

function positionLine(position: ApiPosition): string | null {
  const items = position.selection?.items ?? []
  if (!items.length) return null
  return items.map((item) => `${item.name ?? "服务"}${item.quantity && item.quantity > 1 ? ` ×${item.quantity}` : ""}`).join("、")
}

export function LiveFloor({
  today,
  workbench,
  positions,
  feedback,
  staffName,
  onAvatar,
  onAI,
  onFeedbackUpdated,
}: {
  today?: ApiToday
  workbench?: ApiWorkbench
  positions?: ApiPositionMap
  feedback?: ApiFeedback
  staffName: string
  onAvatar: () => void
  onAI?: () => void
  onFeedbackUpdated?: (updated: ApiFeedbackItem) => void
}) {
  const [reviewItems, setReviewItems] = useState<ApiFeedbackItem[]>([])
  const [editingId, setEditingId] = useState<number | null>(null)
  const [followStatus, setFollowStatus] = useState("in_progress")
  const [followNote, setFollowNote] = useState("")
  const [saving, setSaving] = useState(false)
  const [saveError, setSaveError] = useState("")
  const [savedMessage, setSavedMessage] = useState("")
  useEffect(() => {
    setReviewItems(feedback?.items ?? [])
  }, [feedback])

  function startEdit(review: ApiFeedbackItem) {
    setEditingId(review.id)
    setFollowStatus(review.follow_up_status || "open")
    setFollowNote(review.follow_up_note || "")
    setSaveError("")
    setSavedMessage("")
  }

  async function saveFollowUp(review: ApiFeedbackItem) {
    if (saving) return
    setSaving(true)
    setSaveError("")
    try {
      const updated = await managerApi.updateFeedback(review.feedback_type, review.id, {
        follow_up_status: followStatus,
        follow_up_note: followNote,
      })
      setReviewItems((items) => items.map((item) => (item.id === review.id ? { ...item, ...updated } : item)))
      onFeedbackUpdated?.(updated)
      setEditingId(null)
      setSavedMessage("跟进记录已保存；不会自动给顾客发消息")
      window.setTimeout(() => setSavedMessage(""), 2400)
    } catch (error) {
      setSaveError(error instanceof Error ? error.message : "跟进记录保存失败")
    } finally {
      setSaving(false)
    }
  }

  const list = positions?.positions ?? []
  const summary = workbench?.summary
  const counts = {
    available: list.filter((position) => position.state === "available").length,
    inService: list.filter((position) => position.state === "in_service").length,
    waiting: list.filter((position) => position.state === "waiting_service").length,
    held: list.filter((position) => position.state === "held").length,
    other: list.filter((position) => !["available", "in_service", "waiting_service"].includes(position.state)).length,
  }
  const reviews = reviewItems
  const storeName = shortStoreName(today?.store_name)
  const staffChar = staffName.slice(0, 1) || "店"

  return (
    <>
      <CPageHeader
        eyebrow={cnDate(today?.business_date)}
        title="现场"
        meta={`${storeName} · 服务位与评价 · 数据截至 ${timeOf(positions?.updated_at ?? today?.as_of, false)}`}
        onAvatar={onAvatar}
        onAI={onAI}
        avatarText={staffChar}
      />
      <div className="flex-1 space-y-7 px-5 pb-5 pt-5">
        <section className="relative overflow-hidden rounded-[30px] bg-[#0F5132] p-6 text-white shadow-[0_20px_44px_rgba(15,82,50,0.30)]">
          <div className="pointer-events-none absolute inset-0 bg-[radial-gradient(120%_90%_at_100%_0%,rgba(224,186,116,0.38)_0%,transparent_56%)]" />
          <div className="relative">
            <div className="flex items-center justify-between gap-2">
              <span className="inline-flex items-center gap-1.5 rounded-full bg-white/15 px-3 py-1.5 text-[11px] font-medium text-white/95">
                <span className="size-1.5 rounded-full bg-[#F4D8A5]" /> 现场 · 以本店实时接口为准
              </span>
              <span className="text-[11px] text-white/70">{timeOf(positions?.updated_at ?? today?.as_of, false)} 更新</span>
            </div>
            <h2 className="mt-5 text-[30px] font-semibold leading-[1.22] tracking-[-0.035em]">
              现在 <span className="text-[#F4D8A5]">{counts.inService}</span> 位在服务
            </h2>
            <p className="mt-2 text-[12.5px] leading-[1.8] text-white/75">
              {list.length} 个服务位：空闲 {counts.available} · 待服务 {counts.waiting} · 已保留 {counts.held}{counts.other > counts.held ? ` · 其他 ${counts.other - counts.held}` : ""}。服务位、选单与评价均从当前门店接口读取。
            </p>
            <div className="mt-5 flex flex-wrap items-center gap-3">
              <button type="button" onClick={openLegacyWorkspace} className="inline-flex h-11 items-center gap-1.5 rounded-full bg-white px-5 text-[13px] font-semibold text-[#0F5132] shadow-[0_10px_22px_rgba(0,0,0,0.18)]">
                去旧版现场操作 <ArrowRight className="size-4" />
              </button>
              <span className="text-[11px] text-white/70">排位/加选/结账仍走旧版流程</span>
            </div>
          </div>
        </section>

        <CSection title="服务位" hint={`${list.length} 个`}>
          {list.length ? (
            <div className={`${panel} space-y-3`}>
              <div className="grid grid-cols-3 gap-2">
                {[
                  [summary?.waiting_service ?? counts.waiting, "待服务"],
                  [summary?.in_service ?? counts.inService, "服务中"],
                  [summary?.completed_today ?? 0, "今日完成"],
                ].map(([value, label]) => (
                  <div key={String(label)} className="rounded-2xl bg-[#F7F5EF] px-3 py-3 text-center">
                    <p className="text-[23px] font-semibold leading-none tabular-nums">{String(value)}</p>
                    <p className="mt-1.5 text-[11px] text-[#5F6F64]">{String(label)}</p>
                  </div>
                ))}
              </div>
              <div className="grid grid-cols-2 gap-2">
                {list.map((position) => (
                  <div key={position.id} className="flex min-h-[58px] flex-col justify-between gap-1 rounded-2xl border border-[#EEF1EC] bg-[#FCFBF8] px-3.5 py-3">
                    <div className="flex items-center justify-between gap-2">
                      <span className="truncate text-[12.5px] font-semibold">{position.name}</span>
                      <Pill tone={stateTone(position.state)}>{stateText[position.state] ?? position.state}</Pill>
                    </div>
                    {positionLine(position) ? (
                      <span className="truncate text-[10.5px] text-[#6B7A70]">{positionLine(position)}</span>
                    ) : position.operational_status && position.operational_status !== "active" ? (
                      <span className="truncate text-[10.5px] text-[#A9482F]">{position.maintenance_note || "不可用"}</span>
                    ) : (
                      <span className="text-[10.5px] text-[#6B7A70]">{position.type === "sofa" ? "沙发位" : position.type === "room" ? "房间" : "床位"}</span>
                    )}
                  </div>
                ))}
              </div>
              <p className={`text-[11px] leading-relaxed ${smallMuted}`}>“待服务/服务中/今日完成”来自工作台概览；“空闲”按服务位状态统计；两套口径以各自接口为准。</p>
            </div>
          ) : (
            <EmptyState title="暂无服务位数据" description="服务位接口未返回本店布局；不会用演示房间填充。" />
          )}
        </CSection>

        <CSection title="顾客评价" hint={`${feedback?.total ?? reviews.length} 条`}>
          {reviews.length ? (
            <div className="space-y-3">
              {reviews.slice(0, 3).map((review) => (
                <article key={review.id} className={`${panel} space-y-2.5`}>
                  <div className="flex items-start justify-between gap-3">
                    <div className="flex items-center gap-2">
                      <span className="grid size-9 place-items-center rounded-full bg-[#FBF0DE] text-[#8A5A1E]">
                        <MessageCircle className="size-[17px]" />
                      </span>
                      <div>
                        <div className="flex items-center gap-1">
                          {Array.from({ length: Math.max(0, Math.min(5, review.rating ?? 0)) }).map((_, index) => (
                            <Star key={index} className="size-3 fill-[#D4A24E] text-[#D4A24E]" />
                          ))}
                          {review.rating ? <span className="ml-1 text-[11px] text-[#6B7A70]">{review.rating} 星</span> : null}
                        </div>
                        <p className={`mt-0.5 text-[10.5px] ${smallMuted}`}>{review.feedback_type === "visit_feedback" ? "到店反馈" : "服务评价"} · {timeOf(review.created_at)}</p>
                      </div>
                    </div>
                    {review.follow_up_status ? (
                      <Pill tone={review.follow_up_status === "open" ? "gold" : review.follow_up_status === "in_progress" ? "blue" : "neutral"}>
                        {{ open: "待跟进", in_progress: "处理中", resolved: "已解决", dismissed: "已忽略" }[review.follow_up_status] ?? review.follow_up_status}
                      </Pill>
                    ) : null}
                  </div>
                  {review.note ? <p className="text-[13px] leading-relaxed text-[#26352C]">{review.note}</p> : null}
                  {review.tags?.length ? (
                    <div className="flex flex-wrap gap-1.5">
                      {review.tags.map((tag) => (
                        <span key={tag} className="rounded-full bg-[#F4F6F2] px-2.5 py-1 text-[10.5px] text-[#536158]">{tag}</span>
                      ))}
                    </div>
                  ) : null}
                  {review.follow_up_note ? (
                    <p className={`rounded-2xl bg-[#F7F5EF] px-3 py-2.5 text-[11px] leading-relaxed ${muted}`}>
                      跟进记录：{review.follow_up_note}
                      {review.followed_up_at ? ` · ${timeOf(review.followed_up_at)}` : ""}
                    </p>
                  ) : null}
                  {editingId === review.id ? (
                    <div className="space-y-2.5 rounded-2xl border border-[#DCE8DF] bg-[#FCFDFB] p-3.5">
                      <p className="text-[11px] font-semibold text-[#26352C]">跟进状态</p>
                      <div className="flex flex-wrap gap-1.5">
                        {[
                          ["open", "待跟进"],
                          ["in_progress", "处理中"],
                          ["resolved", "已解决"],
                          ["dismissed", "已忽略"],
                        ].map(([value, label]) => (
                          <button key={value} type="button" onClick={() => setFollowStatus(value)} className={`h-8 rounded-full px-3 text-[11px] font-medium ${followStatus === value ? "bg-[#0F5132] text-white" : "bg-white text-[#445449] ring-1 ring-[#E5E9E3]"}`}>
                            {label}
                          </button>
                        ))}
                      </div>
                      <p className="text-[11px] font-semibold text-[#26352C]">跟进备注</p>
                      <textarea
                        value={followNote}
                        onChange={(event) => setFollowNote(event.target.value)}
                        maxLength={500}
                        rows={3}
                        placeholder="记录实际发生的跟进：联系时间、顾客反馈、下一步…不写诊断，不承诺疗效。"
                        className="w-full resize-none rounded-2xl border border-[#E5E9E3] bg-white px-3 py-2.5 text-[12px] leading-relaxed text-[#26352C] outline-none placeholder:text-[#6B7A70] focus-visible:ring-2 focus-visible:ring-[#197A3B]"
                      />
                      {saveError ? <p className="text-[11px] text-[#A9482F]">{saveError}</p> : null}
                      <div className="flex items-center justify-between gap-2">
                        <p className="text-[10px] leading-relaxed text-[#6B7A70]">只记录实际跟进；不会自动联系顾客。</p>
                        <div className="flex shrink-0 gap-2">
                          <button type="button" onClick={() => setEditingId(null)} className="h-9 rounded-full px-3 text-[11px] font-medium text-[#536158]">取消</button>
                          <button type="button" disabled={saving} onClick={() => void saveFollowUp(review)} className="inline-flex h-9 items-center gap-1 rounded-full bg-[#0F5132] px-4 text-[11px] font-semibold text-white disabled:opacity-55">
                            {saving ? "保存中…" : "保存跟进"}
                          </button>
                        </div>
                      </div>
                    </div>
                  ) : (
                    <div className="flex items-center justify-between gap-2">
                      <button type="button" onClick={() => startEdit(review)} className="inline-flex h-9 items-center rounded-full bg-[#0F5132] px-4 text-[11.5px] font-semibold text-white">
                        {review.follow_up_status === "open" ? "记录跟进" : "修改跟进"}
                      </button>
                      <LegacyLink compact label="去旧版查看评价" />
                    </div>
                  )}
                </article>
              ))}
              {savedMessage ? <p role="status" className="rounded-2xl bg-[#E6F1E9] px-3.5 py-2.5 text-[11.5px] font-medium text-[#14553A]">{savedMessage}</p> : null}
            </div>
          ) : (
            <EmptyState title="暂无顾客评价" description="当前接口未返回评价；不会用演示评价填充。" />
          )}
        </CSection>

        <div className="flex flex-wrap items-center justify-between gap-2 px-1 text-[11px] text-[#6B7A70]">
          <span className="inline-flex items-center gap-1.5">
            <Clock3 className="size-3.5" /> 现场数据截至 {timeOf(positions?.updated_at ?? today?.as_of, false)}
          </span>
          <LegacyLink compact />
        </div>
      </div>
    </>
  )
}
