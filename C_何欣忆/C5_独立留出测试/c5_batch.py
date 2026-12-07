#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
C5 正式独立留出测试（何欣忆 / C 组）

对 4 个独立留出场景运行四组主实验（RR / MLFQ / 云仓人工权重 / 云仓冻结权重），
在留出负载上复用 C4 机制对照配置，并用 5 个紧急比例扫描场景做趋势实验。
冻结权重取 C4/frozen_weight.json（已接入 B4 正式值 B4-20261206-PSO-20261212）。

链路与 C4 一致但完全独立：A 组主引擎 engine.js 真实日志 → C3 区间日志 →
C3 compute_metrics 独立计算 → 与引擎自带 metrics 交叉核对 + 周转恒等式。

输出：样本量、三项指标、J、逐场景配对差值（含持平与退化）、
配对差值图、紧急比例趋势图、CSV/JSON/事件日志。

运行：python c5_batch.py
"""

import json
import os
import subprocess
import sys
from collections import OrderedDict

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", ".."))
C1 = os.path.join(REPO, "C_何欣忆", "C1_负载设计")
C3 = os.path.join(REPO, "C_何欣忆", "C3_统计与图表")
C4 = os.path.join(REPO, "C_何欣忆", "C4_批量对照与任务单")
sys.path.insert(0, C4)
sys.path.insert(0, C3)

import c4_batch as c4  # noqa: E402  复用事件→区间映射与交叉核对
from c3_pipeline import compute_metrics  # noqa: E402
from c3_charts import setup_font  # noqa: E402

CODE_VERSION = "C5-v1-2026-12-07"
ADAPTER = os.path.join(C4, "engine_adapter.cjs")
OUT = os.path.join(HERE, "exports")


def load_json(path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def build_job(cfg):
    cases = {c["id"]: c for c in load_json(os.path.join(C1, "cases.json"))["cases"]}
    c4runs = load_json(os.path.join(C4, "c4_runs.json"))
    policies = c4runs["policies"]
    frozen = load_json(os.path.join(C4, "frozen_weight.json"))
    job = []

    # 1) 主实验：留出场景 × 四策略
    for case_id in cfg["main_experiment"]["cases"]:
        case = cases[case_id]
        for pkey in cfg["main_experiment"]["use"]:
            pdef = dict(policies[pkey])
            if pdef.get("weight_source") == "frozen":
                pdef["weight"] = frozen["weight"]
                pdef["weight_status"] = frozen["status"]
                pdef["weight_version"] = frozen["version"]
            job.append(OrderedDict([
                ("run_id", "%s_%s" % (case_id, pkey)),
                ("case", case_id), ("title", case["title"]),
                ("phase", "holdout"), ("processes", case["processes"]),
                ("config", pdef), ("expected", {}),
            ]))

    # 2) 机制对照：同一留出负载，固定权重切保护 / 固定保护切权重
    mech = cfg["mechanism_contrast"]
    for case_id in mech["per_case"]:
        case = cases[case_id]
        for grp in mech["groups"]:
            for r in grp["runs"]:
                pdef = OrderedDict([
                    ("policy", "加权"), ("quantum", 2),
                    ("weight", r.get("weight", frozen["weight"])),
                    ("protect", r["protect"]),
                    ("weight_source", r["weight_source"]),
                ])
                if r["weight_source"] == "frozen":
                    pdef["weight_status"] = frozen["status"]
                    pdef["weight_version"] = frozen["version"]
                else:
                    pdef["weight_status"] = "MANUAL"
                    pdef["weight_version"] = "manual"
                rid = "%s_%s_%s" % (case_id, grp["id"], r["suffix"])
                job.append(OrderedDict([
                    ("run_id", rid), ("case", case_id),
                    ("title", case["title"] + " · " + grp["title"] + " · " + r["label"]),
                    ("phase", "mechanism"), ("processes", case["processes"]),
                    ("config", pdef), ("expected", {}),
                    ("contrast_group", grp["id"]), ("label", r["label"]),
                ]))

    # 3) 趋势实验：固定其他生成参数，只变紧急比例
    for case_id in cfg["trend_experiment"]["cases"]:
        case = cases[case_id]
        for pkey in cfg["trend_experiment"]["use"]:
            pdef = dict(policies[pkey])
            if pdef.get("weight_source") == "frozen":
                pdef["weight"] = frozen["weight"]
                pdef["weight_status"] = frozen["status"]
                pdef["weight_version"] = frozen["version"]
            job.append(OrderedDict([
                ("run_id", "%s_%s" % (case_id, pkey)),
                ("case", case_id), ("title", case["title"]),
                ("phase", "trend"), ("processes", case["processes"]),
                ("config", pdef), ("expected", {}),
            ]))

    # 4) 课堂样例预检（统计列核对）
    pre = cfg["classroom_precheck"]
    job.append(OrderedDict([
        ("run_id", pre["run"]), ("case", pre["case"]),
        ("title", cases[pre["case"]]["title"]), ("phase", "precheck"),
        ("processes", cases[pre["case"]]["processes"]),
        ("config", dict(policies["WEIGHT_MANUAL"])),
        ("expected", pre["expected"]),
    ]))
    return job, policies, frozen


def run_engine(job):
    job_path = os.path.join(OUT, "c5_job.json")
    raw_path = os.path.join(OUT, "engine_raw.json")
    os.makedirs(OUT, exist_ok=True)
    with open(job_path, "w", encoding="utf-8") as f:
        json.dump(job, f, ensure_ascii=False, indent=2)
    proc = subprocess.run(["node", ADAPTER, job_path, raw_path],
                          cwd=REPO, capture_output=True, text=True, encoding="utf-8")
    if proc.returncode != 0:
        raise RuntimeError("engine adapter failed:\n%s\n%s" % (proc.stdout, proc.stderr))
    return load_json(raw_path)


def verify_expected(metrics, expected):
    per = metrics["per_proc"]
    by_pid = {pid: v for pid, v in per.items()}
    checks = []
    for key, val in expected.items():
        if key == "B_first":
            got = by_pid.get("B", {}).get("first_run")
        elif key == "B_resp":
            got = by_pid.get("B", {}).get("resp")
        elif key == "A_turn":
            got = by_pid.get("A", {}).get("turn")
        elif key == "end":
            got = metrics.get("end_tick")
        else:
            continue
        checks.append({"key": key, "expected": val, "actual": got, "ok": got == val})
    return checks


def export_csv(rows, paired, out_dir):
    import csv

    cols = ["run_id", "case", "phase", "strategy", "unit", "sample_count",
            "urgent_count", "normal_count", "urgent_avg_resp", "all_avg_turn",
            "normal_max_cw", "J", "end_tick", "all_identity_ok",
            "weight_source", "weight_status", "weight_version", "protect"]
    with open(os.path.join(out_dir, "metrics.csv"), "w",
              encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        for r in rows:
            p = r["params"]
            w.writerow({
                "run_id": r["run_id"], "case": r["case"], "phase": r["phase"],
                "strategy": r["strategy"], "unit": r["unit"],
                "sample_count": r["sample_count"], "urgent_count": r["urgent_count"],
                "normal_count": r["normal_count"],
                "urgent_avg_resp": r["urgent_avg_resp"], "all_avg_turn": r["all_avg_turn"],
                "normal_max_cw": r["normal_max_cw"], "J": r["J"],
                "end_tick": r["end_tick"], "all_identity_ok": r["all_identity_ok"],
                "weight_source": p.get("weight_source", ""),
                "weight_status": p.get("weight_status", ""),
                "weight_version": p.get("weight_version", ""),
                "protect": p.get("protect", ""),
            })

    pcols = ["run_id", "case", "phase", "pid", "urgency", "arrival",
             "resp", "turn", "cpu", "io", "ready_wait", "max_cw", "first_run",
             "finish", "identity_ok"]
    with open(os.path.join(out_dir, "per_process.csv"), "w",
              encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=pcols)
        w.writeheader()
        for r in rows:
            for pid, v in r["per_proc"].items():
                w.writerow({
                    "run_id": r["run_id"], "case": r["case"], "phase": r["phase"],
                    "pid": pid, "urgency": v["urgency"], "arrival": v["arrival"],
                    "resp": v["resp"], "turn": v["turn"], "cpu": v["cpu"],
                    "io": v["io"], "ready_wait": v["ready_wait"],
                    "max_cw": v["max_cw"], "first_run": v["first_run"],
                    "finish": v["finish"], "identity_ok": v["identity_ok"],
                })

    dcols = ["case", "baseline_run", "treatment", "treatment_run", "metric",
             "baseline_value", "treatment_value", "diff_tick", "verdict"]
    with open(os.path.join(out_dir, "paired_diff.csv"), "w",
              encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=dcols)
        w.writeheader()
        w.writerows(paired)


def make_pairs(rows, cfg):
    eps = cfg["pairing"]["tie_epsilon"]
    base = cfg["pairing"]["baseline"]
    treatments = cfg["pairing"]["treatments"]
    metrics = cfg["pairing"]["metrics"]
    # 按完整 run_id 索引：不能用 strategy 字段（加权两组都叫"加权"），
    # 也不能用 rsplit("_",1)（WEIGHT_MANUAL 会被截成 MANUAL）。
    policy_keys = [base] + treatments
    by = {}
    for r in rows:
        if r["phase"] != "holdout":
            continue
        for key in policy_keys:
            if r["run_id"] == "%s_%s" % (r["case"], key):
                by[(r["case"], key)] = r
    paired = []
    for case_id in cfg["main_experiment"]["cases"]:
        b = by.get((case_id, base))
        if b is None:
            continue
        for t in treatments:
            tr = by.get((case_id, t))
            if tr is None:
                continue
            for metric in metrics:
                bv, tv = b[metric], tr[metric]
                d = round(tv - bv, 4)
                if d < -eps:
                    verdict = "改善"
                elif d > eps:
                    verdict = "退化"
                else:
                    verdict = "持平"
                paired.append(OrderedDict([
                    ("case", case_id), ("baseline_run", b["run_id"]),
                    ("treatment", t), ("treatment_run", tr["run_id"]),
                    ("metric", metric), ("baseline_value", bv),
                    ("treatment_value", tv), ("diff_tick", d),
                    ("verdict", verdict),
                ]))
    return paired


def draw_paired_chart(paired, out_path):
    import matplotlib.pyplot as plt
    setup_font()
    cases = list(OrderedDict((p["case"], None) for p in paired).keys())
    treatments = list(OrderedDict((p["treatment"], None) for p in paired).keys())
    fig, ax = plt.subplots(figsize=(10, 5.2))
    width = 0.26
    idx = range(len(cases))
    colors = {"WEIGHT_FROZEN": "#c0392b",
              "WEIGHT_MANUAL": "#2980b9", "MLFQ": "#7f8c8d"}
    labels = {"WEIGHT_FROZEN": "冻结权重 vs RR",
              "WEIGHT_MANUAL": "人工权重 vs RR", "MLFQ": "MLFQ vs RR"}
    for i, t in enumerate(treatments):
        vals = []
        for c in cases:
            hit = next((p for p in paired if p["case"] == c and
                        p["treatment"] == t and p["metric"] == "J"), None)
            vals.append(hit["diff_tick"] if hit else 0.0)
        off = (i - 1) * width
        bars = ax.bar([x + off for x in idx], vals, width, label=labels.get(t, t),
                      color=colors.get(t, "#555555"))
        for b, v in zip(bars, vals):
            ax.text(b.get_x() + b.get_width() / 2,
                    v - 0.12, "%+.2f" % v, ha="center", va="top",
                    fontsize=8, color=colors.get(t, "#333333"))
    ax.axhline(0, color="#333333", lw=0.8)
    ax.set_xticks(list(idx))
    ax.set_xticklabels(cases)
    ax.set_ylim(min(min(p["diff_tick"] for p in paired if p["metric"] == "J"),
                    -1) - 0.8, 0.35)
    ax.set_ylabel("ΔJ = 策略 − RR（tick，负=改善 / 正=退化）")
    ax.set_title("独立留出场景 · 配对差值（J）")
    ax.legend(fontsize=9, loc="upper center", bbox_to_anchor=(0.5, -0.14), ncol=3)
    fig.text(0.01, 0.01,
             "单位 tick · 基线 RR · 每场景四组策略 · verdict 见 paired_diff.csv",
             fontsize=8, color="#555555")
    fig.subplots_adjust(left=0.09, right=0.97, bottom=0.25)
    fig.savefig(out_path, dpi=150)
    plt.close(fig)


def draw_trend_chart(rows, out_path):
    import matplotlib.pyplot as plt
    setup_font()
    ratio_map = {"S_r0": 0, "S_r25": 25, "S_r50": 50, "S_r75": 75, "S_r100": 100}
    treatments = ["RR", "MLFQ", "WEIGHT_MANUAL", "WEIGHT_FROZEN"]
    labels = {"RR": "RR", "MLFQ": "MLFQ",
              "WEIGHT_MANUAL": "人工权重 w=0.6", "WEIGHT_FROZEN": "冻结权重"}
    # 人工权重与冻结权重实测曲线完全重合，用不同线型让"重合"本身可见
    styles = {"RR": ":", "MLFQ": "-.", "WEIGHT_MANUAL": "--", "WEIGHT_FROZEN": "-"}
    colors = {"RR": "#7f8c8d", "MLFQ": "#8e44ad",
              "WEIGHT_MANUAL": "#2980b9", "WEIGHT_FROZEN": "#c0392b"}
    by = {(r["case"], r["strategy"]): r for r in rows if r["phase"] == "trend"}
    fig, axes = plt.subplots(2, 1, figsize=(9, 7.6), sharex=True)
    for ax, metric in zip(axes, ["J", "urgent_avg_resp"]):
        for t in treatments:
            xs, ys = [], []
            for c, ratio in ratio_map.items():
                r = by.get((c, t))
                if r:
                    xs.append(ratio)
                    ys.append(r[metric])
            ax.plot(xs, ys, marker="o", linestyle=styles[t], color=colors[t],
                    label=labels[t], linewidth=1.6)
        ax.set_ylabel(metric)
        ax.grid(alpha=0.3)
    axes[0].set_title("紧急比例趋势（其他生成参数固定，8 进程 / 种子 20261204；人工与冻结曲线重合）")
    axes[1].set_xlabel("紧急任务占比（%）")
    axes[1].set_xticks(list(ratio_map.values()))
    axes[0].legend(fontsize=8, ncol=2)
    fig.text(0.01, 0.01,
             "单位 tick · 冻结权重=B4-20261206-PSO-20261212 · 趋势用 S_* 扫描场景",
             fontsize=8, color="#555555")
    fig.subplots_adjust(left=0.10, right=0.97, bottom=0.10, top=0.94)
    fig.savefig(out_path, dpi=150)
    plt.close(fig)


def draw_mech_chart(rows, out_path):
    import matplotlib.pyplot as plt
    setup_font()
    groups = ["固定权重切保护", "固定保护切权重"]
    cases = ["H_mixed", "H_burst", "H_io", "H_pressure"]
    fig, axes = plt.subplots(1, 2, figsize=(11, 4.6), sharey=False)
    specs = [
        ("固定权重切保护", "FIXED_WEIGHT_TOGGLE_PROTECT", "PROT_ON", "PROT_OFF"),
        ("固定保护切权重", "FIXED_PROTECT_TOGGLE_WEIGHT", "W_MANUAL", "W_FROZEN"),
    ]
    label_map = {"PROT_ON": "冻结w 保护开", "PROT_OFF": "冻结w 保护关",
                 "W_MANUAL": "人工 w=0.6", "W_FROZEN": "冻结 w"}
    for ax, (grp, fid, on_key, off_key) in zip(axes, specs):
        x = range(len(cases))
        on_vals, off_vals = [], []
        for c in cases:
            on = next((r for r in rows if r["run_id"] == "%s_%s_%s" % (c, fid, on_key)), None)
            off = next((r for r in rows if r["run_id"] == "%s_%s_%s" % (c, fid, off_key)), None)
            on_vals.append(on["normal_max_cw"] if on else 0)
            off_vals.append(off["normal_max_cw"] if off else 0)
            assert on is not None and off is not None, (c, fid, "机制对照 run_id 缺失")
        ax.bar([i - 0.18 for i in x], on_vals, 0.36,
               label=label_map[on_key], color="#2980b9")
        ax.bar([i + 0.18 for i in x], off_vals, 0.36,
               label=label_map[off_key], color="#c0392b")
        for bars in (ax.containers[0], ax.containers[1]):
            for b in bars:
                ax.text(b.get_x() + b.get_width() / 2, b.get_height() + 0.15,
                        str(int(b.get_height())), ha="center", fontsize=8)
        ax.set_xticks(list(x))
        ax.set_xticklabels(cases, rotation=15, fontsize=8)
        ax.set_title(grp)
        ax.legend(fontsize=8)
    axes[0].set_ylabel("普通任务最大连续就绪等待（tick）")
    fig.suptitle("留出负载机制对照：保护开关 / 权重切换", fontsize=11)
    fig.text(0.01, 0.01, "单位 tick · 冻结权重=B4-20261206-PSO-20261212", fontsize=8, color="#555555")
    fig.subplots_adjust(left=0.08, right=0.97, bottom=0.18, top=0.82)
    fig.savefig(out_path, dpi=150)
    plt.close(fig)


def main():
    setup_font()
    os.makedirs(OUT, exist_ok=True)
    cfg = load_json(os.path.join(HERE, "c5_config.json"))
    job, policies, frozen = build_job(cfg)
    raw_runs = run_engine(job)
    by_id = {r["run_id"]: r for r in raw_runs}

    logs, rows, cross_all, expect_all = [], [], [], []
    for j in job:
        raw = by_id[j["run_id"]]
        item = {"job": j, "raw": raw}
        log = c4.to_c3_log(item)
        log["meta"]["end_tick"] = raw["end"]
        metrics = compute_metrics(log)
        metrics["phase"] = j["phase"]
        metrics["end_tick"] = raw["end"]
        logs.append(log)
        rows.append(metrics)
        cross_all.append({"run_id": j["run_id"], "identity_ok": metrics["all_identity_ok"],
                          "checks": c4.cross_check(metrics, raw)})
        exp = verify_expected(metrics, j.get("expected", {}))
        if exp:
            expect_all.append({"run_id": j["run_id"], "checks": exp})

    paired = make_pairs(rows, cfg)

    with open(os.path.join(OUT, "engine_raw.json"), "w", encoding="utf-8") as f:
        json.dump(raw_runs, f, ensure_ascii=False, indent=2)
    with open(os.path.join(OUT, "engine_logs.json"), "w", encoding="utf-8") as f:
        json.dump(logs, f, ensure_ascii=False, indent=2)
    with open(os.path.join(OUT, "metrics.json"), "w", encoding="utf-8") as f:
        json.dump(rows, f, ensure_ascii=False, indent=2)
    with open(os.path.join(OUT, "paired_diff.json"), "w", encoding="utf-8") as f:
        json.dump(paired, f, ensure_ascii=False, indent=2)
    export_csv(rows, paired, OUT)

    draw_paired_chart(paired, os.path.join(OUT, "paired_diff_J.png"))
    draw_trend_chart(rows, os.path.join(OUT, "trend_urgent_ratio.png"))
    draw_mech_chart(rows, os.path.join(OUT, "mechanism_contrast.png"))

    identity_ok = all(c["identity_ok"] for c in cross_all)
    engine_match = all(all(ch["ok"] for ch in c["checks"]) for c in cross_all)
    precheck_ok = all(all(ch["ok"] for ch in e["checks"]) for e in expect_all)
    verdicts = {}
    for p in paired:
        verdicts.setdefault(p["verdict"], 0)
        verdicts[p["verdict"]] += 1

    report = OrderedDict([
        ("code_version", CODE_VERSION),
        ("engine_version", raw_runs[0]["engine_version"] if raw_runs else "-"),
        ("unit", "tick"),
        ("runs", len(rows)),
        ("phases", OrderedDict([
            ("holdout", sum(1 for r in rows if r["phase"] == "holdout")),
            ("mechanism", sum(1 for r in rows if r["phase"] == "mechanism")),
            ("trend", sum(1 for r in rows if r["phase"] == "trend")),
            ("precheck", sum(1 for r in rows if r["phase"] == "precheck")),
        ])),
        ("frozen_weight", OrderedDict([
            ("weight", frozen["weight"]), ("status", frozen["status"]),
            ("version", frozen["version"]),
            ("source", frozen.get("b4_source", {})),
        ])),
        ("holdout_seed", cfg["seeds"]["holdout"]),
        ("scan_seed", cfg["seeds"]["scan"]),
        ("all_identity_ok", identity_ok),
        ("engine_metrics_match", engine_match),
        ("classroom_precheck_passed", precheck_ok),
        ("paired_verdict_counts", verdicts),
        ("cross_check", cross_all),
        ("expected_check", expect_all),
        ("outputs", ["engine_raw.json", "engine_logs.json", "metrics.json",
                     "metrics.csv", "per_process.csv", "paired_diff.json",
                     "paired_diff.csv", "paired_diff_J.png",
                     "trend_urgent_ratio.png", "mechanism_contrast.png"]),
    ])
    with open(os.path.join(OUT, "verification.json"), "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    print(json.dumps({k: report[k] for k in
                      ("code_version", "engine_version", "runs", "phases",
                       "frozen_weight", "all_identity_ok", "engine_metrics_match",
                       "classroom_precheck_passed", "paired_verdict_counts")},
                     ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
