import { useEffect, useState } from "react"
import {
  ArrowRight,
  BadgeCheck,
  Camera,
  Check,
  ChevronRight,
  CircleAlert,
  FileText,
  ListChecks,
  Mic,
  Pause,
  Play,
  ShieldCheck,
  Sparkles,
} from "lucide-react"

import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Card } from "@/components/ui/card"
import { Progress } from "@/components/ui/progress"
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs"
import { DetailTopBar, Note, SectionTitle } from "@/components/manager/shared"

const WAVE = [8, 16, 24, 11, 20, 14, 28, 18, 10, 22, 30, 13, 19, 26, 12, 8, 22, 17, 29, 14, 10, 24, 18, 12, 20, 26, 14, 9, 18, 27, 15, 11, 22, 19, 28, 13, 10, 21, 16, 24, 12, 18, 25, 11, 15, 23, 17, 10]

function formatTime(totalSeconds: number) {
  const minutes = Math.floor(totalSeconds / 60)
  const seconds = totalSeconds % 60
  return `${String(minutes).padStart(2, "0")}:${String(seconds).padStart(2, "0")}`
}

function RecordingPlayer() {
  const duration = 1500
  const [playing, setPlaying] = useState(false)
  const [seconds, setSeconds] = useState(0)

  useEffect(() => {
    if (!playing) return
    const timer = window.setInterval(() => {
      setSeconds((current) => {
        if (current >= duration) {
          setPlaying(false)
          return duration
        }
        return current + 1
      })
    }, 1000)
    return () => window.clearInterval(timer)
  }, [playing])

  const progress = Math.min(1, seconds / duration)

  return (
    <Card className="p-4">
      <div className="flex items-center justify-between gap-3">
        <div className="flex items-center gap-2">
          <span className="grid size-9 place-items-center rounded-xl bg-secondary text-secondary-foreground">
            <Mic className="size-[18px]" />
          </span>
          <div>
            <h3 className="text-[14px] font-semibold">会议录音</h3>
            <p className="mt-0.5 text-[11px] text-muted-foreground">09:30–09:55 · 4 人参会 · 店长主持</p>
          </div>
        </div>
        <Badge variant="gold">目标态</Badge>
      </div>

      <div className="mt-4 flex items-center gap-3 rounded-xl bg-[#FBF8F2] px-3 py-3">
        <button
          type="button"
          onClick={() => setPlaying((current) => !current)}
          className="grid size-10 shrink-0 place-items-center rounded-full bg-primary text-white shadow-[0_5px_14px_rgba(25,122,59,0.2)] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2"
          aria-label={playing ? "暂停录音" : "播放录音"}
        >
          {playing ? <Pause className="size-4 fill-current" /> : <Play className="ml-0.5 size-4 fill-current" />}
        </button>
        <div className="flex h-8 flex-1 items-end gap-[3px] overflow-hidden">
          {WAVE.map((height, index) => (
            <span
              key={index}
              className={`block w-[3px] rounded-full transition-colors duration-300 ${index / WAVE.length <= progress ? "bg-primary" : "bg-[#D9C7A8]"}`}
              style={{ height: `${Math.min(height, 32)}px` }}
            />
          ))}
        </div>
        <span className="shrink-0 text-[11px] tabular-nums text-muted-foreground">
          {formatTime(seconds)} / 25:00
        </span>
      </div>

      <div className="mt-3 flex items-center gap-2 text-[11px] text-muted-foreground">
        <ShieldCheck className="size-3.5 shrink-0 text-primary" />
        录音已加密保存；仅店长与授权人可查看。演示播放器，未接真实录音 / 转写服务。
      </div>
    </Card>
  )
}

const DECISIONS = [
  { no: "1", title: "2 号房整改今日复核", owner: "责任人 小周", due: "今天 11:00", status: "已转任务" as const },
  { no: "2", title: "抖音团购到店话术统一", owner: "责任人 前台小陈", due: "今天 17:00", status: "待转任务" as const },
  { no: "3", title: "新人小唐 · 肩颈手法复训", owner: "责任人 林老师", due: "今天 15:00", status: "待转任务" as const },
]

const FOLLOW_UPS = [
  { title: "服务区收纳复查", note: "昨日遗留 · 责任人 小林 · 待复查" },
  { title: "会员卡到期提醒名单整理", note: "责任人 小陈 · 今天 17:00 前" },
]

const TRANSCRIPT = [
  { time: "00:12", speaker: "店长", text: "昨天评价里提到“安排说明不够清楚”，今天前台要统一到店话术。" },
  { time: "04:38", speaker: "前台小陈", text: "抖音团购顾客到店后，先确认项目时长再安排服务位。" },
  { time: "11:20", speaker: "店长", text: "2 号房消毒记录今天 11 点前复核，小周负责；12:30 有预约。" },
]

export function MeetingDetailPage({
  onBack,
  onAI,
  showToast,
}: {
  onBack: () => void
  onAI: () => void
  showToast: (message: string) => void
}) {
  const [confirmed, setConfirmed] = useState(false)

  return (
    <>
      <DetailTopBar
        eyebrow="日常 / 会议"
        title="管理会议"
        meta="紫薇壹号店 · 12月16日 09:30–09:55 · 店长主持 · 4 人"
        onBack={onBack}
        onAI={onAI}
      />
      <div className="flex-1 space-y-5 px-5 pb-6 pt-5">
        <RecordingPlayer />

        <Card className="relative overflow-hidden border-[#E8D9BD] bg-gradient-to-br from-[#FFFBF4] via-white to-white p-5 shadow-card">
          <div className="flex items-center justify-between">
            <Badge variant="gold" className="gap-1 px-2.5 py-1 text-[11px]">
              <Sparkles className="size-3.5" />
              AI 会议摘要
            </Badge>
            <span className="text-[11px] text-muted-foreground">{confirmed ? "已确认" : "需店长确认"}</span>
          </div>
          <p className="mt-3.5 text-[12px] leading-[1.75] text-[#3d4a43]">
            昨日客诉已闭环；今日重点：2 号房整改复核、抖音团购到店话术统一、新人小唐肩颈复训；2 项待跟进。
          </p>
          <div className="mt-3 rounded-xl bg-white/70 px-3 py-2.5 text-[11px] leading-relaxed text-[#725323]">
            依据：录音转写 00:12–11:20 · 今日管理会议程 · 2 号房 12:30 预约
          </div>
          <div className="mt-4 flex flex-wrap gap-2">
            <Button size="sm" variant={confirmed ? "outline" : "default"} onClick={() => { setConfirmed(true); showToast("摘要已确认（演示），转为正式会议记录") }}>
              {confirmed ? (
                <>
                  <Check /> 已确认
                </>
              ) : (
                "确认摘要"
              )}
            </Button>
            <Button size="sm" variant="ghost" onClick={() => showToast("重新生成摘要（演示）")}>
              重新生成
            </Button>
          </div>
          <p className="mt-2.5 text-[10px] leading-relaxed text-muted-foreground">
            AI 摘要需店长确认后才成为正式会议记录；未确认前只作参考。
          </p>
        </Card>

        <section className="space-y-2.5">
          <SectionTitle count={DECISIONS.length} action="纪要 ›" onAction={() => showToast("查看完整纪要（演示）")}>
            会议决议
          </SectionTitle>
          <Card className="overflow-hidden p-0">
            {DECISIONS.map((decision) => (
              <div key={decision.no} className="flex items-start gap-3 border-b border-[#EDF2EF] px-4 py-3.5 last:border-b-0">
                <span className="mt-0.5 grid size-6 shrink-0 place-items-center rounded-full bg-secondary text-[10px] font-semibold text-secondary-foreground">
                  {decision.no}
                </span>
                <div className="min-w-0 flex-1">
                  <p className="text-[13px] font-semibold leading-snug">{decision.title}</p>
                  <p className="mt-1 text-[11px] text-muted-foreground">
                    {decision.owner} · {decision.due}
                  </p>
                </div>
                {decision.status === "已转任务" ? (
                  <button
                    type="button"
                    onClick={() => showToast(`查看任务：${decision.title}`)}
                    className="mt-0.5 inline-flex shrink-0 items-center gap-1 text-[11px] font-semibold text-primary"
                  >
                    已转任务 <ChevronRight className="size-3.5" />
                  </button>
                ) : (
                  <Button size="sm" variant="outline" className="shrink-0" onClick={() => showToast(`已转任务（演示）：${decision.title}`)}>
                    转任务
                  </Button>
                )}
              </div>
            ))}
          </Card>
          <p className="px-0.5 text-[11px] text-muted-foreground">没有责任人和时限不算决议；转任务复用团队任务对象，不复制。</p>
        </section>

        <section className="space-y-2.5">
          <SectionTitle count={FOLLOW_UPS.length}>待跟进</SectionTitle>
          <Card className="divide-y divide-[#EDF2EF] p-0">
            {FOLLOW_UPS.map((item) => (
              <div key={item.title} className="flex items-center gap-3 px-4 py-3">
                <span className="size-1.5 shrink-0 rounded-full bg-[#C9A768]" />
                <div className="min-w-0 flex-1">
                  <p className="text-[12px] font-semibold">{item.title}</p>
                  <p className="mt-0.5 text-[11px] text-muted-foreground">{item.note}</p>
                </div>
                <ChevronRight className="size-4 shrink-0 text-[#A6B7AE]" />
              </div>
            ))}
          </Card>
          <p className="px-0.5 text-[11px] text-muted-foreground">未关闭事项下次会议继续带出，不随会议结束清空。</p>
        </section>

        <section className="space-y-2.5">
          <SectionTitle>转写摘录</SectionTitle>
          <Card className="space-y-3 p-4">
            {TRANSCRIPT.map((line) => (
              <div key={line.time} className="flex gap-3">
                <span className="shrink-0 pt-0.5 text-[10px] tabular-nums text-muted-foreground">{line.time}</span>
                <p className="text-[12px] leading-relaxed">
                  <span className="mr-1.5 font-semibold">{line.speaker}</span>
                  {line.text}
                </p>
              </div>
            ))}
            <div className="flex items-center gap-2 rounded-xl bg-[#F7FAF8] px-3 py-2.5 text-[11px] text-muted-foreground">
              <FileText className="size-3.5 shrink-0 text-primary" />
              转写摘录 · 演示文本，未接真实语音转写
            </div>
          </Card>
        </section>

        <Note tone="gap">
          <b className="font-semibold">目标能力：</b>录音、转写、AI 摘要与决议转任务均未接入生产；当前没有会议录音模块。本页只用于验证信息层级与交互，不宣称已上线。
        </Note>
      </div>
    </>
  )
}

const CHECK_STAGES = [
  {
    key: "open",
    label: "开店前 2/2",
    tasks: [
      { name: "检查开店准备", desc: "服务位 / 用品区 / 通道", done: true },
      { name: "组织一次短训", desc: "主题复述或演练", done: true },
    ],
  },
  {
    key: "during",
    label: "营业中 0/3",
    tasks: [
      { name: "巡查顾客服务", desc: "接待等待 / 项目说明 / 要求响应", done: false },
      { name: "抽查项目执行", desc: "开始前确认 / 流程 / 收尾", done: false },
      { name: "跟进反馈与整改", desc: "顾客评价 / 服务待办", done: false },
    ],
  },
  {
    key: "close",
    label: "交班时 0/1",
    tasks: [{ name: "完成收尾交接", desc: "未完成服务 / 遗留事项", done: false }],
  },
]

const CHECK_ANSWERS = [
  { label: "服务区与通道整洁", state: "符合" as const },
  { label: "用品设备齐全", state: "符合" as const },
  { label: "消毒记录", state: "有问题" as const },
]

const ISSUES = [
  { title: "2 号房消毒记录未签", owner: "责任人 小周", due: "11:00 到期", state: "待整改" },
  { title: "服务区收纳未归位", owner: "责任人 小林", due: "12:00 到期", state: "待整改" },
]

export function InspectionDetailPage({
  onBack,
  onAI,
  showToast,
}: {
  onBack: () => void
  onAI: () => void
  showToast: (message: string) => void
}) {
  return (
    <>
      <DetailTopBar
        eyebrow="日常 / 巡检"
        title="门店巡检"
        meta="紫薇壹号店 · 12月16日 · 今日 6 项 · 演示"
        onBack={onBack}
        onAI={onAI}
      />
      <div className="flex-1 space-y-5 px-5 pb-6 pt-5">
        <Card className="p-4">
          <div className="flex items-center justify-between gap-3">
            <div>
              <h2 className="text-[15px] font-semibold">今日巡检进度</h2>
              <p className="mt-1 text-[11px] text-muted-foreground">按阶段展开当前要做的检查；完成检查 ≠ 问题已解决。</p>
            </div>
            <span className="shrink-0 text-[20px] font-semibold tabular-nums tracking-[-0.02em] text-secondary-foreground">2 / 6</span>
          </div>
          <Progress value={33} className="mt-3.5 h-2" />
        </Card>

        <Tabs defaultValue="open" className="gap-4">
          <TabsList className="grid w-full grid-cols-3">
            {CHECK_STAGES.map((stage) => (
              <TabsTrigger key={stage.key} value={stage.key} className="px-1 text-[11px]">
                {stage.label}
              </TabsTrigger>
            ))}
          </TabsList>
          {CHECK_STAGES.map((stage) => (
            <TabsContent key={stage.key} value={stage.key} className="space-y-2.5">
              <SectionTitle count={stage.tasks.length}>阶段任务</SectionTitle>
              <Card className="overflow-hidden p-0">
                {stage.tasks.map((task) => (
                  <button
                    key={task.name}
                    type="button"
                    onClick={() => showToast(`${task.done ? "查看" : "开始"}：${task.name}（演示）`)}
                    className="flex w-full items-center gap-3 border-b border-[#EDF2EF] px-4 py-3.5 text-left last:border-b-0 hover:bg-[#FBFDFC]"
                  >
                    <span
                      className={`grid size-6 shrink-0 place-items-center rounded-full border ${
                        task.done ? "border-primary bg-primary text-white" : "border-[#B7C8BE] text-transparent"
                      }`}
                    >
                      <Check className="size-3.5" />
                    </span>
                    <span className="min-w-0 flex-1">
                      <span className="block text-[13px] font-semibold">{task.name}</span>
                      <span className="mt-0.5 block text-[11px] text-muted-foreground">{task.desc}</span>
                    </span>
                    <span className="shrink-0 text-[11px] text-muted-foreground">{task.done ? "已完成" : "待开始"}</span>
                    <ChevronRight className="size-4 shrink-0 text-[#A6B7AE]" />
                  </button>
                ))}
              </Card>
            </TabsContent>
          ))}
        </Tabs>

        <section className="space-y-2.5">
          <SectionTitle>检查项 · 开店准备</SectionTitle>
          <Card className="p-4">
            <div className="grid grid-cols-3 gap-2">
              {["服务位", "用品区", "通道"].map((place, index) => (
                <button
                  key={place}
                  type="button"
                  onClick={() => showToast(`查看现场照片：${place}（演示，非实景）`)}
                  className="flex h-[68px] flex-col items-center justify-center gap-1.5 rounded-xl border border-[#CFE0D6] bg-[#F6FBF8] text-[11px] text-[#4B6356]"
                >
                  <span className="flex items-center gap-1 font-semibold">
                    <Camera className="size-3.5" /> {index + 1} · {place}
                  </span>
                  <span className="inline-flex items-center gap-1 text-[10px] text-primary">
                    <BadgeCheck className="size-3" /> 已现拍
                  </span>
                </button>
              ))}
            </div>
            <p className="mt-2.5 text-[10px] leading-relaxed text-muted-foreground">
              三处顺序现拍，无相册 / 上传、不可跳过；照片提交 ≠ 现场合格；示意图非实景。
            </p>
            <div className="mt-4 divide-y divide-[#EDF2EF] border-t border-[#EDF2EF]">
              {CHECK_ANSWERS.map((answer) => (
                <div key={answer.label} className="flex items-center gap-2 py-3 text-[12px]">
                  <span className="flex-1">{answer.label}</span>
                  <Badge variant={answer.state === "符合" ? "default" : "warn"}>{answer.state}</Badge>
                </div>
              ))}
            </div>
            <div className="mt-1 rounded-xl bg-[#FFF8E8] px-3 py-2.5 text-[11px] leading-relaxed text-[#725323]">
              “有问题”须填写说明与整改责任人；无默认合格，无“一键全部合格”；不适用必须说明。
            </div>
          </Card>
        </section>

        <section className="space-y-2.5">
          <SectionTitle count={ISSUES.length} action="整改记录 ›" onAction={() => showToast("整改记录（演示）")}>
            需要整改
          </SectionTitle>
          <Card className="overflow-hidden p-0">
            {ISSUES.map((issue) => (
              <div key={issue.title} className="flex items-start gap-3 border-b border-[#EDF2EF] px-4 py-3.5 last:border-b-0">
                <span className="mt-0.5 grid size-9 shrink-0 place-items-center rounded-xl bg-[#FFF2F0] text-[#B44230]">
                  <CircleAlert className="size-4" />
                </span>
                <div className="min-w-0 flex-1">
                  <p className="text-[13px] font-semibold leading-snug">{issue.title}</p>
                  <p className="mt-1 text-[11px] text-muted-foreground">
                    {issue.owner} · {issue.due}
                  </p>
                </div>
                <Button size="sm" variant="outline" className="shrink-0" onClick={() => showToast(`查看整改：${issue.title}`)}>
                  查看
                </Button>
              </div>
            ))}
          </Card>
          <div className="flex flex-wrap items-center gap-x-1 gap-y-1 px-0.5 text-[11px] text-muted-foreground">
            <span>状态：待整改</span>
            <ArrowRight className="size-3" />
            <span>已整改待复查</span>
            <ArrowRight className="size-3" />
            <span>已关闭 / 退回</span>
          </div>
          <p className="px-0.5 text-[11px] leading-relaxed text-muted-foreground">
            处理中不自动关闭；关闭必须有复查说明；照片类问题补整改后证据；跨日未关闭继续保留，交班指定接手人。
          </p>
        </section>

        <Note tone="gap">
          <b className="font-semibold">当前边界：</b>AI 照片判断未接入，本页仅人工确认；V6 巡检预览无后端、无私有图片持久化。没有真实相机/后端时不显示“已巡检 / 已合格”。
        </Note>

        <Button variant="outline" className="w-full" onClick={() => showToast("打开每日必做说明（演示）")}>
          <ListChecks />
          查看六项每日必做
        </Button>
      </div>
    </>
  )
}
