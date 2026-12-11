# TickWire 工作链

采集操作员从加速卡读出传输带，发布离线回放工单。设备操作员选卡装载并执行，凭设备历史复核是否在原采集拍观察到目标探针。

| 子系统 | 边界 | 代码 | 测试 |
|---|---|---|---|
| wire | 编码体、连续零、隔断和原带游标 | `src/tickwire/wire/` | `tests/test_wire.py` |
| intake | 原始片段位置、写入回执、导出分页 | `src/tickwire/intake/` | `tests/test_intake.py` |
| catalog | 按通道和时间发布不可变工单 | `src/tickwire/catalog/` | `tests/test_catalog.py` |
| program | 指令、槽位、预览及跨度 | `src/tickwire/program/` | `tests/test_program.py` |
| card | 设备实钟、加载、执行和历史 | `src/tickwire/card/` | `tests/test_card.py` |
| replay | 卡与工单绑定、执行回执、核对 | `src/tickwire/replay/` | `tests/test_replay.py` |
| ledger | 原子替换、事务、目录自检 | `src/tickwire/ledger/` | `tests/test_ledger.py` |

原始片段经 wire 形成带原带范围的采样和拒绝记录。intake 保留断点和回执，catalog 用封存后的内容发布工单。replay 从工单安排设备，program 理解物理指令的实际时间占用，card 记录设备实际时钟。ledger 在一次有状态动作内提交这些改变。

当前采集器在块码结尾切片时有旧设备假定。现有 `load` 走连续采样派发，可能在 `run-reconcile` 看到目标与实值拍号不同。起始工作流和对照见 README。模拟卡无需硬件，现场变更请通过 rejoin 报告设备实钟。
