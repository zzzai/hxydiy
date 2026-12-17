import { ArrowRight, Camera, CheckCircle2, CircleAlert, Clock3, ImageIcon, ShieldCheck, Sparkles } from "lucide-react"

import { CDetailHeader, CSection, Pill, SoftNote } from "@/components/manager/c/CShell"
import type { ApiDaily, ApiToday } from "../api"
import { LegacyLink, muted, openLegacyWorkspace, panel, smallMuted, timeOf } from "../ui"

export function LiveInspection({
  today,
  daily,
  areaKey,
  onBack,
}: {
  today?: ApiToday
  daily?: ApiDaily
  areaKey: string
  onBack: () => void
}) {
  const dailyArea = daily?.areas.find((item) => item.key === areaKey)
  const todayArea = today?.areas.find((item) => item.key === areaKey)
  const area = dailyArea ?? todayArea
  const checklist = today?.checklist.find((item) => item.key === areaKey)
  const issues = (daily?.open_issues ?? today?.issues ?? []).filter((issue) => issue.area === areaKey)
  const closed = (daily?.closed_issues ?? []).filter((issue) => issue.area === areaKey)
  const title = area?.label ?? areaKey
  const done = !!dailyArea?.done || !!checklist?.photographed
  const label = areaKey.startsWith("spa_") ? "SPA 房" : "公共区域"

  return (
    <>
      <CDetailHeader
        eyebrow={`巡检 · ${label}`}
        title={title}
        meta={`${today?.store_name ? today.store_name.replace(/^荷小悦[·\-—]草本泡脚（/, "").replace(/）$/, "") : "本店"} · 数据截至 ${timeOf(today?.as_of, false)}`}
        onBack={onBack}
      />
      <div className="flex-1 space-y-6 px-5 pb-5 pt-4">
        <section className={`${panel} flex items-start gap-4`}>
          <span className={`grid size-12 shrink-0 place-items-center rounded-full ${issues.length ? "bg-[#FBF0DE] text-[#8A5A1E]" : done ? "bg-[#E6F1E9] text-[#197A3B]" : "bg-[#F1F4F1] text-[#536158]"}`}>
            {issues.length ? <CircleAlert className="size-[22px]" /> : done ? <CheckCircle2 className="size-[22px]" /> : <Camera className="size-[22px]" />}
          </span>
          <div className="min-w-0 flex-1">
            <div className="flex flex-wrap items-center gap-2">
              <p className="text-[16px] font-semibold">{issues.length ? `待处理 ${issues.length} 项` : done ? "已拍照，待/已审核" : "待拍照"}</p>
              {issues.length ? <Pill tone="gold">{issues[0].status === "retake" ? "需补拍" : "需整改"}</Pill> : null}
            </div>
            <p className={`mt-1.5 text-[12px] leading-relaxed ${muted}`}>
              {issues.length
                ? "以下为照片复核发现与整改建议，需店长确认；处理完成后回到旧版巡检拍照复核。"
                : done
                  ? "该区域今日已拍照；如审核后有整改或补拍问题，会出现在待处理列表。"
                  : "该区域今天尚未拍照。请使用旧版巡检拍照并提交复核。"}
            </p>
            {dailyArea && Array.isArray(dailyArea.photos) ? (
              <p className={`mt-2 text-[11px] ${smallMuted}`}>今日照片 {dailyArea.photos.length} / {daily?.max_photos_per_area ?? 3} 张</p>
            ) : null}
          </div>
        </section>

        {issues.length ? (
          <CSection title="发现与建议" hint={`${issues.length} 项`}>
            <div className="space-y-3">
              {issues.map((issue) => (
                <article key={issue.id} className="overflow-hidden rounded-[26px] bg-white shadow-[0_10px_26px_rgba(24,45,32,0.055)]">
                  {issue.image_url || issue.original_media?.url ? (
                    <div className="relative h-40 w-full overflow-hidden bg-[#EEF2EE]">
                      {/* signed image from the live inspection record; kept on the same origin rendering context */}
                      <img src={issue.image_url || issue.original_media?.url} alt={`${title}巡检照片`} className="size-full object-cover" loading="lazy" />
                      <span className="absolute left-3 top-3 inline-flex items-center gap-1 rounded-full bg-black/45 px-2.5 py-1 text-[10.5px] text-white backdrop-blur">
                        <ImageIcon className="size-3" /> 巡检原图
                      </span>
                    </div>
                  ) : null}
                  <div className="space-y-3 p-4">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <p className="text-[14px] font-semibold">{issue.label} · {issue.status === "retake" ? "需要补拍" : issue.status === "fix" ? "需要整改" : "待复核"}</p>
                      {issue.business_date ? <span className="text-[10.5px] text-[#6B7A70]">原巡检 {issue.business_date}</span> : null}
                    </div>
                    {(issue.location || issue.original?.location) ? (
                      <div>
                        <p className="text-[10.5px] font-semibold tracking-[0.08em] text-[#6B7A70]">位置</p>
                        <p className="mt-1 text-[12.5px] leading-relaxed text-[#26352C]">{issue.location || issue.original?.location}</p>
                      </div>
                    ) : null}
                    {(issue.evidence || issue.original?.evidence) ? (
                      <div>
                        <p className="text-[10.5px] font-semibold tracking-[0.08em] text-[#6B7A70]">复核发现</p>
                        <p className="mt-1 text-[12.5px] leading-relaxed text-[#26352C]">{issue.evidence || issue.original?.evidence}</p>
                      </div>
                    ) : null}
                    {(issue.action || issue.original?.action) ? (
                      <div className="rounded-2xl bg-[#F7F4EC] px-3.5 py-3">
                        <p className="text-[10.5px] font-semibold tracking-[0.08em] text-[#8A5A1E]">建议动作</p>
                        <p className="mt-1 text-[12.5px] leading-relaxed text-[#4A3414]">{issue.action || issue.original?.action}</p>
                      </div>
                    ) : null}
                  </div>
                </article>
              ))}
            </div>
          </CSection>
        ) : (
          <div className={`${panel} flex items-center gap-3`}>
            <span className="grid size-10 shrink-0 place-items-center rounded-full bg-[#E6F1E9] text-[#197A3B]">
              <CheckCircle2 className="size-[18px]" />
            </span>
            <div>
              <p className="text-[13.5px] font-semibold">该区域当前没有待处理问题</p>
              <p className={`mt-0.5 ${smallMuted}`}>如需补拍或查看历史，请进入旧版巡检。</p>
            </div>
          </div>
        )}

        {closed.length ? (
          <CSection title="今日已关闭" hint={`${closed.length} 项`}>
            <div className={`${panel} space-y-2`}>
              {closed.map((issue) => (
                <div key={issue.id} className="flex items-center gap-2 text-[12px] text-[#3F5B4B]">
                  <CheckCircle2 className="size-4 shrink-0 text-[#197A3B]" />
                  <span>{issue.label} · {issue.action || issue.evidence || "已完成复核"}</span>
                </div>
              ))}
            </div>
          </CSection>
        ) : null}

        <SoftNote tone="gold">
          <span className="inline-flex items-center gap-1 font-semibold">
            <ShieldCheck className="size-3.5" /> 审核边界
          </span>
          <br />
          照片复核只依据照片中可见问题给出建议，不是医学/卫生检测结论；店长可复核/人工改判，整改与补拍以旧版完整流程为准。
        </SoftNote>

        <div className="flex flex-wrap items-center justify-between gap-2">
          <button
            type="button"
            onClick={openLegacyWorkspace}
            className="inline-flex h-11 items-center gap-1.5 rounded-full bg-[#0F5132] px-5 text-[12.5px] font-semibold text-white shadow-[0_10px_22px_rgba(15,81,50,0.2)]"
          >
            去旧版拍照 / 复核 <ArrowRight className="size-4" />
          </button>
          <LegacyLink compact label="旧版完整功能" />
        </div>

        <div className="flex items-center gap-1.5 px-1 text-[11px] text-[#6B7A70]">
          <Clock3 className="size-3.5" /> 数据截至 {timeOf(today?.as_of, false)} · 本店实时接口
        </div>
      </div>
    </>
  )
}
