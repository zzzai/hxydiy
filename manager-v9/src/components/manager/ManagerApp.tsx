import { useState, type ReactNode } from "react"
import {
  ArrowRight,
  BarChart3,
  CalendarCheck2,
  CheckCircle2,
  ChevronRight,
  CircleAlert,
  LayoutDashboard,
  MapPin,
  MessageCircle,
  Mic,
  Package,
  Play,
  ShieldCheck,
  Sparkles,
  Store,
  Users,
} from "lucide-react"

import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Card } from "@/components/ui/card"
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog"
import { Progress } from "@/components/ui/progress"
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs"
import { SectionTitle, TopBar } from "@/components/manager/shared"
import { BusinessPage } from "@/components/manager/pages/Business"
import { InspectionDetailPage, MeetingDetailPage } from "@/components/manager/pages/DailyDetails"
import { MEMBERS, MemberDetailPage, MembersPage } from "@/components/manager/pages/Members"

export type PageKey = "workbench" | "daily" | "live" | "members" | "business"

export type Detail =
  | { type: "member"; id: string }
  | { type: "meeting" }
  | { type: "inspection" }

type NavKey = PageKey

const NAV_ITEMS: { key: NavKey; label: string; icon: typeof LayoutDashboard }[] = [
  { key: "workbench", label: "工作台", icon: LayoutDashboard },
  { key: "daily", label: "日常", icon: CalendarCheck2 },
  { key: "live", label: "现场", icon: Store },
  { key: "members", label: "会员", icon: Users },
  { key: "business", label: "经营", icon: BarChart3 },
]

const SERVICES = {
  soak: "招牌草本泡",
  feet: "足部精修",
  massage: "局部推拿",
  care: "采耳",
}

function BottomNav({ active, onNavigate }: { active: PageKey; onNavigate: (key: NavKey) => void }) {
  return (
    <nav className="mt-auto flex items-center gap-1 border-t border-border bg-white px-2 pb-[max(8px,env(safe-area-inset-bottom))] pt-2">
      {NAV_ITEMS.map((item) => {
        const Icon = item.icon
        const isActive = item.key === active
        return (
          <button
            key={item.key}
            type="button"
            onClick={() => onNavigate(item.key)}
            aria-current={isActive ? "page" : undefined}
            className={`flex h-[54px] flex-1 flex-col items-center justify-center gap-1 rounded-xl text-[10px] font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring ${
              isActive ? "bg-secondary font-semibold text-secondary-foreground" : "text-muted-foreground hover:bg-muted"
            }`}
          >
            <Icon className="size-[19px]" strokeWidth={1.8} />
            <span>{item.label}</span>
          </button>
        )
      })}
    </nav>
  )
}

function CompactDecision({
  badge,
  badgeVariant,
  title,
  suggestion,
  meta,
  onClick,
}: {
  badge: string
  badgeVariant: "warn" | "gold" | "info"
  title: string
  suggestion: string
  meta: string
  onClick: () => void
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      className="flex w-full items-start gap-3 border-b border-[#EDF2EF] px-4 py-3.5 text-left last:border-b-0 hover:bg-[#FBFDFC] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-ring"
    >
      <div className="mt-0.5 grid size-9 shrink-0 place-items-center rounded-xl bg-[#F3F9F5] text-primary">
        <Sparkles className="size-4" />
      </div>
      <div className="min-w-0 flex-1">
        <div className="flex items-center gap-2">
          <Badge variant={badgeVariant}>{badge}</Badge>
        </div>
        <p className="mt-1.5 text-[14px] font-semibold leading-snug">{title}</p>
        <p className="mt-1 text-[12px] leading-relaxed text-muted-foreground">{suggestion}</p>
        <p className="mt-1.5 text-[11px] text-muted-foreground">{meta}</p>
      </div>
      <ChevronRight className="mt-3 size-4 shrink-0 text-[#A6B7AE]" />
    </button>
  )
}

function Workbench({
  onNavigate,
  onAI,
  showToast,
  onOpenMember,
  onOpenMeeting,
  onOpenInspection,
}: {
  onNavigate: (key: NavKey) => void
  onAI: () => void
  showToast: (message: string) => void
  onOpenMember: (id: string) => void
  onOpenMeeting: () => void
  onOpenInspection: () => void
}) {
  return (
    <>
      <TopBar
        eyebrow="周三 · 12月16日"
        title="今日工作"
        meta="紫薇壹号店 · 店长 · 数据截至 11:17"
        onAI={onAI}
        onMore={() => showToast("更多：电脑后台 / 退出登录")}
      />
      <div className="flex-1 space-y-6 px-5 pb-6 pt-5">
        <Card className="relative overflow-hidden border-[#D7E8DC] bg-gradient-to-br from-[#F1FAF4] via-white to-white p-5 shadow-card">
          <div className="pointer-events-none absolute -right-16 -top-20 size-56 rounded-full border border-primary/10" />
          <div className="pointer-events-none absolute -right-10 -top-14 size-40 rounded-full border border-primary/[0.06]" />
          <div className="relative">
            <div className="flex items-center justify-between">
              <Badge variant="default" className="gap-1 bg-secondary px-2.5 py-1 text-[11px] text-secondary-foreground">
                <Sparkles className="size-3.5" />
                AI 今日简报
              </Badge>
              <span className="text-[11px] text-muted-foreground">11:17 更新</span>
            </div>
            <h2 className="mt-4 text-[25px] font-semibold leading-[1.3] tracking-[-0.03em]">
              今天先处理
              <br />
              <span className="text-primary">2 号房整改</span>
            </h2>
            <p className="mt-3 max-w-[310px] text-[13px] leading-[1.7] text-muted-foreground">
              巡检发现 2 项异常；会议形成 3 条决议、2 项待跟进。12:30 有预约，复核晚了会影响下一场。
            </p>
            <div className="mt-4 flex flex-wrap gap-1.5">
              <Badge variant="outline" className="bg-white/80">巡检 2 项异常</Badge>
              <Badge variant="outline" className="bg-white/80">会议 3 条决议</Badge>
              <Badge variant="outline" className="bg-white/80">2 项待跟进</Badge>
            </div>
            <div className="mt-5 flex flex-wrap gap-2.5">
              <Button onClick={() => onNavigate("daily")} className="shadow-[0_6px_16px_rgba(25,122,59,0.2)]">
                去日常
                <ArrowRight />
              </Button>
              <Button variant="outline" onClick={onAI}>
                <MessageCircle />
                问 AI
              </Button>
            </div>
          </div>
        </Card>

        <section className="space-y-2.5">
          <SectionTitle count={2} action="全部 ›">接下来</SectionTitle>
          <Card className="overflow-hidden p-0">
            <CompactDecision
              badge="P1 会员"
              badgeVariant="warn"
              title="张女士已 30 天未到店"
              suggestion="建议本周由前台回访，不推高客单。"
              meta="上次到店 11-16 · 上次项目招牌草本泡"
              onClick={() => onOpenMember("zhang")}
            />
            <CompactDecision
              badge="P2 会议"
              badgeVariant="info"
              title="抖音团购到店话术待统一"
              suggestion="会议决议待转任务，交给前台小陈。"
              meta="今日管理会 09:30 · 今天 17:00"
              onClick={onOpenMeeting}
            />
          </Card>
        </section>

        <section className="space-y-2.5">
          <SectionTitle action="去现场 ›" onAction={() => onNavigate("live")}>今日现场</SectionTitle>
          <Card className="p-4">
            <div className="grid grid-cols-4 gap-2">
              {[
                ["6", "今日选单"],
                ["2", "待服务"],
                ["2", "服务中"],
                ["2", "已完成"],
              ].map(([value, label]) => (
                <div key={label} className="rounded-xl bg-[#FAFCFB] px-2 py-2.5">
                  <p className="text-[21px] font-semibold leading-none tracking-[-0.03em]">{value}</p>
                  <p className="mt-1.5 text-[10px] text-muted-foreground">{label}</p>
                </div>
              ))}
            </div>
            <div className="mt-3 flex items-start gap-2 text-[11px] leading-relaxed text-muted-foreground">
              <ShieldCheck className="mt-0.5 size-3.5 shrink-0 text-primary" />
              <span>订单只读。现场配置以接口为准；当前门店 8 沙发 / 7 房间。</span>
            </div>
          </Card>
        </section>

        <section className="space-y-2.5">
          <SectionTitle count={2} action="全部 ›">需要跟进</SectionTitle>
          <Card className="overflow-hidden p-0">
            <button
              type="button"
              onClick={() => showToast("回应顾客反馈")}
              className="flex w-full items-center gap-3 border-b border-[#EDF2EF] px-4 py-3.5 text-left hover:bg-[#FBFDFC]"
            >
              <span className="grid size-9 shrink-0 place-items-center rounded-xl bg-[#FFF8E8] text-[#8A5200]">
                <MessageCircle className="size-4" />
              </span>
              <span className="min-w-0 flex-1">
                <span className="flex items-center gap-1.5 text-[13px] font-semibold">
                  回应顾客反馈 <span className="rounded-full bg-[#FFF8E8] px-1.5 py-0.5 text-[10px] text-[#8A5200]">1</span>
                </span>
                <span className="mt-0.5 block text-[11px] text-muted-foreground">等待安排的说明需要跟进</span>
              </span>
              <ChevronRight className="size-4 shrink-0 text-[#A6B7AE]" />
            </button>
            <button
              type="button"
              onClick={onOpenInspection}
              className="flex w-full items-center gap-3 px-4 py-3.5 text-left hover:bg-[#FBFDFC]"
            >
              <span className="grid size-9 shrink-0 place-items-center rounded-xl bg-[#F1F6F3] text-primary">
                <CheckCircle2 className="size-4" />
              </span>
              <span className="min-w-0 flex-1">
                <span className="flex items-center gap-1.5 text-[13px] font-semibold">
                  复查巡检问题 <span className="rounded-full bg-[#F1F6F3] px-1.5 py-0.5 text-[10px] text-primary">1</span>
                </span>
                <span className="mt-0.5 block text-[11px] text-muted-foreground">服务区收纳需要复查</span>
              </span>
              <ChevronRight className="size-4 shrink-0 text-[#A6B7AE]" />
            </button>
          </Card>
        </section>
      </div>
    </>
  )
}

function Daily({
  onAI,
  showToast,
  onOpenMeeting,
  onOpenInspection,
}: {
  onAI: () => void
  showToast: (message: string) => void
  onOpenMeeting: () => void
  onOpenInspection: () => void
}) {
  return (
    <>
      <TopBar
        eyebrow="店长每日例行"
        title="日常"
        meta="紫薇壹号店 · 巡检 + 会议 · 12月16日"
        onAI={onAI}
        onMore={() => showToast("历史日常记录")}
      />
      <div className="flex-1 space-y-5 px-5 pb-6 pt-5">
        <Card className="relative overflow-hidden border-transparent bg-gradient-to-br from-primary to-[#145545] p-5 text-white shadow-[0_14px_34px_rgba(25,122,59,0.22)]">
          <div className="pointer-events-none absolute -right-12 -top-16 size-48 rounded-full border border-white/10" />
          <div className="relative flex items-start justify-between gap-3">
            <div>
              <p className="text-[11px] font-medium tracking-[0.12em] text-white/70">今日日常</p>
              <h2 className="mt-2 text-[23px] font-semibold leading-tight tracking-[-0.02em]">巡检 2/6 · 会议已记录</h2>
              <p className="mt-2 max-w-[280px] text-[12px] leading-relaxed text-white/75">
                先完成当前时段的巡检；会议已记录 3 条决议、2 项待跟进。
              </p>
            </div>
            <div className="grid size-12 shrink-0 place-items-center rounded-2xl bg-white/10 text-white">
              <CalendarCheck2 className="size-6" strokeWidth={1.7} />
            </div>
          </div>
          <div className="relative mt-5 flex gap-2">
            <Button onClick={onOpenInspection} className="bg-white text-primary hover:bg-[#f1f8f3]">
              进入巡检
              <ArrowRight />
            </Button>
            <Button variant="outline" onClick={onOpenMeeting} className="border-white/25 bg-white/10 text-white hover:bg-white/15 hover:text-white">
              进入会议
            </Button>
          </div>
        </Card>

        <section className="space-y-2.5">
          <SectionTitle count={2}>今日例行</SectionTitle>

          <Card className="overflow-hidden">
            <div className="p-4">
              <div className="flex items-start justify-between gap-3">
                <div className="flex items-center gap-2.5">
                  <span className="grid size-9 place-items-center rounded-xl bg-secondary text-secondary-foreground">
                    <CheckCircle2 className="size-[18px]" />
                  </span>
                  <div>
                    <h3 className="text-[14px] font-semibold">门店巡检 / 每日必做</h3>
                    <p className="mt-0.5 text-[11px] text-muted-foreground">开店前 · 营业中 · 交班时</p>
                  </div>
                </div>
                <Badge variant="default">进行中</Badge>
              </div>
              <div className="mt-4 flex items-center gap-3">
                <Progress value={33} className="h-2 flex-1" />
                <span className="text-[12px] font-semibold text-secondary-foreground">2 / 6</span>
              </div>
              <p className="mt-2 text-[11px] leading-relaxed text-muted-foreground">六项：开店准备、短训、服务巡查、项目执行抽查、反馈整改、收尾交接。</p>
              <button
                type="button"
                onClick={onOpenInspection}
                className="mt-4 flex w-full items-center justify-between rounded-xl bg-[#F7FAF8] px-3 py-2.5 text-left text-[12px] hover:bg-[#F1F7F3]"
              >
                <span className="flex items-center gap-2">
                  <span className="grid size-6 place-items-center rounded-full bg-white text-[10px] font-semibold text-primary">2</span>
                  下一项：巡查顾客服务
                </span>
                <ChevronRight className="size-4 text-primary" />
              </button>
            </div>
          </Card>

          <Card className="overflow-hidden">
            <div className="p-4">
              <div className="flex items-start justify-between gap-3">
                <div className="flex items-center gap-2.5">
                  <span className="grid size-9 place-items-center rounded-xl bg-[#F1F6F3] text-primary">
                    <Mic className="size-[18px]" />
                  </span>
                  <div>
                    <h3 className="text-[14px] font-semibold">管理会议录音</h3>
                    <p className="mt-0.5 text-[11px] text-muted-foreground">今日管理会 · 09:30–09:55 · 4 人</p>
                  </div>
                </div>
                <Badge variant="gold">目标态</Badge>
              </div>
              <div className="mt-4 flex items-center gap-3 rounded-xl bg-[#FBF8F2] px-3 py-2.5">
                <button
                  type="button"
                  onClick={() => showToast("播放会议录音（演示）")}
                  className="grid size-8 shrink-0 place-items-center rounded-full bg-primary text-white"
                  aria-label="播放录音"
                >
                  <Play className="ml-0.5 size-3.5 fill-current" />
                </button>
                <div className="flex h-7 flex-1 items-center gap-[3px] overflow-hidden">
                  {[8, 16, 24, 11, 20, 14, 28, 18, 10, 22, 30, 13, 19, 26, 12, 8, 22, 17, 29, 14, 10, 24, 18, 12].map((height, index) => (
                    <span
                      key={index}
                      className={`block w-[3px] rounded-full ${index < 12 ? "bg-primary" : "bg-[#D9C7A8]"}`}
                      style={{ height: `${height}px` }}
                    />
                  ))}
                </div>
                <span className="text-[11px] text-muted-foreground">25:00</span>
              </div>
              <div className="mt-3 flex items-center justify-between">
                <span className="text-[11px] text-muted-foreground">3 条决议 · 2 项待跟进</span>
                <button type="button" onClick={onOpenMeeting} className="inline-flex items-center gap-1 text-[12px] font-semibold text-primary">
                  查看记录 <ArrowRight className="size-3.5" />
                </button>
              </div>
            </div>
          </Card>
        </section>

        <div className="flex items-start gap-2 rounded-2xl border border-[#E8D9BD] bg-[#FFFBF4] px-4 py-3.5 text-[11px] leading-relaxed text-[#725323]">
          <CircleAlert className="mt-0.5 size-4 shrink-0 text-[#8A5200]" />
          <span>巡检发现问题 → 会议形成决议 → 决议转任务 → 责任人处理 → 复核关闭。完成检查不等于问题解决。</span>
        </div>
      </div>
    </>
  )
}

const POSITIONS = [
  { name: "3 号沙发", state: "服务中", tone: "serving", detail: `${SERVICES.soak} · 小林`, note: "已服务 42 分钟" },
  { name: "2 号房", state: "待服务", tone: "waiting", detail: `${SERVICES.feet} · 已到店`, note: "等待安排" },
  { name: "5 号沙发", state: "待清洁", tone: "clean", detail: "上一单已结束", note: "请保持现场" },
  { name: "8 号房", state: "空闲", tone: "idle", detail: "服务位可用", note: "可接待" },
  { name: "1 号房", state: "服务中", tone: "serving", detail: `${SERVICES.massage} · 小周`, note: "已服务 18 分钟" },
  { name: "6 号沙发", state: "空闲", tone: "idle", detail: "服务位可用", note: "可接待" },
] as const

const TONE_CLASS: Record<string, string> = {
  serving: "border-[#BFDCCB] bg-[#F6FBF8]",
  waiting: "border-[#E8CB85] bg-[#FFFBF4]",
  clean: "border-[#C7D8E4] bg-[#F7FBFD]",
  idle: "border-[#E1EBE5] bg-white",
}

function Live({ onAI, showToast }: { onAI: () => void; showToast: (message: string) => void }) {
  return (
    <>
      <TopBar
        eyebrow="门店现场"
        title="现场"
        meta="紫薇壹号店 · 8 沙发 / 7 房间"
        onAI={onAI}
        onMore={() => showToast("刷新现场")}
      />
      <div className="flex-1 space-y-5 px-5 pb-6 pt-5">
        <div className="flex flex-wrap items-center gap-2">
          <Badge variant="default" className="gap-1 bg-secondary px-2.5 py-1 text-[11px]">
            <ShieldCheck className="size-3.5" />
            订单只读
          </Badge>
          <span className="text-[11px] text-muted-foreground">顾客提交后由系统归单；店长不逐单确认、不分配座位。</span>
        </div>

        <Tabs defaultValue="positions" className="gap-4">
          <TabsList className="grid w-full grid-cols-4">
            <TabsTrigger value="positions">服务位</TabsTrigger>
            <TabsTrigger value="orders">服务单</TabsTrigger>
            <TabsTrigger value="selections">选单</TabsTrigger>
            <TabsTrigger value="reviews">评价</TabsTrigger>
          </TabsList>

          <TabsContent value="positions" className="space-y-4">
            <div className="grid grid-cols-2 gap-3">
              {POSITIONS.map((position) => (
                <button
                  key={position.name}
                  type="button"
                  onClick={() => showToast(`查看 ${position.name} 详情`)}
                  className={`min-h-[112px] rounded-2xl border p-3.5 text-left shadow-card transition-transform active:scale-[0.99] ${TONE_CLASS[position.tone]}`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-[13px] font-semibold">{position.name}</span>
                    <span
                      className={`text-[10px] font-semibold ${
                        position.tone === "serving"
                          ? "text-primary"
                          : position.tone === "waiting"
                            ? "text-[#8A5200]"
                            : position.tone === "clean"
                              ? "text-[#2F6B94]"
                              : "text-muted-foreground"
                      }`}
                    >
                      {position.state}
                    </span>
                  </div>
                  <p className="mt-3 text-[11px] leading-relaxed text-muted-foreground">{position.detail}</p>
                  <p className="mt-1 text-[10px] text-muted-foreground/80">{position.note}</p>
                </button>
              ))}
            </div>
            <div className="flex items-center gap-2 text-[11px] text-muted-foreground">
              <MapPin className="size-3.5 text-primary" />
              位置以门店配置为准；沙发 / 房间不拆床位。
            </div>
          </TabsContent>

          <TabsContent value="orders" className="space-y-3">
            <Card className="p-4">
              <div className="flex items-center justify-between gap-3">
                <div>
                  <p className="text-[10px] font-medium tracking-[0.08em] text-muted-foreground">服务单 #325</p>
                  <h3 className="mt-1.5 text-[16px] font-semibold">3 号沙发 · {SERVICES.soak}</h3>
                </div>
                <Badge variant="default">服务中</Badge>
              </div>
              <div className="mt-4 grid grid-cols-2 gap-3 text-[12px]">
                <div><span className="block text-[10px] text-muted-foreground">技师</span>小林</div>
                <div><span className="block text-[10px] text-muted-foreground">已服务</span>42 分钟</div>
                <div><span className="block text-[10px] text-muted-foreground">顾客</span>张女士</div>
                <div><span className="block text-[10px] text-muted-foreground">开始时间</span>10:35</div>
              </div>
              <div className="mt-4 flex items-center gap-2 rounded-xl bg-[#F7FAF8] px-3 py-2.5 text-[11px] text-muted-foreground">
                <ShieldCheck className="size-3.5 shrink-0 text-primary" />
                店长端只读；服务确认 / 结束由技师与系统处理。
              </div>
            </Card>
            <Card className="p-4">
              <div className="flex items-center justify-between gap-3">
                <div>
                  <p className="text-[10px] font-medium tracking-[0.08em] text-muted-foreground">选单 #A12</p>
                  <h3 className="mt-1.5 text-[16px] font-semibold">2 号房 · {SERVICES.feet}</h3>
                </div>
                <Badge variant="warn">待服务</Badge>
              </div>
              <p className="mt-3 text-[12px] text-muted-foreground">顾客已到店 · 等待安排服务位</p>
            </Card>
          </TabsContent>

          <TabsContent value="selections" className="space-y-3">
            <Card className="p-4">
              <div className="flex items-center justify-between">
                <h3 className="text-[15px] font-semibold">顾客选单</h3>
                <span className="text-[11px] text-muted-foreground">2 单待服务</span>
              </div>
              <div className="mt-3 divide-y divide-[#EDF2EF]">
                {[
                  ["2 号房", SERVICES.feet, "王女士 · 会员", "已到店"],
                  ["5 号房", SERVICES.care, "李先生 · 散客", "待到店"],
                ].map(([room, project, guest, status]) => (
                  <div key={room + project} className="flex items-center gap-3 py-3">
                    <span className="grid size-9 shrink-0 place-items-center rounded-xl bg-[#F1F6F3] text-primary">
                      <Package className="size-4" />
                    </span>
                    <div className="min-w-0 flex-1">
                      <p className="text-[13px] font-semibold">{room} · {project}</p>
                      <p className="mt-0.5 text-[11px] text-muted-foreground">{guest}</p>
                    </div>
                    <Badge variant={status === "已到店" ? "default" : "outline"}>{status}</Badge>
                  </div>
                ))}
              </div>
            </Card>
          </TabsContent>

          <TabsContent value="reviews" className="space-y-3">
            <Card className="p-4">
              <div className="flex items-start justify-between gap-3">
                <div>
                  <p className="text-[10px] font-medium tracking-[0.08em] text-muted-foreground">顾客评价 · 1 条待回应</p>
                  <h3 className="mt-1.5 text-[15px] font-semibold">“安排的说明还需要再清楚一点。”</h3>
                </div>
                <Badge variant="warn">待跟进</Badge>
              </div>
              <p className="mt-3 text-[12px] leading-relaxed text-muted-foreground">来自张女士 · 3 号沙发 · 12月15日</p>
              <Button variant="outline" size="sm" className="mt-4" onClick={() => showToast("记录跟进")}>
                记录跟进
                <ChevronRight />
              </Button>
            </Card>
          </TabsContent>
        </Tabs>
      </div>
    </>
  )
}

function AskAIDialog({ open, onOpenChange }: { open: boolean; onOpenChange: (open: boolean) => void }) {
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent>
        <DialogHeader>
          <div>
            <DialogTitle>问 AI</DialogTitle>
            <DialogDescription className="mt-1">AI 示例 · 目标态 · 演示数据</DialogDescription>
          </div>
        </DialogHeader>
        <div className="no-scrollbar flex-1 space-y-3.5 overflow-y-auto px-4 py-4">
          <div className="ml-auto max-w-[86%] rounded-2xl rounded-br-md bg-primary px-3.5 py-2.5 text-[12px] leading-relaxed text-white">
            今天最该先处理什么？
          </div>
          <div className="max-w-[92%] rounded-2xl rounded-bl-md border border-border bg-[#FAFCFB] px-3.5 py-3 text-[12px] leading-relaxed">
            <p>
              <span className="mr-1.5 rounded bg-secondary px-1.5 py-0.5 text-[9px] font-semibold text-secondary-foreground">AI</span>
              先处理 <b>2 号房消毒记录</b>。12:30 有预约，复核晚了会影响下一场。
            </p>
            <div className="mt-2.5 rounded-lg bg-white px-2.5 py-2 text-[10px] leading-relaxed text-muted-foreground">
              依据：AI 巡检识别登记表缺失 · 责任人 小周 · 11:00 到期。AI 照片判断尚未接入，需人工复核。
            </div>
            <div className="mt-2.5 flex gap-1.5">
              <Button size="sm" onClick={() => { onOpenChange(false); }}>
                去巡检
              </Button>
              <Button size="sm" variant="outline" onClick={() => onOpenChange(false)}>
                稍后
              </Button>
            </div>
          </div>
          <div className="ml-auto max-w-[86%] rounded-2xl rounded-br-md bg-primary px-3.5 py-2.5 text-[12px] leading-relaxed text-white">
            张女士今天该回访吗？
          </div>
          <div className="max-w-[92%] rounded-2xl rounded-bl-md border border-border bg-[#FAFCFB] px-3.5 py-3 text-[12px] leading-relaxed">
            <p>
              <span className="mr-1.5 rounded bg-secondary px-1.5 py-0.5 text-[9px] font-semibold text-secondary-foreground">AI</span>
              建议本周回访，不推高客单。上次到店 11-16，间隔约 30 天；上次项目招牌草本泡，无投诉记录。
            </p>
            <div className="mt-2.5 rounded-lg bg-white px-2.5 py-2 text-[10px] leading-relaxed text-muted-foreground">
              依据：会员服务时间线 · 当前仅展示本店、已授权字段；健康类信息不作诊断、不推断。
            </div>
            <div className="mt-2.5 flex gap-1.5">
              <Button size="sm" onClick={() => onOpenChange(false)}>生成回访草稿</Button>
              <Button size="sm" variant="outline" onClick={() => onOpenChange(false)}>暂不</Button>
            </div>
          </div>
          <div className="ml-auto max-w-[86%] rounded-2xl rounded-br-md bg-primary px-3.5 py-2.5 text-[12px] leading-relaxed text-white">
            货品能预测采购吗？
          </div>
          <div className="max-w-[92%] rounded-2xl rounded-bl-md border border-border bg-[#FAFCFB] px-3.5 py-3 text-[12px] leading-relaxed">
            <p>
              <span className="mr-1.5 rounded bg-secondary px-1.5 py-0.5 text-[9px] font-semibold text-secondary-foreground">AI</span>
              现在不能。SKU、期初库存、领用/损耗、采购入库数据尚未接入，做采购预测会编数。
            </p>
            <div className="mt-2.5 rounded-lg bg-[#FFFBF4] px-2.5 py-2 text-[10px] leading-relaxed text-[#725323]">
              数据缺口：商品/SKU · 期初库存 · 领用/损耗 · 采购/入库。先补数据，再做草稿；付款仍需人工审批。
            </div>
            <div className="mt-2.5 flex gap-1.5">
              <Button size="sm" variant="outline" onClick={() => onOpenChange(false)}>看接入条件</Button>
            </div>
          </div>
        </div>
        <div className="mx-4 mb-4 flex items-center gap-2 rounded-full border border-border bg-[#F7FAF8] px-3.5 py-2.5 text-[11px] text-muted-foreground">
          <span className="flex-1">继续问…</span>
          <span className="grid size-7 place-items-center rounded-full bg-primary text-white">
            <Mic className="size-3.5" />
          </span>
        </div>
      </DialogContent>
    </Dialog>
  )
}

export function ManagerApp({
  initialPage = "workbench",
  initialDetail = null,
  initialAI = false,
}: {
  initialPage?: PageKey
  initialDetail?: Detail | null
  initialAI?: boolean
}) {
  const [page, setPage] = useState<PageKey>(initialPage)
  const [detail, setDetail] = useState<Detail | null>(initialDetail)
  const [aiOpen, setAiOpen] = useState(initialAI)
  const [toast, setToast] = useState<string | null>(null)

  function showToast(message: string) {
    setToast(message)
    window.setTimeout(() => setToast((current) => (current === message ? null : current)), 1800)
  }

  function onNavigate(key: NavKey) {
    setDetail(null)
    setPage(key)
  }

  function openDetail(next: Detail) {
    setDetail(next)
  }

  const currentMember = detail?.type === "member" ? MEMBERS.find((member) => member.id === detail.id) ?? null : null

  return (
    <div className="flex min-h-[820px] flex-col bg-background text-foreground">
      {detail?.type === "member" && currentMember ? (
        <MemberDetailPage
          member={currentMember}
          onBack={() => setDetail(null)}
          onAI={() => setAiOpen(true)}
          onAskAI={() => setAiOpen(true)}
          showToast={showToast}
        />
      ) : null}
      {detail?.type === "meeting" ? (
        <MeetingDetailPage onBack={() => setDetail(null)} onAI={() => setAiOpen(true)} showToast={showToast} />
      ) : null}
      {detail?.type === "inspection" ? (
        <InspectionDetailPage onBack={() => setDetail(null)} onAI={() => setAiOpen(true)} showToast={showToast} />
      ) : null}

      {!detail && page === "workbench" ? (
        <Workbench
          onNavigate={onNavigate}
          onAI={() => setAiOpen(true)}
          showToast={showToast}
          onOpenMember={(id) => openDetail({ type: "member", id })}
          onOpenMeeting={() => openDetail({ type: "meeting" })}
          onOpenInspection={() => openDetail({ type: "inspection" })}
        />
      ) : null}
      {!detail && page === "daily" ? (
        <Daily
          onAI={() => setAiOpen(true)}
          showToast={showToast}
          onOpenMeeting={() => openDetail({ type: "meeting" })}
          onOpenInspection={() => openDetail({ type: "inspection" })}
        />
      ) : null}
      {!detail && page === "live" ? <Live onAI={() => setAiOpen(true)} showToast={showToast} /> : null}
      {!detail && page === "members" ? (
        <MembersPage
          onAI={() => setAiOpen(true)}
          onMore={() => showToast("会员更多：导出 / 权限说明（演示）")}
          showToast={showToast}
          onOpenMember={(id) => openDetail({ type: "member", id })}
        />
      ) : null}
      {!detail && page === "business" ? (
        <BusinessPage
          onAI={() => setAiOpen(true)}
          onMore={() => showToast("经营更多：口径说明 / 数据来源（演示）")}
          showToast={showToast}
        />
      ) : null}

      {detail ? null : <BottomNav active={page} onNavigate={onNavigate} />}

      {toast ? (
        <div className="pointer-events-none fixed left-1/2 top-1/2 z-[90] -translate-x-1/2 -translate-y-1/2 rounded-lg bg-[#14231C]/88 px-4 py-2.5 text-center text-[12px] text-white shadow-float">
          {toast}
        </div>
      ) : null}
      <AskAIDialog open={aiOpen} onOpenChange={setAiOpen} />
    </div>
  )
}

export function PhoneFrame({ children }: { children: ReactNode }) {
  return (
    <div className="phone-frame">
      <div className="phone-screen">{children}</div>
    </div>
  )
}

export { NAV_ITEMS }
export type { NavKey }
