# C3 · 统计与可导出图表（何欣忆 / C 组）

- 交付日期：2026-12-02
- 对应工作台任务：C3（截至 12/5）
- 自包含：交给韩云倩时只需本目录，不依赖 C1/C2 的运行环境

## 0. 交付文件

| 文件 | 用途 |
|---|---|
| `c3_pipeline.py` | 主流水线：事件日志 → 指标 → 图表 → 导出 → 核验 |
| `c3_charts.py` | 甘特图、并列柱状图、负载折线 |
| `c3_cases.json` | 样例输入与手算期望值 |
| `exports/event_logs.json` | 九次运行的样例事件日志（接口样例） |
| `exports/metrics.json` | 从日志计算的指标（含逐进程） |
| `exports/metrics.csv` / `per_process.csv` | 场景级与进程级 CSV |
| `exports/gantt_CAB.png` / `bars_metrics.png` / `trend_urgent_ratio.png` | 三类图 |
| `exports/verification.json` | 手算核对与恒等式核验结果 |
| `MANIFEST.sha256` | 文件哈希清单 |

复现：`python c3_pipeline.py`（需要 matplotlib）

## 1. 指标口径（从事件日志计算，不读生成器内部状态）

| 指标 | 计算 |
|---|---|
| 首次响应 | 首个 CPU 区间起点 − 到达时刻 |
| 周转 | 最后 CPU 区间终点 − 到达时刻 |
| 累计就绪等待 | 所有 ready 区间长度之和 |
| 最长连续就绪等待 | 单条 ready 区间的最大长度 |
| 恒等式 | 周转 = CPU 段总长 + I/O 段总长 + 就绪等待 |

J = 0.5×紧急平均响应 + 0.3×全体平均周转 + 0.2×普通任务最大连续等待。

**核验结果**：9 次运行全部 `all_identity_ok = true`；C_AB 的 w=0.6 与 w=0.1 两条轨迹的四个指标与手算值逐项相等（`handcheck_passed = true`）。JSON、两份 CSV 的同一进程时刻与指标已逐项对齐。

## 2. 事件日志接口（交给 A2 引擎）

A 组引擎只要产出符合下列 schema 的日志，本模块即可直接统计绘图，无需改代码：

```json
{
  "meta": {
    "run_id": "...", "case": "...", "strategy": "weighted|mlfq",
    "params": {"w": 0.6, "quantum": 2, "protect": true, "ref_wait": 4, "protect_threshold": 8},
    "seed": 20261201, "unit": "tick", "code_version": "...",
    "x_axis": "tick（整数时刻）", "sample_count": 2, "end_tick": 7
  },
  "processes": [
    {
      "pid": "A", "arrival": 0, "urgency": 1, "segments": [6],
      "cpu_intervals": [[0, 2], [2, 4], [4, 6]],
      "io_intervals": [],
      "ready_intervals": []
    }
  ],
  "events": [
    {"t": 0, "kind": "arrival", "pid": "A"},
    {"t": 0, "kind": "dispatch", "pid": "A", "reason": "score", "level": null, "score": 0.6},
    {"t": 2, "kind": "slice_full", "pid": "A", "level": null},
    {"t": 6, "kind": "finish", "pid": "A"}
  ]
}
```

- 区间均为左闭右开 `[start, end)`；单位 tick。
- `kind` 枚举：`arrival / wakeup / dispatch / slice_full / block / finish / preempt / boost`。
- `reason`：加权为 `score / protect`；MLFQ 为 `idle_dispatch / high_level_preempt`。
- **`cpu_intervals` / `io_intervals` / `ready_intervals` 是统计的唯一数据源**，A2 引擎必须逐进程给出；`events` 用于界面回放，不参与指标计算。

## 3. 图表说明

- 甘特图：横轴 tick，纵轴为配置（`weighted w=0.6` / `w=0.1` / `mlfq`），红=紧急 CPU、蓝=普通 CPU、灰=I/O 阻塞。
- 并列柱状图：紧急平均响应、全体平均周转、普通最大连续等待三组柱，带数值标注。
- 负载折线：五个扫描场景仅改紧急比例，三条指标线，横轴为比例百分比。
- 三张图均标注单位 tick、样本数、参数、策略版本；横轴含义写在标题与轴标签中。

## 4. 给组员的交接

- **韩云倩（A）**：第 2 节是事件日志接口；`exports/event_logs.json` 是完整样例。A2 交付后请把真实日志按此格式给我或直接替换样例，我重跑核验。
- **李昕洋（B）**：J 的三个分项口径与本目录一致；`exports/metrics.json` 可作你寻优代价函数的交叉核对。

## 5. 已知限制

- 本目录内的事件日志由 `c3_pipeline.py` 自带的推演器生成，仅用于口径验证；**正式实验必须用 A2 引擎日志**，不得用本推演器代替引擎。
- A2 引擎尚未交付，事件字段名与 `reason` 枚举待联调时冻结；若 A 组采用不同命名，按第 2 节做映射即可。
- 折线图当前使用 C1 的扫描场景（固定到达与段长，只改 U），未使用随机生成负载。
