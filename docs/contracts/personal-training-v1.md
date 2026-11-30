# 个人训练接口契约 V1

工作台通过 `/api/v1/personal-training` 提供本店个人训练。前台入口、启用范围及实际发布记录见工作台契约和 CURRENT-STATE。

## 权限与范围
所有路由沿用既有 staff-learning 的会话与即时身份校验，再检查 `store_enabled('training', store_id)`，默认关闭。店长操作本店；技师只读本人。技师调店/离岗后旧门店本人不可访问，原门店店长仍可看历史并记录原因结束安排。顾客资料和原始健康报告不进入训练模型输入。关联课程必须为本店适用、内容哈希一致且带审核依据的 published 版本，停用和替代版本不可安排或发送提醒。

## 一次发起
`POST /api/v1/personal-training/automatic` 接收店长事实观察、结构化训练方向、安排日期和幂等键；按本店有效技师、在岗身份、已有目标/日课校验，创建观察；同一输入重复请求返回已有目标，改动输入复用键返回 409。模型仅接收方向、最近答题中有已审核 `trainingSignals` 映射的同方向错题数量和本店课程目录；不存在映射或相关答题时数量为 null，不推断为零。输入、目录、模型版本及作用域一致时复用建议。模型选择必须在可安排目录内，失败/未匹配返回 manual_required 和已存观察 ID，店长可以手动选择。人工输入是待审核观察事实，不由模型断言对错。

## 训练和复评
`/observations`、`/observations/{id}/suggest`、`/goals` 是手动回退入口。目标记录 observation/course/assignment/daily_plan；同店在岗技师同一时间只有一个 active 目标，按技师行锁与唯一索引防并发重复。已有其他当日日课返回冲突，不覆盖；同课程未完成日计划复用，已完成的不把旧成绩当新目标。学习/答案/辅导/复练继续调用原 staff-learning API，按 daily_plan_id 区分。`/goals/{id}/observations` 追加本人补充或店长真实观察，知识是否通过与现场观察分别返回；列表 `source_name` 来自原观察人，`check_action` 原样取自店长记录的动作，不由模型补写；`/goals/{id}/close` 的 complete 必须两项均完成，cancel 要写原因。店长可继续管理已转店人员的旧目标，技师不得再读取。

## 投递与打开
每目标一个 `training_notification_outbox`。统一由总控工作进程调用 `dispatch_one(enabled=settings.personal_training_delivery_enabled)`，默认关闭。原子领取后提交 sending，重新锁定员工、技师、目标、绑定和消息并复核门店开关、发布课程与企微身份，再发中性提醒。多个 worker 不重复领取。明确拒绝 rejected；网络不确定或 5 分钟超时 sending 转 unknown，禁止盲目重发。blocked/rejected 可经店长确认身份后恢复 pending，unknown 要人工核对。关闭目标取消尚未发送通知。企微 accepted 仅为接口受理，不表示终端送达或已读。

通知深链 `/technician/wecom?training=<delivery UUID>`，企微认证后转 `/technician/training?notice=<delivery UUID>`；前端调用 `POST /notices/{id}/open`，服务端校验 WeCom 会话、门店、本人、绑定版本和目标有效性，记录打开时间。转发、身份停用或调店不可打开。个人课程可以通过正常学习页访问，与企微提醒失效分开处理。

## 存储与迁移
三表 `training_observations`、`personal_training_goals`、`training_notification_outbox`。知识成绩仍在既有学习事件里；现场观察为追加记录。迁移 `20261201_personal_training` 承接 `20261127_visit_callback_phone`，非空时禁止降级删除；无生产数据库操作在本工作区执行。

## 验证与未完成
合成 SQLite 与隔离 PostgreSQL 覆盖两店不同内部 code 相同展示号、真实 API 观察/课程/练习/辅导/复评、跨店、重复、双 worker、转店串行、超时不盲发及门店停用。由于实际 `technicians.code` 全局唯一，不能把不同内部 code 假称数据库同 code。浏览器真机、真实企业微信收件、生产课程适用范围和首次启用由总控另行验收。无法保证外部消息在响应丢失时精确一次；unknown 必须核对。
