# Member finance incremental acceptance

The 2026-11-16 user instruction is to skip retirement facts that cannot be queried and to synchronize only currently queryable, verified facts. Missing cards, zero balance and unlinked refunds do not authorize retirement. The retirement draft is isolated and is not part of this release.

Reuse the existing append-only financial importer and the existing four tables. On repeat synchronization the full observed packet may contain existing bills. Freeze the exact read-only preview counts, bind them to the input/manifest/runtime SHA, and require those exact additions after the transaction. Do not use the full packet length as the expected insert count. A new source revision conflict stops this controlled flow for review.

Customer verification includes the complete observed owned-bill subset, all existing visible history, per-row source/store/person isolation and the newest appended balance. Existing legitimate records outside the current input remain visible; they are not a cross-person leak. Unverified refund/payment evidence keeps savings unknown. No old card, user, balance, wallet, order, price or financial row is updated.

A new batch still requires new normal-UI source observations, complete pages, exact source hashes, a current read-only protection baseline, a real backup, isolated restore/application/projection/replay verification, then one transaction and a zero-write duplicate preview. The host runner accepts only date-scoped member-history directories directly under /root/hxy-diy-private-operations. No old manifest is replayed.

Validation and production outcome are recorded separately with the batch receipts. This document alone is not evidence of a production import or app deployment.

When a new card was imported after the financial source collection, its original card fact can be newer than the appended observation. Acceptance follows the existing customer projection timestamp contract: retain that newer card fact, verify its exact amount and timestamp, and preserve the earlier observation as history. Equal-time disagreement still fails acceptance; no production display rule or old data is changed.

## 2026-12-13 全店营业与收款快照

- 02:00 双店仍按原流程逐店使用受限 Windows 采集机和固定签名版本。先等查询前端更新，核查查询期间、门店、页号、页数、末页和逐行时间。营业及支付每页 store_rows 记录受限业务列，营业 content_cells 保留原项目和数量节点。旧 rows 只做原会员投影，编译阶段校验子集。缺页、错店、错期间阻断，旧证据按原格式复算。全店数据仅留在受限原始包，不复制到 Git、客户端或营销渠道。
- 每批 source-summary.json 的 store 是窗口快照，跨批次不能累加。只将同号唯一正常单计入单据分析，撤单、重录和版本争议单独核对。只对原位置与文本均匹配的数量和内容配对，不能从项目数量推客流。收款流水按独立交易号区分状态，只有明确关联才对账，不把收款成功等同收入或单笔分摊。原始退款单独保存，未确认的退款金额不扣减。
- 同一个门店、平台和快照内，按券码出现次数排除重复码，缺码另列。同一笔允许多券，金额不按券数倍乘。只用已通过归属验证的服务单观察后续消费，不把券码当作用户。智荟宝登记用券不证明外部平台已结算或投放有效。一张两年权益卡继续单独挂起。未改原卡、原账、数据库结构或定时频次。
