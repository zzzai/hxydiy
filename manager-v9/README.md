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
- **采购货架完整采购链路**：商品卡加入采购车 → 采购车调数量/移除 → `purchases/preview` 实时报价 → 二次确认弹窗 → `purchases/{id}/confirm` 下单 → pending 查回执/ordered 查进度；localStorage+服务端恢复原请求；未自动下单/付款；收货/退货走旧版。
- **采购货架（货架式展示）**：货品→采购货架按分类呈现暖米色货架台面 + 双列/三列商品卡（真实图、单位/编号、名称、规格、木色搁板投影），支持商品搜索与分类 chips；不虚构价格，采购车/下单走旧版入口。
- **会员 AI 智能分层与 AI 跟进策略**：会员页调用 `POST /admin/v2/manager/ai/member-segments`，展示 AI 生成互斥分层（成员编号、优先级、证据、每层是否跟进/时机/渠道/做法/不要做），支持只看本层/分层筛选/重新生成；会员详情 AI 分析返回 `segment` 与 `follow_up` 并新增策略四行。仅经营/服务参考，不写会员标签、不自动联系；DNC 强制暂不联系；服务端校验 33/33 覆盖。
- **2026-12-17 向本店店员开放**：以 `hxy_admin_staff` 或 `hxy_technician_staff` 识别本店 manager/staff/technician；技师经 `/technician/members` 进入；店员模式仅显示会员目录、会员档案、TCM 13/14 风险、AI 会员分析与问 AI；无管理导航/写工作台。
- **2026-12-17 全量数据 + AI 扩展**（本店服务人员授权；顾客已同意）：member-directory / member-records/{id}（完整手机号、会员卡/余额/快照、权益、逐笔消费与支付拆分、充值、偏好/画像、服务记录、反馈、回访任务、DNC）/ tcm-reports（检测方真实 9 项体质倾向+生命体征+原站链接）/ revenue-overview（真实会员消费实收）/ wellness-overview（12/33 报告、9 项分布）/ ai/member-analysis、ai/store-advice、ai/ask（生产 DeepSeek）。读取档案、报告与 AI 写审计；仅本店范围。
- **真实 13/14 项风险**：TCM 只读适配层已扩展返回 `finger_pulse_report.risk_estimate`（女性 14 项含妇科；男性/无妇科项 13 项，不补造）、`physical_therapy_index`（2 项）、`meridian_bar_chart`（8 项）；会员报告与经营体质检测均展示实际返回项。另有 9 项体质倾向 + 心率/血氧/湿气 + 原站链接。AI 不做诊断、不自动写库/外发；不向模型发送手机号/姓名。
- 写操作（巡检拍照/复核、晨会录音、回访提交、采购、库存、员工考核等）仍走旧版 `?legacy=1` 的完整流程；新 UI 所有相关页面提供入口。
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
