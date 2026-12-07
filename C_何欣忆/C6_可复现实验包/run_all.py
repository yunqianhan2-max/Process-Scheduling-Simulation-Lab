#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
C6 一键复跑入口（何欣忆 / C 组）

按 C1 → C2 → C3 → C4 → C5 → B4接收复跑 顺序重放全部 C 组实验。
每步独立子进程、独立工作目录，记录退出码与产出文件；任一失败即停并报错。

前置：
  - Node.js 在 PATH（A 组引擎 engine.js）
  - Python 装有 matplotlib（C3 出 PNG）
  - 仓库根目录含 engine.js / C_何欣忆 全部目录
  - C4/frozen_weight.json 已接入 B4 正式冻结权重

运行：python run_all.py
输出：run_all_report.json
"""

import json
import os
import subprocess
import sys
import time
from collections import OrderedDict

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", ".."))
C = os.path.join(REPO, "C_何欣忆")

# (名称, 脚本绝对路径, 工作目录, 关键产出相对仓库路径)
STEPS = [
    ("C1 负载与手算", os.path.join(C, "C1_负载设计", "handcheck.py"),
     os.path.join(C, "C1_负载设计"),
     ["C_何欣忆/C1_负载设计/handcheck_results.json"]),
    ("C2 MLFQ 验算", os.path.join(C, "C2_MLFQ", "mlfq_check.py"),
     os.path.join(C, "C2_MLFQ"),
     ["C_何欣忆/C2_MLFQ/mlfq_results.json"]),
    ("C3 统计与图表", os.path.join(C, "C3_统计与图表", "c3_pipeline.py"),
     os.path.join(C, "C3_统计与图表"),
     ["C_何欣忆/C3_统计与图表/exports/metrics.json",
      "C_何欣忆/C3_统计与图表/exports/gantt_CAB.png"]),
    ("C4 批量对照", os.path.join(C, "C4_批量对照与任务单", "c4_batch.py"),
     os.path.join(C, "C4_批量对照与任务单"),
     ["C_何欣忆/C4_批量对照与任务单/exports/metrics.json",
      "C_何欣忆/C4_批量对照与任务单/exports/verification.json"]),
    ("C5 独立留出测试", os.path.join(C, "C5_独立留出测试", "c5_batch.py"),
     os.path.join(C, "C5_独立留出测试"),
     ["C_何欣忆/C5_独立留出测试/exports/metrics.json",
      "C_何欣忆/C5_独立留出测试/exports/paired_diff.csv",
      "C_何欣忆/C5_独立留出测试/exports/paired_diff_J.png"]),
    ("B4 接收复跑", os.path.join(C, "C5_独立留出测试", "b4_receipt", "replay_frozen_receipt.py"),
     os.path.join(C, "C5_独立留出测试", "b4_receipt"),
     ["C_何欣忆/C5_独立留出测试/b4_receipt/receipt.json"]),
]


def main():
    report = OrderedDict([
        ("schema", "c6-repro-1"),
        ("owner", "何欣忆 (C)"),
        ("repo_root", REPO),
        ("python", sys.executable),
        ("python_version", sys.version.split()[0]),
        ("started_at", time.strftime("%Y-%m-%dT%H:%M:%S")),
        ("steps", []),
    ])
    all_ok = True
    for name, script, cwd, outputs in STEPS:
        if not os.path.isfile(script):
            print("MISSING SCRIPT:", script)
            report["steps"].append({"name": name, "ok": False, "error": "script missing"})
            all_ok = False
            break
        t0 = time.time()
        proc = subprocess.run([sys.executable, script], cwd=cwd,
                              capture_output=True, text=True, encoding="utf-8")
        elapsed = round(time.time() - t0, 2)
        missing = [p for p in outputs if not os.path.isfile(os.path.join(REPO, p))]
        ok = proc.returncode == 0 and not missing
        step = OrderedDict([
            ("name", name), ("ok", ok), ("returncode", proc.returncode),
            ("seconds", elapsed), ("stdout_tail", proc.stdout[-600:]),
            ("stderr_tail", proc.stderr[-600:]),
            ("expected_outputs", outputs), ("missing_outputs", missing),
        ])
        report["steps"].append(step)
        print("%-18s %s  %.2fs" % (name, "OK" if ok else "FAIL", elapsed))
        if not ok:
            print("  stderr:", proc.stderr[-800:])
            all_ok = False
            break

    report["all_ok"] = all_ok
    report["finished_at"] = time.strftime("%Y-%m-%dT%H:%M:%S")
    out = os.path.join(HERE, "run_all_report.json")
    with open(out, "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    print("report ->", out)
    if not all_ok:
        sys.exit(1)


if __name__ == "__main__":
    main()
