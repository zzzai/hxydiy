import { useState } from "react"
import {
  ArrowRight,
  BedDouble,
  Check,
  Droplets,
  Ear,
  Hand,
  Minus,
  Package,
  Plus,
  ShoppingCart,
  Sparkles,
  SprayCan,
  Store,
  Truck,
} from "lucide-react"

import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog"
import { CSection, CTabs, Pill, SoftNote } from "@/components/manager/c/CShell"
import { useCState } from "@/components/manager/c/CSessionState"

type GoodsCategory = "床品布草" | "泡脚耗材" | "推拿用品" | "清洁消毒" | "器具耗材"
type CategoryFilter = "全部" | GoodsCategory
type GoodsSub = "shelf" | "orders" | "stock"
type Delivery = "ship" | "pickup"

type GoodsItem = {
  id: string
  name: string
  spec: string
  unit: string
  price: number
  category: GoodsCategory
  stock: number
  low?: boolean
  icon: typeof Package
  iconClass: string
}

type Order = {
  id: string
  summary: string
  total: number
  delivery: Delivery
  status: string
  tone: "gold" | "blue" | "green"
  time: string
  pickupCode?: string
}

const CATEGORIES: CategoryFilter[] = ["全部", "床品布草", "泡脚耗材", "推拿用品", "清洁消毒", "器具耗材"]
const GOODS_TABS: { key: GoodsSub; label: string }[] = [
  { key: "shelf", label: "采购货架" },
  { key: "orders", label: "采购单" },
  { key: "stock", label: "库存盘点" },
]

const GOODS_ITEMS: GoodsItem[] = [
  { id: "sheet", name: "一次性床单", spec: "60×180cm · 20 张/包", unit: "包", price: 16, category: "床品布草", stock: 18, low: true, icon: BedDouble, iconClass: "bg-[#EAF4EE] text-[#197A3B]" },
  { id: "slipper", name: "一次性拖鞋", spec: "加厚防滑 · 独立包装", unit: "双", price: 3.5, category: "床品布草", stock: 120, icon: BedDouble, iconClass: "bg-[#EAF4EE] text-[#197A3B]" },
  { id: "pillow", name: "一次性枕巾", spec: "50 张/包", unit: "包", price: 9, category: "床品布草", stock: 36, icon: BedDouble, iconClass: "bg-[#EAF4EE] text-[#197A3B]" },
  { id: "herb", name: "草本泡包", spec: "招牌草本泡 · 20 小包/袋", unit: "袋", price: 38, category: "泡脚耗材", stock: 26, low: true, icon: Droplets, iconClass: "bg-[#FBF0DE] text-[#B07A2E]" },
  { id: "footbag", name: "一次性泡脚袋", spec: "50 只/卷", unit: "卷", price: 12, category: "泡脚耗材", stock: 42, icon: Droplets, iconClass: "bg-[#FBF0DE] text-[#B07A2E]" },
  { id: "salt", name: "足浴盐", spec: "500g/罐", unit: "罐", price: 22, category: "泡脚耗材", stock: 28, icon: Droplets, iconClass: "bg-[#FBF0DE] text-[#B07A2E]" },
  { id: "oil", name: "按摩油", spec: "500ml · 清爽型", unit: "瓶", price: 42, category: "推拿用品", stock: 5, low: true, icon: Hand, iconClass: "bg-[#E8EFF8] text-[#2F6B94]" },
  { id: "balm", name: "按摩膏", spec: "300g/支", unit: "支", price: 36, category: "推拿用品", stock: 34, icon: Hand, iconClass: "bg-[#E8EFF8] text-[#2F6B94]" },
  { id: "wipes", name: "消毒湿巾", spec: "80 抽/桶", unit: "桶", price: 18, category: "清洁消毒", stock: 26, icon: SprayCan, iconClass: "bg-[#EDF6F0] text-[#2F7A56]" },
  { id: "alcohol", name: "75% 酒精", spec: "500ml/瓶", unit: "瓶", price: 12, category: "清洁消毒", stock: 32, icon: SprayCan, iconClass: "bg-[#EDF6F0] text-[#2F7A56]" },
  { id: "gloves", name: "一次性手套", spec: "100 只/盒", unit: "盒", price: 15, category: "清洁消毒", stock: 58, icon: SprayCan, iconClass: "bg-[#EDF6F0] text-[#2F7A56]" },
  { id: "earkit", name: "采耳工具包", spec: "一次性 · 10 件套", unit: "套", price: 68, category: "器具耗材", stock: 12, icon: Ear, iconClass: "bg-[#F4EEE5] text-[#8A6E42]" },
]

// AI 建议补货量：床单 30 包 + 草本泡包 30 袋 + 按摩油 12 瓶 = ¥2,124
const AI_RECOMMEND: Record<string, number> = { sheet: 30, herb: 30, oil: 12 }

const LOW_STOCK = [
  { name: "一次性床单", note: "耗材 · 床品", stock: "18 包", safe: "30 包", cover: "约 3 天", suggest: "+30 包", pct: 60 },
  { name: "草本泡包", note: "耗材 · 招牌草本泡", stock: "26 袋", safe: "40 袋", cover: "约 4 天", suggest: "+30 袋", pct: 65 },
  { name: "按摩油", note: "耗材 · 局部推拿", stock: "5 瓶", safe: "12 瓶", cover: "约 2 天", suggest: "+12 瓶", pct: 42 },
]

const STOCKTAKE = [
  { name: "一次性床单", system: "18 包", actual: "20 包", diff: "+2 包", plus: true },
  { name: "按摩油", system: "5 瓶", actual: "4 瓶", diff: "-1 瓶", plus: false },
]

const INITIAL_ORDERS: Order[] = [
  { id: "PO-1215", summary: "一次性拖鞋 ×60 双 · 一次性枕巾 ×20 包", total: 390, delivery: "ship", status: "待发货", tone: "gold", time: "今天 10:40" },
  { id: "PO-1209", summary: "一次性拖鞋 ×100 双", total: 350, delivery: "ship", status: "运输中", tone: "blue", time: "昨天 16:40" },
  { id: "PO-1205", summary: "一次性床单 ×30 包", total: 480, delivery: "pickup", status: "已完成", tone: "green", time: "12-12 10:05" },
]

function money(value: number) {
  return `¥${value.toLocaleString("zh-CN")}`
}

export function GoodsTab({ showToast }: { showToast: (message: string) => void }) {
  const [sub, setSub] = useState<GoodsSub>("shelf")
  const [category, setCategory] = useState<CategoryFilter>("全部")
  const [cart, setCart] = useCState<Record<string, number>>("c-v9-goods-cart", {})
  const [orders, setOrders] = useCState<Order[]>("c-v9-goods-orders", INITIAL_ORDERS)
  const [checkoutOpen, setCheckoutOpen] = useState(false)
  const [delivery, setDelivery] = useState<Delivery>("ship")

  const list = category === "全部" ? GOODS_ITEMS : GOODS_ITEMS.filter((item) => item.category === category)
  const cartEntries = Object.entries(cart).filter(([, quantity]) => quantity > 0)
  const cartCount = cartEntries.reduce((sum, [, quantity]) => sum + quantity, 0)
  const cartTotal = cartEntries.reduce((sum, [id, quantity]) => {
    const item = GOODS_ITEMS.find((goods) => goods.id === id)
    return sum + (item ? item.price * quantity : 0)
  }, 0)

  function addToCart(id: string, quantity = 1) {
    setCart((current) => ({ ...current, [id]: (current[id] ?? 0) + quantity }))
  }

  function removeFromCart(id: string) {
    setCart((current) => {
      const next = { ...current }
      const quantity = (next[id] ?? 0) - 1
      if (quantity <= 0) delete next[id]
      else next[id] = quantity
      return next
    })
  }

  function applyRecommendation() {
    setCart((current) => {
      const next = { ...current }
      for (const [id, quantity] of Object.entries(AI_RECOMMEND)) {
        next[id] = Math.max(next[id] ?? 0, quantity)
      }
      return next
    })
    setSub("shelf")
    showToast("已把 AI 建议的 3 款加入采购车（保留已有商品）")
  }

  function openCheckout() {
    if (cartEntries.length === 0) return
    setDelivery("ship")
    setCheckoutOpen(true)
  }

  function placeOrder() {
    if (cartEntries.length === 0) return
    const summary = cartEntries
      .map(([id, quantity]) => {
        const item = GOODS_ITEMS.find((goods) => goods.id === id)
        return item ? `${item.name} ×${quantity} ${item.unit}` : ""
      })
      .filter(Boolean)
      .join(" · ")
    const order: Order = {
      id: `PO-${1217 + (orders.length - INITIAL_ORDERS.length)}`,
      summary,
      total: cartTotal,
      delivery,
      status: delivery === "ship" ? "待发货" : "待自提",
      tone: "gold",
      time: "刚刚",
      pickupCode: delivery === "pickup" ? `Z${String(8100 + (orders.length - INITIAL_ORDERS.length) * 17)}` : undefined,
    }
    setOrders((current) => [order, ...current])
    setCart({})
    setCheckoutOpen(false)
    setSub("orders")
    showToast(delivery === "ship" ? "已下单 · 总部发货（演示）" : "已下单 · 到店自提（演示）")
  }

  return (
    <div className="space-y-5">
      <CTabs tabs={GOODS_TABS} value={sub} onChange={setSub} label="货品视图" />

      {sub === "shelf" ? (
        <div className="space-y-5">
          <section className="relative overflow-hidden rounded-[28px] bg-gradient-to-br from-[#FBF1E2] via-[#FAEEDB] to-[#F4E3C8] p-5 shadow-[0_14px_34px_rgba(140,98,36,0.10)]">
            <div className="flex items-center justify-between">
              <span className="inline-flex items-center gap-1.5 rounded-full bg-white/70 px-3 py-1.5 text-[11px] font-semibold text-[#8F6320]">
                <Sparkles className="size-3.5" />
                AI 补货建议
              </span>
              <span className="text-[10.5px] text-[#9A7B4B]">目标态 · 演示</span>
            </div>
            <h2 className="mt-3.5 text-[19px] font-semibold leading-snug tracking-[-0.02em] text-[#3F2C10]">这 3 款本周该补了</h2>
            <p className="mt-1.5 text-[12px] leading-relaxed text-[#7A5A2B]">
              一次性床单 30 包 · 草本泡包 30 袋 · 按摩油 12 瓶，按建议量采购约 ¥2,124。可直接加入采购车下单。
            </p>
            <button
              type="button"
              onClick={applyRecommendation}
              className="mt-4 inline-flex h-10 items-center gap-1.5 rounded-full bg-[#0F5132] px-4 text-[12px] font-semibold text-white transition-transform active:scale-[0.97]"
            >
              一键加入采购车
              <ShoppingCart className="size-4" />
            </button>
          </section>

          <div className="no-scrollbar -mx-5 flex gap-2 overflow-x-auto px-5 pb-1">
            {CATEGORIES.map((item) => {
              const active = category === item
              const count = item === "全部" ? GOODS_ITEMS.length : GOODS_ITEMS.filter((goods) => goods.category === item).length
              return (
                <button
                  key={item}
                  type="button"
                  onClick={() => setCategory(item)}
                  aria-pressed={active}
                  className={`inline-flex h-9 shrink-0 items-center gap-1.5 rounded-full px-3.5 text-[12px] font-medium transition-colors ${
                    active ? "bg-[#0F5132] text-white shadow-[0_5px_12px_rgba(15,81,50,0.22)]" : "bg-white text-[#77857A]"
                  }`}
                >
                  {item}
                  <span className={`text-[10.5px] ${active ? "text-white/65" : "text-[#A3AEA5]"}`}>{count}</span>
                </button>
              )
            })}
          </div>

          <CSection title="全部商品" hint={`${list.length} 款`}>
            <div className="grid grid-cols-2 gap-3">
              {list.map((item) => {
                const quantity = cart[item.id] ?? 0
                const Icon = item.icon
                return (
                  <div key={item.id} className="flex flex-col rounded-[24px] bg-white p-3 shadow-[0_10px_26px_rgba(24,45,32,0.055)]">
                    <div className={`grid h-[84px] place-items-center rounded-[18px] ${item.iconClass}`}>
                      <Icon className="size-9" strokeWidth={1.5} />
                    </div>
                    <p className="mt-2.5 text-[13px] font-semibold leading-tight tracking-[-0.01em]">{item.name}</p>
                    <p className="mt-1 text-[10px] leading-relaxed text-[#8A978D]">{item.spec}</p>
                    <div className="mt-1.5 flex items-center gap-1.5">
                      {item.low ? (
                        <>
                          <Pill tone="gold">低库存</Pill>
                          <span className="text-[10px] text-[#8A978D]">余 {item.stock} {item.unit}</span>
                        </>
                      ) : (
                        <span className="text-[10px] text-[#8A978D]">库存 {item.stock} {item.unit}</span>
                      )}
                    </div>
                    <div className="mt-auto flex items-end justify-between gap-1 pt-3">
                      <p>
                        <span className="text-[17px] font-semibold tracking-[-0.02em] tabular-nums">¥{item.price}</span>
                        <span className="text-[10px] text-[#8A978D]">/{item.unit}</span>
                      </p>
                      {quantity > 0 ? (
                        <div className="flex items-center gap-0.5 rounded-full bg-[#0F5132] p-1 text-white">
                          <button
                            type="button"
                            onClick={() => removeFromCart(item.id)}
                            aria-label={`减少 ${item.name}`}
                            className="grid size-7 place-items-center rounded-full bg-white/10 transition-transform active:scale-95"
                          >
                            <Minus className="size-3.5" />
                          </button>
                          <span className="w-5 text-center text-[12px] font-semibold tabular-nums">{quantity}</span>
                          <button
                            type="button"
                            onClick={() => addToCart(item.id)}
                            aria-label={`增加 ${item.name}`}
                            className="grid size-7 place-items-center rounded-full bg-white/10 transition-transform active:scale-95"
                          >
                            <Plus className="size-3.5" />
                          </button>
                        </div>
                      ) : (
                        <button
                          type="button"
                          onClick={() => addToCart(item.id)}
                          aria-label={`加入采购车：${item.name}`}
                          className="grid size-9 place-items-center rounded-full bg-[#E6F1E9] text-[#0F5132] transition-transform active:scale-95 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#197A3B]"
                        >
                          <Plus className="size-4" />
                        </button>
                      )}
                    </div>
                  </div>
                )
              })}
            </div>
          </CSection>

          {cartCount > 0 ? (
            <div className="sticky bottom-2 z-20 flex items-center gap-2.5 rounded-full bg-[#0F5132] py-2 pl-4 pr-2 text-white shadow-[0_18px_40px_rgba(15,81,50,0.35)]">
              <ShoppingCart className="size-[18px] shrink-0 text-[#F4D8A5]" />
              <div className="min-w-0 flex-1">
                <p className="text-[10px] leading-tight text-white/60">采购车 · {cartEntries.length} 款 {cartCount} 件</p>
                <p className="text-[15px] font-semibold leading-tight tabular-nums">{money(cartTotal)}</p>
              </div>
              <button type="button" onClick={() => setCart({})} className="px-2 py-2 text-[11px] text-white/60">
                清空
              </button>
              <button
                type="button"
                onClick={openCheckout}
                className="inline-flex h-10 shrink-0 items-center gap-1 rounded-full bg-white px-4 text-[12.5px] font-semibold text-[#0F5132] transition-transform active:scale-[0.97]"
              >
                去下单
                <ArrowRight className="size-3.5" />
              </button>
            </div>
          ) : (
            <p className="px-1 text-center text-[11px] text-[#8A978D]">选购后在这里下单 · 无需审批 · 总部发货或到店自提</p>
          )}
        </div>
      ) : null}

      {sub === "orders" ? (
        <div className="space-y-4">
          <CSection title="采购单" hint={`${orders.length} 单`}>
            <div className="space-y-3">
              {orders.map((order) => (
                <div key={order.id} className="rounded-[24px] bg-white p-4 shadow-[0_10px_26px_rgba(24,45,32,0.055)]">
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-[11px] font-medium tracking-[0.08em] text-[#8A978D]">采购单 #{order.id}</span>
                    <Pill tone={order.tone}>{order.status}</Pill>
                  </div>
                  <p className="mt-2 text-[13.5px] font-semibold leading-relaxed">{order.summary}</p>
                  <div className="mt-2.5 flex items-center justify-between gap-2 text-[11px] text-[#6B7A70]">
                    <span className="inline-flex items-center gap-1.5">
                      {order.delivery === "ship" ? <Truck className="size-3.5 text-[#197A3B]" /> : <Store className="size-3.5 text-[#197A3B]" />}
                      {order.delivery === "ship" ? "总部发货" : "到店自提"} · {order.time}
                    </span>
                    <span className="text-[14px] font-semibold tabular-nums text-[#1F2B24]">{money(order.total)}</span>
                  </div>
                  {order.delivery === "pickup" && order.status !== "已完成" ? (
                    <div className="mt-3 flex items-center justify-between rounded-2xl bg-[#FBF0DE] px-3.5 py-2.5 text-[11px] text-[#7A5A2B]">
                      <span>自提门店：紫薇壹号店 · 前台</span>
                      {order.pickupCode ? <span className="font-semibold">自提码 {order.pickupCode}</span> : null}
                    </div>
                  ) : null}
                </div>
              ))}
            </div>
          </CSection>
          <p className="px-1 text-[11px] leading-relaxed text-[#8A978D]">
            采购无需审批：下单后由总部安排发货，或备货到店后前台自提。演示数据。
          </p>
        </div>
      ) : null}

      {sub === "stock" ? (
        <div className="space-y-5">
          <section className="rounded-[28px] bg-white p-5 shadow-[0_14px_34px_rgba(24,45,32,0.07)]">
            <div className="flex items-center justify-between gap-2">
              <p className="text-[11px] font-medium tracking-[0.12em] text-[#8A978D]">库存快照 · 12月16日 10:47</p>
              <Pill tone="green">数据完整 · 演示</Pill>
            </div>
            <div className="mt-4 grid grid-cols-4 gap-1.5">
              {[
                ["12", "在库 SKU"],
                ["¥7,112", "库存金额"],
                ["3", "低库存"],
                ["2", "待收货"],
              ].map(([value, label], index) => (
                <div key={label} className={`text-center ${index > 0 ? "border-l border-[#F1EEE6]" : ""}`}>
                  <p className="text-[18px] font-semibold leading-none tracking-[-0.02em] tabular-nums">{value}</p>
                  <p className="mt-2 text-[10.5px] text-[#8A978D]">{label}</p>
                </div>
              ))}
            </div>
          </section>

          <CSection title="低库存" hint="3 个 SKU">
            <div className="overflow-hidden rounded-[24px] bg-white shadow-[0_10px_26px_rgba(24,45,32,0.055)]">
              {LOW_STOCK.map((item, index) => (
                <div key={item.name} className={`px-4 py-4 ${index > 0 ? "border-t border-[#F3EFE6]" : ""}`}>
                  <div className="flex items-start justify-between gap-3">
                    <div className="min-w-0 flex-1">
                      <div className="flex items-baseline gap-2">
                        <p className="text-[13.5px] font-semibold">{item.name}</p>
                        <span className="text-[10.5px] text-[#8A978D]">{item.note}</span>
                      </div>
                      <div className="mt-2 flex items-center gap-2">
                        <span className="text-[12px] font-semibold tabular-nums text-[#B07A2E]">{item.stock}</span>
                        <span className="text-[10.5px] text-[#8A978D]">安全库存 {item.safe}</span>
                        <span className="text-[10.5px] text-[#8A978D]">· 可用{item.cover}</span>
                      </div>
                      <div className="mt-2 h-1.5 overflow-hidden rounded-full bg-[#F3EEE4]">
                        <div className="h-full rounded-full bg-[#D8A24C]" style={{ width: `${item.pct}%` }} />
                      </div>
                    </div>
                    <div className="shrink-0 text-right">
                      <p className="text-[10.5px] text-[#8A978D]">建议采购</p>
                      <p className="mt-0.5 text-[13px] font-semibold tabular-nums text-[#0F5132]">{item.suggest}</p>
                    </div>
                  </div>
                </div>
              ))}
            </div>
          </CSection>

          <CSection title="自动盘点" hint="12-15 23:30">
            <div className="rounded-[24px] bg-white p-5 shadow-[0_10px_26px_rgba(24,45,32,0.055)]">
              <div className="flex items-center justify-between gap-2">
                <p className="text-[12.5px] font-semibold">盘点差异 · 2 项待复核</p>
                <Pill tone="gold">¥186 差异</Pill>
              </div>
              <p className="mt-1 text-[11px] leading-relaxed text-[#8A978D]">系统按销售扣减、领用、调拨、损耗自动计算；人工只复核差异，调整前后留痕。</p>
              <div className="mt-4 divide-y divide-[#F3EFE6] border-y border-[#F3EFE6]">
                {STOCKTAKE.map((row) => (
                  <div key={row.name} className="flex items-center gap-3 py-3.5">
                    <span className="min-w-0 flex-1">
                      <span className="block text-[12.5px] font-semibold">{row.name}</span>
                      <span className="mt-0.5 block text-[10.5px] text-[#8A978D]">
                        系统 {row.system} · 实盘 {row.actual}
                      </span>
                    </span>
                    <Pill tone={row.plus ? "green" : "blue"}>{row.diff}</Pill>
                  </div>
                ))}
              </div>
              <button
                type="button"
                onClick={() => showToast("打开盘点差异复核（演示）")}
                className="mt-4 inline-flex h-11 items-center gap-1.5 rounded-full bg-[#F3EEE4] px-5 text-[12.5px] font-semibold text-[#5E4F38] transition-transform active:scale-[0.97]"
              >
                复核 2 项差异
                <ArrowRight className="size-4" />
              </button>
            </div>
          </CSection>

          <SoftNote tone="gold">
            <b className="font-semibold">演示假设：</b>本页假设 SKU、期初库存、耗用、领用、调拨、损耗与采购入库数据完整，用于验证“数据齐全时”的货品体验；生产尚未接入，不代表当前可自动盘点。采购下单不涉及付款，由总部安排发货或备货。
          </SoftNote>
        </div>
      ) : null}

      <Dialog open={checkoutOpen} onOpenChange={setCheckoutOpen}>
        <DialogContent className="max-h-[90dvh] gap-0 rounded-t-[32px] bg-[#FAF6EE] p-0">
          <DialogHeader className="border-b-0 px-5 pb-2 pt-5">
            <div>
              <DialogTitle className="text-[19px] font-semibold">确认采购单</DialogTitle>
              <DialogDescription className="mt-1 text-[11.5px]">无需审批 · 直接下单 · 总部发货或到店自提</DialogDescription>
            </div>
          </DialogHeader>
          <div className="no-scrollbar flex-1 space-y-4 overflow-y-auto px-4 pb-2">
            <div className="rounded-[22px] bg-white p-4 shadow-[0_8px_22px_rgba(24,45,32,0.05)]">
              {cartEntries.map(([id, quantity]) => {
                const item = GOODS_ITEMS.find((goods) => goods.id === id)
                if (!item) return null
                return (
                  <div key={id} className="flex items-center justify-between gap-3 border-b border-[#F5F1E8] py-2.5 text-[12px] first:pt-0 last:border-b-0 last:pb-0">
                    <span className="min-w-0 flex-1 truncate">
                      {item.name} <span className="text-[#8A978D]">×{quantity} {item.unit}</span>
                    </span>
                    <span className="shrink-0 font-semibold tabular-nums">{money(item.price * quantity)}</span>
                  </div>
                )
              })}
            </div>

            <div>
              <p className="mb-2 px-1 text-[12px] font-semibold">配送方式</p>
              <div className="grid grid-cols-2 gap-2.5">
                <button
                  type="button"
                  onClick={() => setDelivery("ship")}
                  aria-pressed={delivery === "ship"}
                  className={`rounded-[20px] p-3.5 text-left transition-all ${
                    delivery === "ship" ? "bg-[#0F5132] text-white shadow-[0_10px_22px_rgba(15,81,50,0.24)]" : "bg-white text-[#3F5245]"
                  }`}
                >
                  <div className="flex items-center justify-between">
                    <Truck className="size-[19px]" />
                    {delivery === "ship" ? <Check className="size-4" /> : null}
                  </div>
                  <p className="mt-2 text-[13px] font-semibold">总部发货</p>
                  <p className={`mt-0.5 text-[10.5px] ${delivery === "ship" ? "text-white/60" : "text-[#8A978D]"}`}>预计 1–2 天到店</p>
                </button>
                <button
                  type="button"
                  onClick={() => setDelivery("pickup")}
                  aria-pressed={delivery === "pickup"}
                  className={`rounded-[20px] p-3.5 text-left transition-all ${
                    delivery === "pickup" ? "bg-[#0F5132] text-white shadow-[0_10px_22px_rgba(15,81,50,0.24)]" : "bg-white text-[#3F5245]"
                  }`}
                >
                  <div className="flex items-center justify-between">
                    <Store className="size-[19px]" />
                    {delivery === "pickup" ? <Check className="size-4" /> : null}
                  </div>
                  <p className="mt-2 text-[13px] font-semibold">到店自提</p>
                  <p className={`mt-0.5 text-[10.5px] ${delivery === "pickup" ? "text-white/60" : "text-[#8A978D]"}`}>总部备货后前台取</p>
                </button>
              </div>
            </div>

            <div className="rounded-[20px] bg-[#FBF0DE] px-4 py-3 text-[11px] leading-relaxed text-[#7A5A2B]">
              {delivery === "ship" ? (
                <>收货门店：紫薇壹号店 · 前台签收。总部发货后约 1–2 天到店，到店后由店长确认入库。</>
              ) : (
                <>自提门店：紫薇壹号店 · 前台。总部备货后通知取货，预计明天 14:00 后可取；到店出示自提码。</>
              )}
            </div>
          </div>

          <div className="border-t border-[#EDE4D4] px-4 pb-4 pt-3">
            <div className="flex items-center justify-between gap-3">
              <div>
                <p className="text-[10.5px] text-[#8A978D]">合计 · {cartEntries.length} 款 {cartCount} 件</p>
                <p className="text-[22px] font-semibold leading-tight tracking-[-0.02em] tabular-nums">{money(cartTotal)}</p>
              </div>
              <button
                type="button"
                onClick={placeOrder}
                className="inline-flex h-12 items-center gap-1.5 rounded-full bg-[#0F5132] px-6 text-[13px] font-semibold text-white shadow-[0_10px_22px_rgba(15,81,50,0.28)] transition-transform active:scale-[0.97]"
              >
                直接下单
                <ArrowRight className="size-4" />
              </button>
            </div>
            <p className="mt-2 text-[10.5px] text-[#9A8F7C]">演示：下单后总部安排发货 / 备货；无需审批，不涉及线上付款。</p>
          </div>
        </DialogContent>
      </Dialog>
    </div>
  )
}
