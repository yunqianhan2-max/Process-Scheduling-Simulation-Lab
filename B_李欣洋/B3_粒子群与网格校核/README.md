# B3：粒子群与网格校核

## 任务范围

B3 在 C1 的固定训练集上寻找一个评分权重 `w`，并比较网格搜索与粒子群的训练代价、仿真次数和耗时。它不修改评分公式；C1 的 `H_*` 留出场景不进入寻优输入。

每个候选权重都使用 2 tick 时间片并开启久候保护。先逐场景计算：

`J = 0.5 × 紧急任务平均响应 + 0.3 × 全体任务平均周转 + 0.2 × 普通任务最大连续就绪等待`

再对四个训练场景的 `J` 等权平均。J 越小越好。

## B3 交付内容

| 交付物 | 状态与用途 |
|---|---|
| `train_cases.json` | 仅含 C1 的四个 `T_*` 输入，附原始文件哈希与训练数据种子 |
| `metrics.py` | 从 A2 引擎的逐进程指标计算每场景 J；用分数表示精确代价，避免比较时受显示舍入影响 |
| `engine_eval.cjs`、`engine_bridge.py` | Python 搜索调用 A2 的 `engine.js`，不另写一套调度模拟器 |
| `grid_search.py` | 0 到 1、步长 0.05 的 21 点网格搜索 |
| `verify_grid_repeatability.py` | 重跑相同网格并逐项核对输出 |
| `reference/c1_train_reference.json`、`verify_c1_training.py` | 仅用 C1 已有的训练参考结果，核对 A2 引擎在 `w=0.6/0.1` 时的指标 |
| `test_b3_*.py` | 目标函数和网格边界测试 |
| `results/`、`logs/` | 实际输出与运行日志；每次运行使用独立文件名 |
| `MANIFEST.sha256` | B3 目录交付文件的哈希清单 |

## 网格阶段实测结果

- 本轮枚举 21 个权重，执行 84 次场景仿真；训练输入仅含 `T_mixed`、`T_burst`、`T_io`、`T_pressure`，训练数据种子为 `20261202`。
- 四个场景等权平均后的最低训练代价为 **J = 5.0080**，精确值 `5609/1120`。在网格点中，`w=0.45` 是达到该代价的最小权重；`w=0.45…1.00` 的网格点代价相同。
- `w=0.45` 时，四场景平均分项为：紧急平均响应 **1.4000 tick**、全体平均周转 **10.3601 tick**、普通任务最大连续等待 **6.0000 tick**。这只是当前训练集上的网格结果，不是留出测试结论，也不是 B4 冻结值。
- 首次网格运行耗时 **0.07484 秒**。重复运行覆盖 21 个点、每次 84 次场景仿真，全部指标和代价一致；两次耗时分别为 **0.06738 秒**和 **0.06619 秒**。
- 在 `w=0.6` 和 `w=0.1` 下，A2 引擎对 4 个训练场景的 J 分项、完成时刻和逐进程响应/周转/连续等待均与 C1 独立记录一致，共核对 8 组场景结果。
- 2026-12-04，B1、B2 和 B3 网格模块共 25 项单元/边界测试全部通过；Python 启动器另打印了安装路径提示，但测试进程退出码为 0。

| 单列交付记录 | 文件 |
|---|---|
| 网格搜索完整输出 | [grid_primary JSON](results/20261204T144934861331Z_grid_primary.json) |
| 网格搜索运行日志 | [grid_primary log](logs/20261204T144934861331Z_grid_primary.log) |
| 同输入重复运行核对 | [repeatability JSON](results/20261204T144947167654Z_grid_repeatability.json) |
| C1 训练参考交叉核对 | [cross-check JSON](results/20261204T145239782804Z_c1_training_crosscheck.json) |

网格阶段已完成。**PSO 阶段尚未开始**：更新参数、5 个搜索种子和初始群体是否计入 20 轮，仍待确认；因此 B3 整体未完成。

## 运行

在仓库根目录运行：

```powershell
$env:PYTHONPATH = (Join-Path (Get-Location) 'src')
python -m unittest discover -s B_李欣洋 -p "test_*.py" -v
python -m B_李欣洋.B3_粒子群与网格校核.grid_search
python -m B_李欣洋.B3_粒子群与网格校核.verify_grid_repeatability
python -m B_李欣洋.B3_粒子群与网格校核.verify_c1_training
```

需要 Python 3 和 Node.js。Node.js 调用仓库内 A2 `engine.js`，Python 负责权重枚举、指标与实验记录。
