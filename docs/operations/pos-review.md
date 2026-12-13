# 全店经营核对 · POS-REVIEW-20261213

总控窗口负责。目标是让总部对比连续两个完整七天的账单结构、可识别团购回访和收款差异。判断依据为[管理端经营分析契约](../contracts/admin-analytics.md)。本次不改会员导入、历史单据、数据库、体测权限、库存和营销开关。

## 数据与运行

- 既有 Windows 采集器每天北京时间 02:00 依次跑两店，使用按 UTC 命名的批次。新服务只读取服务器上通过验证的收尾回执。核对文件清单、输入及来源摘要、门店、期间、分页和收款分列。旧版缺全店明细的批次不参与。发布后首批正式定时结果出现前，允许以双次一致、与当日已确认会员事实复算一致的只读全店观察初始化，来源明确标记 verified_replay。不能将其当作定时实跑。
- 受审提交中的 tools/operations/pos_review_snapshot.py、tools/member_sync/{contracts,store_ledger}.py 放到 /usr/local/lib/hxy-pos-review/，另按包路径放置 hxy-server/app/domain/pos_review.py 到同目录的 app/domain/。只复制这些程序，逐一核对 SHA，不执行回执目录的程序。不需要新密码或密钥。
- 部署 tools/operations/hxy-pos-review.service 到 /etc/systemd/system/ 并启用。与既有 hxy-operating-review.service 配合，在该服务启动前读取最近三个日期目录，不增设高频定时器。联网和写入源目录均关闭。各店独立写入 /var/lib/hxy-pos-review/ 的 1.json、2.json，权限 0600。应用 compose 仅读挂载此聚合目录。每日档案仍由原程序写入原目录，不覆盖已留存的历史。没有新增对外发送。
- 缺新批次时保留上次数据并显示日期。校验错误返回失败，另一店继续核对。晚到后可单独启动 hxy-pos-review.service，只刷新更晚的完整聚合。检查 systemd 运行结果和网页的覆盖日期，不能仅凭服务退出码判断采集成功。回退时先停用该前置服务，原定时核对仍保留，按受控发布流程回退应用。

## 验收

测试覆盖分次付款、双渠道、重复券、跨店拒绝、错误凭证、未来和半日数据、UTC 目录、幂等和缺样本。分别验证受限回执的两次回放、旧行和表结构保护、总部访问与门店拒绝、手机和桌面宽度下切换门店与页签，复核已发布的只读挂载和聚合。真实定时运行、登录和门店现场验收分别记录。
