# v1–v35 验收进度索引

本档记录截至 2026-12-03 的历史现场。各轮固定的产品版本、私有收据位置、失败尝试与恢复结果见[逐轮原文](https://github.com/zmbksyyr/dnf-tool/blob/828e34a92741436ad9523289f1d5da787b3a6027/docs/archive/progress.md)。后续 3.0.3 定向验证见[发布审查](../../REVIEW-3.0.3.md)。

## v35 交接

- Windows 完整启动 33.723 秒，正常停服 47.884 秒。四类日志核对批次 1 项通过。最终两端相关进程及共享端口已清理。
- GM／Robot 联合周期观察到封停后未确认上线、解封后可上下线。原服务缺明确拒绝原因。首次遇 CDP 端口冲突，第二次完整周期返回 1。修正统计判据后仅离线复核，完整 live 复跑仍待完成。
- 该轮账号、地点和 GM 配置已恢复。早期桥接／路由、CID21 库存、ItemInfo 和部署配置仍有恢复债。ENV-024 记录 MySQL 重启后五张 InnoDB 表的 next-ID 自然变化。
- 总收据为 `x/dnf-tool/sessions/windows-account-v35/acceptance.json`，最终停服、进程和版本核对见同目录 `closeout.json`。[固定版本、详细结果与缺口](../../HANDOFF.md)

## 早期阶段

| 阶段 | 可查证的内容 |
| --- | --- |
| [v34–v31](https://github.com/zmbksyyr/dnf-tool/blob/828e34a92741436ad9523289f1d5da787b3a6027/docs/archive/progress.md?plain=1#L12) | Windows／Linux 两端日志与 GM 写入、城镇跟随、任务与 IP 设置、低 MP 场景。原 Linux monitor 延迟停服单独记录。 |
| [v30–v25](https://github.com/zmbksyyr/dnf-tool/blob/828e34a92741436ad9523289f1d5da787b3a6027/docs/archive/progress.md?plain=1#L40) | 普通邮件附件领取与恢复、日志窗口、资源跨房观测、Windows 布局、账号封停反馈及双架构时间测试。加载中暂停仍缺有效窗口。 |
| [v24 与随后各轮](https://github.com/zmbksyyr/dnf-tool/blob/828e34a92741436ad9523289f1d5da787b3a6027/docs/archive/progress.md?plain=1#L74) | GM 材料、物品闸门、悬停取码，Robot 战斗、城镇移动、创建与清理，以及各阶段独立恢复。 |
| [较早的集成与环境准备](https://github.com/zmbksyyr/dnf-tool/blob/828e34a92741436ad9523289f1d5da787b3a6027/docs/archive/progress.md?plain=1#L128) | 客户端同步、泡点、市场成交与结算、在线桥接、调度及最初夹具，含失败收据和当轮判定。 |

三产品固定版本的全面复跑在此次交接时仍未完成。后续按[问题清单](../../issues.json)和[实测手册](../runbook.md)核对适用范围。
