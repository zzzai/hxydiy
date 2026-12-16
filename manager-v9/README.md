# 店长端 v9 · 生产实时数据版

新店长端 UI 的独立静态应用，构建产物提交在 `admin-react/public/manager-v9/`，由既有生产入口 `/technician/store` 在登录/企微校验之后跳转到 `/admin/manager-v9/index.html` 使用。

## 路由与回退

- 新版入口：企微工作台 → `/technician/store` → 登录/企微校验 → `/admin/manager-v9/index.html`。
- 旧版完整功能：`/technician/store?legacy=1`（券 / 学习 / 巡检拍照与复核 / 采购下单 / 收货 / 盘点 / 现场操作 / 完整回访流程）。
- 旧版通知深链：带 `order` / `review` / `inspection` / `notice` / `workbench_notice` 的 `/technician/store?...` 保留走旧版，不会被跳转。
- 旧版其它路径（`/technician/store/recordings`、`/technician/store/learning` 等）保持原样。

## 数据与权限

- 登录/会话复用现有 admin manager 槽：`hxy_admin_token` / `hxy_admin_staff`；不新增登录，不另存 token。
- 只读调用同源 `/api/v1/admin/v2/manager/*` 真实接口；不写业务数据。写操作通过页面上的旧版入口回到现有生产流程。
- 本店实时数据：today / workbench / daily / daily/team / member-insights / member-followups / supply/shelf / supply/inventory / supply/purchases/orders / live-service-position-map / feedback / member-profile。
- 本期**不伪造**的数据：营收财务口径、体质检测聚合、会员 14 项报告/原文、AI 会员判断/经营建议/问数、会员卡余额权益（接口未返回）。相关页面显示"暂未开放/未接入"或明确说明，不使用 v9 演示值。
- 真实 API 有分页上限：`member-insights` 每页最多 30，本应用已合并两页取全。

## 开发 / 构建

```bash
npm ci
npm run build   # 输出到 ../admin-react/public/manager-v9（base=/admin/manager-v9/）
npm run dev     # http://127.0.0.1:4176，/api 代理到生产用于只读联调
```

本地 dev 联调需要在 localStorage 注入现有管理员会话（由父应用登录后就有），不要将任何 token/密码写入仓库。

## 目录

- `src/live/api.ts`：同源 API 客户端 + 类型
- `src/live/LiveApp.tsx`：加载、页面切换、详情、账号面板
- `src/live/pages/*`：工作台 / 日常 / 巡检详情 / 现场 / 会员 / 会员详情 / 经营
- `src/components/manager/c/CShell.tsx`：v9 shell 与展示组件（复用 v9 基线，`CPageHeader` 支持真实用户名/隐藏 AI）
- `src/live/ui.tsx`：时间、金额、空态、错误态等
