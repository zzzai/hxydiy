import { CheckCircle2, CircleAlert, LoaderCircle, Minus, Plus, RefreshCw, ShieldCheck, ShoppingCart, Trash2, Truck, X } from "lucide-react"
import { useCallback, useEffect, useRef, useState } from "react"

import { managerApi, type ApiProduct, type ApiPurchase, type ApiPurchasePriceLine } from "./api"
import { LegacyLink, muted, openLegacyWorkspace, panel, smallMuted } from "./ui"

const STATUS_TEXT: Record<string, string> = {
  draft: "待预览", quoted: "待确认下单", pending: "回执待查询", ordered: "已下单", rejected: "未下单",
}
const SUPPLY_STATUS: Record<string, string> = {
  PENDING: "待供货方确认", CONFIRMED: "供货方已确认", PARTIALLY_SHIPPED: "部分发货", SHIPPED: "已发货",
  RECEIVED: "已收货", COMPLETED: "已完成", CANCELLED: "已取消",
}

export function milliMoney(value: number | null | undefined): string {
  if (value === null || value === undefined || !Number.isFinite(Number(value))) return "—"
  return "¥" + (Number(value) / 1000).toLocaleString("zh-CN", { minimumFractionDigits: 0, maximumFractionDigits: 3 })
}

function newRequestId(): string {
  try {
    if (typeof crypto !== "undefined" && "randomUUID" in crypto) return crypto.randomUUID()
  } catch {
    // fall through to the RFC4122 v4 fallback
  }
  const bytes = new Uint8Array(16)
  if (typeof crypto !== "undefined" && crypto.getRandomValues) crypto.getRandomValues(bytes)
  else for (let index = 0; index < 16; index += 1) bytes[index] = Math.floor(Math.random() * 256)
  bytes[6] = (bytes[6] & 15) | 64
  bytes[8] = (bytes[8] & 63) | 128
  const hex = [...bytes].map((byte) => byte.toString(16).padStart(2, "0")).join("")
  return [hex.slice(0, 8), hex.slice(8, 12), hex.slice(12, 16), hex.slice(16, 20), hex.slice(20)].join("-")
}

function validQuantity(value: string): boolean {
  return /^\d+(?:\.\d{1,2})?$/.test(String(value).trim()) && Number(value) > 0 && Number(value) <= 9999.99
}

function cartItemCount(quantities: Record<string, string>): number {
  return Object.values(quantities).filter(validQuantity).length
}

function messageOf(error: unknown, fallback: string): string {
  return error instanceof Error && error.message ? error.message : fallback
}

export type PurchaseCart = {
  ready: boolean
  quantities: Record<string, string>
  purchase: ApiPurchase | null
  requestId: string
  cartOpen: boolean
  setCartOpen: (open: boolean) => void
  confirmOpen: boolean
  setConfirmOpen: (open: boolean) => void
  busy: boolean
  message: string
  locked: boolean
  count: number
  add: (code: string) => void
  setQty: (code: string, value: string) => void
  remove: (code: string) => void
  preview: () => Promise<void>
  confirm: () => Promise<void>
  lookup: () => Promise<void>
  openOrder: (requestId: string) => Promise<void>
  retryRejected: () => Promise<void>
  resetCart: () => void
}

/**
 * v9 procurement cart over the existing manager purchase API.
 * - one request_id per cart; preview quotes real supplier prices; explicit user
 *   confirmation only (never auto-submits), persists request id locally and
 *   recovers the staff member's pending/ordered request from the server.
 */
export function usePurchaseCart(storeId: number | string | undefined): PurchaseCart {
  const numericStoreId = Number(storeId) || 0
  const storageKey = numericStoreId ? `hxy.manager.v9.purchase.v1.${numericStoreId}` : ""
  const [ready, setReady] = useState(false)
  const [quantities, setQuantities] = useState<Record<string, string>>({})
  const [requestId, setRequestId] = useState("")
  const [purchase, setPurchase] = useState<ApiPurchase | null>(null)
  const [cartOpen, setCartOpen] = useState(false)
  const [confirmOpen, setConfirmOpen] = useState(false)
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState("")
  const mounted = useRef(true)

  const adopt = useCallback((data: ApiPurchase) => {
    if (String(data.store_id) !== String(numericStoreId)) throw new Error("门店已切换，请重新进入采购车")
    setPurchase(data)
    setRequestId(data.request_id)
    setQuantities(Object.fromEntries((data.items || []).map((row) => [row.code, String(row.qty)])))
    setMessage(data.message || "")
    if (data.status === "pending" || data.status === "ordered") setCartOpen(true)
  }, [numericStoreId])

  useEffect(() => {
    mounted.current = true
    return () => {
      mounted.current = false
    }
  }, [])

  useEffect(() => {
    let alive = true
    setReady(false)
    setPurchase(null)
    setMessage("")
    setConfirmOpen(false)
    setCartOpen(false)
    if (!storageKey || !numericStoreId) {
      setReady(true)
      return () => { alive = false }
    }
    let saved: { requestId?: string; quantities?: Record<string, string>; serverSaved?: boolean } | null = null
    try {
      const raw = window.localStorage.getItem(storageKey)
      if (raw) saved = JSON.parse(raw)
    } catch {
      saved = null
    }
    const savedId = typeof saved?.requestId === "string" ? saved.requestId : ""
    const savedQuantities = saved?.quantities && typeof saved.quantities === "object" ? saved.quantities : {}
    setRequestId(savedId || newRequestId())
    setQuantities(savedQuantities)
    ;(async () => {
      try {
        // A saved server-side request (quoted/pending/ordered) wins, so a
        // refresh never silently turns a pending order into a fresh draft.
        if (savedId && saved?.serverSaved) {
          try {
            const recovered = await managerApi.purchaseReceipt(savedId)
            if (alive) adopt(recovered)
            return
          } catch {
            // stale local pointer: fall through to the server's current pending request
          }
        }
        const current = await managerApi.purchaseCurrent()
        if (alive && current.purchase) adopt(current.purchase)
      } catch {
        // Offline recovery: the local draft remains usable; preview will report details.
      } finally {
        if (alive) setReady(true)
      }
    })()
    return () => {
      alive = false
    }
  }, [storageKey, numericStoreId, adopt])

  useEffect(() => {
    if (!ready || !storageKey) return
    try {
      window.localStorage.setItem(storageKey, JSON.stringify({ requestId, quantities, serverSaved: !!purchase }))
    } catch {
      // localStorage unavailable: the in-memory cart still works.
    }
  }, [ready, storageKey, requestId, quantities, purchase])

  const locked = purchase?.status === "pending" || purchase?.status === "ordered"
  const count = cartItemCount(quantities)

  function edit(next: Record<string, string>) {
    if (locked) return
    if (purchase) {
      // Same request_id with different items is rejected by the server (409).
      setPurchase(null)
      setRequestId(newRequestId())
    }
    setQuantities(next)
    setMessage("")
  }

  function add(code: string) {
    if (locked || busy) return
    const old = Number(quantities[code] || 0)
    const next = Math.min(9999.99, Math.round(((Number.isFinite(old) ? old : 0) + 1) * 100) / 100)
    edit({ ...quantities, [code]: String(next) })
  }

  function setQty(code: string, value: string) {
    if (locked || busy) return
    edit({ ...quantities, [code]: value.replace(/[^\d.]/g, "").slice(0, 9) })
  }

  function remove(code: string) {
    if (locked || busy) return
    const next = { ...quantities }
    delete next[code]
    edit(next)
  }

  async function runPreview(rid: string, cart: Record<string, string>) {
    if (busy || locked) return
    const entries = Object.entries(cart).filter(([, value]) => String(value).trim() !== "")
    if (!entries.length) {
      setMessage("采购车还是空的，请先从货架加入商品")
      return
    }
    if (entries.some(([, value]) => !validQuantity(value))) {
      setMessage("请输入大于 0 且不超过 9999.99 的数量，最多保留两位小数")
      return
    }
    setBusy(true)
    setMessage("")
    try {
      const data = await managerApi.purchasePreview({
        store_id: numericStoreId,
        request_id: rid,
        items: entries.map(([code, value]) => ({ code, qty: Number(value) })),
      })
      if (!mounted.current) return
      adopt(data)
      if (!data.quote) setMessage(data.message || "实时采购暂不可用，采购车已保存，尚未下单")
    } catch (error) {
      if (mounted.current) {
        const text = messageOf(error, "价格预览失败，采购车已保留，请稍后重试")
        if (text.includes("同一采购请求号")) {
          setRequestId(newRequestId())
          setMessage("采购车内容已更新，已生成新的采购请求号；请再点一次「预览本店价格」。")
        } else {
          setMessage(text)
        }
      }
    } finally {
      if (mounted.current) setBusy(false)
    }
  }

  async function preview() {
    await runPreview(requestId, quantities)
  }

  async function confirm() {
    if (busy) return
    if (!purchase?.quote) {
      setMessage("请先预览本店价格，再确认下单")
      return
    }
    if (purchase.status === "ordered") return
    setBusy(true)
    setMessage("")
    try {
      const data = await managerApi.purchaseConfirm(requestId, {
        store_id: numericStoreId,
        confirmed: true,
        quote_id: purchase.quote.id,
      })
      if (!mounted.current) return
      adopt(data)
      setConfirmOpen(false)
      if (data.status === "ordered") {
        setMessage(data.message || `已下单${data.receipt?.order_no ? `，供货单号 ${data.receipt.order_no}` : ""}`)
      } else if (data.status === "pending") {
        setMessage(data.message || "已记录本次确认，供货回执待查询。请保留原请求号")
      } else if (data.status === "rejected") {
        setMessage(`尚未下单。${data.receipt?.message || data.message || ""}`)
      } else {
        setMessage(data.message || "采购回执待核对，请查询原请求回执")
      }
    } catch (error) {
      if (mounted.current) setMessage(`回执待核对，请查询这份采购请求：${messageOf(error, "网络异常")}`)
    } finally {
      if (mounted.current) setBusy(false)
    }
  }

  async function lookup() {
    if (busy || !requestId) return
    setBusy(true)
    setMessage("")
    try {
      const data = await managerApi.purchaseReceipt(requestId)
      if (!mounted.current) return
      adopt(data)
      if (data.status === "ordered") setMessage(data.message || `已下单${data.receipt?.order_no ? `，供货单号 ${data.receipt.order_no}` : ""}`)
    } catch (error) {
      if (mounted.current) setMessage(messageOf(error, "回执查询失败，请稍后重试"))
    } finally {
      if (mounted.current) setBusy(false)
    }
  }

  async function retryRejected() {
    if (busy || locked) return
    const rid = newRequestId()
    setPurchase(null)
    setRequestId(rid)
    setMessage("")
    await runPreview(rid, quantities)
  }

  async function openOrder(id: string) {
    if (busy || !id) return
    if (count > 0 && purchase?.status !== "pending" && purchase?.status !== "ordered") {
      // Never silently replace an unsent draft or quote with a historical order.
      setCartOpen(true)
      setMessage("当前采购车还有未下单内容；请先完成本车或新建采购车，再查看历史采购单。")
      return
    }
    setBusy(true)
    setMessage("")
    try {
      const data = await managerApi.purchaseReceipt(id)
      if (!mounted.current) return
      adopt(data)
      setCartOpen(true)
    } catch (error) {
      if (mounted.current) {
        setMessage(messageOf(error, "采购单读取失败，请稍后重试"))
        setCartOpen(true)
      }
    } finally {
      if (mounted.current) setBusy(false)
    }
  }

  function resetCart() {
    if (busy) return
    setQuantities({})
    setPurchase(null)
    setRequestId(newRequestId())
    setMessage("")
    setConfirmOpen(false)
    try {
      if (storageKey) window.localStorage.removeItem(storageKey)
    } catch {
      // ignore
    }
  }

  return {
    ready, quantities, purchase, requestId, cartOpen, setCartOpen, confirmOpen, setConfirmOpen,
    busy, message, locked, count, add, setQty, remove, preview, confirm, lookup, openOrder, retryRejected, resetCart,
  }
}

export function PurchaseCartBar({ cart }: { cart: PurchaseCart }) {
  const hasEntries = Object.keys(cart.quantities).length > 0
  if (cart.count === 0 && !cart.purchase && !hasEntries) return null
  const total = cart.purchase?.quote?.total_milli ?? cart.purchase?.receipt?.total_milli
  const status = cart.purchase ? STATUS_TEXT[cart.purchase.status] || "查看采购车" : cart.count > 0 ? "待预览价格" : "请填写采购数量"
  return (
    <div className="sticky bottom-3 z-30 pt-1">
      <button
        type="button"
        onClick={() => cart.setCartOpen(true)}
        className="flex w-full items-center gap-3 rounded-[24px] bg-[#0F5132] px-4 py-3.5 text-left text-white shadow-[0_16px_34px_rgba(15,81,50,0.32)] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#F4D8A5]"
      >
        <span className="relative grid size-10 shrink-0 place-items-center rounded-full bg-white/12 text-[#F4D8A5]">
          <ShoppingCart className="size-[19px]" />
          {cart.count ? <span className="absolute -right-1 -top-1 grid size-5 place-items-center rounded-full bg-[#E0BA74] text-[10px] font-bold text-[#3F2C10]">{cart.count}</span> : null}
        </span>
        <span className="min-w-0 flex-1">
          <span className="block text-[13px] font-semibold">本店采购车 · {cart.count} 种商品</span>
          <span className="mt-0.5 block text-[10.5px] text-white/75">{status}{total != null ? ` · 合计 ${milliMoney(total)}` : ""}</span>
        </span>
        <span className="inline-flex shrink-0 items-center gap-1 rounded-full bg-white/14 px-3 py-1.5 text-[11px] font-semibold">查看采购车</span>
      </button>
    </div>
  )
}

export function PurchaseCartSheet({ cart, products, storeName }: { cart: PurchaseCart; products: ApiProduct[]; storeName?: string }) {
  if (!cart.cartOpen) return null
  const catalog = new Map(products.map((product) => [product.code, product]))
  const entries = Object.entries(cart.quantities)
  const purchase = cart.purchase
  const quote = purchase?.quote ?? null
  const quoteLine = (code: string): ApiPurchasePriceLine | undefined => quote?.lines.find((line) => line.code === code)
  const total = quote?.total_milli ?? purchase?.receipt?.total_milli
  const supplyStatus = purchase?.receipt?.source_status ? SUPPLY_STATUS[purchase.receipt.source_status] || purchase.receipt.source_status : ""
  const status = purchase ? STATUS_TEXT[purchase.status] || purchase.status : "待预览"

  function step(code: string, delta: number) {
    const current = Number(cart.quantities[code] || 0)
    const next = Math.min(9999.99, Math.max(0.01, Math.round((((Number.isFinite(current) ? current : 0) + delta) * 100)) / 100))
    cart.setQty(code, String(next))
  }

  return (
    <>
      <div className="fixed inset-0 z-[120] flex items-end justify-center bg-[#0A1914]/45 backdrop-blur-[2px]" role="dialog" aria-modal="true" aria-label="本店采购车">
        <button type="button" aria-label="关闭采购车" className="absolute inset-0 cursor-default" onClick={() => cart.setCartOpen(false)} />
        <section className="relative flex max-h-[92dvh] w-full max-w-[480px] flex-col rounded-t-[28px] bg-[#FAF6EE] shadow-[0_-18px_50px_rgba(15,40,28,0.22)]">
          <div className="flex shrink-0 items-center justify-between gap-3 px-5 pb-3 pt-4">
            <div className="min-w-0">
              <p className="text-[17px] font-semibold text-[#1F2B24]">本店采购车</p>
              <p className={`mt-0.5 text-[10.5px] ${smallMuted}`}>{storeName || "本店"} · {status} · 真实供货价预览后确认下单</p>
            </div>
            <button type="button" aria-label="关闭" onClick={() => cart.setCartOpen(false)} className="grid size-9 shrink-0 place-items-center rounded-full bg-white text-[#26352C] shadow-[0_4px_12px_rgba(24,45,32,0.06)]">
              <X className="size-4" />
            </button>
          </div>

          <div className="min-h-0 flex-1 space-y-3 overflow-y-auto px-5 pb-4">
            {purchase?.status === "ordered" ? (
              <div className="rounded-[22px] border border-[#CDE3D3] bg-[#F0F8F2] px-4 py-3.5 text-[#1D5B3A]">
                <p className="inline-flex items-center gap-1.5 text-[13px] font-semibold"><CheckCircle2 className="size-4" /> 已下单</p>
                <p className="mt-1 text-[12px] leading-relaxed">供货单号 <b>{purchase.receipt?.order_no || "以供货回执为准"}</b>{total != null ? ` · 金额 ${milliMoney(total)}` : ""}</p>
                {supplyStatus ? <p className="mt-1 text-[11px] text-[#3D6B50]">供货进度：{supplyStatus}{purchase.receipt?.source_updated_at ? ` · ${new Date(purchase.receipt.source_updated_at).toLocaleString("zh-CN", { timeZone: "Asia/Shanghai", hour12: false })}` : ""}</p> : null}
              </div>
            ) : null}
            {purchase?.status === "pending" ? (
              <div className="rounded-[22px] border border-[#EADFC8] bg-[#FFF9EE] px-4 py-3.5 text-[#6B4F23]">
                <p className="inline-flex items-center gap-1.5 text-[12.5px] font-semibold"><CircleAlert className="size-4" /> 已记录本次确认，供货回执待查询</p>
                <p className="mt-1 break-all text-[10.5px] leading-relaxed">原请求号：{cart.requestId}</p>
                <p className="mt-1 text-[11px] leading-relaxed">请保留原请求号；可点“查询原请求回执”，或稍后用原请求号再次确认。不会重复创建一个新订单。</p>
              </div>
            ) : null}
            {purchase?.status === "ordered" ? (
              <div className="rounded-[22px] border border-[#E5E9E3] bg-white px-4 py-3.5">
                <p className="text-[11.5px] font-semibold text-[#26352C]">到货批次 {purchase.receipt?.shipments?.length ? `· ${purchase.receipt.shipments.length} 批` : ""}</p>
                {purchase.receipt?.shipments?.length ? (
                  <div className="mt-2 space-y-2.5">
                    {purchase.receipt.shipments.map((shipment) => (
                      <div key={shipment.shipment_id} className="rounded-2xl bg-[#F7F5EF] px-3 py-2.5 text-[10.5px] leading-relaxed text-[#3F5147]">
                        <p className="font-semibold text-[#26352C]">{shipment.shipment_no} · {shipment.status === "RECEIVED" ? "供货方已记收货" : "已发货"}</p>
                        <p className={`mt-0.5 text-[9.5px] ${smallMuted}`}>发货 {shipment.shipped_at ? new Date(shipment.shipped_at).toLocaleString("zh-CN", { timeZone: "Asia/Shanghai", hour12: false }) : "—"}{shipment.received_at ? ` · 原单收货 ${new Date(shipment.received_at).toLocaleString("zh-CN", { timeZone: "Asia/Shanghai", hour12: false })}` : ""}{shipment.all_lines_visible === false ? " · 含其他仓商品，需在原商城核对整批签收" : ""}</p>
                        <ul className="mt-1.5 space-y-0.5">{shipment.lines.map((line) => <li key={line.line_id}>· {line.name}（{line.code}）实发 {line.shipped_qty} {line.unit}</li>)}</ul>
                      </div>
                    ))}
                    <p className="text-[10px] leading-relaxed text-[#6B7A70]">下一步：实收到货后，在旧版采购单「采购下单 → 到货批次」逐项填写实收数量并确认入库（沿用生产收货/退货流程）；本页展示真实供货回执，不会替你确认实物收货。</p>
                  </div>
                ) : (
                  <p className="mt-1.5 text-[10.5px] leading-relaxed text-[#6B7A70]">当前阶段：{supplyStatus || "状态待核对"}，尚无到货批次。下一步：供货方确认并发货后点「更新供货进度」查看到货批次；实收到货后在旧版采购单逐项确认实收并入库。不会替你确认实物收货。</p>
                )}
              </div>
            ) : null}
            {purchase?.status === "rejected" ? (
              <div className="rounded-[22px] border border-[#F1D7C9] bg-[#FFF7F2] px-4 py-3.5 text-[#7A4A3B]">
                <p className="inline-flex items-center gap-1.5 text-[12.5px] font-semibold text-[#A9482F]"><CircleAlert className="size-4" /> 尚未下单</p>
                <p className="mt-1 text-[11.5px] leading-relaxed">{purchase.receipt?.message || purchase.message || "供货方未接受本次采购请求，可核对商品与数量后重试。"}</p>
              </div>
            ) : null}

            {entries.length ? (
              <>
                {entries.map(([code, qty]) => {
                  const product = catalog.get(code)
                  const line = quoteLine(code)
                  const name = product?.name || line?.name || code
                  return (
                    <article key={code} className="flex gap-3 rounded-[22px] bg-white p-3 shadow-[0_8px_22px_rgba(24,45,32,0.055)]">
                      <span className="relative size-[58px] shrink-0 overflow-hidden rounded-[16px] bg-[#F5EFE4]">
                        {product?.image ? <img src={product.image} alt="" className="size-full object-contain p-1" loading="lazy" /> : <span className="grid size-full place-items-center text-[#B6A588]"><ShoppingCart className="size-6" /></span>}
                      </span>
                      <div className="min-w-0 flex-1">
                        <div className="flex items-start justify-between gap-2">
                          <div className="min-w-0 flex-1">
                            <p className="text-[12.5px] font-semibold leading-snug text-[#243027]">{name}</p>
                            <p className={`mt-0.5 text-[10px] ${smallMuted}`}>{code} · {product?.spec || "规格以包装为准"} · {product?.unit || line?.unit || "单位"}</p>
                          </div>
                          {!cart.locked ? (
                            <button type="button" aria-label={`移除${name}`} disabled={cart.busy} onClick={() => cart.remove(code)} className="grid size-7 shrink-0 place-items-center rounded-full bg-[#FCF5F2] text-[#A9482F] disabled:opacity-50">
                              <Trash2 className="size-3.5" />
                            </button>
                          ) : null}
                        </div>
                        <div className="mt-2 flex items-end justify-between gap-2">
                          {cart.locked ? (
                            <p className="text-[12px] font-semibold tabular-nums text-[#26352C]">× {qty} {product?.unit || line?.unit || ""}</p>
                          ) : (
                            <div className="flex items-center gap-1.5">
                              <button type="button" aria-label={`减少${name}数量`} disabled={cart.busy} onClick={() => step(code, -1)} className="grid size-8 place-items-center rounded-full bg-[#F4F6F2] text-[#26352C] disabled:opacity-50"><Minus className="size-3.5" /></button>
                              <input
                                aria-label={`${name}采购数量`}
                                inputMode="decimal"
                                value={qty}
                                disabled={cart.busy}
                                onChange={(event) => cart.setQty(code, event.target.value)}
                                className="h-8 w-[60px] rounded-xl border border-[#E5E9E3] bg-white text-center text-[12px] font-semibold tabular-nums text-[#26352C] outline-none focus-visible:ring-2 focus-visible:ring-[#197A3B]"
                              />
                              <button type="button" aria-label={`增加${name}数量`} disabled={cart.busy} onClick={() => step(code, 1)} className="grid size-8 place-items-center rounded-full bg-[#F4F6F2] text-[#26352C] disabled:opacity-50"><Plus className="size-3.5" /></button>
                              <span className={`ml-0.5 text-[10px] ${smallMuted}`}>{product?.unit || line?.unit || ""}</span>
                            </div>
                          )}
                          <div className="shrink-0 text-right">
                            {line ? (
                              <>
                                <p className="text-[12px] font-semibold tabular-nums text-[#1F2B24]">{milliMoney(line.amount_milli)}</p>
                                <p className={`mt-0.5 text-[9.5px] ${smallMuted}`}>{milliMoney(line.unit_price_milli)} / {line.unit}</p>
                              </>
                            ) : <p className="text-[10px] text-[#8A765A]">价格待预览</p>}
                          </div>
                        </div>
                      </div>
                    </article>
                  )
                })}

                {quote ? (
                  <div className="rounded-[22px] border border-[#EADFC8] bg-[#FFF9EE] px-4 py-3.5">
                    <div className="flex items-center justify-between gap-3">
                      <p className="text-[12px] font-semibold text-[#4A3414]">本店采购明细（实时供货报价）</p>
                      <p className="text-[18px] font-semibold tabular-nums text-[#1F2B24]">{milliMoney(quote.total_milli)}</p>
                    </div>
                    {quote.warnings?.length ? <div className="mt-2 space-y-1 text-[10.5px] leading-relaxed text-[#8A5A1E]">{quote.warnings.map((warning, index) => <p key={index}>· {warning}</p>)}</div> : null}
                    <p className="mt-2 text-[10px] leading-relaxed text-[#8A6E42]">报价由供货方实时返回，金额单位为元；确认下单时以该报价单为准。价格/起订量/可采量以本次报价和供货回执为准。</p>
                  </div>
                ) : null}
              </>
            ) : (
              <div className="rounded-[24px] bg-white px-4 py-8 text-center shadow-[0_8px_22px_rgba(24,45,32,0.05)]">
                <span className="mx-auto grid size-12 place-items-center rounded-full bg-[#F4F6F2] text-[#587063]"><ShoppingCart className="size-5" /></span>
                <p className="mt-3 text-[13px] font-semibold text-[#26352C]">采购车还是空的</p>
                <p className={`mt-1 text-[11px] leading-relaxed ${muted}`}>关闭采购车，在货架上点「加入采购车」挑选商品。</p>
                <button type="button" onClick={() => cart.setCartOpen(false)} className="mt-3 inline-flex h-9 items-center rounded-full bg-[#0F5132] px-4 text-[11.5px] font-semibold text-white">继续逛货架</button>
              </div>
            )}

            <div aria-live="polite" className="space-y-2">
              {cart.message ? (
                <p className={`rounded-2xl px-3.5 py-2.5 text-[11.5px] leading-relaxed ${purchase?.status === "rejected" ? "bg-[#FFF7F2] text-[#7A4A3B]" : purchase?.status === "pending" ? "bg-[#FFF9EE] text-[#6B4F23]" : purchase?.status === "ordered" ? "bg-[#F0F8F2] text-[#1D5B3A]" : "bg-[#F7F5EF] text-[#5F6B61]"}`}>{cart.message}</p>
              ) : null}
            </div>
            <p className="flex items-start gap-1.5 text-[10px] leading-relaxed text-[#6B7A70]">
              <ShieldCheck className="mt-0.5 size-3.5 shrink-0 text-[#197A3B]" />
              只有点击「确认下单」才会向供货方提交采购单；不会自动付款或重复下单。待核对回执时请保留原请求号；收货/退货仍在旧版采购单完成。
            </p>
          </div>

          <div className="shrink-0 space-y-2 border-t border-[#EDE7DB] bg-white/90 px-5 pb-5 pt-3">
            {purchase?.status === "ordered" ? (
              <div className="space-y-2">
                <div className="flex gap-2">
                  <button type="button" disabled={cart.busy} onClick={() => void cart.lookup()} className="inline-flex h-11 flex-1 items-center justify-center gap-1.5 rounded-full bg-white px-4 text-[12px] font-semibold text-[#197A3B] ring-1 ring-[#DCE8DF] disabled:opacity-55">
                    {cart.busy ? <LoaderCircle className="size-4 animate-spin" /> : <RefreshCw className="size-4" />} 更新供货进度
                  </button>
                  <button type="button" disabled={cart.busy} onClick={cart.resetCart} className="inline-flex h-11 flex-1 items-center justify-center rounded-full bg-[#0F5132] px-4 text-[12px] font-semibold text-white disabled:opacity-55">新建采购车</button>
                </div>
                <button type="button" onClick={() => { cart.setCartOpen(false); openLegacyWorkspace() }} className="inline-flex h-10 w-full items-center justify-center rounded-full bg-white px-4 text-[11.5px] font-semibold text-[#197A3B] ring-1 ring-[#DCE8DF]">去旧版采购单 → 到货批次 / 实收确认入库 / 退货</button>
              </div>
            ) : purchase?.status === "pending" ? (
              <>
                <button type="button" disabled={cart.busy} onClick={() => void cart.lookup()} className="inline-flex h-11 w-full items-center justify-center gap-1.5 rounded-full bg-[#0F5132] px-4 text-[12.5px] font-semibold text-white disabled:opacity-55">
                  {cart.busy ? <LoaderCircle className="size-4 animate-spin" /> : <RefreshCw className="size-4" />} 查询原请求回执
                </button>
                {purchase.can_retry ? <button type="button" disabled={cart.busy} onClick={() => void cart.confirm()} className="inline-flex h-11 w-full items-center justify-center rounded-full bg-white px-4 text-[12px] font-semibold text-[#197A3B] ring-1 ring-[#DCE8DF] disabled:opacity-55">用原请求号再次确认</button> : null}
                <LegacyLink compact label="去旧版采购单 / 收货" />
              </>
            ) : purchase?.status === "rejected" ? (
              <>
                <button type="button" disabled={cart.busy} onClick={() => void cart.retryRejected()} className="inline-flex h-11 w-full items-center justify-center gap-1.5 rounded-full bg-[#0F5132] px-4 text-[12.5px] font-semibold text-white disabled:opacity-55">
                  {cart.busy ? <LoaderCircle className="size-4 animate-spin" /> : <RefreshCw className="size-4" />} 重新建立采购草稿并预览
                </button>
                <LegacyLink compact label="去旧版采购单 / 收货" />
              </>
            ) : (
              <>
                {quote ? (
                  <button type="button" disabled={cart.busy} onClick={() => cart.setConfirmOpen(true)} className="inline-flex h-12 w-full items-center justify-center gap-1.5 rounded-full bg-[#0F5132] px-5 text-[13px] font-semibold text-white shadow-[0_10px_22px_rgba(15,81,50,0.22)] disabled:opacity-55">
                    <CheckCircle2 className="size-4" /> 确认下单 {milliMoney(quote.total_milli)}
                  </button>
                ) : null}
                <button type="button" disabled={cart.busy || entries.length === 0} onClick={() => void cart.preview()} className={`inline-flex h-11 w-full items-center justify-center gap-1.5 rounded-full px-5 text-[12px] font-semibold disabled:opacity-55 ${quote ? "bg-white text-[#197A3B] ring-1 ring-[#DCE8DF]" : "bg-[#0F5132] text-white shadow-[0_10px_22px_rgba(15,81,50,0.20)]"}`}>
                  {cart.busy ? <LoaderCircle className="size-4 animate-spin" /> : <RefreshCw className="size-4" />} {quote ? "重新预览本店价格" : "预览本店价格"}
                </button>
                <p className="text-center text-[10px] leading-relaxed text-[#6B7A70]">先看实时供货价，再点确认下单；不会自动提交。</p>
              </>
            )}
          </div>
        </section>
      </div>

      {cart.confirmOpen && quote ? (
        <div className="fixed inset-0 z-[160] flex items-center justify-center bg-[#0A1914]/55 px-5 backdrop-blur-[3px]" role="dialog" aria-modal="true" aria-label="确认提交采购单">
          <div className="w-full max-w-[380px] rounded-[28px] bg-[#FAF6EE] p-5 shadow-[0_24px_60px_rgba(10,25,20,0.35)]">
            <div className="flex items-start gap-3">
              <span className="grid size-11 shrink-0 place-items-center rounded-full bg-[#0F5132] text-[#F4D8A5]"><Truck className="size-[20px]" /></span>
              <div className="min-w-0 flex-1">
                <p className="text-[16px] font-semibold text-[#1F2B24]">确认提交本店采购单？</p>
                <p className={`mt-1 text-[11.5px] leading-relaxed ${muted}`}>{storeName || "本店"} · {entries.length} 种商品 · 合计 <b className="text-[#1F2B24]">{milliMoney(quote.total_milli)}</b></p>
              </div>
            </div>
            <div className="mt-3 space-y-1.5 rounded-2xl bg-white px-3.5 py-3">
              {quote.lines.map((line) => (
                <div key={line.code} className="flex items-center justify-between gap-3 text-[11.5px] text-[#3F5147]">
                  <span className="min-w-0 flex-1 truncate">{line.name} <span className="text-[#8A765A]">× {line.qty} {line.unit}</span></span>
                  <span className="shrink-0 font-semibold tabular-nums">{milliMoney(line.amount_milli)}</span>
                </div>
              ))}
            </div>
            {quote.warnings?.length ? <div className="mt-2 space-y-1 text-[10.5px] leading-relaxed text-[#8A5A1E]">{quote.warnings.map((warning, index) => <p key={index}>· {warning}</p>)}</div> : null}
            <p className="mt-3 text-[10.5px] leading-relaxed text-[#6B7A70]">确认后将向供货方提交采购单（待供货方确认），金额以本次实时报价为准；不会自动付款。提交后按供货回执/收货流程处理，收货与退货仍在旧版采购单完成。</p>
            <div className="mt-4 flex gap-2">
              <button type="button" disabled={cart.busy} onClick={() => cart.setConfirmOpen(false)} className="h-11 flex-1 rounded-full bg-white px-4 text-[12px] font-semibold text-[#536158] ring-1 ring-[#E5E9E3] disabled:opacity-55">再核对一下</button>
              <button type="button" disabled={cart.busy} onClick={() => void cart.confirm()} className="inline-flex h-11 flex-1 items-center justify-center gap-1.5 rounded-full bg-[#0F5132] px-4 text-[12px] font-semibold text-white shadow-[0_10px_22px_rgba(15,81,50,0.2)] disabled:opacity-55">
                {cart.busy ? <LoaderCircle className="size-4 animate-spin" /> : <CheckCircle2 className="size-4" />} {cart.busy ? "提交中…" : `确认下单 ${milliMoney(quote.total_milli)}`}
              </button>
            </div>
          </div>
        </div>
      ) : null}
    </>
  )
}
