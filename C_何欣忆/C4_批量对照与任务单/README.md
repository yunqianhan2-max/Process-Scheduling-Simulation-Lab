# C4 · 批量对照与课堂任务单（何欣忆 / C 组）

- 交付日期：2026-12-05
- 对应工作台任务：C4（截至 12/7）
- 引擎：A 组 `engine.js`（single-core-1.0），**真实运行日志**，不是 C 组自带推演器

## 0. 交付文件

| 文件 | 用途 |
|---|---|
| `c4_runs.json` | 运行清单：四组策略、机制对照、手算期望值 |
| `frozen_weight.json` | B4 冻结权重占位；收到 B4 后**只改这个文件** |
| `engine_adapter.cjs` | Node 适配器：批量调用主引擎，输出原始日志 |
| `c4_batch.py` | 主脚本：映射日志 → 独立算指标 → 交叉核对 → 导出图表 |
| `课堂任务单.md` | 四个课堂任务：时刻2预测、保护开关、三分项、四组对照 |
| `exports/engine_raw.json` | 主引擎原始输出（timeline/events/frames/metrics） |
| `exports/engine_logs.json` | 映射后的 C3 区间日志（cpu/io/ready intervals） |
| `exports/metrics.json` | C3 从日志计算的指标（含逐进程） |
| `exports/metrics.csv` / `per_process.csv` / `first_divergence.csv` | 场景级、进程级、首次分歧 CSV |
| `exports/gantt_CAB_four.png` / `bars_CAB_four.png` | 课堂四组甘特图与三指标柱状图 |
| `exports/verification.json` | 三项核验：恒等式、引擎一致性、手算期望 |
| `MANIFEST.sha256` | 文件哈希清单 |

复现：`python c4_batch.py`（需 node + matplotlib；本目录为仓库根下路径，脚本自动定位）。

## 1. 四组策略与对照矩阵

同一进程输入、同一时间片（RR/加权 2 tick，MLFQ 三级 2/4/8）、同一派发时机：

| 组 | 配置 | 权重来源 |
|---|---|---|
| RR | `policy=RR, quantum=2` | 无 |
| MLFQ | `policy=MLFQ, boost=20` | 无（层级反馈） |
| 云仓经验权重 | `policy=加权, w=0.6, 保护开` | 团队课堂参数 |
| 云仓冻结权重 | `policy=加权, w=<frozen_weight.json>, 保护开` | **B4 未交，当前为临时值 0.5** |

机制对照（`c4_runs.json` 的 `mechanism_contrast`）：

- `MECH_WEIGHT_SAME_W_*`：固定 w=1，切保护开/关 → B 首次 8 / 12
- `MECH_PROTECT_SAME_ON_*`：固定保护开，切 w=0.6/0.1 → B 响应 5 / 1
- `MECH_LONG_PROTECT_*`：H_pressure 固定 w=0.6，切保护 → 三分项取舍

## 2. 引擎事件 → C3 区间日志的映射

| C3 字段 | 来源 |
|---|---|
| `cpu_intervals` | 引擎 `timeline` 中 pid 非 null 的 `[start,end,pid]`，相邻同 pid 合并 |
| `io_intervals` | `block` 事件 tick → 随后 `wake` 事件 tick 配对 |
| `ready_intervals` | 各入队事件（arrival/wake/quantumExpired/requeue）记起点 → dispatch.tick 收口；起点以 dispatch.candidates[].readySince 为准 |
| `end_tick` | 引擎 `end` |

**交叉核对**：C3 `compute_metrics` 从区间独立算出的 first_run / finish / resp /
turn / ready_wait / max_cw，与引擎自带 `metrics` 逐进程比对，42 次运行全部一致。
这证明映射没有丢失或重复区间，统计口径与引擎自洽。

## 3. 核验结果（2026-12-05）

- `all_identity_ok = true`：42 次运行全部满足 `周转 = CPU段 + I/O段 + 就绪等待`
- `engine_metrics_match = true`：C3 指标与引擎 metrics 逐进程一致
- `handcheck_passed = true`：7 项手算/平台预设值全部命中，包括 B 响应 5/1、
  B 首次 8/12、A 周转 6/7、C_AB 结束 7
- 引擎版本：single-core-1.0；本模块版本：C4-v1-2026-12-05

## 4. 交接

- **韩云倩（A）**：C4 直接用你的 `engine.js`，未改引擎一行。适配器把 `protect`
  映射为你的 `protection` 字段。四组策略在你平台上都能复现。
- **李昕洋（B）**：`exports/metrics.json` 的 `J` 三分项与你的寻优代价口径一致；
  冻结权重替换入口见下节。B4 交付后请复跑一个训练实例确认。
- **何欣忆（C5 自用）**：本目录就是 C5 留出测试的批跑入口；B4 到位后改
  `frozen_weight.json` 复跑，`main_experiment` 里 `phase=holdout` 的 4 个场景即可出正式结果。

## 5. B4 冻结权重替换流程（重要）

`frozen_weight.json` 当前：

```json
{"status": "PENDING_B4", "weight": 0.5, "version": "TEMP_C4_PLACEHOLDER"}
```

收到 B4 后：

1. 把 `status` 改为 `FROZEN`、`weight` 改为冻结值、`version` 改为 B4 版本号，
   填 `replaced_at` 与 `b4_source`；
2. 复跑 `python c4_batch.py`；
3. 检查 `exports/verification.json` 的 `frozen_weight.is_temporary` 变为 `false`；
4. `exports/metrics.csv` 中 `weight_source=frozen` 的行即为正式冻结组结果。

**不要用临时权重 0.5 出正式报告。** 所有导出都带 `weight_status` 列，可追溯。

## 6. 已知限制

- 冻结权重未交前，云仓冻结组仅为联调占位，不能作正式结论。
- `first_divergence.csv` 以各场景第一条 run 的派发时刻为候选时刻，逐 tick 对齐各组；
  某组在某 tick 无派发则留空，不代表"无分歧"。
- 本任务单的课堂数值基于 C_AB 与保护对照场景；改输入后需重算，不得直接套用表格。
- matplotlib 为本机必需依赖；换机复现（C6）需先安装。
