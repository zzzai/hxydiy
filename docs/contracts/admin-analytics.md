# 管理端经营分析契约

## 评价与等待时间（2026-12-12）

- 总部 `GET /api/v1/admin/v2/brand/overview` 的 summary 和各店、门店经营汇总的 feedback 都按评价创建时间合并到店评价和服务评价，各条独立计数。总部按上海自然日，门店经营汇总沿用 UTC 自然日，跨午夜核对需先统一实际时间窗口。总部按全部评价算加权均分，空样本返回 null。
- `low_rating_count` 保留 1～2 星历史总数。`pending_low_rating_count` 是其中当前 `follow_up_status=open` 的数量。进入处理中、已解决或无需跟进后退出待跟进，重新打开则重新计入。只读统计不包含姓名、手机号或反馈正文。
- 本店工作台 low_review 与 `feedback?low_rating_only=true&follow_up_status=open` 同范围，跨全部日期。经营汇总的待跟进数字只用选定日期，跳转入口明确标出全部日期。门店权限由登录上下文确定。
- 本店工作台 stale_order 与 selection-sessions 的 stale_only 共用口径。已提交或确认，从提交起严格超过 30 分钟，且没有已开始或完成服务的证据。旧单缺提交时间才取确认时间，两者都缺时仍在普通列表可查，不用草稿时间判超时。
- 店长端的会员消费覆盖展示起止日。覆盖缺失、过期或中断时不推荐复访，原有服务约定保留。首页的待拍按区域，整改与补拍按未结事项，两个数同时可见。
- DIY 有效已付金额不含智荟宝收银。每单均额分母为有效已付订单笔数，无单时显示空值。跨店人力按档案状态扣除请假，不能据此认定实际出勤。异常或人力接口失败展示加载失败。

## 门店经营汇总

`GET /api/v1/admin/operations-summary` 仅对绑定当前门店的店长或绑定门店的历史 `admin` 开放；普通员工和未绑定门店的总部账号不得以该接口越过门店范围。

- 日期范围按 UTC 自然日筛选；开始日不得晚于结束日。
- `transactions` 仅统计该门店、该日期内已支付且未取消/退款的订单。
- `project_sales` 从这些订单的冻结 `items` 行快照聚合，返回最多五项 `project_id`、历史 `name`、`quantity` 与去重 `order_count`。
- `project_sales` 不返回顾客字段，也不分摊优惠券或组合加项的结算金额；它是已支付项目销量，不是财务结算报表。
- 跨店订单、未支付/退款/取消订单以及没有 `project_id` 的行不得进入该汇总。

## 2026-11-13 数据源与时区边界

- `period.timezone` 明确为 `UTC`；当前 `/admin/operations-summary` 不静默切换为北京时间自然日。品牌总览使用 `Asia/Shanghai` 的部分保持独立口径，跨报表比较前必须先确认时区。
- 新增 `data_sources`：`transactions=diy_orders`、`includes_external_pos=false`、`external_pos_name=智荟宝`，并明确实收不包括外部收银。
- 取消、过期、退款、退款驳回不计入实收；项目名来自订单冻结行快照，目录改名不回写历史。
- 没有受控支付/订单关联时，本汇总不得称为全店真实营收；页面显示该边界，不把 DIY 汇总和外部收银相加。
