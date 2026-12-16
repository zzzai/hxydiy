// 体质检测 UI 预览数据（2026-12-16）
// 口径来自本轮调研：线上 /me/tcm-reports 只对顾客本人开放；14 项风险字段仅存在于 V17–V25 预览。
// 这里的风险聚合、体质分、AI 摘要全部是固定演示数据，不代表生产统计或医学结论。
// 经营层只展示聚合；会员层必须显示授权状态，未授权 / 过期不返回任何报告内容。

export type WellnessConsent = "active" | "none" | "expired"
export type WellnessRiskLevel = "正常" | "轻风险" | "中风险" | "待核实"

export type WellnessRiskName = {
  code: string
  name: string
}

export const WELLNESS_RISK_NAMES: WellnessRiskName[] = [
  { code: "sleepProblems", name: "睡眠问题" },
  { code: "stress", name: "疲劳/压力" },
  { code: "immunity", name: "免疫力" },
  { code: "renalHypofunction", name: "肾功能不足" },
  { code: "coronaryHeartDisease", name: "心梗/冠心病" },
  { code: "anxiety", name: "焦虑" },
  { code: "depression", name: "抑郁" },
  { code: "gastritis", name: "胃炎" },
  { code: "gastrodymosis", name: "胃动力不足" },
  { code: "acutePharyngitis", name: "急性咽炎" },
  { code: "chronicPharyngitis", name: "慢性咽炎/咳嗽" },
  { code: "cervicalSpondylosis", name: "颈椎病" },
  { code: "insufficientBloodSupply", name: "脑供血不足" },
  { code: "gynecology", name: "女性[妇科炎症]" },
]

// 聚合风险计数：按报告计、可多项；全部为演示聚合。
const RISK_COUNTS: Record<string, { light: number; medium: number }> = {
  sleepProblems: { light: 14, medium: 2 },
  stress: { light: 10, medium: 1 },
  immunity: { light: 4, medium: 0 },
  renalHypofunction: { light: 2, medium: 0 },
  coronaryHeartDisease: { light: 1, medium: 0 },
  anxiety: { light: 4, medium: 1 },
  depression: { light: 1, medium: 0 },
  gastritis: { light: 2, medium: 1 },
  gastrodymosis: { light: 4, medium: 0 },
  acutePharyngitis: { light: 1, medium: 0 },
  chronicPharyngitis: { light: 3, medium: 0 },
  cervicalSpondylosis: { light: 8, medium: 1 },
  insufficientBloodSupply: { light: 2, medium: 1 },
  gynecology: { light: 2, medium: 0 },
}

export const WELLNESS_OVERVIEW = {
  asOf: "2026-12-14",
  period: "2026-09-19 — 2026-12-13",
  reportCount: 72,
  twoStoreTotal: 82,
  twoStoreByStore: "紫薇 72 · 华富 10",
  dedupCount: null,
  coverage: null,
  attribution: "30.0% / 24.7%",
  unresolvedReports: 4,
  riskRows: WELLNESS_RISK_NAMES.map((item) => ({
    ...item,
    ...RISK_COUNTS[item.code],
    total: RISK_COUNTS[item.code].light + RISK_COUNTS[item.code].medium,
  })).sort((a, b) => b.total - a.total),
}

export const WELLNESS_FLAGGED_TOTAL = WELLNESS_OVERVIEW.riskRows.reduce((sum, row) => sum + row.total, 0)
export const WELLNESS_LIGHT_TOTAL = WELLNESS_OVERVIEW.riskRows.reduce((sum, row) => sum + row.light, 0)
export const WELLNESS_MEDIUM_TOTAL = WELLNESS_OVERVIEW.riskRows.reduce((sum, row) => sum + row.medium, 0)

export type MemberWellness =
  | {
      consent: "active"
      grantedAt: string
      expiresAt: string
      reportDate: string
      source: string
      reportCode: string
      risks: { code: string; name: string; level: WellnessRiskLevel; reason?: string }[]
      aiRef: { kicker: string; lead: string; question: string; evidence: string; boundary: string }
    }
  | { consent: "none" }
  | { consent: "expired"; expiredAt: string }

// 会员授权与报告：只给 UI 预览使用；不接真实接口，不包含真实顾客数据。
export const MEMBER_WELLNESS: Record<string, MemberWellness> = {
  zhang: {
    consent: "active",
    grantedAt: "2026-11-29",
    expiresAt: "2027-11-29",
    reportDate: "2026-11-28",
    source: "检测方报告 · TCM",
    reportCode: "DR-1128-07",
    risks: WELLNESS_RISK_NAMES.map((item) => {
      if (item.code === "sleepProblems" || item.code === "cervicalSpondylosis") {
        return { ...item, level: "轻风险" as const }
      }
      if (item.code === "stress") {
        return { ...item, level: "待核实" as const, reason: "报告缺该项，不当正常" }
      }
      return { ...item, level: "正常" as const }
    }),
    aiRef: {
      kicker: "服务前，先问一句",
      lead: "这份报告提示睡眠和肩颈两项轻风险；先听顾客今天的感觉，不据此调整力度或加项。",
      question: "今晚睡得怎么样？肩颈有没有哪一处不太舒服？",
      evidence: "依据：2026-11-28 报告 · 睡眠问题（轻风险）· 颈椎病（轻风险）· 11 项正常 · 1 项待核实",
      boundary: "报告提示不是诊断，也不能替代医疗评估；先按顾客当场感受与门店规范服务。",
    },
  },
  zhao: { consent: "none" },
  wang: { consent: "expired", expiredAt: "2026-12-01" },
}

// AI 回访草稿：只用服务事实/偏好/约定，不引用报告病名；渠道只展示当前获准的两条。
export type ReturnScript = {
  due: string
  channels: string[]
  opening: string
  question: string
  evidence: string
}

export const RETURN_SCRIPTS: Record<string, ReturnScript> = {
  zhang: {
    due: "回访约定 · 12-16 18:00 前",
    channels: ["电话", "到店当面沟通"],
    opening: "张女士您好，我是紫薇壹号店的周店长。上次 11-16 的草本泡还舒服吗？最近有没有哪一处特别想放松？",
    question: "这周如果想过来，我帮您留晚间时段，您看哪天方便？",
    evidence: "上次到店 11-16 · 招牌草本泡 · 偏好 晚间时段 / 力度适中 · 当前回访联系授权有效（电话/到店）",
  },
  zhao: {
    due: "会员卡 12-22 到期 · 建议本周提醒",
    channels: ["电话", "到店当面沟通"],
    opening: "赵敏您好，我是紫薇壹号店的周店长。您的会员卡 12-22 到期，想和您确认一下后续安排，看哪天方便到店。",
    question: "余额和到期方式，您想先了解哪一项？到店时我再帮您核对。",
    evidence: "会员卡到期 12-22 · 余额 ¥5,200 · 最近到店 12-11 · 当前回访联系授权有效（电话/到店）",
  },
  wang: {
    due: "沉睡 44 天 · 先了解原因",
    channels: ["电话", "到店当面沟通"],
    opening: "王女士您好，我是紫薇壹号店的周店长。上次 11-02 的局部推拿之后，最近肩颈和腰背还好吗？想听听您的感受。",
    question: "最近有没有哪里不舒服，或者有什么想调整的？不着急，按您方便的时间来。",
    evidence: "上次到店 11-02 · 局部推拿 · 年卡有效 · 年度赠送权益 1 次可用 · 当前回访联系授权有效（电话/到店）",
  },
}
