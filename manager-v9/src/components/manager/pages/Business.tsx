import {
  ArrowRight,
  BadgeCheck,
  ChevronRight,
  ClipboardList,
  Clock3,
  Package,
  ShieldCheck,
  Sparkles,
  UsersRound,
} from "lucide-react"

import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Card } from "@/components/ui/card"
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs"
import { Note, SectionTitle, TopBar } from "@/components/manager/shared"

const KPIS = [
  { value: "¥186,420", label: "本月实收", note: "环比 +8.2% · 演示" },
  { value: "1,168", label: "到店人次", note: "11-01 至 12-16 · 演示" },
  { value: "¥159.6", label: "客单价", note: "实收 / 到店人次 · 演示" },
  { value: "61%", label: "会员复购", note: "近 90 天 · 演示" },
]

const REVENUE_MIX = [
  { name: "招牌草本泡", value: 32 },
  { name: "足部精修", value: 26 },
  { name: "局部推拿", value: 18 },
  { name: "SPA / 头疗", value: 14 },
  { name: "采耳 / 其他", value: 10 },
]

const GOODS_PREREQS = [
  "商品 / SKU 主数据",
  "期初库存与本店安全库存",
  "销售扣减 / 内部领用登记",
  "调拨 / 损耗登记",
  "采购申请 → 审批 → 收货 → 入库",
]

const STAFF = [
  { name: "小林", initial: "林", role: "技师", tags: ["招牌草本泡", "局部推拿"], note: "本周带教 1 次" },
  { name: "小周", initial: "周", role: "技师", tags: ["足部精修", "局部推拿"], note: "本周带教 1 次" },
  { name: "小唐", initial: "唐", role: "技师 · 新人", tags: ["肩颈复训中"], note: "带教：林老师" },
  { name: "林老师", initial: "林", role: "带教", tags: ["技术带教"], note: "今日 1 项带教" },
  { name: "小陈", initial: "陈", role: "前台", tags: ["顾客接待"], note: "会议决议 1 项待转任务" },
]

function RevenueTab({ showToast }: { showToast: (message: string) => void }) {
  return (
    <div className="space-y-5">
      <div className="grid grid-cols-2 gap-3">
        {KPIS.map((kpi) => (
          <Card key={kpi.label} className="p-4">
            <p className="text-[11px] text-muted-foreground">{kpi.label}</p>
            <p className="mt-1.5 text-[23px] font-semibold leading-none tracking-[-0.03em] tabular-nums">{kpi.value}</p>
            <p className="mt-2 text-[10px] leading-relaxed text-muted-foreground">{kpi.note}</p>
          </Card>
        ))}
      </div>

      <Card className="relative overflow-hidden border-[#E8D9BD] bg-gradient-to-br from-[#FFFBF4] via-white to-white p-5 shadow-card">
        <div className="flex items-center justify-between">
          <Badge variant="gold" className="gap-1 px-2.5 py-1 text-[11px]">
            <Sparkles className="size-3.5" />
            AI 经营诊断
          </Badge>
          <span className="text-[11px] text-muted-foreground">目标态 · 演示</span>
        </div>
        <h2 className="mt-3.5 text-[18px] font-semibold leading-snug tracking-[-0.01em]">会员消费归属 30.0%，顾客级判断受限</h2>
        <p className="mt-1.5 text-[12px] leading-relaxed text-muted-foreground">
          两店中仅 30.0% / 24.7% 的消费单能明确归属到个人，团购身份样本不足。建议先把身份归属补上，再扩大 AI 顾客级建议；现阶段不做“顾客要流失”这类强结论。
        </p>
        <div className="mt-3 rounded-xl bg-white/70 px-3 py-2.5 text-[11px] leading-relaxed text-[#725323]">
          依据：两店 2026-12-14 核对 · 严格匹配支付 178 / 30 · 可明确归属 154 / 19
        </div>
        <div className="mt-4 flex flex-wrap gap-2">
          <Button size="sm" variant="outline" onClick={() => showToast("数据缺口：归属、身份合并、渠道样本")}>
            看数据缺口
          </Button>
          <Button size="sm" variant="ghost" onClick={() => showToast("打开经营口径（演示）")}>
            经营口径
            <ArrowRight />
          </Button>
        </div>
      </Card>

      <section className="space-y-2.5">
        <SectionTitle action="明细 ›" onAction={() => showToast("项目营收明细（演示）")}>项目营收结构</SectionTitle>
        <Card className="p-4">
          <div className="space-y-3">
            {REVENUE_MIX.map((item) => (
              <div key={item.name} className="flex items-center gap-3">
                <span className="w-[86px] shrink-0 text-[11px] text-muted-foreground">{item.name}</span>
                <div className="h-2 flex-1 overflow-hidden rounded-full bg-[#EEF3F0]">
                  <div className="h-full rounded-full bg-primary" style={{ width: `${(item.value / 32) * 100}%` }} />
                </div>
                <span className="w-9 shrink-0 text-right text-[11px] font-semibold tabular-nums">{item.value}%</span>
              </div>
            ))}
          </div>
          <p className="mt-3 text-[10px] text-muted-foreground">演示数据 · 口径：本店已结账单实收占比</p>
        </Card>
      </section>

      <section className="space-y-2.5">
        <SectionTitle>口径与缺口</SectionTitle>
        <Card className="divide-y divide-[#EDF2EF] p-0">
          {[
            ["已纳入", "本店已结账单：实收、到店人次、项目结构（演示）"],
            ["未接入", "成本、利润、财务账套；本页不估算利润"],
            ["暂不判断", "渠道质量：团购/渠道身份样本不足"],
          ].map(([label, text]) => (
            <div key={label} className="flex gap-3 px-4 py-3 text-[12px]">
              <span className="w-14 shrink-0 text-[11px] text-muted-foreground">{label}</span>
              <span className="leading-relaxed">{text}</span>
            </div>
          ))}
        </Card>
      </section>

      <Note tone="gap">
        演示数据，不是经营结论。真实指标必须带业务日、数据截止时间和口径；成本/财务接入前不补猜、不编利润。
      </Note>
    </div>
  )
}

function GoodsTab({ showToast }: { showToast: (message: string) => void }) {
  return (
    <div className="space-y-5">
      <Card className="border-[#E8D9BD] bg-gradient-to-br from-[#FFFBF4] via-white to-white p-5">
        <div className="flex items-center justify-between">
          <Badge variant="gold" className="gap-1 px-2.5 py-1 text-[11px]">
            <Package className="size-3.5" />
            货品 · 待接入
          </Badge>
          <span className="text-[11px] text-muted-foreground">目标态</span>
        </div>
        <h2 className="mt-3.5 text-[18px] font-semibold leading-snug tracking-[-0.01em]">货品数据尚未接入</h2>
        <p className="mt-1.5 text-[12px] leading-relaxed text-muted-foreground">
          当前没有完整的 SKU、期初库存、领用/调拨/损耗、采购入库数据；自动盘点与 AI 库存预测暂不能上线。这里不显示假库存、假差异。
        </p>
        <Button size="sm" variant="outline" className="mt-4" onClick={() => showToast("已记录：补充货品基础数据（演示）")}>
          记录数据需求
          <ClipboardList />
        </Button>
      </Card>

      <section className="space-y-2.5">
        <SectionTitle count={GOODS_PREREQS.length}>接入前置条件</SectionTitle>
        <Card className="overflow-hidden p-0">
          {GOODS_PREREQS.map((item) => (
            <div key={item} className="flex items-center gap-3 border-b border-[#EDF2EF] px-4 py-3 last:border-b-0">
              <span className="grid size-7 shrink-0 place-items-center rounded-lg bg-[#F1F6F3] text-[11px] font-semibold text-muted-foreground">
                <Clock3 className="size-3.5" />
              </span>
              <span className="min-w-0 flex-1 text-[12px] font-medium">{item}</span>
              <Badge variant="warn">待补</Badge>
            </div>
          ))}
        </Card>
      </section>

      <section className="space-y-2.5">
        <SectionTitle>接入后形态</SectionTitle>
        <Card className="overflow-hidden p-0">
          {[
            ["低库存 / AI 采购草稿", "依据库存、耗用、在途生成草稿；仍需审批，不自动下单/付款。"],
            ["自动盘点 / 差异复核", "系统按销售、领用、调拨、损耗计算；人工只复核差异。"],
            ["收货 / 入库", "无审批不下单，无收货不入库；差异留痕。"],
          ].map(([title, desc]) => (
            <div key={title} className="flex gap-3 border-b border-[#EDF2EF] px-4 py-3 last:border-b-0">
              <span className="mt-0.5 size-1.5 shrink-0 rounded-full bg-[#C9A768]" />
              <div>
                <p className="text-[12px] font-semibold">{title}</p>
                <p className="mt-0.5 text-[11px] leading-relaxed text-muted-foreground">{desc}</p>
              </div>
            </div>
          ))}
        </Card>
      </section>

      <Note>
        货品不是项目/商品：项目面向顾客可售，耗材/货品是店内库存、采购、盘点对象；沿用现有项目/商品契约，不混用。
      </Note>
    </div>
  )
}

function StaffTab({ showToast }: { showToast: (message: string) => void }) {
  return (
    <div className="space-y-5">
      <Card className="border-[#D7E8DC] bg-gradient-to-br from-[#F1FAF4] via-white to-white p-5">
        <div className="flex items-center justify-between">
          <Badge variant="default" className="gap-1 px-2.5 py-1 text-[11px]">
            <UsersRound className="size-3.5" />
            员工 · 人
          </Badge>
          <span className="text-[11px] text-muted-foreground">本店 7 人（演示）</span>
        </div>
        <h2 className="mt-3.5 text-[18px] font-semibold leading-snug tracking-[-0.01em]">能力、带教与复训</h2>
        <p className="mt-1.5 text-[12px] leading-relaxed text-muted-foreground">
          店长端看员工能力与带教跟进；不做当班、排班、考勤，不以单次 AI 评分自动处罚。
        </p>
      </Card>

      <section className="space-y-2.5">
        <SectionTitle count={STAFF.length}>本店员工</SectionTitle>
        <Card className="overflow-hidden p-0">
          {STAFF.map((person) => (
            <button
              key={person.name}
              type="button"
              onClick={() => showToast(`查看 ${person.name} · 能力与带教（演示）`)}
              className="flex w-full items-center gap-3 border-b border-[#EDF2EF] px-4 py-3.5 text-left last:border-b-0 hover:bg-[#FBFDFC]"
            >
              <span className="grid size-10 shrink-0 place-items-center rounded-full bg-[#E6F1EB] text-[14px] font-semibold text-secondary-foreground">
                {person.initial}
              </span>
              <span className="min-w-0 flex-1">
                <span className="flex items-center gap-1.5">
                  <span className="text-[14px] font-semibold">{person.name}</span>
                  <span className="text-[11px] text-muted-foreground">{person.role}</span>
                </span>
                <span className="mt-1.5 flex flex-wrap gap-1">
                  {person.tags.map((tag) => (
                    <span key={tag} className="rounded-[4px] bg-secondary px-1.5 py-0.5 text-[9px] font-medium text-secondary-foreground">
                      {tag}
                    </span>
                  ))}
                </span>
                <span className="mt-1 block text-[10px] text-muted-foreground">{person.note}</span>
              </span>
              <ChevronRight className="size-4 shrink-0 text-[#A6B7AE]" />
            </button>
          ))}
        </Card>
      </section>

      <section className="space-y-2.5">
        <SectionTitle count={2}>今日带教</SectionTitle>
        <Card className="overflow-hidden p-0">
          <div className="flex items-start gap-3 border-b border-[#EDF2EF] px-4 py-3.5">
            <span className="mt-0.5 grid size-9 shrink-0 place-items-center rounded-xl bg-[#FFF8E8] text-[#8A5200]">
              <Clock3 className="size-4" />
            </span>
            <div className="min-w-0 flex-1">
              <p className="text-[13px] font-semibold">新人小唐 · 肩颈手法复训</p>
              <p className="mt-1 text-[11px] text-muted-foreground">带教 林老师 · 今天 15:00 · 待开始</p>
            </div>
            <Button size="sm" variant="outline" onClick={() => showToast("打开带教记录（演示）")}>
              查看
            </Button>
          </div>
          <div className="flex items-start gap-3 px-4 py-3.5">
            <span className="mt-0.5 grid size-9 shrink-0 place-items-center rounded-xl bg-secondary text-secondary-foreground">
              <BadgeCheck className="size-4" />
            </span>
            <div className="min-w-0 flex-1">
              <p className="text-[13px] font-semibold">服务意识短训</p>
              <p className="mt-1 text-[11px] text-muted-foreground">今日 09:40 已完成 · 2 人参加</p>
            </div>
            <Button size="sm" variant="ghost" onClick={() => showToast("查看短训记录（演示）")}>
              查看
            </Button>
          </div>
        </Card>
      </section>

      <div className="flex items-start gap-2 px-0.5 text-[11px] leading-relaxed text-muted-foreground">
        <ShieldCheck className="mt-0.5 size-3.5 shrink-0 text-primary" />
        <span>技术能力由具备资格的人现场观察；AI 不自动授予技术资格，不自动记处分；员工可申诉、可审计。</span>
      </div>

      <Note>
        演示数据。门店只展示本店绑定员工；员工账号管理、角色与主数据在总部/管理员侧；本页不出现排班、考勤、当班。
      </Note>
    </div>
  )
}

export function BusinessPage({
  onAI,
  onMore,
  showToast,
}: {
  onAI: () => void
  onMore: () => void
  showToast: (message: string) => void
}) {
  return (
    <>
      <TopBar
        eyebrow="经营"
        title="经营"
        meta="紫薇壹号店 · 12月16日 · 演示数据 · 数据截至 11:17"
        onAI={onAI}
        onMore={onMore}
      />
      <div className="flex-1 space-y-5 px-5 pb-6 pt-5">
        <Tabs defaultValue="revenue" className="gap-5">
          <TabsList className="grid w-full grid-cols-3">
            <TabsTrigger value="revenue">营收</TabsTrigger>
            <TabsTrigger value="goods">货品</TabsTrigger>
            <TabsTrigger value="staff">员工</TabsTrigger>
          </TabsList>
          <TabsContent value="revenue">
            <RevenueTab showToast={showToast} />
          </TabsContent>
          <TabsContent value="goods">
            <GoodsTab showToast={showToast} />
          </TabsContent>
          <TabsContent value="staff">
            <StaffTab showToast={showToast} />
          </TabsContent>
        </Tabs>
      </div>
    </>
  )
}
