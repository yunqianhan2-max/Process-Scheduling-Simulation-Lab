#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
B4 冻结权重接收复跑（何欣忆 / C 组）

B4 README 点名要求：使用 frozen_config.json 的权重，从 T_mixed_a5_input.json
读取相同进程输入，独立重跑并回传实际运行版本及复核结果。

本脚本不调用 B 组的 replay_frozen.cjs，而是：
  1. 读本地快照 b4_inputs_snapshot.json（B4 分支输入与 B3 期望值，离线可复跑）
  2. 读 C4 的 frozen_weight.json（已接入的正式冻结值）
  3. 调用 A 组主引擎 engine.js（经 C4 的 engine_adapter.cjs）
  4. 用 C3 的 compute_metrics 独立计算指标，并与 B3 逐进程期望值核对
  5. 输出 receipt.json / receipt_raw.json 与可回传的 Markdown 回执

运行：python replay_frozen_receipt.py
"""

import json
import os
import subprocess
import sys
from collections import OrderedDict

HERE = os.path.dirname(os.path.abspath(__file__))
C5 = os.path.abspath(os.path.join(HERE, ".."))
REPO = os.path.abspath(os.path.join(C5, "..", ".."))
C4 = os.path.join(REPO, "C_何欣忆", "C4_批量对照与任务单")
C3 = os.path.join(REPO, "C_何欣忆", "C3_统计与图表")
sys.path.insert(0, C4)
sys.path.insert(0, C3)

import c4_batch as c4  # noqa: E402  复用 C4 的事件→区间映射
from c3_pipeline import compute_metrics  # noqa: E402

CODE_VERSION = "C5-B4-RECEIPT-v1-2026-12-07"


def load_json(path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def main():
    snap = load_json(os.path.join(HERE, "b4_inputs_snapshot.json"))
    frozen = load_json(os.path.join(C4, "frozen_weight.json"))
    b4_cfg = snap["files"]["frozen_config"]["content"]
    train = snap["files"]["train_input"]["content"]
    replay = snap["files"]["replay"]["content"]

    expected = replay["compared_metrics"]["expected_from_b3"]
    expected_end = replay["output"]["end"]

    checks = []

    # 1) 冻结配置一致性：C4 已接入的值必须等于 B4 正式冻结值
    checks.append(OrderedDict([
        ("item", "C4 frozen_weight.weight == B4 frozen_config.weight"),
        ("expected", b4_cfg["weight"]), ("actual", frozen["weight"]),
        ("ok", abs(frozen["weight"] - b4_cfg["weight"]) < 1e-15),
    ]))
    checks.append(OrderedDict([
        ("item", "C4 frozen_weight.version == B4 frozen_config.version"),
        ("expected", b4_cfg["version"]), ("actual", frozen["version"]),
        ("ok", frozen["version"] == b4_cfg["version"]),
    ]))
    checks.append(OrderedDict([
        ("item", "C4 frozen_weight.status == FROZEN"),
        ("expected", "FROZEN"), ("actual", frozen["status"]),
        ("ok", frozen["status"] == "FROZEN"),
    ]))
    checks.append(OrderedDict([
        ("item", "B4 replay 记录的权重与冻结配置一致"),
        ("expected", b4_cfg["weight"]),
        ("actual", replay["configuration"]["weight"]),
        ("ok", abs(replay["configuration"]["weight"] - b4_cfg["weight"]) < 1e-15),
    ]))

    # 2) 训练输入一致性
    checks.append(OrderedDict([
        ("item", "训练输入 case_id == T_mixed"),
        ("expected", "T_mixed"), ("actual", train["case_id"]),
        ("ok", train["case_id"] == "T_mixed"),
    ]))
    checks.append(OrderedDict([
        ("item", "训练种子 == 20261202"),
        ("expected", 20261202), ("actual", train["training_seed"]),
        ("ok", train["training_seed"] == 20261202),
    ]))
    checks.append(OrderedDict([
        ("item", "训练输入进程数 == 4"),
        ("expected", 4), ("actual", len(train["processes"])),
        ("ok", len(train["processes"]) == 4),
    ]))

    # 3) 用 A 组主引擎独立复跑
    procs = [OrderedDict([
        ("pid", p["id"]), ("arrival", p["arrival"]),
        ("urgency", p["urgent"]), ("burst", p["bursts"]),
    ]) for p in train["processes"]]

    job = [OrderedDict([
        ("run_id", "B4_RECEIPT_T_mixed"),
        ("case", "T_mixed"),
        ("title", "B4 接收复跑 · T_mixed 训练场景"),
        ("phase", "b4_receipt"),
        ("processes", procs),
        ("config", OrderedDict([
            ("policy", "加权"), ("quantum", 2),
            ("weight", frozen["weight"]), ("protect", True),
            ("weight_source", "frozen"),
            ("weight_status", frozen["status"]),
            ("weight_version", frozen["version"]),
        ])),
    ])]

    job_path = os.path.join(HERE, "receipt_job.json")
    raw_path = os.path.join(HERE, "receipt_raw.json")
    with open(job_path, "w", encoding="utf-8") as f:
        json.dump(job, f, ensure_ascii=False, indent=2)
    proc = subprocess.run(["node", os.path.join(C4, "engine_adapter.cjs"),
                           job_path, raw_path],
                          cwd=REPO, capture_output=True, text=True, encoding="utf-8")
    if proc.returncode != 0:
        raise RuntimeError("engine adapter failed:\n%s\n%s" % (proc.stdout, proc.stderr))
    raw = load_json(raw_path)[0]

    log = c4.to_c3_log({"job": job[0], "raw": raw})
    log["meta"]["end_tick"] = raw["end"]
    m = compute_metrics(log)

    # 4) 逐进程核对 B3 期望值
    per_proc_checks = []
    for e in expected:
        pid = e["pid"]
        got = m["per_proc"].get(pid, {})
        per_proc_checks.append(OrderedDict([
            ("pid", pid), ("urgency", e["urgency"]),
            ("response", OrderedDict([("expected", e["response"]),
                                      ("actual", got.get("resp")),
                                      ("ok", got.get("resp") == e["response"])])),
            ("turnaround", OrderedDict([("expected", e["turnaround"]),
                                        ("actual", got.get("turn")),
                                        ("ok", got.get("turn") == e["turnaround"])])),
            ("max_ready_streak", OrderedDict([("expected", e["max_ready_streak"]),
                                              ("actual", got.get("max_cw")),
                                              ("ok", got.get("max_cw") == e["max_ready_streak"])])),
        ]))

    all_per_ok = all(all(v["ok"] for k, v in c.items() if k in
                         ("response", "turnaround", "max_ready_streak"))
                     for c in per_proc_checks)
    checks.append(OrderedDict([
        ("item", "逐进程指标与 B3 种子 20261212 记录一致（4 进程 × 3 指标）"),
        ("expected", "全部一致"), ("actual", "一致" if all_per_ok else "有差异"),
        ("ok", all_per_ok),
    ]))
    checks.append(OrderedDict([
        ("item", "总结束时刻"),
        ("expected", expected_end), ("actual", raw["end"]),
        ("ok", raw["end"] == expected_end),
    ]))
    checks.append(OrderedDict([
        ("item", "周转恒等式 周转 = CPU + I/O + 就绪等待"),
        ("expected", True), ("actual", m["all_identity_ok"]),
        ("ok", m["all_identity_ok"]),
    ]))

    # 5) C3 独立计算与引擎自带 metrics 交叉核对
    cc = c4.cross_check(m, raw)
    checks.append(OrderedDict([
        ("item", "C3 统计核心与引擎自带 metrics 逐进程一致"),
        ("expected", "全部一致"),
        ("actual", "一致" if all(x["ok"] for x in cc) else "有差异"),
        ("ok", all(x["ok"] for x in cc)),
    ]))

    receipt = OrderedDict([
        ("schema", "b4-receipt-1"),
        ("code_version", CODE_VERSION),
        ("receiver", "何欣忆（C 组）"),
        ("executed_at", "2026-12-07"),
        ("engine_version", raw["engine_version"]),
        ("engine_config", raw["config_used"]),
        ("frozen_weight", OrderedDict([
            ("weight", frozen["weight"]), ("version", frozen["version"]),
            ("status", frozen["status"]),
            ("b4_source_commit", snap["source_commit"]),
            ("b4_source_branch", snap["source_branch"]),
            ("merged_to_main", frozen.get("b4_source", {}).get("merged_to_main", None)),
        ])),
        ("training_input_sha256", snap["files"]["train_input"]["sha256"]),
        ("frozen_config_sha256", snap["files"]["frozen_config"]["sha256"]),
        ("all_checks_passed", all(c["ok"] for c in checks)),
        ("checks", checks),
        ("per_proc_checks", per_proc_checks),
        ("metrics_from_c3", OrderedDict([
            ("sample_count", m["sample_count"]),
            ("urgent_count", m["urgent_count"]), ("normal_count", m["normal_count"]),
            ("urgent_avg_resp", m["urgent_avg_resp"]),
            ("all_avg_turn", m["all_avg_turn"]),
            ("normal_max_cw", m["normal_max_cw"]), ("J", m["J"]),
            ("end_tick", raw["end"]),
        ])),
        ("b3_reference", replay["reference"]),
        ("limitation", "B4 位于 feature/b4-weight-freeze 分支，尚未合并 main；本回执按快照 commit 追溯，封版合并后应复核一次。"),
    ])

    out_path = os.path.join(HERE, "receipt.json")
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(receipt, f, ensure_ascii=False, indent=2)
    print(json.dumps({k: receipt[k] for k in
                      ("code_version", "engine_version", "frozen_weight",
                       "all_checks_passed", "metrics_from_c3")},
                     ensure_ascii=False, indent=2))
    print("checks:", [(c["item"], c["ok"]) for c in checks])
    return receipt


if __name__ == "__main__":
    main()
