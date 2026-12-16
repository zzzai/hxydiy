// 会员经营闭环 UI 演示数据（2026-12-16）
// 会员类型对齐线上会员口径：年卡（年度会员：会员周期 + 年度赠送权益）/ 储值卡（储值总额、已消费、余额）。
// 说明：线上年度会员每个周期有一次赠送权益、可按会员价消费；本文件金额/次数/到期日均为演示。
// 闭环逻辑：会员类型与余额 → 消费记录 → 服务偏好/服务记录 → 授权后的身体数据 → AI 分析
//          → 是否需要跟进 → 跟进策略 → 渠道 → AI 话术 → 人工记录结果。
// 报告风险只作到店服务参考，不决定是否跟进，不用于营销/定价；未授权/过期不引用报告。

export type MemberCardKind = "annual" | "stored"

export type MemberStory = {
  card: {
    kind: MemberCardKind
    typeLabel: string
    planName: string
    expiry: string
    summary: string
    primary: { label: string; value: string }
    metrics: { label: string; value: string; hint?: string }[]
    note: string
  }
  consumption: {
    date: string
    title: string
    detail: string
    amount: string
    method: "年卡会员价" | "年卡权益" | "储值卡" | "到店付"
  }[]
  followup: {
    need: "建议跟进" | "先观察"
    decision: string
    points: { label: string; text: string }[]
    strategy: {
      timing: string
      channel: string
      approach: string
      avoid: string
    }
    evidence: string
  }
}

export const MEMBER_STORY: Record<string, MemberStory> = {
  zhang: {
    card: {
      kind: "annual",
      typeLabel: "年卡",
      planName: "年度会员",
      expiry: "有效期至 2027-05-20",
      summary: "年卡 · 年度赠送权益 1 次可用",
      primary: { label: "年度赠送权益", value: "1 次可用" },
      metrics: [
        { label: "会员周期", value: "生效中", hint: "年度会员" },
        { label: "年度权益", value: "1 次", hint: "本周期赠送" },
        { label: "已核销", value: "0 次", hint: "本周期" },
      ],
      note: "年卡不储值：年度会员周期内享会员价，本周期赠送权益 1 次可用。到期、续费与权益核销以会员卡和审计记录为准（演示）。",
    },
    consumption: [
      { date: "11-16", title: "招牌草本泡 · 90 分钟", detail: "小林 · 年卡会员价 · 加项 ¥0", amount: "¥89", method: "年卡会员价" },
      { date: "10-19", title: "足部精修", detail: "小周 · 到店另付 · 未用赠送权益", amount: "¥128", method: "到店付" },
      { date: "09-21", title: "招牌草本泡 · 90 分钟", detail: "小林 · 年卡会员价 · 加项 ¥0", amount: "¥89", method: "年卡会员价" },
    ],
    followup: {
      need: "建议跟进",
      decision: "本周轻回访 · 不推高客单",
      points: [
        { label: "时机", text: "上次到店 11-16，距今约 30 天；常见周期约 28 天，到了轻问候的时点。" },
        { label: "权益", text: "年卡有效，年度赠送权益 1 次可用；回访可自然聊下次安排，不催核销、不自动续费。" },
        { label: "服务参考", text: "已授权报告提示睡眠、肩颈 2 项轻风险（1 项待核实）；只在到店服务前参考，不是诊断，不写进电话话术。" },
      ],
      strategy: {
        timing: "本周内 · 顾客偏好晚间时段",
        channel: "电话 或 到店当面沟通（当前回访联系授权内）",
        approach: "先问上次体验和近期想放松的地方，再约下次；轻回访，不推高客单。",
        avoid: "不自动发消息/拨号；电话不报报告病名、不承诺疗效；不以风险推销、不自动续费或催核销。",
      },
      evidence:
        "依据：上次到店 11-16 · 到店 8 次 · 年卡有效 · 年度赠送权益 1 次可用 · 偏好 晚间/力度适中 · 已授权报告（1 项待核实）。报告提示不是诊断。",
    },
  },
  zhao: {
    card: {
      kind: "stored",
      typeLabel: "储值卡",
      planName: "会员储值卡",
      expiry: "卡有效期至 2026-12-22",
      summary: "储值卡 · 余额 ¥5,200",
      primary: { label: "储值余额", value: "¥5,200" },
      metrics: [
        { label: "储值总额", value: "¥6,000", hint: "累计充值" },
        { label: "已消费", value: "¥800", hint: "演示" },
        { label: "储值余额", value: "¥5,200", hint: "可用余额" },
      ],
      note: "储值卡有余额：储值 ¥6,000、已消费 ¥800、剩余 ¥5,200。余额消费与到期处理以会员卡和消费流水为准（演示）；不自动续卡。",
    },
    consumption: [
      { date: "12-11", title: "足部精修", detail: "小周 · 储值卡扣款 · 消费后余额 ¥5,200", amount: "−¥168", method: "储值卡" },
      { date: "11-20", title: "招牌草本泡 · 90 分钟", detail: "小林 · 储值卡扣款 · 消费后余额 ¥5,368", amount: "−¥178", method: "储值卡" },
      { date: "10-30", title: "局部推拿", detail: "小周 · 储值卡扣款 · 消费后余额 ¥5,546", amount: "−¥128", method: "储值卡" },
    ],
    followup: {
      need: "建议跟进",
      decision: "本周提醒卡到期 · 不自动续卡",
      points: [
        { label: "卡权益", text: "储值卡 12-22 到期，余额 ¥5,200；本周适合由前台/店长提醒到期与余额处理方式。" },
        { label: "到店", text: "最近 12-11 到店，仍活跃；有一条 4 星反馈“安排说明还需更清楚”，到店当面沟通比电话更能一并确认。" },
        { label: "身体数据", text: "未获服务参考授权：本段分析不使用任何报告信息，也不在提醒中提及健康。" },
      ],
      strategy: {
        timing: "本周内 · 到期前 7 天",
        channel: "电话 或 到店当面沟通（当前回访联系授权内）",
        approach: "先提醒卡到期与余额处理方式，询问是否方便到店；可帮顾客核对余额，不自动续卡或扣款。",
        avoid: "不自动续卡、不自动营销；未授权不显示或引用报告；不把到期提醒说成健康风险。",
      },
      evidence: "依据：储值卡余额 ¥5,200 · 12-22 到期 · 最近到店 12-11 · 4 星反馈 1 条 · 无服务参考授权。金额/到期为演示。",
    },
  },
  wang: {
    card: {
      kind: "annual",
      typeLabel: "年卡",
      planName: "年度会员",
      expiry: "有效期至 2027-01-31",
      summary: "年卡 · 年度赠送权益 1 次可用",
      primary: { label: "年度赠送权益", value: "1 次可用" },
      metrics: [
        { label: "会员周期", value: "生效中", hint: "年度会员" },
        { label: "年度权益", value: "1 次", hint: "本周期赠送" },
        { label: "已核销", value: "0 次", hint: "本周期" },
      ],
      note: "年卡不储值：年度会员周期内享会员价，本周期赠送权益 1 次可用。到期与权益核销以会员卡为准（演示）。",
    },
    consumption: [
      { date: "11-02", title: "局部推拿", detail: "小周 · 年卡会员价", amount: "¥128", method: "年卡会员价" },
      { date: "10-05", title: "采耳", detail: "小林 · 到店另付 · 未用赠送权益", amount: "¥68", method: "到店付" },
      { date: "09-08", title: "局部推拿", detail: "小周 · 年卡会员价", amount: "¥128", method: "年卡会员价" },
    ],
    followup: {
      need: "建议跟进",
      decision: "先了解原因 · 轻回访，不急着续费",
      points: [
        { label: "时机", text: "已 44 天未到店，超过常见周期约 30 天；先了解原因比直接推销更合适。" },
        { label: "权益", text: "年卡有效，年度赠送权益 1 次可用；先确认是否方便再来，不催核销、不自动推续费。" },
        { label: "身体数据", text: "服务参考授权已到期：不引用报告，先问顾客最近感受与需求。" },
      ],
      strategy: {
        timing: "本周内 · 先轻回访，不设定硬性邀约",
        channel: "电话 或 到店当面沟通（当前回访联系授权内）",
        approach: "先问上次体验与近期需求，听原因；有需要再约时间，不推高客单。",
        avoid: "不自动发消息/拨号；不诊断、不以报告风险推销、不自动续费或催核销；不追问与本次服务无关的私事。",
      },
      evidence: "依据：上次到店 11-02 · 距今 44 天 · 到店 3 次 · 年卡有效 · 年度赠送权益 1 次可用 · 无有效服务参考授权。",
    },
  },
}
