# 供货商城与 DIY 采购接入

原商城位于供应链主机 `/opt/hxydhjxc`，原服务为 `hxydhjxc.service`。临时 SSH 调用仅在受限专用账号执行。公开商城复用自己的 3000 端口与登录，DIY 通过私有 Unix socket 代理。源码目录 `src/app/api/internal/diy-purchase` 供隔离联验使用，源发布脚本只把私有业务模块交给命令行适配器。

## 准备与验收

在独立目录运行 `prepare-source.py --source /opt/hxydhjxc --staging /opt/hxy-diy-purchase/staging`。脚本核对原业务模块指纹、复制源码、在隔离数据库串行构建原商城、绑定回环地址检查健康，产出带原版本和两个清单摘要的 prepared.json。原商城仅修改共享签收及状态汇总函数，Schema 增加防重表声明。侧挂适配器额外抽出原有共用定价、库存检查和建单事务。发货、收款、拣配、结算原规则保持兼容。

`backup-check.py --database /opt/hxydhjxc/prisma/dev.db --vault /var/backups/hxy-diy-purchase --receipt-sql receipt.sql` 对在线库只读备份，压缩还原到私有目录，校验完整性、外键、每张旧表全部行指纹和旧结构，并在恢复库执行添加唯一回执表。完整真实备份留在供应链主机的受限目录。

业务联验 `test-source.ts` 使用全新隔离 SQLite、原 Prisma 客户端及实际原商城接口。双端重复签收、变价、跨门店、部分出库/补发、丢响应、回执事务故障与既有完单的结果均以运行回执为准。`test-socket.py --source-copy /tmp/hxy-purchase-source-EXAMPLE --synthetic-db /tmp/hxy-purchase-source-EXAMPLE/run/checkout-test.db` 用两把测试钥匙、真实回环 SSH 和 Unix socket 运行两店测试。正式机器不会发送测试订货或收货。

## 切换与停用

在 DIY 主机执行 `release-dispatch.py prepare --keys <private-new-directory> --source-host <verified-source-IP> --verified-host-public-key <verified-public-key-file>`。两店的私钥只留 DIY；仅把 ziwei.pub、huafu.pub 送供应链暂存。来源地址按供货主机实际白名单核定。两个已有的本店采购人必须仍处于启用状态且映射唯一。

在供应链主机执行 `release-source.py inspect --stage <prepared-stage> --prepared-sha <sha256-of-prepared.json>` 复核原 current、源文件、构建指纹和现有健康。协调者放行后执行 `release-source.py activate --stage <prepared-stage> --prepared-sha <sha256-of-prepared.json> --keys <two-public-key-directory> --from-address <verified-DIY-IP>`。脚本先再做一次新真备份/隔离迁移，再短暂停原商城，交换同文件系统上的构建目录与共用源码，在单一数据库事务内核实所有旧数据和表结构，创建空回执表；原商城健康就绪才启用两把专用公钥。正常激活报告在原 stage 的 activated.json。启动失败时脚本关闭专用钥匙，回滚未提交事务，交换回原版后重新验健康。

DIY 主机执行 `release-dispatch.py activate --keys <private-new-directory>`，原 API 容器只读挂载 `/run/hxy-manager-purchase`。可从应用容器验证两店的已知商品预览及原单只读查询。原商城运行用户、原数据库及其订单保留。运行过程中停用 DIY 连接可执行 `release-dispatch.py disable --keys <private-new-directory>`。供应链的 `release-source.py rollback --stage <prepared-stage> --prepared-sha <sha256-of-prepared.json>` 只接受该精确新版本，先停用专用公钥再切回原商城构建和共用函数。正式产生的订单、批次、回执和新增表声明继续保留。
