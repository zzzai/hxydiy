import { useMemo, useState } from "react"
import {
  ArrowRight,
  CalendarClock,
  ChevronRight,
  CircleAlert,
  Clock3,
  FileText,
  MessageCircle,
  Search,
  ShieldCheck,
  Sparkles,
  UserRound,
} from "lucide-react"

import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Card } from "@/components/ui/card"
import { DetailTopBar, Note, SectionTitle, TopBar } from "@/components/manager/shared"

export type Member = {
  id: string
  name: string
  initial: string
  card: string
  lastVisit: string
  visits: string
  cycle: string
  stage: string
  balance?: string
  tags: { label: string; tone: "green" | "warn" | "danger" }[]
  filter: "待回访" | "卡到期" | "沉睡"
  aiTitle: string
  aiBody: string
  aiEvidence: string
  timeline: { date: string; title: string; staff: string; note?: string }[]
  preferences: string[]
  preferencePending?: string
}

export const MEMBERS: Member[] = [
  {
    id: "zhang",
    name: "张女士",
    initial: "张",
    card: "年卡",
    lastVisit: "11-16",
    visits: "8 次",
    cycle: "约 28 天",
    stage: "稳定复购",
    tags: [
      { label: "招牌草本泡", tone: "green" },
      { label: "晚间偏好", tone: "green" },
      { label: "年度权益 1 次可用", tone: "green" },
    ],
    filter: "待回访",
    aiTitle: "已 30 天未到店，建议本周回访",
    aiBody: "上次体验良好、无投诉记录；建议由前台做一次轻回访，不推高客单。",
    aiEvidence: "依据：上次到店 11-16 · 到店 8 次 · 上次项目招牌草本泡 · 无投诉记录",
    timeline: [
      { date: "11-16", title: "招牌草本泡 · 90 分钟", staff: "小林", note: "离店时反馈“肩颈轻松”" },
      { date: "10-19", title: "足部精修", staff: "小周" },
      { date: "09-21", title: "招牌草本泡 · 90 分钟", staff: "小林" },
    ],
    preferences: ["招牌草本泡", "晚间时段", "力度适中"],
    preferencePending: "下次服务参考“肩颈重点放松”待顾客确认",
  },
  {
    id: "zhao",
    name: "赵敏",
    initial: "赵",
    card: "储值卡",
    lastVisit: "12-11",
    visits: "5 次",
    cycle: "约 21 天",
    stage: "活跃",
    balance: "¥5,200",
    tags: [
      { label: "足部精修", tone: "green" },
      { label: "卡 12-22 到期", tone: "danger" },
    ],
    filter: "卡到期",
    aiTitle: "会员卡 12-22 到期，建议提前提醒",
    aiBody: "余额 ¥5,200。建议由前台提醒卡到期与余额处理方式，不做自动续卡或自动营销。",
    aiEvidence: "依据：会员卡到期日 12-22 · 余额 ¥5,200（演示）· 最近到店 12-11",
    timeline: [
      { date: "12-11", title: "足部精修", staff: "小周", note: "评价 4 星：安排的说明还需要再清楚一点" },
      { date: "11-20", title: "招牌草本泡 · 90 分钟", staff: "小林" },
      { date: "10-30", title: "局部推拿", staff: "小周" },
    ],
    preferences: ["足部精修", "周末下午"],
  },
  {
    id: "wang",
    name: "王女士",
    initial: "王",
    card: "年卡",
    lastVisit: "11-02",
    visits: "3 次",
    cycle: "约 30 天",
    stage: "待唤醒",
    tags: [
      { label: "局部推拿", tone: "green" },
      { label: "沉睡 44 天", tone: "warn" },
    ],
    filter: "沉睡",
    aiTitle: "已 44 天未到店，建议先了解原因",
    aiBody: "不直接推高客单。建议由店长或前台回访，先确认上次体验与近期需求。",
    aiEvidence: "依据：上次到店 11-02 · 到店 3 次 · 年卡有效 · 无投诉记录",
    timeline: [
      { date: "11-02", title: "局部推拿", staff: "小周" },
      { date: "10-05", title: "采耳", staff: "小林" },
      { date: "09-08", title: "局部推拿", staff: "小周" },
    ],
    preferences: ["局部推拿", "工作日白天"],
  },
]

const FILTERS = ["全部", "待回访", "卡到期", "沉睡"] as const
const FILTER_COUNTS: Record<(typeof FILTERS)[number], number> = { 全部: 153, 待回访: 12, 卡到期: 5, 沉睡: 9 }

const TAG_TONE: Record<Member["tags"][number]["tone"], string> = {
  green: "bg-secondary text-secondary-foreground",
  warn: "bg-[#FFF8E8] text-[#8A5200]",
  danger: "bg-[#FFF2F0] text-[#B44230]",
}

export function MembersPage({
  onAI,
  onMore,
  showToast,
  onOpenMember,
}: {
  onAI: () => void
  onMore: () => void
  showToast: (message: string) => void
  onOpenMember: (id: string) => void
}) {
  const [filter, setFilter] = useState<(typeof FILTERS)[number]>("全部")
  const list = useMemo(() => (filter === "全部" ? MEMBERS : MEMBERS.filter((member) => member.filter === filter)), [filter])

  return (
    <>
      <TopBar
        eyebrow="顾客 · 人"
        title="会员"
        meta="紫薇壹号店 · 本店会员 153 · 脱敏演示"
        onAI={onAI}
        onMore={onMore}
      />
      <div className="flex-1 space-y-5 px-5 pb-6 pt-5">
        <Card className="relative overflow-hidden border-[#E8D9BD] bg-gradient-to-br from-[#FFFBF4] via-white to-white p-5 shadow-card">
          <div className="flex items-center justify-between">
            <Badge variant="gold" className="gap-1 px-2.5 py-1 text-[11px]">
              <Sparkles className="size-3.5" />
              AI 今日建议
            </Badge>
            <span className="text-[11px] text-muted-foreground">目标态 · 演示</span>
          </div>
          <div className="mt-4 space-y-3.5">
            <div>
              <div className="flex items-start justify-between gap-3">
                <h2 className="text-[16px] font-semibold leading-snug">张女士 · 30 天未到店</h2>
                <button
                  type="button"
                  onClick={() => onOpenMember("zhang")}
                  className="mt-0.5 inline-flex shrink-0 items-center gap-1 text-[12px] font-semibold text-[#8A5200]"
                >
                  去回访 <ArrowRight className="size-3.5" />
                </button>
              </div>
              <p className="mt-1 text-[12px] leading-relaxed text-muted-foreground">上次体验良好，建议本周由前台轻回访，不推高客单。</p>
            </div>
            <div className="h-px bg-[#F1E7D4]" />
            <div>
              <div className="flex items-start justify-between gap-3">
                <h2 className="text-[16px] font-semibold leading-snug">赵敏 · 会员卡 12-22 到期</h2>
                <button
                  type="button"
                  onClick={() => onOpenMember("zhao")}
                  className="mt-0.5 inline-flex shrink-0 items-center gap-1 text-[12px] font-semibold text-[#8A5200]"
                >
                  去查看 <ArrowRight className="size-3.5" />
                </button>
              </div>
              <p className="mt-1 text-[12px] leading-relaxed text-muted-foreground">余额 ¥5,200（演示）。建议提前提醒，不做自动续卡或自动营销。</p>
            </div>
          </div>
        </Card>

        <button
          type="button"
          onClick={() => showToast("搜索：手机号 / 卡号 / 姓名（本店权限内）")}
          className="flex h-11 w-full items-center gap-2 rounded-xl border border-border bg-white px-3.5 text-[12px] text-muted-foreground hover:border-[#b9cfc2]"
        >
          <Search className="size-4" />
          手机号 / 卡号 / 姓名（本店）
        </button>

        <div className="flex flex-wrap gap-2">
          {FILTERS.map((item) => {
            const active = filter === item
            return (
              <button
                key={item}
                type="button"
                onClick={() => setFilter(item)}
                aria-pressed={active}
                className={`inline-flex h-9 shrink-0 items-center gap-1.5 rounded-full border px-3 text-[12px] font-medium transition-colors ${
                  active ? "border-transparent bg-primary text-white" : "border-border bg-white text-muted-foreground hover:bg-muted"
                }`}
              >
                {item}
                <span className={`text-[10px] ${active ? "text-white/70" : "text-muted-foreground/70"}`}>{FILTER_COUNTS[item]}</span>
              </button>
            )
          })}
        </div>

        <section className="space-y-2.5">
          <SectionTitle count={list.length}>本店会员</SectionTitle>
          <Card className="overflow-hidden p-0">
            {list.length === 0 ? (
              <div className="px-4 py-8 text-center text-[12px] text-muted-foreground">当前筛选下没有示例会员</div>
            ) : (
              list.map((member) => (
                <button
                  key={member.id}
                  type="button"
                  onClick={() => onOpenMember(member.id)}
                  className="flex w-full items-center gap-3 border-b border-[#EDF2EF] px-4 py-3.5 text-left last:border-b-0 hover:bg-[#FBFDFC] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-ring"
                >
                  <span className="grid size-10 shrink-0 place-items-center rounded-full bg-[#E6F1EB] text-[14px] font-semibold text-secondary-foreground">
                    {member.initial}
                  </span>
                  <span className="min-w-0 flex-1">
                    <span className="flex items-center gap-1.5">
                      <span className="text-[14px] font-semibold">{member.name}</span>
                      <span className="rounded-[4px] bg-[#FFF8E8] px-1.5 py-0.5 text-[9px] font-semibold text-[#8A5200]">{member.card}</span>
                    </span>
                    <span className="mt-1 block text-[11px] leading-relaxed text-muted-foreground">
                      上次到店 {member.lastVisit} · 到店 {member.visits} · 周期{member.cycle}
                    </span>
                    <span className="mt-1.5 flex flex-wrap gap-1">
                      {member.tags.map((tag) => (
                        <span key={tag.label} className={`rounded-[4px] px-1.5 py-0.5 text-[9px] font-medium ${TAG_TONE[tag.tone]}`}>
                          {tag.label}
                        </span>
                      ))}
                    </span>
                  </span>
                  <ChevronRight className="size-4 shrink-0 text-[#A6B7AE]" />
                </button>
              ))
            )}
          </Card>
        </section>

        <div className="flex items-start gap-2 px-0.5 text-[11px] leading-relaxed text-muted-foreground">
          <ShieldCheck className="mt-0.5 size-3.5 shrink-0 text-primary" />
          <span>
            默认聚合优先；敏感身体记录不在列表展示；详情按授权与门店范围；体测风险不是医学诊断；不做自动营销或歧视性定价。
          </span>
        </div>

        <Note tone="gap">
          <b className="font-semibold">数据现状：</b>个人消费明确归属 30.0% / 24.7%（两店，2026-12-14），团购身份样本不足；顾客级 AI 判断受限，缺失数据不补猜。
        </Note>
      </div>
    </>
  )
}

export function MemberDetailPage({
  member,
  onBack,
  onAI,
  showToast,
  onAskAI,
}: {
  member: Member
  onBack: () => void
  onAI: () => void
  showToast: (message: string) => void
  onAskAI: () => void
}) {
  return (
    <>
      <DetailTopBar eyebrow="会员详情" title={member.name} meta={`${member.card} · 本店会员 · 已脱敏演示`} onBack={onBack} onAI={onAI} />
      <div className="flex-1 space-y-5 px-5 pb-6 pt-5">
        <Card className="p-5">
          <div className="flex items-center gap-3.5">
            <span className="grid size-14 shrink-0 place-items-center rounded-full bg-[#E6F1EB] text-[22px] font-semibold text-secondary-foreground">
              {member.initial}
            </span>
            <div className="min-w-0 flex-1">
              <div className="flex items-center gap-2">
                <h2 className="text-[20px] font-semibold tracking-[-0.02em]">{member.name}</h2>
                <Badge variant="gold">{member.card}</Badge>
              </div>
              <p className="mt-1 text-[11px] text-muted-foreground">
                到店 {member.visits} · 典型周期{member.cycle} · {member.stage}
              </p>
              {member.balance ? <p className="mt-0.5 text-[11px] text-muted-foreground">余额 {member.balance}（演示）</p> : null}
            </div>
          </div>
          <div className="mt-4 grid grid-cols-3 gap-2">
            {[
              [member.lastVisit, "最近到店"],
              [member.visits, "到店次数"],
              [member.cycle, "典型周期"],
            ].map(([value, label]) => (
              <div key={label} className="rounded-xl bg-[#FAFCFB] px-3 py-2.5">
                <p className="text-[15px] font-semibold leading-tight tracking-[-0.01em]">{value}</p>
                <p className="mt-1 text-[10px] text-muted-foreground">{label}</p>
              </div>
            ))}
          </div>
        </Card>

        <Card className="relative overflow-hidden border-[#E8D9BD] bg-gradient-to-br from-[#FFFBF4] via-white to-white p-5 shadow-card">
          <div className="flex items-center justify-between">
            <Badge variant="gold" className="gap-1 px-2.5 py-1 text-[11px]">
              <Sparkles className="size-3.5" />
              AI 回访建议
            </Badge>
            <span className="text-[11px] text-muted-foreground">目标态 · 演示</span>
          </div>
          <h2 className="mt-3.5 text-[18px] font-semibold leading-snug tracking-[-0.01em]">{member.aiTitle}</h2>
          <p className="mt-1.5 text-[12px] leading-relaxed text-muted-foreground">{member.aiBody}</p>
          <p className="mt-3 rounded-xl bg-white/70 px-3 py-2.5 text-[11px] leading-relaxed text-[#725323]">{member.aiEvidence}</p>
          <div className="mt-4 flex flex-wrap gap-2">
            <Button size="sm" onClick={() => showToast("已生成回访草稿（演示），发送前需确认")}>
              <MessageCircle />
              生成回访草稿
            </Button>
            <Button size="sm" variant="outline" onClick={() => showToast("已标记稍后跟进（演示）")}>
              稍后
            </Button>
            <Button size="sm" variant="ghost" onClick={onAskAI}>
              <Sparkles />
              问 AI
            </Button>
          </div>
        </Card>

        <section className="space-y-2.5">
          <SectionTitle>已确认偏好</SectionTitle>
          <Card className="p-4">
            <div className="flex flex-wrap gap-1.5">
              {member.preferences.map((item) => (
                <span key={item} className="rounded-lg bg-secondary px-2.5 py-1.5 text-[12px] font-medium text-secondary-foreground">
                  {item}
                </span>
              ))}
            </div>
            {member.preferencePending ? (
              <div className="mt-3 flex items-start gap-2 rounded-xl bg-[#FFF8E8] px-3 py-2.5 text-[11px] leading-relaxed text-[#725323]">
                <CircleAlert className="mt-0.5 size-3.5 shrink-0 text-[#8A5200]" />
                <span>{member.preferencePending}；未确认前只作参考，不当事实使用。</span>
              </div>
            ) : null}
            <p className="mt-3 text-[11px] leading-relaxed text-muted-foreground">
              仅展示本店、已授权字段。画像更正走顾客确认流程，店长端不直接修改当前画像。
            </p>
          </Card>
        </section>

        <section className="space-y-2.5">
          <SectionTitle count={member.timeline.length}>服务时间线</SectionTitle>
          <Card className="p-4">
            <ol className="relative ml-1 space-y-4 border-l border-[#E6EFE9] pl-4">
              {member.timeline.map((item) => (
                <li key={item.date + item.title} className="relative">
                  <span className="absolute -left-[21px] top-1.5 size-2.5 rounded-full border-2 border-white bg-primary" />
                  <div className="flex items-baseline justify-between gap-3">
                    <p className="text-[13px] font-semibold leading-snug">{item.title}</p>
                    <span className="shrink-0 text-[11px] text-muted-foreground">{item.date}</span>
                  </div>
                  <p className="mt-0.5 text-[11px] text-muted-foreground">技师 {item.staff}</p>
                  {item.note ? <p className="mt-1 text-[11px] leading-relaxed text-muted-foreground">备注：{item.note}</p> : null}
                </li>
              ))}
            </ol>
          </Card>
        </section>

        <section className="space-y-2.5">
          <SectionTitle>隐私与授权</SectionTitle>
          <Card className="space-y-2.5 p-4">
            <div className="flex items-start gap-2.5">
              <ShieldCheck className="mt-0.5 size-4 shrink-0 text-primary" />
              <p className="text-[11px] leading-relaxed text-muted-foreground">
                体测风险字段只作服务提示，不是医学诊断；AI 不据此推断疾病、不做疗效承诺。
              </p>
            </div>
            <div className="flex items-start gap-2.5">
              <CalendarClock className="mt-0.5 size-4 shrink-0 text-primary" />
              <p className="text-[11px] leading-relaxed text-muted-foreground">
                数据更新 11:17 · 来源：到店记录 / 会员卡 / 服务参考。访问与导出留痕审计。
              </p>
            </div>
            <div className="flex items-start gap-2.5">
              <FileText className="mt-0.5 size-4 shrink-0 text-primary" />
              <p className="text-[11px] leading-relaxed text-muted-foreground">
                敏感身体记录、完整手机号、健康报告全文默认不进列表、不默认送入模型。
              </p>
            </div>
          </Card>
        </section>

        <div className="grid grid-cols-2 gap-2.5">
          <Button variant="outline" onClick={() => showToast("回访记录（演示）")}>
            <Clock3 />
            回访记录
          </Button>
          <Button variant="outline" onClick={() => showToast("查看授权记录（演示）")}>
            <UserRound />
            授权记录
          </Button>
        </div>

        <Note>
          演示数据 · 仅用于验证信息层级与交互。真实会员数据须通过现有会员/画像接口按门店权限读取，本实验室未接后端。
        </Note>
      </div>
    </>
  )
}
