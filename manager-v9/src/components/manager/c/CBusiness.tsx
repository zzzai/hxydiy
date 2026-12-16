import { useEffect, useState } from "react"
import {
  ArrowRight,
  BadgeCheck,
  ChevronRight,
  Clock3,
  ShieldCheck,
  Sparkles,
  UsersRound,
} from "lucide-react"

import { CPageHeader, CSection, CTabs, Pill, SoftNote } from "@/components/manager/c/CShell"
import { GoodsTab } from "@/components/manager/c/CGoods"
import { WellnessTab } from "@/components/manager/c/CWellness"

export type BusinessTab = "revenue" | "wellness" | "goods" | "staff"

const TABS: { key: BusinessTab; label: string }[] = [
  { key: "revenue", label: "营收" },
  { key: "wellness", label: "体质检测" },
  { key: "goods", label: "货品" },
  { key: "staff", label: "员工" },
]

const REVENUE_MIX = [
  { name: "招牌草本泡", value: 32, color: "#197A3B" },
  { name: "足部精修", value: 26, color: "#4B9C74" },
  { name: "局部推拿", value: 18, color: "#8BBFA2" },
  { name: "SPA / 头疗", value: 14, color: "#C9A25C" },
  { name: "采耳 / 其他", value: 10, color: "#E0D2B5" },
]

const STAFF = [
  { name: "小林", initial: "林", role: "技师", tags: ["招牌草本泡", "局部推拿"], note: "本周带教 1 次", tone: "mint" },
  { name: "小周", initial: "周", role: "技师", tags: ["足部精修", "局部推拿"], note: "本周带教 1 次", tone: "gold" },
  { name: "小唐", initial: "唐", role: "技师 · 新人", tags: ["肩颈复训中"], note: "带教：林老师", tone: "blue" },
  { name: "林老师", initial: "林", role: "带教", tags: ["技术带教"], note: "今日 1 项带教", tone: "mint" },
  { name: "小陈", initial: "陈", role: "前台", tags: ["顾客接待"], note: "会议决议 1 项待转任务", tone: "gold" },
]

const AVATAR_TONE: Record<string, string> = {
  mint: "bg-gradient-to-br from-[#DCEFE2] to-[#BFE0CC] text-[#0F5132]",
  gold: "bg-gradient-to-br from-[#F4E6CF] to-[#E8D1AC] text-[#7A5A26]",
  blue: "bg-gradient-to-br from-[#E3ECF6] to-[#C9DCF0] text-[#2F5C7E]",
}

function RevenueTab({ showToast }: { showToast: (message: string) => void }) {
  return (
    <div className="space-y-6">
      <section className="relative overflow-hidden rounded-[30px] bg-[#0F5132] p-6 text-white shadow-[0_20px_44px_rgba(15,81,50,0.28)]">
        <div className="pointer-events-none absolute inset-0 bg-[radial-gradient(120%_90%_at_100%_0%,rgba(224,186,116,0.34)_0%,transparent_56%)]" />
        <div className="pointer-events-none absolute -right-16 -top-20 size-60 rounded-full border border-white/10" />
        <div className="relative">
          <div className="flex items-center justify-between">
            <p className="text-[11px] font-medium tracking-[0.14em] text-white/60">本周期实收 · 演示</p>
            <span className="rounded-full bg-white/12 px-2.5 py-1 text-[10.5px] text-white/70">11-01 至 12-16</span>
          </div>
          <div className="mt-3 flex items-end gap-3">
            <span className="text-[40px] font-semibold leading-none tracking-[-0.04em] tabular-nums">¥186,420</span>
            <span className="mb-1 inline-flex items-center gap-1 rounded-full bg-white/15 px-2 py-0.5 text-[11px] font-medium text-[#F4D8A5]">
              +8.2%
            </span>
          </div>
          <p className="mt-2 text-[11.5px] text-white/55">较上期 · 数据截至 10:47</p>

          <svg viewBox="0 0 300 68" className="relative mt-5 h-[68px] w-full" preserveAspectRatio="none" aria-hidden="true">
            <defs>
              <linearGradient id="crevFill" x1="0" x2="0" y1="0" y2="1">
                <stop offset="0%" stopColor="#F4D8A5" stopOpacity="0.38" />
                <stop offset="100%" stopColor="#F4D8A5" stopOpacity="0" />
              </linearGradient>
            </defs>
            <path
              d="M0 54 C 18 52, 30 48, 48 48 S 74 44, 92 42 S 122 38, 142 36 S 172 32, 192 26 S 224 24, 244 18 S 276 11, 300 8 L300 68 L0 68 Z"
              fill="url(#crevFill)"
            />
            <path
              d="M0 54 C 18 52, 30 48, 48 48 S 74 44, 92 42 S 122 38, 142 36 S 172 32, 192 26 S 224 24, 244 18 S 276 11, 300 8"
              fill="none"
              stroke="#F4D8A5"
              strokeWidth="2.2"
              strokeLinecap="round"
            />
            <circle cx="300" cy="8" r="3.5" fill="#F4D8A5" />
            <circle cx="300" cy="8" r="7" fill="#F4D8A5" opacity="0.22" />
          </svg>
          <div className="relative mt-2 flex justify-between text-[10px] text-white/40">
            <span>11-01</span>
            <span>11-20</span>
            <span>12-01</span>
            <span>12-16</span>
          </div>
        </div>
      </section>

      <div className="grid grid-cols-3 rounded-[24px] bg-white px-2 py-4 shadow-[0_10px_26px_rgba(24,45,32,0.055)]">
        {[
          ["1,168", "到店人次"],
          ["¥159.6", "客单价"],
          ["61%", "会员复购"],
        ].map(([value, label], index) => (
          <div key={label} className={`px-1 text-center ${index > 0 ? "border-l border-[#F1EEE6]" : ""}`}>
            <p className="text-[19px] font-semibold leading-none tracking-[-0.02em] tabular-nums">{value}</p>
            <p className="mt-1.5 text-[10.5px] text-[#8A978D]">{label}</p>
          </div>
        ))}
      </div>

      <section className="relative overflow-hidden rounded-[28px] bg-gradient-to-br from-[#FBF1E2] via-[#FAEEDB] to-[#F4E3C8] p-5 shadow-[0_14px_34px_rgba(140,98,36,0.10)]">
        <div className="flex items-center justify-between">
          <span className="inline-flex items-center gap-1.5 rounded-full bg-white/70 px-3 py-1.5 text-[11px] font-semibold text-[#8F6320]">
            <Sparkles className="size-3.5" />
            AI 经营诊断
          </span>
          <span className="text-[10.5px] text-[#9A7B4B]">目标态 · 演示</span>
        </div>
        <h2 className="mt-3.5 text-[20px] font-semibold leading-snug tracking-[-0.02em] text-[#3F2C10]">会员消费归属 30.0%，顾客级判断受限</h2>
        <p className="mt-1.5 text-[12.5px] leading-relaxed text-[#7A5A2B]">
          两店中仅 30.0% / 24.7% 的消费单能明确归属到个人，团购身份样本不足。先把身份归属补上，再扩大顾客级建议；现在不做“顾客要流失”这类强结论。
        </p>
        <p className="mt-3 rounded-2xl bg-white/60 px-3.5 py-3 text-[11px] leading-relaxed text-[#8A6E42]">
          依据：两店 2026-12-14 核对 · 严格匹配支付 178 / 30 · 可明确归属 154 / 19
        </p>
        <button
          type="button"
          onClick={() => showToast("数据缺口：归属、身份合并、渠道样本")}
          className="mt-4 inline-flex h-10 items-center gap-1.5 rounded-full bg-[#0F5132] px-4 text-[12px] font-semibold text-white transition-transform active:scale-[0.97]"
        >
          看数据缺口
          <ArrowRight className="size-3.5" />
        </button>
      </section>

      <CSection title="项目营收结构" hint="演示">
        <div className="rounded-[24px] bg-white p-5 shadow-[0_10px_26px_rgba(24,45,32,0.055)]">
          <div className="space-y-4">
            {REVENUE_MIX.map((item) => (
              <div key={item.name} className="flex items-center gap-3">
                <span className="w-[84px] shrink-0 text-[12px] text-[#5F6F64]">{item.name}</span>
                <div className="h-2 flex-1 overflow-hidden rounded-full bg-[#F3EFE5]">
                  <div className="h-full rounded-full" style={{ width: `${(item.value / 32) * 100}%`, backgroundColor: item.color }} />
                </div>
                <span className="w-9 shrink-0 text-right text-[12px] font-semibold tabular-nums">{item.value}%</span>
              </div>
            ))}
          </div>
          <p className="mt-4 text-[10.5px] text-[#8A978D]">演示数据 · 口径：本店已结账单实收占比</p>
        </div>
      </CSection>

      <CSection title="口径与缺口">
        <div className="overflow-hidden rounded-[24px] bg-white shadow-[0_10px_26px_rgba(24,45,32,0.055)]">
          {[
            ["已纳入", "本店已结账单：实收、到店人次、项目结构（演示）", "green"],
            ["未接入", "成本、利润、财务账套；本页不估算利润", "coral"],
            ["暂不判断", "渠道质量：团购 / 渠道身份样本不足", "gold"],
          ].map(([label, text, tone], index) => (
            <div key={label} className={`flex gap-3 px-4 py-4 ${index > 0 ? "border-t border-[#F3EFE6]" : ""}`}>
              <Pill tone={tone as "green" | "coral" | "gold"} className="mt-0.5 h-fit w-[54px] shrink-0 justify-center">
                {label}
              </Pill>
              <span className="text-[12px] leading-relaxed text-[#4E5F53]">{text}</span>
            </div>
          ))}
        </div>
      </CSection>

      <SoftNote tone="gold">
        演示数据，不是经营结论。真实指标必须带业务日、数据截止时间和口径；成本 / 财务接入前不补猜、不编利润。
      </SoftNote>
    </div>
  )
}

function StaffTab({ showToast }: { showToast: (message: string) => void }) {
  return (
    <div className="space-y-6">
      <section className="rounded-[30px] bg-white p-6 shadow-[0_14px_34px_rgba(24,45,32,0.07)]">
        <div className="flex items-center justify-between gap-3">
          <div className="flex items-center -space-x-2.5">
            {["林", "周", "唐", "陈"].map((initial, index) => (
              <span
                key={initial}
                className={`grid size-10 place-items-center rounded-full text-[13px] font-semibold ring-[3px] ring-white ${
                  ["bg-[#DCEFE2] text-[#0F5132]", "bg-[#F4E6CF] text-[#7A5A26]", "bg-[#E3ECF6] text-[#2F5C7E]", "bg-[#F1E3D6] text-[#8A5B3A]"][index]
                }`}
              >
                {initial}
              </span>
            ))}
            <span className="grid size-10 place-items-center rounded-full bg-[#F3EEE4] text-[10.5px] font-semibold text-[#7A6F5D] ring-[3px] ring-white">+3</span>
          </div>
          <Pill tone="green">
            <UsersRound className="size-3" />
            本店 7 人 · 演示
          </Pill>
        </div>
        <h2 className="mt-4 text-[21px] font-semibold tracking-[-0.02em]">一起把服务做好</h2>
        <p className="mt-1.5 text-[12.5px] leading-relaxed text-[#6B7A70]">
          店长端看员工能力与带教跟进；不做当班、排班、考勤，不以单次 AI 评分自动处罚。
        </p>
      </section>

      <CSection title="本店员工" hint="5 位示例">
        <div className="space-y-3">
          {STAFF.map((person) => (
            <button
              key={person.name}
              type="button"
              onClick={() => showToast(`查看 ${person.name} · 能力与带教（演示）`)}
              className="flex w-full items-center gap-3.5 rounded-[24px] bg-white p-4 text-left shadow-[0_10px_26px_rgba(24,45,32,0.055)] transition-transform active:scale-[0.985]"
            >
              <span className={`grid size-11 shrink-0 place-items-center rounded-full text-[15px] font-semibold ${AVATAR_TONE[person.tone]}`}>{person.initial}</span>
              <span className="min-w-0 flex-1">
                <span className="flex items-center gap-1.5">
                  <span className="text-[14.5px] font-semibold">{person.name}</span>
                  <span className="text-[11px] text-[#8A978D]">{person.role}</span>
                </span>
                <span className="mt-1.5 flex flex-wrap gap-1.5">
                  {person.tags.map((tag) => (
                    <span key={tag} className="rounded-full bg-[#E6F1E9] px-2 py-0.5 text-[9.5px] font-medium text-[#0F5132]">
                      {tag}
                    </span>
                  ))}
                </span>
                <span className="mt-1.5 block text-[10.5px] text-[#8A978D]">{person.note}</span>
              </span>
              <ChevronRight className="size-5 shrink-0 text-[#C4CEC6]" />
            </button>
          ))}
        </div>
      </CSection>

      <CSection title="今日带教" hint="2 项">
        <div className="space-y-3">
          <div className="flex items-start gap-3.5 rounded-[24px] bg-white p-4 shadow-[0_10px_26px_rgba(24,45,32,0.055)]">
            <span className="grid size-11 shrink-0 place-items-center rounded-full bg-[#FBF0DE] text-[#B07A2E]">
              <Clock3 className="size-[19px]" />
            </span>
            <div className="min-w-0 flex-1">
              <p className="text-[14px] font-semibold">新人小唐 · 肩颈手法复训</p>
              <p className="mt-1 text-[11.5px] text-[#6B7A70]">带教 林老师 · 今天 15:00 · 待开始</p>
            </div>
            <button
              type="button"
              onClick={() => showToast("打开带教记录（演示）")}
              className="inline-flex h-9 shrink-0 items-center rounded-full bg-[#F3EEE4] px-3.5 text-[11.5px] font-semibold text-[#5E4F38]"
            >
              查看
            </button>
          </div>
          <div className="flex items-start gap-3.5 rounded-[24px] bg-white p-4 shadow-[0_10px_26px_rgba(24,45,32,0.055)]">
            <span className="grid size-11 shrink-0 place-items-center rounded-full bg-[#E6F1E9] text-[#197A3B]">
              <BadgeCheck className="size-[19px]" />
            </span>
            <div className="min-w-0 flex-1">
              <p className="text-[14px] font-semibold">服务意识短训</p>
              <p className="mt-1 text-[11.5px] text-[#6B7A70]">今日 09:40 已完成 · 2 人参加</p>
            </div>
            <button
              type="button"
              onClick={() => showToast("查看短训记录（演示）")}
              className="inline-flex h-9 shrink-0 items-center rounded-full bg-[#F3EEE4] px-3.5 text-[11.5px] font-semibold text-[#5E4F38]"
            >
              查看
            </button>
          </div>
        </div>
      </CSection>

      <div className="flex items-start gap-2 px-1 text-[11px] leading-relaxed text-[#8A978D]">
        <ShieldCheck className="mt-0.5 size-3.5 shrink-0 text-[#197A3B]" />
        技术能力由具备资格的人现场观察；AI 不自动授予技术资格、不自动记处分；员工可申诉、可审计。
      </div>

      <SoftNote>
        演示数据。门店只展示本店绑定员工；员工账号管理、角色与主数据在总部 / 管理员侧；本页不出现排班、考勤、当班。
      </SoftNote>
    </div>
  )
}

export function CBusiness({
  onAI,
  showToast,
  defaultTab = "revenue",
  onTabChange,
}: {
  onAI: () => void
  showToast: (message: string) => void
  defaultTab?: BusinessTab
  onTabChange?: (tab: BusinessTab) => void
}) {
  const [tab, setTab] = useState<BusinessTab>(defaultTab)
  useEffect(() => {
    setTab(defaultTab)
  }, [defaultTab])

  return (
    <>
      <CPageHeader
        eyebrow="紫薇壹号店"
        title="经营"
        meta="12月16日 · 演示数据 · 数据截至 10:47"
        onAI={onAI}
        onAvatar={() => showToast("我的：个人资料 / 权限（演示）")}
      />
      <div className="flex-1 space-y-6 px-5 pb-5 pt-5">
        <CTabs
          tabs={TABS}
          value={tab}
          onChange={(next) => {
            setTab(next)
            onTabChange?.(next)
          }}
          label="经营视图"
        />

        {tab === "revenue" ? <RevenueTab showToast={showToast} /> : null}
        {tab === "wellness" ? <WellnessTab /> : null}
        {/* Keep GoodsTab mounted so cart/orders survive switching sub-tabs or AI actions. */}
        <div className={tab === "goods" ? "block" : "hidden"} aria-hidden={tab !== "goods"}>
          <GoodsTab showToast={showToast} />
        </div>
        {tab === "staff" ? <StaffTab showToast={showToast} /> : null}
      </div>
    </>
  )
}
