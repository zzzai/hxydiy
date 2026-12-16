// 参考线上当前店长端「门店 → 区域巡检」（https://diy.hexiaoyue.com/technician/store，2026-12-16 截图）
// 以及线上 bundle：ManagerDailyOpsView / 区域巡检（12 个拍摄点，每处 1~3 张，公共区域 + SPA 房，AI 审核）。
// 公共区域 8 个名称与分组来自线上截图；SPA 房 4 间为演示占位名称（接口按门店配置读取，截图未露出）。
// 现有线上端已有 AI 审核（inspection_ai_enabled；结论：通过 / 需整改 / 需补拍）；本实验室按同一语义演示。

export type AreaGroup = "public" | "spa"
export type AreaTone = "blue" | "gold" | "green"
export type AreaVerdict = "pass" | "fix" | "retake"

export type InspectionArea = {
  key: string
  label: string
  char: string
  tone: AreaTone
  group: AreaGroup
  done: boolean
  verdict: AreaVerdict | null
  result: string
  focusTitle: string
  focus: string
}

export const INSPECTION_AREAS: InspectionArea[] = [
  {
    key: "restroom",
    label: "卫生间",
    char: "卫",
    tone: "blue",
    group: "public",
    done: true,
    verdict: "pass",
    result: "AI 审核 · 通过",
    focusTitle: "卫生间",
    focus: "拍到台面、镜面、地面与垃圾桶周边；看可见污渍、水渍、遗留物。",
  },
  {
    key: "water_room",
    label: "打水房",
    char: "水",
    tone: "blue",
    group: "public",
    done: false,
    verdict: null,
    result: "待拍",
    focusTitle: "打水房",
    focus: "拍到饮水设备、台面与地面；看积水、杂物和摆放。",
  },
  {
    key: "cashier",
    label: "收银台",
    char: "收",
    tone: "gold",
    group: "public",
    done: false,
    verdict: null,
    result: "待拍",
    focusTitle: "收银台",
    focus: "拍到收银台面、设备与周边；看杂物、遮挡和遗留物。",
  },
  {
    key: "rest_area",
    label: "休息区",
    char: "休",
    tone: "green",
    group: "public",
    done: false,
    verdict: null,
    result: "待拍",
    focusTitle: "休息区",
    focus: "拍到座椅、桌面与地面；看遗留物、污渍和水渍。",
  },
  {
    key: "foot_area",
    label: "足疗区",
    char: "足",
    tone: "green",
    group: "public",
    done: true,
    verdict: "fix",
    result: "AI 审核 · 需整改",
    focusTitle: "足疗区 · 3 号沙发",
    focus: "拍到座面、靠垫和脚边地面；看遗留物、污渍、水渍。镜头避开顾客，只拍空出的服务位。",
  },
  {
    key: "herb_room",
    label: "煮药区",
    char: "药",
    tone: "gold",
    group: "public",
    done: false,
    verdict: null,
    result: "待拍",
    focusTitle: "煮药区",
    focus: "拍到操作台、器具与地面；看台面杂物、积水与摆放。",
  },
  {
    key: "warehouse",
    label: "仓库",
    char: "仓",
    tone: "blue",
    group: "public",
    done: false,
    verdict: null,
    result: "待拍",
    focusTitle: "仓库",
    focus: "拍到货架、通道与地面；看杂物、遮挡与明显污渍。",
  },
  {
    key: "shower_room",
    label: "淋浴间",
    char: "浴",
    tone: "green",
    group: "public",
    done: false,
    verdict: null,
    result: "待拍",
    focusTitle: "淋浴间",
    focus: "拍到地面、墙面与排水口周边；看积水、污渍与遗留物。",
  },
  {
    key: "spa_1",
    label: "SPA 房 1",
    char: "S1",
    tone: "gold",
    group: "spa",
    done: false,
    verdict: null,
    result: "待拍",
    focusTitle: "SPA 房 1",
    focus: "拍到床面、靠垫与脚边地面；看遗留物、污渍和水渍。",
  },
  {
    key: "spa_2",
    label: "SPA 房 2",
    char: "S2",
    tone: "gold",
    group: "spa",
    done: false,
    verdict: null,
    result: "待拍",
    focusTitle: "SPA 房 2",
    focus: "拍到床面、靠垫与脚边地面；看遗留物、污渍和水渍。",
  },
  {
    key: "spa_3",
    label: "SPA 房 3",
    char: "S3",
    tone: "gold",
    group: "spa",
    done: false,
    verdict: null,
    result: "待拍",
    focusTitle: "SPA 房 3",
    focus: "拍到床面、靠垫与脚边地面；看遗留物、污渍和水渍。",
  },
  {
    key: "spa_4",
    label: "SPA 房 4",
    char: "S4",
    tone: "gold",
    group: "spa",
    done: false,
    verdict: null,
    result: "待拍",
    focusTitle: "SPA 房 4",
    focus: "拍到床面、靠垫与脚边地面；看遗留物、污渍和水渍。",
  },
]

export const AREA_TONE: Record<AreaTone, string> = {
  blue: "bg-[#EBF2F8] text-[#2F6B94]",
  gold: "bg-[#FBF0DE] text-[#B07A2E]",
  green: "bg-[#E6F1E9] text-[#197A3B]",
}

export const PUBLIC_AREAS = INSPECTION_AREAS.filter((area) => area.group === "public")
export const SPA_AREAS = INSPECTION_AREAS.filter((area) => area.group === "spa")
export const DONE_AREAS = INSPECTION_AREAS.filter((area) => area.done).length
