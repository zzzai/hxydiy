# hxy-diy 当前状态

## 2026-12-30 尊享卡扣款总览缺票提醒

[尊享卡收银](https://hexiaoyue.com/card/) 已发布 `history-alert-20261230-f17cdf6bf9`，对应分支提交 `cde0c7c46a319779627ebcd219101fea10552777`。总览按当前筛选显示待补数，满 3 笔标红并提示「请及时补齐，超过 3 笔未补将无法继续收银。」仅文案提醒，未增加收银限制。「查看待补」保留当前筛选并跳至待补记录。

## 2026-12-30 尊享卡收银满三张缺票红色提醒

[尊享卡收银](https://hexiaoyue.com/card/) 已发布 `receipt-alert-20261230-8742c89f80`，对应分支提交 `9bc98fb34af7d21f01887cd064c20e87e3e3869b`。本人待补小票满 3 张时，查卡框上方显示红色提醒和「去补小票」。低于 3 张恢复普通提示，清零隐藏。仅提醒，不限制收银。

## 2026-12-30 尊享卡跨店消费总览与主卡本金清零人数

[尊享卡收银](https://hexiaoyue.com/card/) 已发布 `ledger-summary-20261230-e51c2394bb`，对应分支提交 `0e00bd30dc5faa673927818fcf4884df3e906d6a`。扣款记录将当前筛选内的消费会员、主卡本金清零人数和净扣合并展示，按本金和赠送金对照净扣与全店当前余额。清零人数按主卡去重，口径见[跨店消费统计](contracts/hetang-transferred-card-cashier.md#跨店消费统计)。

## 2026-12-30 尊享卡普通收银移除更多操作

[尊享卡收银](https://hexiaoyue.com/card/) 已发布 `simple-checkout-20261230-4a3b0aedac`，对应分支提交 `78bc1aa0f331c5a105a109fb9de549b1cff88b54`。普通收银不再展示「更多操作」，扣款后上传小票。无验证码结算弹窗保留凭证上传、票面录入和分扣查询。改用普通收银时不携带凭证草稿的单号和照片。

## 2026-12-30 尊享卡普通收银成功后上传小票

[尊享卡收银](https://hexiaoyue.com/card/) 已发布 `post-receipt-20261230-016ff38128`，对应分支提交 `4906ced599f9911fac5ce95630ef376d2568ce99`。普通收银在扣款成功后展示「上传小票」。无验证码结算保留凭证弹窗内的上传和识别，扣款记录仍可补传。

## 2026-12-30 尊享卡同票分扣入口

[尊享卡收银](https://hexiaoyue.com/card/) 已发布 `ticket-more-20261230-9bc5628899`，对应分支提交 `325776e407494eb9a28a87f73032915271c8de50`。收银页默认折叠「更多操作」，展开后可填写门店、结账单号及查询同票已结金额。凭证结算和上传小票流程不变。

## 2026-12-30 尊享卡待补小票提醒与历史原图复核

[尊享卡收银](https://hexiaoyue.com/card/) 已发布 `receipt-notice-20261230-28701ed829`，对应分支提交 `6e9d3922804bbafd980d65d4f1fbe4e9587f1057`。收银页展示本人待补张数，超过 3 张时突出提醒，可直接打开本人待补列表。提醒不限制扣款。已全退原单仍可查询，不再计入待补和待核对。

## 2026-12-30 尊享卡小票核对与收银录入差异

[尊享卡收银](https://hexiaoyue.com/card/) 已发布 `receipt-review-20261230-68cd50ff0e`，对应分支提交 `535a38c919349e26503781152949a83e25ba16aa`。正式小票实收按卡内净扣、登记另收和已复核的额外收款核对。唯一匹配的自定义加钟纳入票面统计并保留录入差异提示，其他不一致的项目或金额保留待核对，详见[小票自动核对](contracts/hetang-transferred-card-cashier.md#小票自动核对)。

## 2026-12-30 尊享卡桌面查询与扣款列表精简

[尊享卡收银](https://hexiaoyue.com/card/) 已发布 `simplify-20261230-ec5d5553f4`，对应分支提交 `83ad1a405b1234fee8043a115bd6351414037427`。收银页保留整行查卡输入框和查询按钮，去掉重复的标题和提示。扣款记录和店长最近扣款列表去掉卡片缩略图，保留卡尾号。缺票记录和筛选入口标红，店长工作台有待补票时标红对应数字。

## 2026-12-30 尊享卡收银桌面界面更新

[尊享卡收银](https://hexiaoyue.com/card/) 已发布 `desktop-20261230-0d59d73bac`，对应分支提交 `08e59eda27adbb15f5ece87aa7fb69967eb7a1a7`。收银员与管理员共用新版导航、表单和列表。扣款记录按单展示，展开看票面、项目、短信及可用操作。小票重拍提示和已指派接手人保留在列表。扣款统计口径、金额、权限、核验方式及打印纸张尺寸不变。

## 2026-12-23 票面核对默认折叠展示

[二店尊享卡收银](https://hexiaoyue.com/card/) 已发布 `receipt-compact-20261223-42abfd9`，业务提交 `42abfd960e14985e04adaf51144cfc1785e29c11`。记录卡的「票面核对」默认折叠，只显示纸张数、结账单号、卡扣金额及不一致项数；点击后仍可查看分纸明细和逐项比对，展开后的字段比对改为紧凑多列布局。仅调整展示，不改识别、核对统计、台账或人工复核。

## 2026-12-23 小票分纸抄录、字段比对与明细自动展示

[二店尊享卡收银](https://hexiaoyue.com/card/) 已发布 `receipt-sep-20261223-13e58aaca0`，业务提交 `13e58aaca0561a91d75fd09ab65270102bd8a90e`（分支 `codex/card-cashier/consumption-stats`）。识别结果按物理纸张分开抄录到 `papers`（门店结账单、预览单、尊享卡消费小票），记录卡新增只读「票面拆分与字段核对」区，逐张展示项目、时长、钟类、技师、份数、折免、实收与门店付款方式，并逐项比对票面字段与当前记录（一致/不一致/票面补填/票面未载）。只有严格核平的结果写入 `receipt_review` 消费统计；未核平或已更正的旧缓存只进 `receipt_insight` 展示，不改扣款金额、卡余额、手工复核或 `receipt-reviews.json`。参见[票据核对与统计契约](contracts/hetang-transferred-card-cashier.md#小票自动核对)。

## 2026-12-19 双票核对与扣款总览

[二店尊享卡收银](https://hexiaoyue.com/card/) 已发布 `receipt-pair-1219-45121a351a`，业务提交 `2fb2f2d`。扣款记录合并为「扣款与跨店消费总览」。收银员和店长均可见全店剩余主卡金和赠卡金，订单筛选及明细权限不变。两联相同只计一次，不同门店结账单独立核平后与原单逐项比对，固定服务按目录及已入账项目唯一识别时长。参见[票据核对与统计契约](contracts/hetang-transferred-card-cashier.md#小票自动核对)。

## 2026-12-19 尊享卡短信记录独立查询与订单关联

[二店尊享卡收银](https://hexiaoyue.com/card/) 已发布 `sms-log-1219-d948cc52c0`，业务提交 `0f2730f`。电脑端新增「短信发送记录」菜单，按手机或卡号后四位、日期、发送状态筛选。收银员查本人，店长查本店。扣款记录按原单关联短信，显示验证状态与运营商回执，可展开查看重发。「跳到收银单」直达订单，原统计区保持不变。未留存关联的旧记录不推测。详见[会员短信发送记录契约](contracts/hetang-transferred-card-cashier.md#会员短信发送记录)。

## 2026-12-19 尊享卡短信发送记录

[二店尊享卡收银](https://hexiaoyue.com/card/) 已发布 `sms-history-1219-d99dd02653`，业务提交 `3c7a471`。选择会员后，可在会员资料和收银页打开「短信发送记录」。店长看本店，收银员看本人经手的短信。列表区分短信受理、运营商回执和验证码使用状态。已清理的历史记录无法补回，后续按[会员短信发送记录契约](contracts/hetang-transferred-card-cashier.md#会员短信发送记录)保存脱敏摘要。

## 2026-12-14 尊享卡小票核对与重拍提示

[尊享卡收银](https://hexiaoyue.com/card/) 已发布 `receipt-retake-1214-b4f43ba99b`，业务提交 `c8d2e07`。票面模糊、反光、被遮挡或拍错票时，网页提示原因，收银员可重拍后点击「重新上传小票」选择文件，也可稍后补拍。已有原图时保留原图，识别服务故障和账目差异另行提示。上传门店结账单后由已配置的视觉服务读取明细，系统按原单逐项校验。匹配项用于扣款记录、消费统计、导出与重打，未能确认的字段提示核对，原扣款和余额保持不变。备份包含 `receipt-ai/`，须与历史票面补录一并恢复。[小票自动核对契约](contracts/hetang-transferred-card-cashier.md#小票自动核对)

## 2026-12-14 尊享卡收银与交班

[独立收银系统](https://hexiaoyue.com/card/) 已发布 `checkout-1214-796e9f8715`，业务提交 `0d30ae0`。收银确认后余额变化会中止本单，凭证结算按服务门店、营业日和结账单号控制分扣。支持尾款抵扣后另收差额、断线找回回执、小票复核、补退明细、交班对账及余额待办导出。新增收银辅助表、索引和只读视图，原账和余额已核对。真实短信、门店打印机和现场操作待门店验收。[分扣与交班契约](contracts/hetang-transferred-card-cashier.md#分扣与交班)

## 2026-12-12 尊享卡历史小票补录

[独立收银系统](https://hexiaoyue.com/card/) 已发布 `receipt-stats-20261212-8ced6179`。扣款记录可展开「小票识别明细」，跨店统计和逐单导出读取经核对的票面服务与产品。同票分扣合并计数，选钟单列。原扣款和余额不变。补录文件在服务器状态目录单独保管并备份，恢复账本时须另行恢复该文件。门店实际登录验收待完成。

## 2026-12-12 荷塘悦色跨店消费统计

[尊享卡收银](https://hexiaoyue.com/card/) 的「扣款记录」已上线跨店消费统计和逐单导出，按更正后的有效原单统计服务规格、排钟、点钟、加钟和产品。用原单付款门店筛选，未登记的门店、未记录的钟类和未分类的手输行单列。业务提交 `4c9231d`，独立服务版本 `consumption-stats-20261212-4c9231d7`。已核对线上静态资源、未登录访问限制和只读汇总。尚未由门店现场验收。

## 2026-12-09 尊享卡扣款记录增加数据总览

[门店收银](https://hexiaoyue.com/card/) 的扣款记录页新增“扣款数据总览”，按当前筛选的消费会员显示消费会员数、扣款主卡金、扣款赠卡金、剩余主卡金、剩余赠卡金。金额分别按赠送金凭条拆分；剩余主卡金/赠卡金取全店当前账本。发布版本 `overview-total-20261209`，业务提交 `3ef5de1`；本地 63 项测试和 35 个子测试通过，生产入口 200，未改数据库结构、未写入业务数据。真实账号登录后的视觉验收仍待门店完成。

## 2026-12-04 尊享卡取消逐单扣款送审

正式收银和练习环境已运行 `1b8268263b366bff315ebe046ce0883148967583`。收银员用顾客短信验证码或已设置的消费密码结账。历史逐单核验保留已办结果和小票，误提未入账的旧单由原经手人撤回。换号和错单更正沿用原流程。[门店收银](https://hexiaoyue.com/card/) · [主干专项检查](https://github.com/zzzai/hxydiy/actions/runs/47329515125)

## 2026-12-04 尊享卡取消逐单扣款送审

正式收银和练习环境已运行 `1b8268263b366bff315ebe046ce0883148967583`。收银员用顾客短信验证码或已设置的消费密码结账。历史逐单核验保留已办结果和小票，误提未入账的旧单由原经手人撤回。换号和错单更正沿用原流程。[门店收银](https://hexiaoyue.com/card/) · [主干专项检查](https://github.com/zzzai/hxydiy/actions/runs/47329515125)

## 2026-12-04 尊享卡可扣本卡赠送金

本次赠送金功能上线版本为 `6a4f06e018fe353d47e9e7a651e446c8b6fa2c6c`。门店所称「赠卡」对应每张尊享主卡原档里的「赠送金余额」。主卡本金用完后，收银员逐单勾选「店长知悉」，顾客用原有短信或消费密码确认。上线核对了 871 张主卡，591 张有赠送金，其中 172 张当前本金为零且还有赠送金。正式账本可扣本金合计 1,011,651.20 元，赠送金合计 881,666.00 元。练习账本虚拟余额 9.00 元。真实顾客付款和实体小票留给门店现场验收。[门店收银](https://hexiaoyue.com/card/) · [主干专项检查](https://github.com/zzzai/hxydiy/actions/runs/47323965704)

## 2026-12-04 尊享卡多项自定义收费已上线

[荷塘悦色尊享卡收银](https://hexiaoyue.com/card/) 当次上线版本为 `3024a659a5a03e0935cdf307a20ce99fa80db20f`。每单可连续添加多个自定义项目，分别填说明和金额，可逐行编辑、移除，或与固定价项目合并结账。小票、扣款记录和导出保留各行，原单更正按行对照。会员详情和结账页左上角提供「← 返回查会员」。本版本也包含号码异常恢复、单笔更正指派和补扣差额展示。发布后核对了 871 张正式主卡，可扣余额合计 1,011,651.20 元。独立练习账本可用一元测试项目或自定义金额，核验时虚拟余额为 9.00 元。[收银专项检查](https://github.com/zzzai/hxydiy/actions/runs/47312686640)

## 2026-12-04 尊享卡首次认领已上线

荷塘悦色独立收银服务已运行 `8260d79e11c9259843648fea253d88adc3784205`。原店关闭后，已有独立核实号码的主卡继续短信收银，缺号或共用号的顾客可在新店首次认领，使用本人短信或消费密码确认每笔消费。核验时有 871 张主卡、733 个原核实号码，本店可扣余额合计 1,011,651.20 元。门店真实收码、客户输密及实体小票仍待现场验收。[门店收银](https://hexiaoyue.com/card/) · [业务变更](https://github.com/zzzai/hxydiy/pull/504)

## 2026-12-04 尊享卡扣款记录、人工核验与更正

[尊享卡收银](https://hexiaoyue.com/card/) 上一版运行 `1bd4a0f7b6dd5885ee16d447ce21e719da3d7dc6`。收银首页直接显示经手的最近五笔扣款。收银员可从原单申请更正、从待办跟进人工核验，在处理结果中打开对应记录和小票。管理员可核对凭证、申请项目与差额，再逐单处理。上线后核实 871 张主卡，余额合计 1,011,651.20 元，真实扣款和短信请求均为 0。实际收码和门店实体打印机仍待现场验收。

## 2026-12-04 头等舱先行价目与会员总表

[尊享卡收银](https://hexiaoyue.com/card/) 独立生产版本为 `727d43ed35c8b378720c95ea26be28a629a40e28`。两份门店价目已合并为 14 个规格。871 张主卡已逐卡同步登记资料，733 张已绑定短信号码，138 张须人工核验。截至本次核验，本店可扣余额合计 1,011,651.20 元，实际扣款和短信请求均为 0。

## 2026-12-04 尊享卡手机号同步、无号核验和打印

[尊享卡收银](https://hexiaoyue.com/card/) 当前运行 `1b3b81914e2c633a3c6ab52fe5daae964a67c2e8`。新原店顾客表新增 723 个手机号绑定，累计 724 张主卡可用已核实的号码，另 147 张待核对。无可用号码的顾客可出示原店凭证申请管理员逐单批准。已入账单可打印小票，流水支持按查询条件导出 CSV 和打印。公网已核对完整号查卡、新版资源、两个岗位的申请队列和流水报告。核验时生产扣款与短信请求均为 0；实际收码和实体打印机验收待门店办理。

## 2026-12-04 尊享卡可先选项目再验证手机号

[尊享卡收银](https://hexiaoyue.com/card/) 的独立生产版本为 `a8bb6d51db3555c1d4995b958b8c9dbcae089bd4`。仅缺完整原留手机号的可用主卡已能多选项目、加钟及试算；当前单重新检查号码后可继续短信验证。公网已用收银员账号核对缺号卡试算，并用管理员账号核对只读权限。发布核验时 871 张卡中 1 张绑定核实号码，870 张待补；正式扣款、短信请求均为 0。首笔收信与扣款待门店验收。

## 2026-12-04 尊享卡收银逐页复核

独立入口 [尊享卡收银](https://hexiaoyue.com/card/) 当前运行 `38b6049e10f810b94d3045055bb6a4a20d993488`。已上线断线订单核对及关闭、按生效版本提交更正、整单误记核查、审核结果回读、查卡与交班改进。两种岗位的公网站点查询均通过；发布前后备份逐表比对，871 张卡、原档、核实手机号及业务流水保持一致。核验时真实扣款与短信均为 0。门店真机收信和线下误扣处置仍待业务验收。逐页标准见 [产品 PRD](product/hetang-transferred-card-cashier-prd.md)。

## 2026-12-04 尊享卡会员详情已上线

主域名 [尊享卡收银](https://hexiaoyue.com/card/) 当前运行 `f567b1f3ceed3c42c43c84a41e23eaf33b362ef7`。选卡先显示会员原档、本店账本和有权限查看的本卡明细。线上已用收银员与管理员账号核对资料，正式备份已逐卡解密比对原表 871 张卡、每张 22 项。期初本金合计 1,011,651.20 元，核验时生产短信和扣款均为 0 笔。门店真实收银验收待办。

## 2026-12-04 荷塘悦色尊享卡收银与短信核验

主域名 [尊享卡收银](https://hexiaoyue.com/card/) 运行独立服务版本 `f4b685bdca443b158bda0c4b0e8d21d4507bae90`。871 张尊享主卡沿用已核对的原店本金。收银员与管理员可按卡号、手机号或尾号查余额，正常扣款及正额补扣均需验证原留手机号。当前原始导出可绑定完整手机号 1 张，另 870 张待补齐可核实的对照资料。已完成登录、查卡、选项、结账、流水、更正、审核、改密的桌面和窄屏合成测试。公网已核验两种账号的查询、流水筛选、恢复收据及发布资源。核验结束时生产短信请求与扣款均为 0 笔。首笔真实短信收取及消费由门店办理。参见 [业务契约](contracts/hetang-transferred-card-cashier.md)。

## 2026-11-13 顾客会员卡只读概览已上线

- [PR #497](https://github.com/zzzai/hxydiy/pull/497) 合并 `d50941d67579944a201464b4931e40aad3808efd`；[CI 43456867992](https://github.com/zzzai/hxydiy/actions/runs/43456867992) success；[Deploy 43457778128](https://github.com/zzzai/hxydiy/actions/runs/43457778128) success；current=`github-d50941d67579-43457778128`；health ok/production。
- 顾客本人登录后只读显示身份/权益、逐卡来源余额快照及核验日期；年度卡余额不适用；储值余额不称本金、不拆赠金、不进入 DIY 钱包；历史消费/优惠显示未核实。
- 来源卡按已核验 `meiguanjia_export` + 门店1显式过滤，不依赖旧 `membership_store_id`；全局身份复用既有 `membership_snapshot` 并集。
- 页面换号/退出/迟到401/网络错误和重试行为已用真实 React renderer 测试；完整页面合成预览地址 `http://127.0.0.1:4179/?store=1`（本机合成 API，非生产数据）。
- 生产只读核验：匿名接口 401；用户/会员卡/订单/券计数保持 users447/cards102/orders0/coupons10；无数据库迁移、无余额更新、无历史账单导入、无15卡恢复。
- 门店19项、Excel/WPS、真实微信/摄像头/现场本人核验仍待人工。

## 2026-11-13 会员同步回执四项修复已上线（A）

- [PR #495](https://github.com/zzzai/hxydiy/pull/495) 合并 `16aed90999ec017114d56bbd2cb87e99e4742576`；[CI 43444886747](https://github.com/zzzai/hxydiy/actions/runs/43444886747) success；[Deploy 43445761524](https://github.com/zzzai/hxydiy/actions/runs/43445761524) success；current=`github-16aed90999ec-43445761524`。
- 修复：冲突批次整批失效且顺序无关；先门店隔离再聚合；`no_new` 不覆盖 `last_success`；历史 blocked 与追加 `current_processing`（原范围授权、用户暂缓、授权时间未记录）分离；note 冲突整批不挂载、`attempt_at` 优先级、无时区/非法 shape 诊断、页面 applied 三态。
- 验证：定向 19 passed；完整后端 1366 passed/30 skipped/103 subtests；admin build + 321 tests。 生产 loader SHA `53095e5f...` 与独立 8 例验收一致（Codex）。
- 生产只读：public health `ok/production`；回执历史成功与当前 `paused_by_user` 分开，errors/conflicts 空，15候选未提交；备份 `pre-github-16aed90999ec-20261113T151735Z.dump` 校验 OK，恢复演练成功。
- 本批无数据库迁移、无会员导入、无旧数据修改、无自动发券/短信。
- 生产只读接口验证由独立验收完成后补录；门店19项与 Excel/WPS 仍待人工。

## 2026-11-13 券运营验收补强与会员脱敏回执已上线

- [PR #493](https://github.com/zzzai/hxydiy/pull/493) 合并 `28d85bbea72382e415664a0712b353bb32b26736`；精确 [CI 43412185121](https://github.com/zzzai/hxydiy/actions/runs/43412185121) 和 [Deploy 43412883940](https://github.com/zzzai/hxydiy/actions/runs/43412883940) 成功，current=`github-28d85bbea723-43412883940`。
- CSV 导出专项：真实 `ledger`/`redemptions` 路由覆盖公式样本、前导空白、逗号/引号/换行、55行分页、模板/状态/北京日期筛选、核销时间窗、脱敏和导出审计；修复前导空白公式未防护、导出缺日期参数/台账日期筛选。Excel/WPS 打开仍待人工。
- 会员同步接入服务端 allowlist 脱敏回执：上次成功 `MEMBER-SYNC-ZHB-20261106-3CARDS`（3卡/3人，备份恢复通过）；最近 `MEMBER-SYNC-ZHB-20261113-READONLY` 阻塞（116来源卡、15新候选、未提交、业务写入0）。当前有效卡102是数据库事实，不从回执推断，页面不标“已同步”。
- 新增门店逐项验收表 `acceptance/coupon-operations-store-acceptance-20261113.md`；11项主流程+8项补充全部保留待人工，未创建/核销生产测试券。
- 生产只读核验：健康200；receipts `available=True`、last success/blocked attempt 正确；membership `receipt_available`；没有调用会写审计的导出接口，没有业务写入。
- 本批无数据库迁移。真实 Excel/WPS、门店手机/摄像头/现场本人核对、真实会员同步提交仍待人工。
- [验收与回退](release/coupon-acceptance-20261113.md)。

## 2026-11-13 券报表北京时间自然日已上线

- [PR #491](https://github.com/zzzai/hxydiy/pull/491) 合并 `5b77cde049d5ba1f06b881f485eb5a6f3a4da81b`；精确 [CI 43382303392](https://github.com/zzzai/hxydiy/actions/runs/43382303392) 和 [Deploy 43382920670](https://github.com/zzzai/hxydiy/actions/runs/43382920670) 成功，current=`github-5b77cde049d5-43382920670`。
- 券概览/核销记录新增可选 `start_date`/`end_date`：按 `Asia/Shanghai` 自然日解释，显式换算为 UTC 半开区间；默认 `days` 仍为 UTC 滚动窗口，旧接口含义不变。
- 边界验证：2026-11-11T15:59Z（北京 11-11 23:59）排除，2026-11-11T16:01Z（北京 11-12 00:01）纳入；缺日期 422；范围最多 90 天。
- 前端券概览增加日期范围，空值显示 UTC 滚动 30 天，选择后显示北京时间自然日及起止日期。
- 生产只读核验：健康 200；`start_date=2026-11-12/end_date=2026-11-12` 返回 `asia_shanghai_natural_day` 与 `utc_start_at=2026-11-11T16:00:00+00:00`；`days=30` 仍返回 `utc_rolling_days`。无业务写入。
- 本批无数据库迁移。真实门店财务口径、课程/题库写入和自动化执行器仍未完成。
- [验收与回退](release/coupon-shanghai-date-boundary-20261113.md)。

## 2026-11-13 经营分析数据源与 UTC 边界已上线

- [PR #489](https://github.com/zzzai/hxydiy/pull/489) 合并 `c04cc7a1986c6d8de2032640f8759de6c59560c4`；精确 [CI 43377980123](https://github.com/zzzai/hxydiy/actions/runs/43377980123) 和 [Deploy 43378482044](https://github.com/zzzai/hxydiy/actions/runs/43378482044) 成功，current=`github-c04cc7a1986c-43378482044`。
- `/admin/operations-summary` 明示 `period.timezone=UTC` 和 `data_sources`：交易来自 DIY 订单、不含智荟宝、取消/退款/退款驳回排除、项目名使用冻结快照、不能称为全店真实营收。
- 经营分析页增加同一数据源边界提示；未改变历史报表数值、订单、价格或支付。
- 生产只读核验：健康 200，门店经理接口返回 UTC 和 data_sources，无业务写入。
- 本批无数据库迁移。真实门店财务口径和外部收银受控关联仍需另行确认。
- [验收与回退](release/analytics-source-boundary-20261113.md)。

## 2026-11-13 学习治理与会员只读状态已上线

- [PR #487](https://github.com/zzzai/hxydiy/pull/487) 合并 `330879aff11ba2cc64de68a1624bb9b302e3a27b`；精确 [CI 43374072137](https://github.com/zzzai/hxydiy/actions/runs/43374072137) 和 [Deploy 43374976600](https://github.com/zzzai/hxydiy/actions/runs/43374976600) 成功，current=`github-330879aff11b-43374976600`。
- 新增只读学习治理接口/页面：课程版本、章节/题量、内容哈希、安排/提交、AI 调用/失败/token 审计；不返回答案/解析、不代答、不评分、不自动排课、不调用模型。
- 顾客列表增加只读会员概览：旧 `is_member` 标记、来源卡有效/年卡/储值卡/30天到期；无安全批次回执时显示“待核实”，不读取私有输入、不修改导入器。
- 生产只读核验：`/api/v1/admin/v2/learning/overview` 返回 12 个课程版本、8 次 AI 调用/7257 tokens/1 次失败；`membership/overview` 返回本店 330 顾客、102 张有效来源卡、最近观测 2026-11-05；没有业务写入。
- 本批无数据库迁移、无真实学习任务/评分/会员卡写入、无顾客或健康数据外发。P2 的经营分析口径整合、自动化执行器仍未完成，不冒充交付。
- [验收与回退](release/learning-membership-governance-20261113.md)。

## 2026-11-13 肩颈与腰臀主图风格统一已上线

- [PR #484](https://github.com/zzzai/hxydiy/pull/484) 已合并发布；运行 SHA `f2876481ec3727feda65ceebe56916a62c702ab9`，current=`github-f2876481ec37-43368772505`。精确 [CI 43368314990](https://github.com/zzzai/hxydiy/actions/runs/43368314990) 与唯一 [Deploy 43368772505](https://github.com/zzzai/hxydiy/actions/runs/43368772505) 通过。
- 两张主图改为同一套白底留白、淡绿水彩、圆润荷叶帽IP，保留自然肩颈动作与腰臀完整床面支撑。使用独立 `main-v3` 文件；旧主图和详情v2保留。此次图片提交没有价格、券规则或数据变更。
- 顾客端生产构建、62项既有测试通过；实际React与隔离合成API在375/390px通过菜单/详情图片及无溢出核验，完整图片与截图已目视检查。真机现场体验不冒充自动化验收。
- 真实备份与隔离恢复通过；发布前备份恢复基准与发布后71张表的行数、内容摘要完全一致，其中70张为业务表。无迁移、回填，验证业务写入0。
- 828项MANIFEST、188个运行Python文件、14项公网资源验证通过；两张v3主图与保留详情的公网SHA一致，旧图仍保留。
- 本次发布以已合并主干`7c5ab06ae4e7c1eff828c6fb92e85996cb90cb26`为基线，包含此前独立合并的[券运营PR #483](https://github.com/zzzai/hxydiy/pull/483)；不是回退到旧后台，也不把该批业务改动记作图片提交。后端运行文件与该受检主干一致，数据库结构版本保持。
- [设计与截图](design/care-hero-style-20261113.md)、[验收与回退](release/care-hero-style-20261113.md)、[脱敏证据](release/evidence/care-hero-style-20261113.json)。本次事实补录不再次部署。

## 2026-11-13 女神草本泡原价119元已生效

- 用户确认的单项价格更新已完成：门店1 `hxy-nvshen-60` 门店价119元、会员价79元、团购价89元；适用主项5折券展示59.50元。公网目录已实读验证。
- [PR #481](https://github.com/zzzai/hxydiy/pull/481) 合并 `dcbf9dea87f20d85390080ca4c4a7b2be9ddfd3e`，精确 [CI 43358722673](https://github.com/zzzai/hxydiy/actions/runs/43358722673) 通过；11项隔离测试及真实备份/独立PostgreSQL恢复演练通过。
- 正式价格事务仅执行1次：关闭原价记录109的有效期，新增价格记录156及1条审计；旧价格金额和版本保留，重复预览零变化。事务内其余69张表（含迁移版本）摘要与行数保持，会员、余额、订单/选单及历史记录未改。
- 本次为价格数据发布，没有部署应用或修改结构；运行current仍为`github-819c265d5f73-43271983870`，API容器未更换。11月1日菜单来源与冻结学习版本作为历史证据保留，禁止重放旧菜单发布脚本覆盖新价。
- [验收与回退](release/goddess-price-20261113.md)、[脱敏证据](release/evidence/goddess-price-20261113.json)。事实补录不重复执行价格更新。

## 2026-11-13 腰臀肩颈图片与领券菜单简化已上线

- [PR #479](https://github.com/zzzai/hxydiy/pull/479) 已合并并发布；运行 SHA `819c265d5f73ea44f11ca71c95faf22da5cc8520`。精确 [CI 43271270953](https://github.com/zzzai/hxydiy/actions/runs/43271270953) 和唯一 [Deploy 43271983870](https://github.com/zzzai/hxydiy/actions/runs/43271983870) 成功，current=`github-819c265d5f73-43271983870`。
- 腰臀舒理疗、肩颈通理疗使用独立 v2 主图及长详情图，统一既有水彩品牌风格，修正人物姿态和床面支撑。旧图片文件保留；详情依据用户产品手册的60分钟步骤和套盒内容整理。
- 已领券菜单移除顶部重复半价说明；五个足疗/SPA主项仍显示门店价5折，九个排除项目及到店核销说明保留。不改变领取、本人绑定、一次核销、会员或价格规则。
- Trusted PR Gate 改为原生 Actions 总作业，保留主干可信工作流与精确head证据核验，取消手工登记检查及写check权限；分支保护未变。54项仓库合同及11项门禁行为测试通过。[修复依据](release/trusted-pr-gate-20261113.md)。
- 顾客端构建、11项资产/详情/价格测试、53项域测试与完整CI通过；实际React + HTTP + 隔离PostgreSQL九项流程验收通过，375/390px无价格控件重叠。图片逐张目视检查；真实手机体验仍不冒充自动化验收。
- 真实备份恢复演练通过，无迁移和回填。71张表（含迁移版本）实际发布前备份恢复基准与发布后行数、内容摘要一致，70张旧业务表保持；验证业务写入0。
- 811项MANIFEST、187个运行Python文件与22项公网资源一致，四张新图公网哈希匹配；后端和迁移与上版相同，健康检查通过。本次事实补录不再次部署。
- [验收与回退](release/care-project-images-20261113.md)，[脱敏证据](release/evidence/care-project-images-20261113.json)，[Unslop适用性](design/unslop-ui-assessment-20261113.md)。

## 2026-11-12 半价券主项范围与持券菜单价已上线

- [PR #477](https://github.com/zzzai/hxydiy/pull/477) 已合并并上线，运行 SHA `6909c2d69f9517a705ce9b651741ecbfc8e909f8`。精确 [CI 43246307925](https://github.com/zzzai/hxydiy/actions/runs/43246307925) 与唯一 [Deploy 43247328012](https://github.com/zzzai/hxydiy/actions/runs/43247328012) 通过；current=`github-6909c2d69f95-43247328012`。
- 登录领取本店有效未使用半价券后，菜单与项目详情显示足疗、SPA五个主项的门店价5折持券价：44.5/64.5/54.5/64.5/89.5元，不叠加会员价。其余九个项目不参与，小项、加项、痛症调理及套盒保持普通价格。
- 海报、领取页、券包与店长核销页同步范围。店长需显式确认适用范围后核销；新单券海报仍核对本人。扫码券不进入普通自动选券或旧订单直接抵扣，核销前选单仍展示参考价。
- 定向后端33项、独立PostgreSQL并发1项、前端价格合同2项、仓库合同52项、双端构建及完整CI通过。实际React、真实HTTP、隔离PostgreSQL的8项流程通过，375/390像素无价格按钮重叠。真实手机短信、微信/企微摄像头与现场本人核对仍由门店人工验收。
- 真实备份恢复演练通过；本批无迁移或回填。生产 `70` 张原业务表行数与内容摘要一致，会员、余额、价格表、旧券、订单及历史记录未改，验证业务写入0。
- 上传等待期间，门店新增2次真实海报生成及1条登录校验记录；已保留上传初始基准和差异证据。额外恢复正式发布前的真实备份，71张表（含迁移版本）的行数和内容摘要与发布后完全一致，证明变化发生在发布前，未回写或撤销正常业务。
- `792` 项MANIFEST、`187` 个运行Python文件和 `9` 项公网资源一致；生产目录五个持券价与九个非参与项目逐项核验通过。本次事实补录不重复部署。
- [验收与回退](release/coupon-main-project-pricing-20261112.md)，[脱敏证据](release/evidence/coupon-scope-20261112.json)。

## 2026-11-12 单张海报领券与本人核销已上线（真机待人工验收）

- [PR #475](https://github.com/zzzai/hxydiy/pull/475) 已合并；候选 `560f2d89f520eccf0dcdf663426f8708db19a01b`，合并及运行 SHA `a8b8c931b9dd1e5686ce6550aaf3093e96462848`。精确 [CI 43215598983](https://github.com/zzzai/hxydiy/actions/runs/43215598983) 与唯一 [Deploy 43216379246](https://github.com/zzzai/hxydiy/actions/runs/43216379246) 通过。实际 current=`github-a8b8c931b9dd-43216379246`。
- 店长“券→发券”生成新 IP 海报与独立领取二维码。首位顾客必须短信登录，券绑定本人；本人重复打开返回同一张券，其他人扫码显示已领取。店长扫码仅预览，核对本人并明确确认后一次核销；并发核销只一次成功。旧 `c.` 公开海报与旧券保持原规则，应新生成海报才能使用新规则。
- 隔离真实 HTTP、PostgreSQL 和实际 React 全流程通过；并发抢领、并发核销、重复提交、新顾客无历史到店记录、跨店权限及隐私保护已验证。海报为用户确认 v6，导出972×1296、背景与两栏顶线对齐、二维码保持同底色静区；972/720/540宽度可解码。
- 真实备份和独立库恢复、迁移演练通过。生产 `69` 张原业务表逐表记录摘要和行数完全一致；仅迁移版本记录更新，新增空表 `coupon_poster_links`，没有回填或改写旧会员、余额、订单、优惠券。验证过程业务写入0。
- 发布后 `779` 项 MANIFEST、`186` 个运行容器 Python 文件、`8` 项公网入口/资源核验一致；health正常，新接口拒绝未授权或无效请求。生产短信已配置且调试验证码关闭；未发真实短信、未领取或核销真实券。
- 真机短信收取、微信/企微摄像头和现场本人核对仍由门店人工验收；二维码截图无法替代本人核对。本次事实文档补录不再次部署应用。
- [验收与回退](release/coupon-poster-single-claim-20261112.md)；生产脱敏证据 `docs/release/evidence/coupon-poster-20261112.json`。完整备份和只读基准保存在仓库外受限操作目录。

## 2026-11-07 新店开业工具与开业检查已上线（店 2 待建档）

- [PR #407](https://github.com/zzzai/hxydiy/pull/407) 合并 `e14dc2bd07b0155627fec59dd66a190afef55163`，[PR #408](https://github.com/zzzai/hxydiy/pull/408) 合并 `9ffb81c89a155132ad96e9ae3acd13853d610058`；最终 main 为 `9ffb81c8`。精确 [CI 42343983827](https://github.com/zzzai/hxydiy/actions/runs/42343983827) 与唯一 [Deploy 42344217202](https://github.com/zzzai/hxydiy/actions/runs/42344217202) 成功，实际 current=`github-9ffb81c89a15-42344217202`。
- 发布后 `/api/v1/health` 为 `ok/production`，`/`、`/admin/`、`/technician/` 均 200；容器内 `provision_store.py`、`link_staff_technician.py` 存在且模块入口可运行；发布后可用磁盘约 3.4GiB。
- 新增门店配置复制工具 `provision_store.py`：只读预览、preview hash、总部管理员 actor、PostgreSQL 备份摘要校验；复制已发布项目/当前价格/目录选项/加购/首页/空间，项目、加购、空间编码加前缀，选项跨店引用重映射；重复执行幂等，不修改源门店。
- 新增店长绑定技师档案工具 `link_staff_technician.py`：只允许在职店长、同店技师、一对一绑定；预览、备份校验、审计；不改角色、门店范围或权限。
- 开业检查从门店资料/服务位/项目/首页扩为增加负责人（在职且绑定技师档案）、未离职技师、有效门店价，共 7 项；店 1 只读核对负责人 2、技师 9、服务位 17、已发布项目 16、有效价格 16、首页 1，全部通过。
- 本批无数据库迁移、无店 1 业务数据写入、无顾客外部消息；店 2 尚未建档。等待开业日期、门店资料、布局、店长/技师/企微名单和价格确认后，先做生产只读 dry-run。
- 运维注意：脚本需在容器 `/app` 下用 `python -m scripts.provision_store`、`python -m scripts.link_staff_technician` 运行；直接 `python scripts/...` 缺少 `app` 包路径。

## 2026-11-02 新菜单与员工学习已上线（真机待人工验收）

- [PR #405](https://github.com/zzzai/hxydiy/pull/405) 已合并，候选 `10fdde70b6431b5454b1286c1d86fbe89309e2d7`，运行提交 `1b90b4bf52c86ce32d723c71ada7ec2715f53099`。精确 [CI 41334021818](https://github.com/zzzai/hxydiy/actions/runs/41334021818) 与唯一 [Deploy 41334455709](https://github.com/zzzai/hxydiy/actions/runs/41334455709) 成功；实际 current=`github-1b90b4bf52c8-41334455709`。本次事实文档补录不再次部署应用。
- 紫薇壹号店14项新菜单已按用户图稿同步，原11个项目ID沿用，新增3项、旧3项归档。旧价格仅结束适用期并追加8条价格，不删除历史；团购价、选项版本、会员权益和旧业务资料保留。两种套盒仅按1280元/10次展示，禁止当单次服务提交；不再售卖“现煮草本泡”。公网目录逐项核对名称、时长和门店/会员价格通过。
- 已按用户明确授权新增 `learning_course_versions`、`staff_learning_assignments`、`staff_learning_events` 三表，发布不可变正式课程12课36题。前后端学习开关均已启用，沿用现有企微工作台与店长/技师角色。进度保存、答题、错题复习与店长辅导真实接口已接通；未自动安排课程，未发送消息。店长安排后，技师可在学习入口查看本人课程。
- 发布前真实备份恢复核对63表10,879行一致；增量迁移后62张原业务表逐条不变。菜单/课程导入后10,878条原业务记录的保护字段不变；菜单与课程重复预览均零变更。开关启用只修改 `STAFF_LEARNING_ENABLED`，使用同镜像重建API，数据库容器与其他配置保持，启用过程数据库快照完全一致。
- 验证包含隔离PostgreSQL菜单/课程与迁移8项、既有学习42次真实HTTP和权限/重复请求验收、必需CI。生产核验541项MANIFEST、175个安装Python文件、9个运行文件及14项公网资源通过。现有店长与技师身份的线上只读HTTP、未登录拒绝、跨店参数拒绝、答案隐藏及缓存响应通过；不等同手机企微或员工现场验收。最初验收脚本使用旧凭据版本被认证保护拒绝，改为读取当前版本后通过，未改变认证规则或账号。
- 清理仅涉及用户批准的21个历史发布工作目录：7,159文件先归档到本机并试恢复逐项校验，再核对运行引用后删除；归档SHA256=`464c09bd0d628b07ecc50149878e04b241a9e9ed9f3abd43acdc9d5437dad603`。未删除生产版本、数据库卷、旧备份或开发工作区。发布后可用磁盘约3.9GiB。原预览和未验收巡检、画像、报告风险、AI视频功能未带入。
- 本日会员独立批次已新增3张储值卡、2位会员，另1卡归属已有会员；403旧用户92旧卡及钱包/财务保护通过，结果405用户95卡，重复预览零新增。私有输入与回执留在仓库外，不提交个人明细。
- 脱敏发布证据：本机 `output/menu-learning-release-20261102/PRODUCTION-RESULT.json`、`production-verification-1b90b4bf52c8-41334455709.json`；服务器私有回执 `/root/hxy-diy-private-operations/menu-learning-release-20261102/`。回退先关闭学习并保留三表与学习历史，应用可回到前一验证版本；不得用旧全库覆盖新业务数据。

## 2026-10-27 店长默认进入门店工作台（已上线，真机待人工确认）

- [PR #403](https://github.com/zzzai/hxydiy/pull/403) 已合并；候选 `1ce705b095e4bd4452b25848219dd3239fe5d8a3`，合并/运行 `0d85f98eaa7d2937bec0cb1554ef00505ca2e0b1`。精确 [CI 40446323341](https://github.com/zzzai/hxydiy/actions/runs/40446323341) 和唯一 [Deploy 40446641527](https://github.com/zzzai/hxydiy/actions/runs/40446641527) 成功，备份、恢复演练、部署和验证 job 通过；actual current=`github-0d85f98eaa7d-40446641527`。
- 根因是默认首页把有技师档案的店长送到本人服务页。现按店长角色统一默认 `/technician/store`，普通技师仍 `/technician/today`；兼任技师的店长保留主动切换本人服务入口。无身份、权限、门店范围或数据库变更，不混入每日必做/两入口预览。
- 服务器定向37项和类型检查通过；新增预期在修复前失败2项。内置浏览器使用哈希核验源码及合成HTTP，核验兼任店长、纯店长、普通技师的实际React回调落点及本人服务/门店往返。独立Playwright脚本受工具限制未执行；不宣称真实企微、手机或BFCache通过。
- 发布后只读核验 520 项MANIFEST、170 个安装Python文件、7个运行文件、编译后的默认入口逻辑及10项公网资源哈希；health正常、迁移集合不变、备份校验通过。验收未调用生产业务API或写业务数据。证据保存在 `output/manager-default-entry-20261027/`。

## 2026-10-27 店长评价通知已启用（企微受理，终端待人工确认）

- [PR #401](https://github.com/zzzai/hxydiy/pull/401) 已合并，候选 `a3414fce2464cd59d4bd7baf22bffde941f23276`，合并/运行 `a4459b52a8947ab6b4e3ee0770e5521b271c1262`；精确 [CI 40368092274](https://github.com/zzzai/hxydiy/actions/runs/40368092274) 和唯一 [Deploy 40368846317](https://github.com/zzzai/hxydiy/actions/runs/40368846317) success，备份、恢复演练、部署和验证 job 通过。actual current=`github-a4459b52a894-40368846317`。
- 只读核验 520 项 MANIFEST、170 个安装 Python 文件、7 个运行文件及 10 项公网入口/资源哈希通过，health=`ok/production`。迁移集合与前版相同，发布备份 checksum 通过。
- 发现原订单收件名单仍指向张震测试账号后，新增独立 `WECOM_FEEDBACK_NOTIFY_USERIDS`，两类评价可单独配置；空值兼容旧行为，显式无效名单不回退。22 项隔离合成通知合同通过。未改变原订单通知名单、权限或 UI。
- 按用户本轮明确授权，核验紫薇壹号店马文静当前有效绑定及企微姓名后，仅发出 1 条标注“测试”的卡片；企微接口 accepted=1、invalid=0。真实终端送达、点击与手机显示仍由店长人工确认，不能写为已读或真机验收通过。
- 生产 `WECOM_VISIT_FEEDBACK_NOTIFY_ENABLED=true`，评价专用名单精确匹配马文静；在发布锁下备份配置，只调整上述两个评价设置，用同镜像重建 API。数据库容器、应用版本和其他环境值保持；无历史补发、无顾客外发、无操作脚本生产业务写入。
- 服务器脱敏回执：`/root/hxy-diy-private-operations/wecom-review-enable-20261027/activation-v2/enable-result.json`；本机 `output/wecom-review-enable-20261027/` 保存发布核验及脱敏回执。完整配置备份与个人 UserID 不入 Git。店长每日必做/两入口改版仍仅在原独立预览，本次事实补录不再次发布应用。

## 2026-10-27 #399 既往发布核验（通知启用前）

- [PR #399](https://github.com/zzzai/hxydiy/pull/399) 已合并；候选 `cf884537f4ce972df51ec5c063e9807692f09900`，合并/运行版本 `abbdbd9aa20c767dc13259c7504fa75a28481c62`。精确 [CI 40357711435](https://github.com/zzzai/hxydiy/actions/runs/40357711435) 与唯一 [Deploy 40358856792](https://github.com/zzzai/hxydiy/actions/runs/40358856792) 成功，备份、恢复演练、部署和验证 job 通过；实际 current=`github-abbdbd9aa20c-40358856792`。
- 服务评价与独立扫码评价共同进入店长评价列表和低分待办；类型与 ID 共同定位，OAuth 回跳保留正确来源。跟进连续点击只保存一次，失败保留输入，可重试并回读。审计以中文结果和数量展示。
- 新增扫码评价通知开关在生产实际为 false，未发送本批真实测试卡，未补发历史评价。启用和一条店长验收卡等待用户明确外发授权；原服务评价触发范围保留。API accepted 仅表示受理，不代表送达/已读；进程内 best-effort 不等于可靠队列。
- 只读验收通过 520 项 MANIFEST、170 个安装 Python 文件、7 个运行文件及 10 个公网入口/资源哈希；health=`ok/production`，备份 checksum 通过。迁移集合与前一版完全一致；未新增数据库迁移或清理旧数据。核验业务 API 调用、数据库查询和业务写入均为 0。
- 隔离后端 74 项、前端定向 19 项、真实 React 合成浏览器 6 组及类型/构建/必需 CI 通过；真实企微/门店验收交由人员。店长每日必做及两入口简化界面仍仅在原独立预览工作区，未混入本批。
- 证据：`output/takeover-20261026/production-verification-abbdbd9aa20c-40358856792.json`、`deployment-result.json`、`production-notification-flag.json`；操作边界见 `operations/takeover-feedback-20261026.md`。此次事实文档补录不再次部署应用。

## 2026-10-26 总控接管核验：PR #398 已上线

- DeepSeek 目标已暂停；最后 PR [#398](https://github.com/zzzai/hxydiy/pull/398) 的服务记录状态功能已发布。候选 `97efa631a33cf89f1036d7be368d36611e9a7165`，合并及运行版本 `a6ab7bf0d8d06949db407777edc82016a1002407`。
- 精确 CI [40341341317](https://github.com/zzzai/hxydiy/actions/runs/40341341317) 与 Deploy [40342184822](https://github.com/zzzai/hxydiy/actions/runs/40342184822) success；备份、恢复演练、部署、验证 job 均成功。接管时 `current` 实际指向 `github-a6ab7bf0d8d0-40342184822`。
- 总控只读复核 520 项 MANIFEST、170 个安装 Python 文件、3 个运行文件、10 个公网入口/资源哈希；健康检查 `ok/production`。与前一版 `github-6da97254fbf1-40294434239` 的迁移集合及内容一致，发布备份 checksum 通过。核验过程无业务 API 调用、无数据库查询/写入、无重复部署。
- 现场使用仍由人验收。店长每日必做及两入口简化界面仍在独立预览工作区，未混入此版本。评价闭环修复当时处于分支隔离验证；当前结果以上方 2026-10-27 记录为准。
- 本机证据：`output/takeover-20261026/github-handoff-snapshot.json`、`output/takeover-20261026/production-verification-a6ab7bf0d8d0-40342184822.json`。接管记录见 `operations/takeover-feedback-20261026.md`。

更新时间：2026-10-27（Asia/Shanghai）

本文件只记录三个开发窗口开始任务时需要知道的当前事实。发布和回滚历史保存在 `docs/WORK-STATUS.md`。

## 2026-10-25 顾客个人中心既往发布（包含于当前版本）

- `CUSTOMER-ACCOUNT-FEEDBACK-20261025` 已上线：[PR #384](https://github.com/zzzai/hxydiy/pull/384)，候选 `9794f9fb9db42018a6df21706a8d55b56855c681`，合并/生产 `96d26e118f1af3936e86707861607448961fd95c`；精确 [CI 40153564705](https://github.com/zzzai/hxydiy/actions/runs/40153564705) 与唯一 [Deploy 40153790913](https://github.com/zzzai/hxydiy/actions/runs/40153790913) 成功，备份/恢复演练/部署/验证 job 成功。实际 current=`github-96d26e118f1a-40153790913`。
- “我的”保留会员身份大卡片，常用入口两行三列：服务记录、待评价、检测报告、服务号、联系门店、超级星期二。服务记录默认收起；点击记录或待评价后展开对应列表并定位。服务号和周二活动使用说明弹层，沿用原活动规则。
- 独立评价成功后的“返回菜单”直达 `?store=1&view=menu&page=projects`，不再先经过菜单/报告导航页。评价失败保留输入并提示重试，连续点击有即时请求门禁，换号后不展示前一身份记录或接收迟到结果；删除了由最近50条数据推算的累计展示，没有删除历史记录。
- 生产核验 519 项 MANIFEST、169 个安装 Python 文件、3 个运行源文件和 113 个公网入口/资源哈希一致，health=`ok/production`；备份 checksum 通过，迁移集合及内容未变，后台首页与 API 主入口源文件和前版一致。本次不含数据库迁移、历史数据清理、会员/价格规则或其他未验收功能。
- 合成 React、完整 App 身份隔离测试、TypeScript/构建、375/390px 浏览器验收与必需 CI 通过；生产核验业务API调用0、数据库查询0、业务写入0。真实微信手机验收交由人员完成，不以合成测试替代。详见 `operations/customer-account-feedback-release-20261025.md`；事实文档收尾不再次部署。

### 2026-10-25 管理后台既往发布（包含于当前版本）

- `ADMIN-DAILY-OPERATIONS-20261024` 已上线：[PR #382](https://github.com/zzzai/hxydiy/pull/382)，候选 `25565e39ab0782b25eed03ee645af111e689f5f9`，合并/生产 `f705ff522c8498d3d83f44a58ab54f595086b16f`；精确 [CI 40111030635](https://github.com/zzzai/hxydiy/actions/runs/40111030635) 与唯一 [Deploy 40111537521](https://github.com/zzzai/hxydiy/actions/runs/40111537521) 成功，备份/恢复演练/部署/验证 job 成功。实际 current=`github-f705ff522c84-40111537521`。
- 今日工作台读取现行服务位/选单，正常执行项目不再误报缺旧订单；到店选单保留无座提交及失败恢复。待办知悉后继续保留，指派/关闭具备行锁与重复保护；评价状态和说明一次保存，失败保留草稿；总部员工姓名、登录名、角色、门店和状态组合筛选生效。
- 生产核验 511 项 MANIFEST、169 个安装 Python 文件、3 个运行源文件和 10 个公网入口/资源哈希一致，health=`ok/production`；发布备份 checksum 通过，迁移集合及内容与前一版一致。本批没有数据迁移、清理、充值、退款、发券或外发消息。
- 隔离合成 PostgreSQL 的42项真实网络HTTP断言与13项浏览器验收已通过，覆盖保存回读、并发/重复操作及门店权限；最终候选仅补修旧前端接口断言和UTC/北京时间跨午夜测试日期。生产复核业务API调用0、数据库查询0、业务写入0；人工现场验收仍由人完成。详见 `operations/admin-daily-operations-release-20261025.md`。事实文档收尾不再次部署。

### 2026-10-24 目录修复既往发布（包含于当前版本）

- `ADMIN-CATALOG-RECOVERY-20261024` 已上线：[PR #380](https://github.com/zzzai/hxydiy/pull/380)，候选 `c6128ce43b13db1be84c22dfded30813c3efe2f3`，合并/生产 `8362674795a09da45c3e4402efd6e84b1993fa7f`；精确 [CI 40081262322](https://github.com/zzzai/hxydiy/actions/runs/40081262322) 与唯一 [Deploy 40081627303](https://github.com/zzzai/hxydiy/actions/runs/40081627303) 成功，备份/恢复演练/部署/验证 job 成功。实际 current=`github-8362674795a0-40081627303`。
- 服务项目编辑按真实接口限制校验，图片上传携带门店；已发布可选内容先创建草稿再编辑，重复/并发复用一份草稿，旧版不可变，保存后校验发布并刷新返回状态。页面内容、操作记录、分群和规则使用业务表单或中文摘要，未知历史字段保留；停用规则只是配置，未启用执行、发券或消息。
- 生产核验 510 项 MANIFEST、169 个安装 Python 文件、3 个运行源文件与 10 个公网入口/资源哈希一致，health=`ok/production`；本次备份文件 checksum 通过。迁移集合及内容与前一版一致，没有数据库结构、凭据、余额、会员或历史订单变更。
- 验收使用隔离合成 PostgreSQL（51 项真实 HTTP）、27 项后端目录合同、30 项前端定向检查、TypeScript/构建和真实组件浏览器保存/发布回读。生产复核不调用业务写接口、不查询顾客数据，业务写入 0；人工现场验收仍由人完成。详见 `operations/admin-catalog-recovery-release-20261024.md`。本次事实文档收尾不再次部署。

### 2026-10-23 移动待办既往发布（包含于当前版本）

- `MOBILE-WORKBENCH-CLOSEOUT-20261023` 已上线：[PR #378](https://github.com/zzzai/hxydiy/pull/378)，候选 `415adf80992337e91e37a44d98dce33ea5ed8526`，合并/生产 `7684ff3bab9c9540d38a4caa67fbbd3b62a3166d`；精确 [CI 39978453389](https://github.com/zzzai/hxydiy/actions/runs/39978453389) 与唯一 [Deploy 39979231372](https://github.com/zzzai/hxydiy/actions/runs/39979231372) 成功，备份/恢复演练/部署/验证 job 成功。实际 current=`github-7684ff3bab9c-39979231372`。
- 店长近30天待补记录按技师汇总，技师从历史服务筛选并补填本人可写记录；顾客是否确认与记录是否完成分开。知悉不再冒充解决，重复知悉不重复审计；返回只读刷新、失败重试、迟到身份响应和末页保存均覆盖。
- 总控核验504项 MANIFEST、169个安装 Python 文件、4个运行源文件及管理/店长/技师入口 HTML、主 JS/CSS 一致，health=`ok/production`。本批没有新增迁移、款项或外发消息；核验未调用业务 API、未查询数据库、业务写入0，不声称完成生产顾客业务或真机验收。
- 本批不等于全部收尾：旧“超过30分钟未开始”口径还需排除已开始/已结束履约；旧漏单扫描依赖支付 Order，不能自动启用；现行模型自动异常检测、服务位冲突待办和人工真机验收待办见 [接管交付](operations/mobile-workbench-closeout-20261023.md)。发布事实文档收尾不再次部署。

### 2026-10-23 DeepSeek 移动待办既往发布（包含于当前版本）

- 接管时只读核实 current=`github-5329b35a771a-39960000171`（PR #377）。其移动异常展示、知悉入口保留；本批修正知悉即消项等语义，并补齐记录待办。不能把旧阶段“已知悉后消失”的描述继续当成现行规则。

### 2026-10-23 评价与券预算既往发布（包含于当前版本）

- `STORE-FEEDBACK-QR-20261023` 已上线，固定入口为 `https://diy.hexiaoyue.com/?store=1&view=feedback`。无座位、无需登录，主动评分 / 建议选填，提交后可返回菜单或查看本人检测报告；不创建订单、占位或技师评价关系。
- 评价 PR #370 与券预算 PR #371 已包含于当前版本；预算跨入口保护 [PR #372](https://github.com/zzzai/hxydiy/pull/372) 合并/生产为 `59de5b564788111a61c3943dedf6fe66ad4f348a`，实际 current=`github-59de5b564788-39914869286`。精确 [CI 39914253425](https://github.com/zzzai/hxydiy/actions/runs/39914253425) 与唯一 [Deploy 39914869286](https://github.com/zzzai/hxydiy/actions/runs/39914869286) 成功；发布资格、备份恢复演练、部署与验证通过。
- 生产核验：504 项 MANIFEST、168 个安装 Python 文件、9 个运行源文件（3 个评价、6 个券预算入口/保护）及公网 HTML / 主 JS / 评价 chunk 一致，health=`ok/production`。revision 仍为 `20261026_coupon_budget`，本次预算补修没有新增迁移；旧 12 条反馈与 5 个券模板保护摘要不变，旧模板预算仍为空。验收没有提交生产测试评价或发券，业务写入 0。
- 券预算计数与发放使用同模板事务锁，覆盖已有人工、领取、分享、新客及邀请奖励入口；已发预算模板面额/类型保护及购买人/邀请人有序锁已验。预算为空的既有行为不变，不改发券开关、权限或旧券。A5 PDF / PNG / SVG 二维码已交付，公开评价入口和前端资源与首次发布一致；微信真机和实物扫码仍交人验收。
- 早期容量失败及并行重试取消记录保留；先由外部成功发布包含评价的 `6bd447a`，总控核验并交付打印，之后总控仅发布上述 `59de5b5` 预算补修，没有回退旧版本。GitHub 回执读取网络中断只恢复读取，没有重复 dispatch。详见 `operations/store-feedback-qr-20261023.md`；事实文档收尾不再部署。

### 2026-10-21 店长手机工作台既往发布（能力包含于当前版本）

- `MANAGER-MOBILE-20261020` 已上线：[PR #299](https://github.com/zzzai/hxydiy/pull/299)，候选 `646f50332ba49218051656c6806ce237e42f0a66`，合并/生产 `576bcc25982ad742d8767cb65beb1ec5c9d195e4`；精确主干 [CI 39468039639](https://github.com/zzzai/hxydiy/actions/runs/39468039639) 与唯一 [Deploy 39468665453](https://github.com/zzzai/hxydiy/actions/runs/39468665453) 成功。实际 current=`github-576bcc25982a-39468665453`。
- 店长默认进入手机“门店工作台”：选单筛选/分页、确认/取消/配位、加选审批及全店座位只读详情；座位关联异常不展示选单内容，换单后详情不静默切换。店长与技师会话隔离、既有权限和价格快照规则保持，不新增后端接口、权限或数据库结构。
- 最终候选的22项浏览器合成验收通过；总控核验479项MANIFEST全部通过，店长入口与顾客端公网HTML/JS/CSS和安装目录一致，health=`ok/production`，核验业务写入0。未调用可能惰性清理占位的seat-map接口；真实企微、手机/BFCache和门店现场未验，交人验收。详细证据见 `WORK-STATUS.md` 顶部；本次文档收尾不再次部署。

### 2026-10-20 顾客头疗分组既往发布（能力包含于当前版本）

- `CUSTOMER-SCALP-GROUP` 已上线：[PR #297](https://github.com/zzzai/hxydiy/pull/297)，候选 `151de654e7f94e12c2c0c5fc61653eadf45cbd56`，合并/生产 `6bd164881a5291fbeb69f5426ba4e039ca90881d`；精确主干 [CI 39440984059](https://github.com/zzzai/hxydiy/actions/runs/39440984059) 与唯一 [Deploy 39441666460](https://github.com/zzzai/hxydiy/actions/runs/39441666460) 成功。实际 current=`github-6bd164881a52-39441666460`。
- 仅将现煮草本泡的头疗从“再放松一会”移入“重点多按一会”，保留原 choice/direct linked project 路径，不计入局部部位优惠。其他项目、旧版头部放松、内容、价格、时长、API/迁移/权限与品牌素材不变；已合并的企微人员脚本随主干携带，本批不执行建号或改数据。
- 84 项定向测试、TypeScript、375/390px 合成真实组件布局及必需 CI 通过；完整 479 项 MANIFEST、公网 HTML/JS/CSS 与安装目录哈希一致，health=`ok/production`。生产未执行顾客业务写入，未做微信/现场验收；详见 `WORK-STATUS.md` 顶部。本次事实文档不再次部署。

### 2026-10-18 报告中心既往发布（能力包含于当前版本）

- `CUSTOMER-REPORT-CENTER-20261018` 已上线：[PR #281](https://github.com/zzzai/hxydiy/pull/281)，主干/生产 `6c3179850f25907ac9081672c67329b5867959fd`；精确 [CI 39126459099](https://github.com/zzzai/hxydiy/actions/runs/39126459099) 和唯一 [Deploy 39136488194](https://github.com/zzzai/hxydiy/actions/runs/39136488194) 成功。实际 current=`github-6c3179850f25-39136488194`，472 项 MANIFEST、211 安装/202 运行 Git 文件、正式主干顾客制品全部 132 文件和公网 HTML→主 JS→报告页 chunk 一致，health=`ok/production`。
- `view=reports` 停在既有报告中心，顾客点击后查看报告；原 `view=return` 继续旧直达语义。建议自动回复使用 `https://diy.hexiaoyue.com/?store=1&view=reports`；本次没有修改企微自动回复配置。无后台/技师/API/数据库结构变化，上一批店长与三人接入能力保持；59 表发布前后行摘要完全相同，不新建或重放绑定。真实备份恢复演练、checksum 通过，revision 仍为 `20261018_wecom_store_manager`。
- 微信/企微真机、真实跨源返回手势及三人本人首登由人验收，未观察的结果不算通过。发布前精确清理三个可重建 source.local 缓存和一个已停自有测试容器，未动镜像、数据卷、源码、旧版本或备份；发布后可用 3090600 KiB，低于下一批 3 GiB 门槛，后续须重新检查容量，不继续自动清理或降低门槛。详见 `WORK-STATUS.md` 顶部；本次共享事实文档合并不再部署。

### 2026-10-18 v2 员工接入既往发布（能力包含于当前版本）

- `WECOM-STORE-STAFF-20261018` 已上线：[PR #280](https://github.com/zzzai/hxydiy/pull/280)，候选 `4b04149f17e59e6939e19fbc1e0f894bede9acd8`，合并/生产 `bfa16198b34666e28ff8ed2d5d7924000b909664`；主干 [CI 39123372817](https://github.com/zzzai/hxydiy/actions/runs/39123372817) 成功。原 [Deploy 39123878971](https://github.com/zzzai/hxydiy/actions/runs/39123878971) 因解包后容量不足而失败，此结果保留；仅清理本批可重建缓存后，同一已核验包经原发布器单次服务器恢复成功，未重传、新 dispatch 或降低门禁。实际 current 为 `github-bfa16198b346-39123878971`。
- 新版本 470 项 MANIFEST、211 安装/202 运行 Git 文件与两端及企微入口公网资源匹配，健康 `ok/production`；真实备份恢复、演练迁移及正式迁移通过，revision=`20261018_wecom_store_manager`。店长仅接受唯一同店授权的 scoped 会话；技师权限不变，降级遇店长空 technician_id 身份时拒绝，应用回滚不得删除新身份。
- 已批准三人完成建号/绑定：恰好新增 3 Staff、2 Technician、1 本店店长授权、3 外部身份、3 审计；59 表所有旧行保持，预览及同批重放均零新增。真实个人清单仍只在服务器私有目录；不修改旧账号/旧授权/顾客/订单/余额，不发密码或短信。三人本人首次登录未观察；此前专用测试身份已通过真实 Windows 企微首登，不能替代三人的现场验收。手机、BFCache 和真实报告来源仍未验。

### 2026-10-18 v1 既往发布（下述待验/未建号为当时快照）

- `WECOM-TECHNICIAN-20261017` 已上线：[PR #278](https://github.com/zzzai/hxydiy/pull/278)，合并/发布 `05a837d1c7e45145b71243709a1e3ad996006162`；精确主干 [CI 39114153899](https://github.com/zzzai/hxydiy/actions/runs/39114153899) 和唯一 [Deploy 39114515295](https://github.com/zzzai/hxydiy/actions/runs/39114515295) 成功，实际 current 为 `github-05a837d1c7e4-39114515295`。三张新表已迁移至 `20261017_wecom_technician`，真实备份/隔离恢复及备份 checksum 通过。
- 468 项 MANIFEST、209 个安装 Git 文件、200 个运行 Git 文件及两端/企微入口公网资源匹配。企微功能已启用，同一 Secret 的在职/可见性验证、一次性浏览器绑定、角色和门店隔离保留；回调日志查询串保护及合成 303/no-referrer 检查通过。应用主页指向 `https://diy.hexiaoyue.com/technician/wecom`，其他应用字段未改。
- 已获批的单个专用测试 Staff/Technician/身份绑定及一条绑定审计已创建，重复执行零新增，原员工/技师资料哈希不变；没有创建顾客单或派单。真实企微登录、真实报告来源、手机/BFCache 和营业现场仍未验。三位正式员工的单店真实角色接入为独立后续任务，尚未建号/绑定，不计入本次完成；详见 `WORK-STATUS.md` 顶部。

### 2026-10-17 既往发布（能力已包含于上文当前版本）

- `SEAT-OPTIONAL-SELECTION-20261017`已上线，实际安装`github-8b352fab2208-39005452064`。业务[PR #276](https://github.com/zzzai/hxydiy/pull/276)，已审候选`b97b18795dc9353f30aa104cb2b1430159937eb7`，合并/发布`8b352fab22085c56bfa691fb092c7987b43a074e`；精确main [CI 39005206802](https://github.com/zzzai/hxydiy/actions/runs/39005206802)与唯一[Deploy 39005452064](https://github.com/zzzai/hxydiy/actions/runs/39005452064)成功，包含既定备份、隔离恢复和发布验证。
- 顾客可先在门店内无座配置并提交私有选单，原键重试不重复下单；店长在同门店为原单后配服务位，保留项目配置和金额。配位进入`waiting_service`且不提前开始服务；原顾客会话可读回位置，技师复用既有开始、结束、v7记录及历史流程。没有数据库结构迁移、凭据修改或顾客数据可见范围扩张。
- 实际current前后稳定，完整MANIFEST 459项、安装及运行后端99个raw Git文件、两端公网HTML与5个引用资源哈希通过；新配位OpenAPI合同、health `ok/production`、匿名选单401及本次备份checksum通过。此次终验只读、0业务写且未直连数据库；三端合成闭环已通过，真实微信/手机与营业现场仍待验。证据路径及SHA见`WORK-STATUS.md`顶部；本记录合并不再次部署。

### 2026-10-15 既往发布与同步记录（以下current和容量均为当时状态，既有能力包含于上文当前版本）

- `TECHNICIAN-BASIC-TAGS-VISIBLE-20261015`已上线，实际安装`github-1fa97d179c1f-38725804357`。业务[PR #271](https://github.com/zzzai/hxydiy/pull/271)，候选`5dd23262f79c75e8554321ea001dde1a53a03368`，合并/发布`1fa97d179c1f15e8d842d108d26dab13ca023f54`；精确main CI `38717299576`与唯一Deploy `38725804357`成功。
- 技师服务交接把既有年龄段和性别从折叠项移到主流程第一步直接展示；年龄档仍为互不重叠的25–29至60以上，性别仍只有男、女，重点部位及保存、可见范围、权限和历史兼容均未改变。完整MANIFEST 457项通过，CI制品、安装文件和公网主JS/CSS哈希一致，运行后端选项源码匹配精确Git blob，health为`ok/production`。真实技师登录、微信手机及门店服务结束现场仍待验。详见`operations/technician-basic-tags-visible-release-20261015.md`；本记录合并不再次部署。
- `CUSTOMER-REPORT-NO-EXTRA-CONSENT-20261015`此前已上线，能力已包含于上文当前版本；其当时安装为`github-0b88c66e5763-38713160429`。业务[PR #272](https://github.com/zzzai/hxydiy/pull/272)，候选`7143d636564ab001c71add291d31fd8d3fe48921`，合并/发布`0b88c66e57639fe70ef8e5f09a10f6ddf48a5d72`；精确main CI38709471700与唯一Deploy38713160429/attempt1成功。2026-10-15 17:45:27完成终验：MANIFEST457项、安装/运行后端103个raw Git文件、公网HTML/主JS/CSS/报告lazy/IP精确hash、健康200/匿名报告401及实际新镜像隔离合成5项通过。实际API镜像`sha256:4f787978517092c416c59a946691fddc8730d45f1c82615ffe7696f84efae6d7`，current/API核验前后稳定。
- 检测时已授权的顾客查看本人报告不再经过DIY授权页、勾选或v2/active/来源授权证明门禁；保留本人JWT、当前登录版本、手机号短信证明、来源phone+report_no及原站URL校验。企微原`store=1&view=return`链接不变；验证登录后直达最近完整报告，Back到报告中心不循环打开，历史与“DIY 定制我的项目”可达。登录/读取不补写或删除consent/audit，不扩大员工、总部、照片或营销用途，菜单/QR/价格不变。
- 独立来源reader于17:25:34按精确SHA升级到`ed0964494f5c9627b46fc1da5f4ea21b166b7a0d0dcfd1b1f2026b7b0e45d42b`，预检、一致SQLite备份/独立恢复integrity及安装模块合成10项通过；仅重启TCM服务，原模块和两份备份保留。真机微信、真实OTP、真实原站/营业现场未验，未读取真人报告或照片。详见`operations/customer-report-no-extra-consent-release-20261015.md`；本记录合并不再次部署。
- `MEMBER-SYNC-ZHB-20261015`于14:43:09生产单次新增35卡/34名用户（23年卡、12储值卡），导入后276用户/57来源卡；旧242用户/22卡和钱包财务未改，同manifest重放0写。每日10:00、仅异常通知的单一automation-2已启用，依赖本机及智慧宝登录可用；未来批次需新核验，不复用当天56卡状态。wrapper/runbook尚未合并，不能把生产数据导入称为应用部署或脚本已入主干。见`operations/member-sync-zhb-production-result-20261015.md`。
- 此次发布前仅清理离机归档及逐文件恢复核验通过的7个旧重复解压输入，释放193978368字节；所有安装版本、DB、备份、rehearsal保留，可从归档或对应release恢复。终验可用5181919232字节（约4.83GiB），满足3GiB储备但长期容量风险仍保留；不降低门禁、不自动删历史版本或备份。

### 2026-10-15 11:45 上次发布记录（以下current为当时版本，品牌UI仍包含，报告授权门禁已由上文取代）

- `REPORT-CENTER-BRAND-20261014`已上线，实际安装`github-87fbff8afa50-38677354836`。业务[PR #269](https://github.com/zzzai/hxydiy/pull/269)，候选`6f8d3fbf91888fbe77057915d34d94c50808294f`，合并/发布`87fbff8afa506fab6beac09e9142b03ad69cf3a9`；精确CI38589195554和唯一部署38677354836成功。2026-10-15 11:45:08–11:45:12一次只读生产终验11项通过：current前后相同、完整MANIFEST455项、实际运行后端、新主JS/CSS/可达报告lazy/IP的安装公网SHA及健康通过。
- 报告中心采用用户确认的既有荷叶帽IP、白底品牌排版、14px灰色日期与“DIY 定制我的项目”整行入口。仅两个UI源码文件，不改P1报告直达/返回、身份/v2/API、菜单链接、价格、支付、QR或权限；不含总部新功能或报告/面部原图权限扩张。真实微信登录、本人报告及门店现场仍待验。见`operations/report-center-brand-release-20261015.md`；记录合并不再次部署。
- 发布前按明确授权，只清理已离机备份且Linux实际恢复验证通过的一份旧VSCode2a594版本，释放约670.3MiB；最新两版/运行工具、全部业务版本、数据库和备份保留。发布后可用5737888KiB（约5.47GiB）、磁盘86%仍预警，下次仍须通过原容量门槛。见`operations/capacity-recovery-20261015.md`；没有自动清理历史release或备份。

### 2026-10-14 上次发布记录（以下current为当时版本，P1修复仍包含于当前版本）

- `CUSTOMER-EXPERIENCE-P1-20261014`已上线，实际安装`github-d9b4e520675c-38550544089`。业务[PR #266](https://github.com/zzzai/hxydiy/pull/266)，HEAD `58b103f40e87b96c56a36b7e94a9b422c884f53b`，合并/发布SHA `d9b4e520675c75910704ba93b3632e65b7dbbab2`；精确main CI `38545634999`、唯一部署 `38550544089`及实际guarded步骤成功。2026-10-14 18:51:51一次只读生产终验10项通过：current前后相同、完整MANIFEST452项、安装/运行API两后端Git blob和公网主JS/CSS/可达报告lazy SHA一致，health为`ok/production`。
- 本批修复详情保存数量、关联来源撤销、本人受控追加与同行只读、完整目标修订差量及审批冻结。报告明确入口与企微原`?store=1&view=return`兼容，登录/首次查看后直开最近有效报告，原站返回进入报告中心，不自动再开；最新/历史/公开菜单可达。服务号`view=menu`与普通裸入口不被刷新误判为报告任务，既有本人v2动作/归属/撤回及no-referrer不变，不新增独立授权页。企微欢迎语无需因旧return链接失效而调整，本次未写企微配置。
- 真实隔离PG补验4个双线程场景、29实际HTTP、8实际阻塞线程通过；不外推所有竞争组合。新发布备份/强制隔离恢复流程成功，本次重复上传2文件与解压工作区按既有授权自动收尾，已安装版本/数据库/备份保留，未另清盘。终验可用5841888KiB（约5.57GiB）、磁盘86%仍预警。未改价格、素材/IP、支付、迁移、凭据或报告/照片权限；微信/provider真实返回、短信登录及门店营业现场仍待验。见`operations/customer-experience-p1-release-20261014.md`；事实补录不重复发布。

### 2026-10-13 上次发布记录（以下current与旧return说明为当时版本）

- `CUSTOMER-REPORT-ENTRY-DIRECT-01`及登录页精简已上线，实际安装为`github-6b139f8f9a5d-38421212461`。业务[PR #263](https://github.com/zzzai/hxydiy/pull/263)合并`0a8997fa18f7529f95b3ff38d66bc5f1615ddce4`；首屏精简[PR #264](https://github.com/zzzai/hxydiy/pull/264)合并/发布`6b139f8f9a5dadbe99beb67af705a75d6c8f7d12`，精确main CI`38420629981`及唯一正式部署`38421212461`成功。专用链接为`https://diy.hexiaoyue.com/?store=1&view=reports`：验证码“登录并查看报告”后直达最近一次有效原报告；有效会话及v2记录可直接进入。无额外必经勾选或报告列表；仅旧/缺失/撤回v2记录的已登录会话保留同页一次明确查看操作。无报告、日期不确定或链接无效时展示真实错误，不回退旧报告或猜测链接。
- 登录首屏仅保留手机号、验证码、主按钮及一次“仅查看本人报告”；完整既有v2说明默认折叠在“报告查看说明”，全文、版本和权限未变。375/390手机展开、键盘及错误状态、构建/类型检查与独立窄审通过；生产匿名入口及服务器/公网主JS、CSS、报告懒加载包SHA256一致、健康为`ok/production`。原`view=return`、服务号`view=menu`和QR/选单不改；企微自动回复已存在，本次未修改企微配置，需把欢迎语中的旧`view=return`换为专用报告链接。未发送真实SMS、读取真实报告或新增总部/员工权限；微信验证码到原报告的真实现场验收仍待顾客确认。见`operations/report-entry-direct-release-20261013.md`；补录文档不再次部署。

### 2026-10-12 上次发布记录（以下current为当时版本）

- `CUSTOMER-WECHAT-MENU-INSET-01`已上线，当前安装`github-4ae5135e020b-38246760294`：业务[PR #261](https://github.com/zzzai/hxydiy/pull/261)，HEAD`2f3a2b799e96f2f12b0c966868a78306bc8ea019`，合并/发布`4ae5135e020bb9a146da373d5446a63302820783`；精确CI`38246243138`及唯一部署`38246760294`成功。只移除微信公开菜单顶栏重复安全区占位，原版详情、价格/QR/报告/登录不动，普通浏览器及底部安全区保留。构建、252通过/1既有跳过，生产微信UA/安全区模拟6组通过及普通浏览器保护、我的登录/返回通过；完整MANIFEST、公网JS/CSS安装哈希、三端健康与14项价格核验通过。本次成功重复输入自动收尾，可用6963187712字节，历史release/数据库/备份不删；真实微信现场待重开确认。见`operations/wechat-menu-inset-release-20261012.md`；补录文档不再部署。

### 2026-10-12 15:08还原记录（以下current为当时版本）

- `CUSTOMER-DETAIL-RESTORE-01`已上线，当前安装为`github-9ff4212a6bcd-38214586508`：用户要求撤销本轮全部详情优化，业务[PR #259](https://github.com/zzzai/hxydiy/pull/259)，HEAD `60fd00321ec43d7279df1ca608d021ce83b8132b`，合并/发布SHA `9ff4212a6bcd273832257706ad6dca9a8e171ac5`；精确main CI `38213749899`与唯一正式部署`38214586508`成功。顾客源码/测试与#255前`c8460d5152a7b3c6551bda33144817a3166b3605`无差异，撤销#255–#258新增文案/布局/配置说明，服务号入口、我的/报告、QR、价格/默认选择/计费及服务器维护保留。构建、252通过/1既有跳过，生产IAB375/390的14项共28组通过；实际current/完整MANIFEST、公网JS/CSS安装哈希、三端健康和14项价格已核验，无生产业务写入或真实报告读取。成功本次重复输入自动收尾，可用7060434944字节，未删除历史release/数据库/备份。#258本窗口未部署；#255/#257是已被还原覆盖的历史改版，不是当前体验。微信现场待用户确认。详见`operations/customer-detail-restore-release-20261012.md`；文档补录不重发生产。

### 2026-10-11历史快照（以下current/容量为当时事实）

- `OPS-SERVER-DISK-20261011`已完成清理及稳定发布工具安装：磁盘93%→82%，2026-10-11 18:04（Asia/Shanghai）可用7393202176字节（约7.39GB），较起始净增加约4.24GB。清理过期构建/下载缓存、27份有完整安装副本的旧重复工作区及3个已离机备份的旧VS Code服务版本；已安装release、数据库、备份、27个Docker卷和运行工具保留。[PR #253](https://github.com/zzzai/hxydiy/pull/253)合并 `f0a7670a161d268ade73073c70e2845e4211fb1c`，精确main CI `38130054195`成功；gateway及两个清理助手已按合并源码SHA安装到稳定目录，原gateway可恢复。当前成功版本的重复上传包和工作区已通过实际收尾核验；后续GitHub发布成功才自动清理本次重复输入，失败或校验不符保留，不自动删除历史release。业务current仍为下条#251版本，本任务没有重新发布应用；安装/收尾前后容器ID不变、9个运行容器正常，三端入口/健康、完整MANIFEST与公网主包安装哈希通过。82%仍处80%容量预警区，既有容量监测有效，但未验证外部告警触达；不缩减历史/备份保留策略。详见 `operations/server-disk-optimization-20261011.md`。

- `CUSTOMER-SERVICE-MENU-MY-01`已上线，当前安装为 `github-369d90a33d91-38128752578`：业务[PR #251](https://github.com/zzzai/hxydiy/pull/251)，完整HEAD `ddce8e7105c387c1476c5f6b34e7aca6cb9d11d6`，合并 `369d90a33d9120f5e2b2d207f10cd518a3df5fd9`；精确main CI `38127427897`和唯一生产部署 `38128752578`成功。原服务号链接无需更换，进入菜单后恢复正常品牌顶栏与「我的」，匿名使用原登录页并能返回无seat菜单；仍不自动选座、占用或建立选单，分类、项目内容/价格、原IP和本人报告授权不变。完整MANIFEST、公网JS/CSS/IP哈希、健康与匿名报告权限核验通过；生产匿名Chrome 375/390的菜单、我的登录/返回、五分类、加号详情/返回和无seat刷新通过，未登录、选座、发送SMS、写订单或读取真实报告。重检服务器可用空间已恢复，原3GB门禁及暂存预算通过，本次清理0文件；84个此前已安装release与23份核验旧上传包仍保留。微信真机与本人报告现场待用户确认。见 `operations/service-menu-my-release-20261011.md`；发布记录补录不再次部署。

### 既有上线能力（以下版本号为当时记录）

- `CUSTOMER-SERVICE-ACCOUNT-HUB-01`已上线，当前安装为 `github-7536c3a0e89f-38118780088`：业务[PR #249](https://github.com/zzzai/hxydiy/pull/249)，HEAD `a4a985e8d9d264a506491af3b0a05d5555f88bed`，合并 `7536c3a0e89f188f467cb192708a042c90c7a3ff`；CI `38108018553`、正式部署 `38118780088`成功。原服务号无seat链接 `?store=1&view=menu`仅展示「查看检测报告」「进入菜单」，浏览真实菜单/详情不用选座，明确「到店选项目」才进入原座位核对；此入口已替代#246原首页座位图。显式QR/绑定设备、原IP、项目分类/价格、本人报告登录及独立授权不变。252测试通过/1既有跳过、构建及375/390手机验收有效证据复用；installed完整MANIFEST、公网JS/CSS/IP哈希和健康核验通过。总控生产匿名IAB390×844双入口、报告登录/返回、菜单分类/详情、明确选座页及无seat刷新通过，无console warn/error/横向溢出，未选座、发送SMS、写选单或读取健康报告；微信实际本人报告现场待用户确认。最小可恢复容量处理仅移除一份明确授权npm缓存及两份已校验旧重复上传包/校验文件，释放149024768字节，保留已安装release/current、数据库、备份及原3GB门禁；仅一次发布，读取错误未重发。见 `operations/service-account-hub-release-20261011.md`；文档补录不再部署。

- `CUSTOMER-SEAT-PAGE-UI-RELEASE-02`已上线：顾客#246（HEAD `8e64f1a82d3b45dfc91db5e221407a5e54a93e1e`）合并 `942e1080fb6a5d4dc6ca2ea014585b32c5ae6e2c`，CI `38104127310`、正式部署 `38105290034`成功，current为 `github-942e1080fb6a-38105290034`。无seat入口按用户批准预览改为顶部原IP、报告卡、到店选项目及原座位图；21px/600主标题、17px/600报告标题、14px说明，无固定底栏。250测试通过/1既有跳过、构建、375/390×844/568及两组菜单分类/加号/详情回退检查通过。MANIFEST、公网安装JS/CSS及原IP哈希一致，不含演示内容；真实座位编号/排序、QR、菜单内容、价格及本人报告授权不变。经完整本地备份与SHA校验，仅移除6份旧重复上传包及校验文件，保留已安装release、数据库和备份、原3GB门禁；状态读取中断只恢复原部署，没有重复dispatch。总控生产IAB390×844已通过：报告卡在座位图前、原IP加载、21px标题/22px边距及8个原座位顺序核验，报告按钮直达匿名手机号登录且可回退；未选座、发送SMS或读取报告，微信实际本人报告现场仍待用户确认，未创建生产业务选单或读取真实报告。见 `operations/seat-entry-ui-release-20261011.md`；文档补录不再次部署。

- `CUSTOMER-SEAT-PAGE-REPORT-ENTRY-01`已上线：顾客#244（HEAD `fb8a9f6812fbe0dd8df5823a05ab102a12334f57`）合并 `adbc6f887f5ef12765970fdb29badaec230c6534`，CI `38062944356`、正式部署 `38063108772`成功，最新安装为 `github-adbc6f887f5e-38063108772`。按用户选定第3张，在无seat的沙发选择页底部常驻「查报告，不用选沙发」及深绿「查看我的检测报告」，复用现有本人登录/独立授权，不触发选座占用。250测试通过/1既有跳过、构建及8组手机/短屏检查通过；MANIFEST、公网安装资源哈希一致，生产IAB390×844按钮可见、直达匿名报告登录页、回退选座页通过。仅备份后移除10个已校验的旧重复上传包以满足原3GB门禁，已安装release、数据库及备份不动。无生产业务写入、迁移或真实报告读取；微信现场待确认。见 `operations/seat-report-entry-20261010.md`；文档补录不再次部署。

- `CUSTOMER-SERVICE-ACCOUNT-SHEET-02-FIDELITY`已上线：顾客#242（HEAD `bb24bd06c7e4ef59c4916c3ddd7fe83e674fa113`）合并 `f04def6b34424ef3fdb7592d1084d6c3240df5fb`，CI `38045997792`、正式部署 `38046186526`成功，current为 `github-f04def6b3442-38046186526`。用户要求按附件完整还原，不接受#240仅复用站立IP的近似版；本版替换为独立透明趴边人物、圆头像及薄荷绿提示，校准标题/主提示与浅绿搜索横条，保留真实原码。250测试通过/1既有跳过、构建、四组手机短屏及最终原图/实际对照通过；MANIFEST、公网安装JS/CSS与三个新素材哈希、原QR哈希一致。生产IAB390×844匿名个人页打开/素材完整/关闭通过，实际截图已保存。企微、会员价格、服务位、登录/报告独立授权不变，无业务数据写入、迁移或真实报告读取。微信长按识别/关注现场待确认；见 `operations/service-account-sheet-fidelity-20261010.md`，文档补录不再次部署。

- `CUSTOMER-SERVICE-ACCOUNT-SHEET-02`已上线：顾客端#240（HEAD `a97592f220b772e9b2bf6806a23f4880b0626983`）合并 `b83174206afe0623df0c583048b55b0538c78e18`，CI `38041043713`、恢复正式部署 `38041876765`成功；当前安装为 `github-b83174206afe-38041876765`。按用户第2张改纯白圆润底部弹层，突出真实原二维码与长按两步，去掉URL框/复制链接主按钮，搜索/复制名称仅兜底；服务号菜单由用户绑定，本次不改微信后台。250测试通过/1既有跳过、构建、四组手机/短屏及设计QA通过；MANIFEST、公网安装JS/CSS哈希、实际新文案/样式及原码哈希通过。首次部署因容量低于3GB失败且未激活，仅清理27个已校验的旧重复上传包约285MiB，保留release和数据库备份后同一SHA恢复正式发布，未降低门禁。登录/独立授权、企微、价格会员和服务位不变，无生产业务写入或真实报告读取；微信识别服务号/关注现场待确认。见 `operations/service-account-sheet-20261010.md`；旧#238“复制备用链接”提示已由本版替代。

- `CUSTOMER-SERVICE-ACCOUNT-ENTRY-01`已上线：#238（HEAD `34b1508d1251cbff3bb2a84a6ecec8cfe3b928da`）合并 `ae2f1d6bda867104c2da14260d0a89a63fbbb731`，CI `38033663943`、正式部署 `38033862332`成功，current为 `github-ae2f1d6bda86-38033862332`。首页、我的及原保存弹窗改为从“荷小悦草本轻养”服务号底部菜单回访，保留备用链接；菜单绑定由用户确认，本次未改微信后台。250测试通过/1既有跳过、构建及375/390真实组件检查通过；MANIFEST、公网安装哈希和新旧文案核验通过，CSS与前版一致。登录/独立报告授权、企微QR、价格会员及服务位不变，无生产业务数据写入或健康报告读取。检查等待网络超时后恢复原PR，部署读取SSL中断后仅等待原部署，无重复dispatch；新提示微信现场待确认，见 `operations/service-account-entry-20261010.md`。

- `CUSTOMER-DETAIL-HERO-FIT-02`已上线：#236（HEAD `f41dbe4776337981cabe23ede2fd2e689eaf1c16`）合并 `93e7ca7f37c27ce57ec3502714dcc6209d9def56`，CI `38024401686`、正式部署 `38024590358`成功，current为 `github-93e7ca7f37c2-38024590358`。所有常规及局部推拿详情顶部主图统一全宽/自然高度，不再仅精油开背适配；移除手机/桌面固定高度，原插画完整显示。250测试通过/1既有跳过、构建及14项目×375/390/768共42次实际组件检查通过；MANIFEST、公网资源安装哈希和实际CSS/bundle核验通过。列表小图、详情长图、原素材、菜单流程价格、会员、服务位及报告授权不变，无业务数据应用或生产测试占用/选单；网络中断仅恢复读取原部署，无重复dispatch。微信现场待确认，见 `operations/detail-hero-fit-20261010.md`。

- `CUSTOMER-WECOM-BENEFIT-COPY-03`已上线：顾客#234（HEAD `e348d38da722914fcd5b3e699679862c34bb397b`）合并主干 `ddc1318a6481ea42d8d68446a350ae3695de3aba`；CI `38017219504`、正式部署 `38017425692`成功，current为 `github-ddc1318a6481-38017425692`。企微弹窗以“周二会员福利”及现有门店价主项买一赠一说明引导，二维码下仅长按操作及自愿短句；真实门店/二维码、未配置分支和业务规则不变。构建、375/390×已配置/未配置4组本地检查、MANIFEST及公网资源哈希/实际新文案/长按样式核验通过，没有新发券/群/推送/埋点或生产业务写入。用户2026-10-10已确认原码微信长按识别添加可用，仅此现场范围通过，福利兑现不作推定。见 `operations/wecom-benefit-copy-20261010.md`。

- `CUSTOMER-RETURN-CTA-WECOM-02`已上线：顾客#232（HEAD `8e930b8ec49a3d43309e83b1b1992ffa1a21d9ef`）合并 `29ba37d969e81c778ceb75a531b7b4e7c8fb6dc5`，主干CI `38016039893`、正式部署 `38016240339`成功，发布时current为 `github-29ba37d969e8-38016240339`。欢迎页“到店选项目”为深绿主链接、“打开我的”为次入口；企微以长按图片识别为主，不再使用外部添加跳转按钮，后续运营文案以#234为准。真实门店名称/二维码及自愿提示保留。MANIFEST与公网资源安装哈希、实际新文案/主次层级及长按CSS通过；构建、3专项测试及375/390×4回访状态8组本地UI验收通过。既有安全服务位确认、菜单/价格/会员/报告授权不变，无生产测试占用/选单或真实报告读取。2026-10-10用户已确认微信长按识别添加可用，不代表全部营业流程验收。见 `operations/return-cta-wecom-20261010.md`。

- `CUSTOMER-MAIN-IMAGE-FIT-01`已上线：顾客#230（HEAD `dce5e25e37d98a62af5fff375fbfdd9ec2b0cf04`）合并主干 `8f7438ceba911446c82e90842cbe526c88a30595`；CI `37946311535`、正式部署 `37946921274`成功，current为 `github-8f7438ceba91-37946921274`。MANIFEST及公网JS/CSS安装哈希一致，实际CSS确认项目列表主图零内边距/等比铺满及共用SPA图靠右取景；健康200、匿名报告/授权401、来源私有接口公网404。构建、4项专项检查及375/390共28张实际组件主图检查通过。原素材、容器/圆角、菜单/价格/标签、详情头图及业务规则未改，无生产测试占用/选单或数据应用；微信现场另行确认。见 `operations/main-image-fit-20261009.md`。

- `CUSTOMER-RETURN-ENTRY-01` 已上线：顾客 #228（HEAD `96cd71f6005333a0824c3049442c1b9e37789c75`）合并主干 `a0ab3d82b54ab9fad1c6e815bcc8d87a491adde2`，CI `37932279875`、正式部署 `37932830848`成功，current为 `github-a0ab3d82b54a-37932830848`；MANIFEST、公网JS/CSS哈希与安装一致，health200、匿名报告/授权401、来源私有接口公网404。首页新增可关闭保存/联系轻提示，“我的”常驻保存入口、紫薇壹号店真实企微和周二说明，沿用圆润浅绿品牌风格；固定入口 `https://diy.hexiaoyue.com/?store=1&view=return`不含沙发或身份凭证，不占位/创建选单，主动退出保持退出，报告仍须有效本人登录与独立授权。250测试通过/1原有跳过、构建及375/390共8组隔离验收通过；生产375px匿名回访、旧查询清理及真实联系入口通过，无后台写入或真实报告读取。未改菜单价格、会员规则、已打印码、数据库或技师端。微信收藏/长按添加企微及门店营业另行确认，详见 `operations/customer-return-entry-20261009.md`。

- `TCM-DIRECT-REPORT-04` 已上线：顾客 #226（HEAD `6d310d54d7c728f118fb9ef59945a3c7fffb3d22`）合并主干 `10e461fc37bee2f44ec10c1c3bcb954ea98efd75`，主干 CI `37924602736`、正式部署 `37924995502` 成功。current 为 `github-10e461fc37be-37924995502`，MANIFEST、health 与公网 JS/CSS 安装哈希一致。报告列表点击先读取本人详情并校验固定原站及匹配编号，再同页直达原站，不展示 DIY 预览；独立授权、撤回和有效手机号登录不变。个人中心报告入口与会员推广卡增加16px间距。247测试通过/1跳过、构建及375/390×两位合成顾客4组浏览器验收通过；匿名报告/授权401，TCM内部读取接口公网404。用户澄清无报告账号未检测，未补录或重绑历史报告；未改菜单、会员权益、QR或数据库，无真实报告读取或生产测试下单。本次微信真机直达与实际原站显示仍待确认；详见 `WORK-STATUS.md` 顶部。

- `MENU-20261001` 最新图片版已上线并实际应用：#218（HEAD `2238090dabbe0da27a68dab94fb4915ad7522c41`）及顾客#224（HEAD `fb441ed312cd3b76c42b85653a255327b573faf5`），生产主干 `1c19abc5023fa3ebcb42605f399826177a5d84e0`，CI `37869937051`、部署 `37870329343` 成功，current/MANIFEST/工具SHA及health通过。更新14项目名称/完整流程/明确时长/次或套单位，新增12个store/member价格版本，后预览全部0；会员计划差异0。公网14项列表与详情、13个可选项目26组生产只读报价通过，bundle `index-CBuhNdbE.js` 与安装SHA一致。22卡、2赠送、历史616选单/85修订、QR/Rooms、团购、图片和发布选项图均保留；项目更新时间正常变化，已用真实应用前dump逐字段确认无无关业务字段变化。功夫仅展示会员980元/10次套，不造门店价或开放原本不可选的套盒报价。微信/门店现场未验收；旧会员/二维码批次的“不含#218”仅指各自当时发布，不再代表当前菜单状态。见 `operations/menu-release-20261009.md`。

- `MEMBER-BENEFITS-20261008` 已上线并应用：顾客#221（HEAD `b0d7c665dd82d0496034c823162c14a4940aacfc`）、后台#222（HEAD `44212bd0e5b4636dfb8455da5172e4ca119b761b`），发布主干 `730da016cec3c7935ede3593c370a1f68eb9ac0c`，CI `37715825818`、部署 `37716156991` 成功。current/MANIFEST/health与定价及工具SHA通过，公网bundle `index-B9tj80LU.js` 和安装SHA一致。99元年度一年、500元储值余额耗尽失效；两类会员价、周二门店价任意主项买一赠一及开卡赠≤99元项目，储值另赠29.9元养生茶。清除旧499月卡/6.8折推广，新确认不再自动6.8折，历史旧basis及冻结价格保留；买赠及赠品仍门店人工确认，不自动免单、补发或造充值。新官方备份/隔离恢复通过，仅2条计划名称/介绍更新、金额原已正确；后预览0项，22卡/余额、2赠送记录、菜单目录/价格、月卡数据库与历史选单/报价保护一致。顾客19测试/构建/375与390页面验证、后台本地和服务器隔离110测试/34子测试通过；生产运行时无数据库写入的周二定价核验通过，微信/门店现场未验收。没有发布#218全菜单，动态会员码仍隐藏；见 `operations/member-benefits-20261008.md`。
- `QR-PRINTED-BINDING-20261008` 已上线并应用：#219合并主干 `3b5629a36c6810a238ea76782ce722caebaeafa6`，CI `37668858811`、正式部署 `37689786435` 成功；hxy current/MANIFEST、入口保护与工具精确SHA及health通过。原2026-09-23八张短码图片不变，扫码编号对应纸面1/2/3/5/6/7/8/9；只更新8条QR的room_id，当前Rooms和全部历史保护哈希不变。新增占用647经用户本轮明确确认测试后，仅释放该占用并将未提交选单过期，保留历史、不删除；其他历史不收尾。正式备份隔离恢复通过，换绑8项后预览0项且阻断0，原8图解码/307/签名全部通过，未创建验证选单。此前编号配置中的“不改绑定”已被本次明确授权取代；旧长入口需重扫纸面短码。实体/微信扫码待门店核对；详见 `operations/printed-qr-binding-20261008.md`。菜单#218未包含本次交付。
- `SEAT-LABEL-20261007` 正式配置已应用：左侧从下到上1/2/3/5，右侧6/7/8/9；仅改门店1既有8格的name/customer_label，不改ID/code、坐标、旧二维码图片/短链/令牌和订单归属。官方备份与隔离恢复通过，精确工具 `f498c29` / PR #216审查及本地/服务器9项测试通过；事务更新8项、后续预览0项，8组位置/QR保护指纹前后一致。线上地图接口与本人浏览器座位图确认新顺序；未点击换位或下单，未做实体扫码验收。应用版本仍 `add74e7`，无需重新部署；见 `operations/seat-label-production-20261007.md`。
- `TECH-MEMBER-CODE-HIDE-01` 已上线：#214 HEAD `aa0a40456ed655545b4417082dd4b34188a7abc3`，主干 `add74e7f5a6f3a2b0974e038997d05833c2f6e00`，CI `37573218453`、部署 `37573479507` 成功；current/MANIFEST与健康边界通过，技师公网页面200且bundle SHA匹配安装版本。配套顾客端#212隐藏技师会员码入口，旧技师直链回今日服务；保留店长登录，店长旧直链显示暂停页，不获得技师权限。221项前端测试/构建与375/390隔离UI通过。后端核验、会员权益/价格、服务和数据库不改；未使用真实技师会话操作，微信/现场未验收。见 `operations/tech-member-code-hide-release-20261007.md`。
- `CUSTOMER-MY-STABILITY-03` 已上线：PR #212 HEAD `88a36834233589248070270f855f6845ee9933f7`，主干 `8dbfdcdd4b3418d1c5caa508dc75c90715cce5a5`，CI `37570016321`、正式部署 `37570280991` 成功；current精确匹配、MANIFEST通过、DIY/TCM健康200、匿名报告/授权401、来源公网404。修复身份5秒刷新引起个人中心重复加载；动态会员码及历史订单/到店记录、历史派生汇总暂隐藏，不删除数据库、不改变会员权益或当前服务。375/390隔离浏览器回归及迟到响应三组验证通过；本人生产浏览器刷新后打开“我的”，仅会员类型/有效期与报告入口可见，未退出登录、换号或改授权。微信/现场未验收。详见 `operations/customer-my-stability-release-20261007.md`。
- `TCM-ORIGINAL-REPORT-02` 已上线：#209/#210，主干 `9b3344dac7d1e33e6a8510004703326e312c2d0d`，CI `37566300784`、正式部署 `37566548934` 成功；current `github-9b3344dac7d1-37566548934`、MANIFEST通过、DIY/TCM健康200。来源reader已备份并按精确SHA升级；正式DIY容器读取用户提供的样例链接与来源匹配、跨人404；匿名报告/授权401、来源公网404。我的报告详情提供原站完整报告链接及无链接fallback，列表支持手动/返回前台刷新，无周期轮询。有效登录不重复验号；旧授权需本人明确确认新版独立范围。本人内置浏览器进入新版授权页，用户本轮明确允许代确认后才提交，正式列表查询成功但当前手机号无匹配报告；刷新及到店检测提示可见。当前本人真实详情受阻于该账号无报告，需本人使用检测时号码登录或接收新检测，不能重绑样例；微信/现场未验收。原站链接可转发、DIY撤回不能失效已取得链接，授权说明已明示。不改菜单、评价、会员或报告数据；详见 `operations/tcm-original-report-release-20261007.md`。
- `CUSTOMER-TAG-VISUAL-02` 已上线：PR #207，主干 `3541f050a8b6eeebd4df7b5ec858f22c93c400dd`，CI `37488849113`、正式部署 `37489296171` 成功。current `github-3541f050a8b6-37489296171`、MANIFEST通过、DIY/TCM健康200。列表改用基于真实服务内容的简短说明，不再挤完整流程；详情完整内容保留。特色绿标签保留，确有用的选购提示独立金色透明底，重复/通用规则不堆叠。实际生产前端375/390渲染及加号/详情返回/分类验证通过，采用真实公开目录、图片与隔离合成会话，不写生产选单；公网首页匹配 `index-B1_DiPUe.js`。图片、价格、目录数据、品牌顶部、报告和评价未改；微信/现场未验收。证据见 `operations/customer-tag-visual-02-release-20261006.md`。
- `TCM-REPORT-EMPTY-03` 已上线：PR #205，精确主干 `d1f8d3fa65fa53cdcf435dcfd8cbca717946ed21`，CI `37475083825`、正式部署 `37475635966` 成功。current 为 `github-d1f8d3fa65fa-37475635966`，MANIFEST通过、DIY/TCM健康200，匿名报告与授权401、来源公网404。无报告时优先提示“还没做过检测？到店后可联系前台，安排体质检测。”，次要说明核对检测手机号；保留换号与撤回授权入口。375/390空态定向验证及构建通过，线上当前bundle `index-CaxVSEYR.js` 和公网首页匹配且含两条新文案；未操作真实顾客授权或登录，微信/现场未验收。旧补测试提交 `5d71ca9` 保留在原分支，未引入本次发布。证据见 `operations/tcm-report-empty-release-20261006.md`。
- `TCM-REPORT-UI-02` 已上线：PR #203，精确主干 `83da0f3db25f0cfe659a75c3a1b47633a5fc5826`，CI `37470492560`、正式部署 `37471148998` 成功，current `github-83da0f3db25f-37471148998`、MANIFEST通过、DIY/TCM健康200。报告页白色内容、清晰空状态与低优先级授权操作；左上角由关闭整个个人中心改为返回“我的”。375/390合成数据真实API验证通过；生产本人浏览器已实测返回个人中心且登录保留、无重复验号，独立授权保持。当前本人报告列表为空，不代表所有来源报告不存在，也不能用门店汇总替代本人报告。无菜单/评价/会员/后端或数据库变更，详见 `operations/tcm-report-ui-release-20261006.md`。以下旧授权等待描述仅为此前检查时点。
- `TCM-MY-REPORTS-01` 已上线：#198/#199 首批加 #201 释放/过期状态报告入口，精确生产主干 `a2c1bd19219bebb3d5317e5d5dc6c8c88e033a11`，CI `37465333431`、正式部署 `37465762521` 成功；current 为 `github-a2c1bd19219b-37465762521`，MANIFEST通过、两端health200、读取密钥和固定内网地址已确认配置。TCM独立只读模块已安装，来源本人报告详情200、另一身份404证据在源模块未变条件下复用；公网读取404、匿名DIY报告/授权401。实际本人浏览器已进入报告页，无重复短信验证；DIY独立报告授权尚未记录，页面等待本人确认，真实本人详情仍待核验。详见 `operations/tcm-my-reports-release-20261006.md`。不改菜单、评价或会员规则。
- 本次生产也包含先前的 OPS #192 与标签 #197；旧无主上传/工作区已按明确保护清单清理约1.51GiB，数据库/正式release/备份保护，异机备份及外部告警仍未闭环。TCM新增真实socket回归 #200 已合并为 `5aba51aa449dcbc083bccbc28a8bb4776cbfa24f`，仅测试/说明，不需为此重复部署。

以下旧“最新发布”仅为历史批次；当前生产以本节首条实时证据为准。

- 最新发布为第二批整改：精确主干 `28e140fbff726992c39a9a1aaa8f3794e75abde8`，主干 CI `36818342299`、官方部署 `36820787691` 成功；服务器 current 已核为 `github-28e140fbff72-36820787691`，MANIFEST 校验退出0，公网 health 为 production / ok。在前批 SAFE-01 / PRICE-01 基础上包含 MEMBER-02 来源事实工具（#184/#186）、OPS-01 的3GiB容量门禁（#185）、顾客共享弱网同步（#187）、技师操作重试及生命周期提示（#188）、顾客偏好清单/推荐价格/首屏/结算提示修复（#189），以及模拟验收脚本与记录（#190）。没有新迁移、真实卡余额更新、重新导入或历史订单改价。
- 本地真实前后端＋合成数据的手机/弱网/共享/服务释放模拟已完成，证据见 `reviews/field-sim-01-20261001.md`；前台和技师流程为API验证，不能替代其UI验收。真实微信、短信、实体二维码、门店网络及现场服务验收仍未完成。容量仍约90%，历史空间清理、异机备份和来源卡人工维护频率未闭环。
- `MENU-20261001` 当前规范采用 `contracts/menu-20261007.md`，生产交付以本节首条为准。2026-10-01旧表和交接已被最新图片替代：荷小推为60分钟推拿＋20分钟艾灸，不继续承诺旧赠泡或10分钟热敷；舒压45分钟SPA＋15分钟热敷，安神70分钟SPA＋10分钟砭石球温通＋10分钟热敷。

以下为既有能力及历史发布事实，当前发布以本节首条为准。

- SAFE-01 / PRICE-01 已发布：PR #182/#183，精确主干 `08d73c89d0574923d1cbebae0edec3c8801baf10`，主干 CI `36804803958`、官方部署 `36805099566` 成功；服务器 current `github-08d73c89d057-36805099566`。生产旧微信登录缺密钥时拒绝开发身份回退；来源卡确认和受控改价按本店实际定价时刻检查有效权益。动态码核验与已确认价格冻结继续生效。服务器隔离容器 30 项测试 / 9 子测试通过，未接生产数据库；发布包含备份和恢复演练。服务器 MANIFEST 通过，运行容器 auth 与 membership_pricing 文件 SHA256 与精确提交一致，公网健康正常。无迁移、重新导入或历史金额改写；门店现场验收按用户要求稍后安排。
- 前批 SAFE/PRICE 发布时，OPS-01 持久门禁、MEMBER-02 与 CUSTOMER-02 尚未部署；现已随本节首条第二批发布。根盘仍约90%，无历史工作区/备份或全机 Docker 清理，不把门禁上线当作容量风险消除。

- 管理端会员卡底座与受控导入已发布：PR #176/#177，精确主干 `a9a440816f2768141786cd778ee455d8296ccbee`，CI `36512698089`、官方部署 `36513617128` 成功；release `github-a9a440816f27-36513617128`，迁移 `20260928_membership_cards`。官方备份、恢复演练和部署作业成功，导入前对应备份SHA再次校验。冻结批次新增19用户/19卡（5年度、14储值），本店有效权益19，失败0；重复预览新增用户/卡均0。余额字段保留但管理前端不显示金额，来源余额是快照而非实时同步。短信登录、真机及门店现场验收未完成。
- 独立批准批次 `ADMIN-MEMBER-ADD-3-20260929` 已在同一生产版本保存：新增3用户/3储值卡，匹配0、跳过0、失败0，本店有效权益3，重复预览零新增。新的数据库备份及隔离恢复演练通过，既有顾客资料和原19卡保护指纹不变。复用生产导入核心和固定三人批准清单，未修改原19人CLI或冻结输入，没有重新部署或造历史消费。累计两批22人/22卡（5年度、17储值）。

- 2026-09-28 顾客端纯 CSS 精修已发布：PR #173，主干 `c144c7e3e60dc59e98ec4d166cd2117f98d6db3c`；CI `36397014235`、部署 `36400626791` 均成功，部署任务“Backup, rehearse, deploy and verify”成功。线上 CSS `/assets/index-DkUkYC3r.css` 已核验包含选购卡片 `min-height:58px`。没有修改文案、价格、业务逻辑或主 IP；新详情图和药材图未随本批发布。微信/现场验收未完成。

- 顾客端泡脚项目的加购区已恢复正确分组：五个按部位项目单独显示为“重点多按一会”，不再把“局部推拿”混入“再放松一会”；后者只保留项目名、时长与价格，不再堆叠项目长简介。PR #169 的分组修正与 PR #171 的菜单视觉精修已随主干 `1d56272e3941f77ea3862cb7b4a41bc9e244bac1` 发布，主干 CI `36335618869`、生产部署 `36336223833` 成功。公网健康接口返回 production / ok，首页已引用 `/assets/index-CIccpKyu.js` 与 `/assets/index-BgBZaRbS.css`，线上脚本同时包含两组标题。旧扫码会话在浏览器核验时已释放，未据此冒充微信真机或门店现场验收。

- 精油开背详情视觉已发布：`hxy-oil-back-30` 主图及1024×1536详情插画仍按原比例显示；主图适配已随#236推广至所有常规及局部推拿项目，见 `operations/detail-hero-fit-20261010.md`。项目价格、时长、选购规则和API均未改变。
- PR #164 合并为主干 `7747631f1e1cada002efaa03c4502e3ca5ccfbd7`，主干 CI `36287486417` 与生产部署 `36287696355` 均成功。公网健康接口为 production / ok，顾客入口与新 WebP 均为 HTTP 200；新图为 `image/webp`、270130 字节，线上脚本已引用该资源及配套文案。微信真机与门店现场视觉验收尚未完成。

- 1 号店「辅」目录已按六个独立项目发布：头疗 79/49、足部精修 69/39、精油开背 99/69、采耳 89/59、局部推拿 79/49、拔罐/刮痧 59/29（门店价/会员价，元）。旧拔罐、刮痧保持 published 和详情/主项目引用，仅从独立顾客列表隐藏；新合并项目必须免费单选护理方式。PR #160 合并为主干 `4da67f05fa12fe58861f0d540a5266a7750f9463`，主干 CI `35968638396` 和生产部署 `35971527614` 成功；服务器 current 为 `github-4da67f05fa12-35971527614`，Alembic 为 `20260924_aux_visibility`。备份校验、隔离恢复迁移、生产迁移及目录预览/应用/二次空预览已完成；公开 API 六项顺序/价格、旧项目详情和主项目关联已核对。真实浏览器与门店现场验收未完成；已发布主项目历史选项中的“腰臀”未在本次静默改写，仍需独立版本化调整。

- 有效签名服务位二维码已不再受当前浏览器旧位置绑定阻断：扫码后目标已有活动占用时加入共享选单，目标可用时创建独立草稿并直接进入菜单；原位置及其选单不自动释放、不覆盖、不跨位带入。停码、错码、未签名入口、暂停/清洁/维修状态和限流仍保持原限制。PR #161 合并为主干 `988f65d7e8cd4e6bd3ac717e56bfa360e0046afc`，主干 CI `35966142007`、生产部署 `35966439083` 成功；服务器 current 为 `github-988f65d7e8cd-35966439083`，公网健康接口为 production / ok，线上后端已包含签名码优先入口逻辑。微信真机重新扫码尚待现场复验。

- 顾客菜单的独立茶饮选购板块已移除：左侧不再显示“茶 / 茶饮”分类，右侧不再显示“茶｜茶饮”分区和“五行茶饮”卡片，新选单也不再提交茶饮偏好；项目说明中原有“茶饮”文字、茶商品和历史数据不变。PR #158 合并为主干 `c3f45002471c579df3fa2580928feea1b7d43c48`，主干 CI `35960479710`、生产部署 `35960696936` 成功。服务器 current 为 `github-c3f45002471c-35960696936`，公网健康接口为 production / ok，首页引用 `/assets/index-B1cZrhaI.js`；生产浏览器 DOM 已确认分类导航从“泡脚沐足”开始且无独立茶饮分区或卡片。用户微信真机刷新复验仍待完成。

- 服务位短链接已发布：业务 PR #153 合并后，迁移许可 PR #154 合并为主干 `922a19c6eaaa852635f3537a06843b29183ae2fc`，主干 CI `35878238079`、生产部署 `35878718292` 成功。服务器 current 为 `github-922a19c6eaaa-35878718292`，Alembic head 为 `20260923_qr_short_code`；公网健康接口 200，OpenAPI 已包含 `/api/v1/q/{short_code}`。使用现有授权服务位二维码记录完成一次管理端短链读取及公网 307 验证，记录身份、状态、绑定和 active 记录数量均未改变；仅该记录按设计惰性补写短码哈希。8 个现场码尚未导出、打印或微信真机验收。

- 顾客端已移除菜单顶部常驻的“同一服务位共用一份选单”说明条；多人共享、自动同步和 409 冲突保护不变，只有清单已提交进入只读浏览时继续显示状态提醒。PR #149 合并为主干 `ad068bff6bb927e6b0c0c8b1523568988eb5f2ef`，主干 CI `35852482084`、生产部署 `35852809475` 的备份、恢复演练、部署与验证作业成功。公网首页和健康接口 HTTP 200，新顾客端 JS `/assets/index-CVegN5S-.js` 已不含被删除文案并保留只读提醒。

- 顾客端服务位多人共享未提交选单已上线。业务 PR #138 合并为 `f80b633843dbc12eb5e0340ce552c435c725de53`；该提交的首轮主干 CI `35842678289` 仅因两份设计文档尾部空行触发 Static contracts 失败，PR #139 修正后主干 `77b4c818605fc0533e56d76ccaef27ce5d0abf15` 的 CI `35842988929` 全量成功。功能随包含上述提交的 `314f7eec241f2dd0f59914e586d163007b1f846b` 通过生产部署 `35843520748` 上线，并继续包含在当前更晚 release 中。公网 OpenAPI 与顾客 JS 已核实包含协作者令牌、版本冲突和共享提示。
- 生产最小浏览器验收使用当时空闲的 1 号沙发签名码：两台隔离浏览器加入同一草稿且令牌不同，第二台增选后第一台自动同步；陈旧版本写入返回 409 `CART_VERSION_CONFLICT` 且未覆盖；扫码首屏为菜单，匿名「评价与建议」只打开独立到店反馈。测试未提交服务单，草稿已清空，但未使用管理后台强制释放其空占用。提交后原子锁定、跨床隔离、本人服务评价权限仍以合同/集成测试为证据；微信真机、弱网、门店多人同时操作及真实完成服务评价尚未现场验收，不得标记为 `Field Accepted`。

- 品牌总部菜单已改为显式允许清单：PR #146 合并为主干 `7125930c9c3d3fd78875498e1ae67954dc609604`，主干 CI `35850024744`、显式生产部署 `35850385797` 的备份、恢复演练、部署与验证作业成功。总部仅显示有总部接口路径的审计日志、服务项目、项目加项、商城商品、员工账号和门店主数据；技师管理等需门店上下文的页面不显示，保留旧地址也会转回总部默认页。管理端 216 项测试与构建通过，公网健康接口 production / ok，`/admin/` 和本次 JS `/admin/assets/index-C_gCqg0U.js` 均 HTTP 200。真实账号分别进入总部/门店、门店二维码逐位管理和打印仍待人工验收。

- 品牌总部保留旧门店地址的路由守卫已随 PR #144 的主干 `390eb2b2028bede0211ff709257df5e2f18152cb` 发布；主干 CI `35847716336`、显式生产部署 `35848074456` 的备份、恢复演练、部署与验证作业成功。总部未绑定门店时，`/today` 等门店运营页不再出现在导航，保留的旧地址会在页面挂载前转回总部默认页；门店工作区可继续访问。管理端 215 项测试与构建通过，公网健康接口 production / ok，`/admin/` 与本次 JS `/admin/assets/index-DpYwrnS8.js` 均 HTTP 200。真实浏览器旧地址跳转仍待人工验收。

- 品牌总部工作区默认落点已修复：PR #142 合并为主干 `33f1eaf6c376b2bd9770aff6bb4850a1fa7772c0`，主干 CI `35845807723`、显式生产部署 `35846236622` 的备份、恢复演练、部署与验证作业成功。总部管理员未绑定门店是正常权限边界；此前默认进入门店专属“今日运营”，导致两个接口返回“当前账号未绑定门店”。现在总部默认进入“门店主数据”，绑定门店的店长仍进入“今日运营”。本地 214 项管理端测试与生产构建通过；公网健康接口 production / ok，`/admin/` 与本次 JS `/admin/assets/index-U9-K8EWA.js` 均 HTTP 200。真实浏览器重新登录后的跳转和门店列表仍待人工验收。

- 管理后台工作区选择误报“结果不匹配”的前端修复已随 PR #140 的主干 `314f7eec241f2dd0f59914e586d163007b1f846b` 发布；主干 CI `35843262747`、显式生产部署 `35843520748` 的备份、恢复演练、部署与验证作业成功。后端返回 `brand_admin` / `store_manager` 等工作区角色，前端现在按原始角色校验，再转换为现有菜单使用的 `admin` / `manager` 会话角色；单工作区直登也完成转换。本地管理端 213 项测试及生产构建通过。公网健康接口为 production / ok，`/admin/` 与本次构建的 `/admin/assets/index-BlQvvRoo.js` 均 HTTP 200；真实浏览器重新登录总部、门店仍待人工验收。

- 管理后台多工作区选择页已随 PR #136 的主干 `ff3f4675810b9910d1351e9a44413899a0fc9c35` 发布；主干 CI `35838800537`、手动生产部署 `35839162357` 成功，该次发布时服务器 `current` 为 `github-ff3f4675810b-35839162357`。`admin` 原有的 1 号店 `store_manager` 授权 ID 4 已在发布后恢复为 active，品牌管理员授权 ID 1 仍 active；当时凭证版本由 4 增至 5，系统审计 ID 1157 记录恢复原因。线上后台脚本包含工作区选择界面，后台和健康接口 HTTP 200；真实账号分别进入总部、门店及店长二维码管理页面仍待人工验收。

- 到店反馈、顾客端菜单同步及连锁品牌授权底座已随主干 `34fab31cbcb8d3a27801fe81bd6539a93233c241` 发布。业务 PR #130、#132、#133 与迁移许可 PR #134 均已合并；主干 CI `35833984523`、生产部署 `35834287369` 成功。服务器 `current` 为 `github-34fab31cbcb8-35834287369`，发布前备份 `pre-github-34fab31cbcb8-35834287369-20260923T080016Z.dump` 的 SHA-256 校验通过；隔离恢复升级和生产升级完成，数据库 revision 为 `20260921_staff_scope`，`visit_feedback` 与 `staff_scope_assignments` 表存在。
- 该次发布后曾因前端缺少多工作区选择页临时停用 1 号店店长授权；现在已按上方最新记录恢复。生产库已有 8 个活动沙发服务位和对应活动二维码记录，但门店尚未张贴二维码；真实微信扫码、匿名/登录提交、跨店可见范围、弱网与重复提交仍待门店现场验收，不得宣称 `Field Accepted`。

- 技师服务后记录已重构为可交接的极简记录：沟通偏好、最多三组“身体部位 + 下次怎么做”、本次实际调整为主；年龄段、性别和仅本人可见备注按需补充。v1-v6 历史记录继续兼容，管理端不展示身体细节、年龄、性别或私人备注。
- PR #128 合并业务实现，PR #129 修复文档门禁；该次发布主干为 `cfa957c512573330db60016eca7caf13898e6332`。完整主干 CI `35590967031` 成功并生成双端制品，生产部署 `35591215199` 的资格校验和“Backup, rehearse, deploy and verify”作业均成功。
- 发布后独立公网核验：`/`、`/admin/`、`/technician/`、`/api/v1/health` 均为 HTTP 200。微信真机、弱网、重复提交及门店营业现场未验收，不能以本次自动化与公网探针替代。

- 1 号店沙发显示号已调整为左侧 `1、2、3、5`、右侧 `6、7、8、9`。PR #125 合并为主干 `9b60d3a3b6f60ff2cef161e396d29c718cd3bd77`，主干 CI `35579488848` 成功。
- 该次平面图更新时完整 release 为 `github-c76ac301efa0-35576431361`；顾客端使用该生产基线叠加静态构建 `421212a`。数据库仅更新 `sofa-04` 至 `sofa-08` 的 `name/customer_label`，稳定编码 `sofa-01` 至 `sofa-08`、二维码、坐标、排序、占用和历史关联未改。操作前备份为 `pre-sofa-renumber-20260921T084829Z.dump`。
- 发布后公开服务位地图返回 `1、2、3、5、6、7、8、9`，坐标对应左四右四；首页引用 `/assets/index-CZ7oTNho.js`，健康接口返回 `ok`。微信真机的最终视觉排列仍待现场复核。

- 最新已核验发布：`c76ac301efa07f803d251453a5c99151b4a62dc4`（PR #123，商品目录迁移发布许可；业务实现来自 PR #121）。主干 CI `35575952327` 成功；显式生产部署 `35576431361` 的资格校验及“Backup, rehearse, deploy and verify”作业均成功。
- 生产 release 为 `github-c76ac301efa0-35576431361`，发布前备份为 `pre-github-c76ac301efa0-35576431361-20260921T081716Z.dump`，校验通过；恢复演练库与生产库均成功升级到 Alembic `20260921_product_catalog`，服务器 `current` 已指向该 release。
- 发布后独立公网核验：`/`、`/admin/`、`/technician/`、`/api/v1/health` 均为 HTTP 200，健康接口返回 production / ok。1 号店公开商品目录返回 6 条，`member_price_cents`、`display_order`、`detail_modules` 字段齐全，顺序符合 `display_order` 升序后再按商品 ID 升序。总部/店长真实账号写入、跨店权限和门店营业现场仍待验收。

- 顾客端茶饮已更新为菊花清润茶、薏米祛湿茶、桑葚滋养茶，并配套三张荷小悦 IP 品牌杯图片。该次业务变更由 PR #113 合并为 `c3919ff`；图片路径修复由 PR #114 合并为 `285a233`。
- 该次发布时服务器 `current` 为 `/root/hxy-diy-20260811/releases/manual-main-c3919ff`；随后按静态资源热更新方式写入 `285a233` 的顾客端构建。公网首页引用 `/assets/index-BKhw3lzL.js`，三张 WebP 均 HTTP 200，页面内容接口返回三款新茶饮，健康接口为 `ok`。当前 `current` 以上方最新 release 为准。
- 本次未改数据库、价格、状态机、权限或门店隔离。公网校验不替代微信真机的茶饮卡片视觉与缓存刷新验收。

- 最新已核验发布：`f6ab1f98c91cdef4981885aaf7627a5b03566ab9`（PR #110，技师今日看板服务单计数澄清）。主干 CI `35199237392` 与显式生产部署 `35201013678` 均成功；部署中的“Backup, rehearse, deploy and verify”作业成功完成。公网 `/technician/` 与 `/api/v1/health` 均为 HTTP 200，健康接口返回 production / ok。
- 今日看板将服务中、待服务、待核对和已完成服务单分开显示；已完成但顾客仍在位的记录不会再被称为“当前服务单”。本次仅调整技师端呈现，未改数据库、API、价格、服务位状态机、权限、门店隔离、幂等或审计。
- 该发布不替代微信真机、弱网/重复点击或营业现场验收；新数量文案尚待在真实门店设备上复验。

- 最新已核验发布：`3484080a900947c59456a4c272d1bc7ff0317fd6`（PR #107，且包含 PR #106 的上次服务调整展示）。主干 CI `35081036887` 成功；显式触发部署 `35081465247` 的“Backup, rehearse, deploy and verify”成功完成。公网 `/`、`/admin/` 与 `/api/v1/health` 均为 HTTP 200。
- 技师服务连续性闭环已上线：默认服务后记录只包含服务方式、实际调整、反馈/下次安排，身体情况仍按需补充；“查看上次”展示安全摘要与上次实际调整。v5 记录仅创建技师可在本人历史中追加一次带原因的更正，原记录保留；管理端与其他技师不获得私人文字或身体细节。无数据库迁移、价格、服务位状态机或智慧宝物理资源变更。
- 2026-09-16 已在生产的“模拟技师-P0验收”测试门店完成浏览器闭环验收：匿名选单提交后，测试技师登录即看到待确认服务单；完成服务后可用“本次无补充”收尾，并在本人历史看到结果。一次带原因的更正可将经顾客确认的温度、沟通、反馈和下次安排呈现为精简摘要；未写入身体信息或私人笔记。同一浏览器的第二次匿名选单未继承上次参考，符合不以设备识别自然人的边界。两张测试服务单均已完成，浏览器会话已退出。
- 此验收不替代微信真机、摄像头、弱网/重复提交和门店真实营业验收；待按 `docs/operations/technician-body-map-field-acceptance.md` 补齐这些外部环境场景及跨角色可见范围复核。

- 最新已核验发布：`2f9566e3e8e2ae85412cf70a1d5d1cd76b8d1732`（PR #95）。主干 CI `34820540269` 成功；显式触发部署 `34823261580`，发布作业成功，服务器 `current` 为 `github-2f9566e3e8e2-34823261580`，Manifest 校验通过。顾客端五方卡片、五张药材插画、OFL 圆体与加购顺序已上线。
- 1 号店现煮草本泡已启用目录 ID 9 / version 3：仅替换免费草本方，顺序木火土金水。原草稿与发布目录逐字段一致后才复用；其他选项、价格和历史目录不改。通过事务回滚预演后发布并落系统审计，未冒用员工身份。未执行数据库结构迁移。
- 首页、新 CSS/JS、五张 WebP 和字体探针 HTTP 200，健康接口 `status: ok`；实际生产浏览器确认五方显示、水方切换与图片加载。微信真机及现场下单/技师接收仍待验收。下列版本是历史发布证据，不代表最新 current。

- 最新已核验发布：`efb8c187fdb280f90cad159e81d03dda8cd22651`（包含年度会员闭环、媒体引用保护、已支付项目销量与门店员工账号管理）。GitHub 手动发布任务 `34810436752` 由维护者发起并成功完成；服务器 `current` 已切换至 `github-efb8c187fdb2-34810436752`。公网 `/`、`/admin/`、`/technician/` 与 `/api/v1/health` 均为 HTTP 200。该证据不替代会员换机、赠送权益核销、员工调岗、媒体解除引用删除或门店真实营业流程的人工现场验收。
- 已核验发布：`d7ca1f78341b1108746a2d0f62bb29297b4a3eb2`（PR #67，顾客评价与项目分享）。GitHub 可信 CI `34366546055` 和部署 `34366753130` 均成功；服务器 `current` 已切换至 `github-d7ca1f78341b-34366753130`。
- 顾客评价改为必须显式评分，按评分展示分层标签且最多三项，文字评价最多 300 字并提示隐私边界；评价成功后可回到本人到店记录或再次选购。低分自动回访未实现，也未承诺。
- 项目详情分享链接进入公开只读的 Open Graph 落地页，返回项目标题、简介和已发布主图缩略图，再跳转项目详情；不携带服务位、二维码、选单或身份凭证。线上分享页、缩略图、首页与 `/api/v1/health` 均为 HTTP 200；真机微信聊天卡片展示仍待验收。
- 本次没有数据库迁移、价格规则、服务位状态机或既有顾客业务 API 变更。
- 此前已核验发布：`cae3f208c68c37247e1d9f477f58970290bfe6d8`（PR #66，服务笔记重设计）。CI `34359213054`、部署 `34359434662` 均成功，报告 `deployment_succeeded`（2026-09-09 22:10 Asia/Shanghai）。以下较早发布条目为历史证据，不代表最新版本。
- 服务笔记直接填写、常用要求展开；身体补充具名选部位后同页填写，退出保护及清空修复。沿用 v5 契约，无数据库迁移或权限扩张。
- 公网技师入口已引用新版资源，脚本包含“记住这次，下次更好”和“完成身体补充”，样式包含 `technician-notebook`；健康接口返回 production / ok。未重新读取服务器 current 链接；微信真机及门店闭环仍待验收。

- 主干已发布提交：`85c8f46410bb4705b1c60332772d934d9846a356`（PR #63，技师服务后极简快记）。GitHub 可信 CI `34304218505` 与生产部署 `34304347004` 均为 `success`，发布报告为 `deployment_succeeded`。
- 本次只调整技师端前端交互：默认快记收敛为沟通、关键调整、结果与一句交接；身体记录先选大部位，按需进入精确点位。没有数据库迁移、API 载荷、权限或隐私边界变化。
- 发布后只读公网核验：`/technician/`、`/api/v1/health` 均为 HTTP 200，线上入口的脚本含“交接一句话”和“先选常用部位”。未执行登录写入或门店真实服务；真机微信与营业现场验收仍待完成。
- 主干已发布提交：`f2f893797011aea1f9aa924edf2686c5b18af8f8`（PR #51，已完成服务单不再展示不适用的“查看上次服务参考”入口）。
- GitHub 可信 CI `34126497735` 与生产部署 `34126720373` 均为 `success`；授权测试技师账号在生产页面复验：已完成服务单仅显示“填写服务参考”，不再触发原先会返回 409 的读取请求。该复验不替代真实微信或门店现场验收。
- 本次只改技师端前端展示条件，不涉及数据库迁移、画像字段或服务端权限边界。
- 主干已发布提交：`4b2764331c86d9dae02452d748d5f08dc1c5b402`（PR #49，技师人体标注服务记录）。
- GitHub 可信 CI `34116640565` 与生产部署 `34116796271` 均为 `success`；发布报告状态为 `deployment_succeeded`。
- 本次没有数据库迁移；v1–v4 历史服务参考保持只读兼容。
- 以上是 CI/部署任务证据，不替代生产环境当前身份核验或真实微信/门店现场验收；现场验收清单见 `docs/operations/technician-body-map-field-acceptance.md`。

- 服务器部署根目录：`/root/hxy-diy-20260811`
- Release：`github-810817dd91d1-34032430331`
- 对应主干提交：`810817d`（画像迁移发布许可收口）
- Alembic head：`20260906_wellness_current`
- 数据库备份：发布前自动备份已校验（具体文件名见 GitHub 发布日志）
- 备份恢复演练：通过
- 公网 `/`、`/admin/`、`/technician/`、`/api/v1/health`：HTTP 200
- API 与数据库容器：运行中，发布验收时重启次数均为 0，数据库健康
- Release Manifest：发布脚本逐文件校验通过。

本次已按“恢复演练库先升级、生产库再升级”的顺序完成剩余前置迁移和当前画像迁移；发布脚本完成 Manifest、原子切换和三入口健康检查。

自动发布已通过专用受限密钥执行，复用当前 main CI 产物；纯文档变更保留静态门禁，不构建三端应用、不发布。发布脚本和说明见 `docs/customer-release-fast-path.md`。

## 三端当前状态

### 顾客端

- 正式入口：`https://diy.hexiaoyue.com/`
- 服务号自定义菜单沿用 `https://diy.hexiaoyue.com/?store=1&view=menu`：无seat双入口首页；报告不需选座，公共菜单浏览独立于服务位/共享选单，到店明确选座后才恢复原业务流程。生产版本与验收以本页最新`CUSTOMER-SERVICE-ACCOUNT-HUB-01`记录为准。
- 已发布评价显式评分、分层标签与隐私提示，评价不会阻断再次选购；项目详情支持安全分享，公开分享卡片带项目主图缩略图。真机微信分享卡片与弱网评价重试仍待现场验收。
- 已发布服务结束后重新进入空白选购、匿名多次提交整单门店价、浏览器匿名身份自愈、底部会员价和固定高度选购抽屉修复；匿名/非会员在选购清单中可逐项看到低于门店价的会员价参考。
- 已发布各类服务项目与茶饮详情介绍精简及排版优化，保留原 UI 和完整长图；价格标签紧贴金额，同价合并标注，有差价保留会员参考，局部单位不变。
- 新增发券策略已暂停：新客、主动领券、分享和邀请奖励不再发新券，匿名领券引导关闭；已领券与既有使用规则保留。生产 `coupon_issuance_enabled=False`，公开领券模板列表为空。
- 顾客端不直接管理技师服务参考标签；未来如增加顾客确认入口，必须复用后端版本化标签契约。
- 已发布单设备登录、“我的”任务中心、会员到期/累计节省、待评价和到店详情；会员本人权益采用唯一可信设备与30秒动态码，核验后才按会员价重算。
- 旧设备每5秒及页面重新可见/聚焦时校验登录代次；“我的”刷新保持在个人中心，不再返回项目列表。

### 管理端

- 正式入口：`https://diy.hexiaoyue.com/admin/`
- 管理端历史对 v5 身体服务记录只接收“下次服务：服务前再确认”安全摘要；服务端不下发身体部位、侧别、顾客自述或本次处理。
- 不得把结构化服务参考复制为普通用户标签，也不得用于分群、定价或自动营销。

### 技师端

- 正式入口：`https://diy.hexiaoyue.com/technician/`
- 快速服务参考已发布：重点部位、避让部位、力度、温度、服务反馈、下次建议、顾客确认和可选原话。
- 技师可读取当前顾客最近一次已确认的安全摘要；跨店、非活动服务和隐私字段受后端限制。
- 已发布当前画像底座：`customer_profile_current` 仅投影顾客已确认的 v3 安全字段，并按顾客与门店隔离；健康自述、原话和技师观察不进入当前画像投影。
- 已发布人体标注服务参考 v5：正反面点位、顾客自述情况、当前状态与本次处理，单次最多三项；仅本人完成服务的技师可写入。
- “查看上次服务参考”对身体记录仅显示“身体情况：服务前再确认”，不显示具体部位或自述。
- 已完成服务单不再显示只能在活动服务位读取的“查看上次服务参考”，避免前端触发服务端的状态保护 409；“填写服务参考”保持可用。
- 已发布服务连续性收敛：服务后快记默认只呈现服务方式、实际调整、反馈与下次安排；历史卡可展示上次实际调整。v5 本人历史支持一次保留原记录的带原因更正，仍受同门店、同顾客、同服务、同创建账号和幂等校验约束。

## 当前跨端契约

- 服务参考：新写入为 `schema_version=5`；v1–v4 只读兼容。
- 标签体系：新写入为 `taxonomy_version=service_reference_v4`。
- 后端保存稳定英文编码，中文文案仅用于展示。
- 顾客表达、技师观察、顾客确认和下次建议必须分开保存。
- 结构化服务参考与普通运营标签是两类数据，不得相互自动转换。

## 开始任务

先执行 `git fetch origin`，确认当前分支基于最新 `origin/main`，再读取 `docs/CONTEXT-MANIFEST.md` 和本端 workstream。涉及生产状态时必须重新实时核验。

