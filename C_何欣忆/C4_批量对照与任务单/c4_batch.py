#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
C4 批量对照与课堂任务单（何欣忆 / C 组）

用 A 组主引擎 engine.js 真实运行 C1 场景，取引擎的 timeline/events/metrics，
把引擎输出映射成 C3 事件日志 schema（cpu/io/ready 三类区间），再用 C3 的
compute_metrics 独立计算指标，与引擎自带 metrics 交叉核对。

B4 冻结权重未交前，冻结组使用 frozen_weight.json 中显式标注的临时权重；
收到 B4 后只改该文件并复跑，不需要改本脚本。

依赖：node（调用引擎）、matplotlib（C3 图表）、同仓库 C1/C3 目录。
运行：python c4_batch.py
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
sys.path.insert(0, C3)

from c3_charts import setup_font, draw_gantt, draw_bars  # noqa: E402
from c3_pipeline import compute_metrics  # noqa: E402

CODE_VERSION = "C4-v2-2026-12-07"
ENGINE_ADAPTER = os.path.join(HERE, "engine_adapter.cjs")
OUT = os.path.join(HERE, "exports")


def load_json(path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def build_job():
    """构造给 Node 适配器的运行作业：场景 × 策略。"""
    runs = load_json(os.path.join(HERE, "c4_runs.json"))
    cases = {c["id"]: c for c in load_json(os.path.join(C1, "cases.json"))["cases"]}
    frozen = load_json(os.path.join(HERE, "frozen_weight.json"))

    policy_defs = runs["policies"]
    job = []
    for item in runs["main_experiment"]:
        case = cases[item["case"]]
        for pkey in item["use"]:
            pdef = dict(policy_defs[pkey])
            if pdef.get("weight_source") == "frozen":
                pdef["weight"] = frozen["weight"]
                pdef["weight_status"] = frozen["status"]
                pdef["weight_version"] = frozen["version"]
            run_id = "%s_%s" % (item["case"], pkey)
            job.append(OrderedDict([
                ("run_id", run_id), ("case", item["case"]),
                ("title", case["title"]), ("phase", item["phase"]),
                ("processes", case["processes"]), ("config", pdef),
                ("expected", {}),
            ]))

    for mech in runs["mechanism_contrast"]:
        case_id = mech["case"]
        procs = mech.get("processes") or cases[case_id]["processes"]
        for r in mech["runs"]:
            cfg = {k: r[k] for k in ("policy", "quantum", "weight", "protect", "weight_source") if k in r}
            run_id = r["id"]
            job.append(OrderedDict([
                ("run_id", run_id), ("case", case_id),
                ("title", mech["title"] + " · " + r["label"]),
                ("phase", mech["phase"]), ("processes", procs), ("config", cfg),
                ("expected", {}),
                ("label", r["label"]), ("contrast_group", mech["id"]),
            ]))

    # 手算期望值附加到对应 run
    exp_map = runs["handcheck_expected"]
    for j in job:
        rid = j["run_id"]
        if rid in exp_map:
            j["expected"] = exp_map[rid]
        elif rid.startswith("MECH_WEIGHT_SAME_W_ON"):
            j["expected"] = exp_map.get("MECH_WEIGHT_SAME_W_ON", {})
        elif rid.startswith("MECH_WEIGHT_SAME_W_OFF"):
            j["expected"] = exp_map.get("MECH_WEIGHT_SAME_W_OFF", {})
    return job, runs, frozen


def run_engine(job):
    """调用 Node 适配器，取得主引擎真实日志。"""
    job_path = os.path.join(OUT, "c4_job.json")
    raw_path = os.path.join(OUT, "engine_raw.json")
    os.makedirs(OUT, exist_ok=True)
    with open(job_path, "w", encoding="utf-8") as f:
        json.dump(job, f, ensure_ascii=False, indent=2)
    proc = subprocess.run(["node", ENGINE_ADAPTER, job_path, raw_path],
                          cwd=REPO, capture_output=True, text=True, encoding="utf-8")
    if proc.returncode != 0:
        raise RuntimeError("engine adapter failed: %s\n%s" % (proc.stdout, proc.stderr))
    return load_json(raw_path)


def to_c3_log(item):
    """把主引擎 timeline/events 映射成 C3 区间日志。"""
    raw = item["raw"]
    cfg = item["job"]["config"]
    procs = item["job"]["processes"]

    # CPU 区间：timeline 中 pid 非 null 的项；同进程相邻段合并
    cpu = OrderedDict((p["pid"], []) for p in procs)
    for a, b, pid in raw["timeline"]:
        if pid is None:
            continue
        arr = cpu[pid]
        if arr and arr[-1][1] == a:
            arr[-1][1] = b
        else:
            arr.append([a, b])

    # I/O 区间：block 事件与随后的 wake 事件配对
    io = OrderedDict((p["pid"], []) for p in procs)
    io_open = {}
    for ev in raw["events"]:
        if ev.get("type") == "block" and ev.get("id"):
            io_open[ev["id"]] = ev["tick"]
        elif ev.get("type") == "wake" and ev.get("id") in io_open:
            io[ev["id"]].append([io_open.pop(ev["id"]), ev["tick"]])

    # 就绪区间：由 readySince 与随后 dispatch.tick 配对
    ready = OrderedDict((p["pid"], []) for p in procs)
    ready_open = {}
    for ev in raw["events"]:
        if ev.get("type") == "arrival" and ev.get("id"):
            ready_open[ev["id"]] = ev["tick"]
        elif ev.get("type") == "wake" and ev.get("id"):
            ready_open[ev["id"]] = ev["tick"]
        elif ev.get("type") == "quantumExpired" and ev.get("id"):
            ready_open[ev["id"]] = ev["tick"]
        elif ev.get("type") == "requeue" and ev.get("id"):
            ready_open[ev["id"]] = ev["tick"]
        elif ev.get("type") == "dispatch":
            pid = ev.get("selected")
            cand = next((c for c in ev.get("candidates", []) if c["id"] == pid), None)
            start = cand["readySince"] if cand else ready_open.get(pid)
            if start is not None and pid in ready:
                ready[pid].append([start, ev["tick"]])
                ready_open.pop(pid, None)

    # 派发事件（含候选、得分、原因），供首次分歧核对
    dispatches = [e for e in raw["events"] if e.get("type") == "dispatch"]

    plist = []
    for p in procs:
        plist.append(OrderedDict([
            ("pid", p["pid"]), ("arrival", p["arrival"]), ("urgency", p["urgency"]),
            ("segments", p["burst"]),
            ("cpu_intervals", cpu[p["pid"]]),
            ("io_intervals", io[p["pid"]]),
            ("ready_intervals", ready[p["pid"]]),
        ]))

    params = OrderedDict([
        ("policy", cfg.get("policy")), ("quantum", cfg.get("quantum")),
        ("protect", cfg.get("protect", True)),
        ("weight", cfg.get("weight")),
        ("weight_source", cfg.get("weight_source")),
        ("weight_status", cfg.get("weight_status", "manual")),
        ("weight_version", cfg.get("weight_version", "manual")),
    ])
    return OrderedDict([
        ("meta", OrderedDict([
            ("run_id", item["job"]["run_id"]), ("case", item["job"]["case"]),
            ("title", item["job"]["title"]), ("phase", item["job"]["phase"]),
            ("strategy", cfg.get("policy")), ("params", params),
            ("unit", "tick"), ("code_version", CODE_VERSION + "/" + raw["engine_version"]),
            ("x_axis", "tick（整数时刻）"), ("sample_count", len(procs)),
            ("end_tick", raw["end"]),
        ])),
        ("processes", plist),
        ("dispatches", dispatches),
    ])


def cross_check(metrics, raw):
    """C3 从日志算的指标 vs 引擎自带 metrics，逐进程核对。"""
    eng = {m["id"]: m for m in raw["metrics"]}
    checks = []
    for pid, v in metrics["per_proc"].items():
        e = eng.get(pid, {})
        pairs = [
            ("first_run", v["first_run"], e.get("firstRun")),
            ("finish", v["finish"], e.get("finish")),
            ("resp", v["resp"], e.get("response")),
            ("turn", v["turn"], e.get("turnaround")),
            ("ready_wait", v["ready_wait"], e.get("readyTotal")),
            ("max_cw", v["max_cw"], e.get("maxReadyStreak")),
        ]
        bad = [name for name, a, b in pairs if a != b]
        checks.append(OrderedDict([
            ("pid", pid), ("ok", not bad), ("mismatches", bad),
            ("c3", {name: a for name, a, _ in pairs}),
            ("engine", {name: b for name, _, b in pairs}),
        ]))
    return checks


def verify_expected(metrics, expected):
    """手算/平台预设期望值核对。"""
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


def export_csv(rows, out_dir):
    import csv
    path = os.path.join(out_dir, "metrics.csv")
    fields = ["run_id", "case", "phase", "strategy", "policy", "weight_source",
              "weight_status", "weight", "protect", "unit", "sample_count",
              "urgent_count", "normal_count", "urgent_avg_resp", "all_avg_turn",
              "normal_max_cw", "J", "all_identity_ok", "end_tick"]
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        for r in rows:
            p = r["params"]
            w.writerow({
                "run_id": r["run_id"], "case": r["case"], "phase": r["phase"],
                "strategy": r["strategy"], "policy": p.get("policy"),
                "weight_source": p.get("weight_source"), "weight_status": p.get("weight_status"),
                "weight": p.get("weight"), "protect": p.get("protect"),
                "unit": r["unit"], "sample_count": r["sample_count"],
                "urgent_count": r["urgent_count"], "normal_count": r["normal_count"],
                "urgent_avg_resp": r["urgent_avg_resp"], "all_avg_turn": r["all_avg_turn"],
                "normal_max_cw": r["normal_max_cw"], "J": r["J"],
                "all_identity_ok": r["all_identity_ok"], "end_tick": r["end_tick"],
            })
    path2 = os.path.join(out_dir, "per_process.csv")
    fields2 = ["run_id", "case", "pid", "arrival", "urgency", "first_run", "resp",
               "finish", "turn", "cpu", "io", "ready_wait", "max_cw", "identity_ok"]
    with open(path2, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=fields2)
        w.writeheader()
        for r in rows:
            for pid, v in r["per_proc"].items():
                w.writerow({"run_id": r["run_id"], "case": r["case"], "pid": pid,
                            "arrival": v["arrival"], "urgency": v["urgency"],
                            "first_run": v["first_run"], "resp": v["resp"],
                            "finish": v["finish"], "turn": v["turn"],
                            "cpu": v["cpu"], "io": v["io"],
                            "ready_wait": v["ready_wait"], "max_cw": v["max_cw"],
                            "identity_ok": v["identity_ok"]})
    return [path, path2]


def export_dispatch_csv(all_items, out_dir):
    """首次分歧 CSV：每个场景各组策略的派发序列与首次选中不同进程的时刻。"""
    import csv
    path = os.path.join(out_dir, "first_divergence.csv")
    fields = ["case", "phase", "tick", "run_id", "policy", "weight", "selected",
              "reason", "trigger", "candidate_ids"]
    by_case = {}
    for it in all_items:
        by_case.setdefault(it["job"]["case"], []).append(it)

    records = []
    for case, items in by_case.items():
        # 以第一条 run 的派发时刻为候选分歧时刻
        base = items[0]
        base_disp = [e for e in base["raw"]["events"] if e.get("type") == "dispatch"]
        for e in base_disp:
            tick = e["tick"]
            for it in items:
                d = next((x for x in it["raw"]["events"]
                          if x.get("type") == "dispatch" and x["tick"] == tick), None)
                if not d:
                    continue
                cfg = it["job"]["config"]
                records.append({
                    "case": case, "phase": it["job"]["phase"], "tick": tick,
                    "run_id": it["job"]["run_id"], "policy": cfg.get("policy"),
                    "weight": cfg.get("weight"), "selected": d.get("selected"),
                    "reason": d.get("reason"), "trigger": d.get("trigger"),
                    "candidate_ids": ",".join(c["id"] for c in d.get("candidates", [])),
                })
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        for rec in records:
            w.writerow(rec)
    return path


def main():
    setup_font()
    os.makedirs(OUT, exist_ok=True)
    job, runs, frozen = build_job()
    raw_runs = run_engine(job)

    by_id = {r["run_id"]: r for r in raw_runs}
    items = []
    logs, rows = [], []
    cross_all, expect_all = [], []

    for j in job:
        raw = by_id[j["run_id"]]
        item = {"job": j, "raw": raw}
        items.append(item)
        log = to_c3_log(item)
        log["meta"]["end_tick"] = raw["end"]
        metrics = compute_metrics(log)
        metrics["phase"] = j["phase"]
        metrics["end_tick"] = raw["end"]
        logs.append(log)
        rows.append(metrics)
        cross_all.append({"run_id": j["run_id"], "identity_ok": metrics["all_identity_ok"],
                          "checks": cross_check(metrics, raw)})
        exp = verify_expected(metrics, j.get("expected", {}))
        if exp:
            expect_all.append({"run_id": j["run_id"], "checks": exp})

    with open(os.path.join(OUT, "engine_raw.json"), "w", encoding="utf-8") as f:
        json.dump(raw_runs, f, ensure_ascii=False, indent=2)
    with open(os.path.join(OUT, "engine_logs.json"), "w", encoding="utf-8") as f:
        json.dump(logs, f, ensure_ascii=False, indent=2)
    with open(os.path.join(OUT, "metrics.json"), "w", encoding="utf-8") as f:
        json.dump(rows, f, ensure_ascii=False, indent=2)

    csv_files = export_csv(rows, OUT)
    csv_files.append(export_dispatch_csv(items, OUT))

    # 显示层：给图用的副本做简短标签，不改动导出的结构化 JSON/CSV
    import copy

    def short_label(cfg):
        pol = cfg.get("policy")
        w = cfg.get("weight")
        if w is None:
            return pol
        src = cfg.get("weight_source")
        if src == "frozen":
            tag = "冻结" if cfg.get("weight_status") == "FROZEN" else "冻结临时"
            return "加权 w=%s(%s)" % (w, tag)
        return "加权 w=%s(人工)" % w

    def view_meta(m):
        m = copy.deepcopy(m)
        m["strategy"] = short_label(m["params"])
        # draw_gantt 会拼接 params["w"]，故显示副本不放 w 键，改放简短说明
        m["params"] = OrderedDict([
            ("片", m["params"].get("quantum")),
            ("保护", m["params"].get("protect")),
            ("权重来源", m["params"].get("weight_source")),
        ])
        m["code_version"] = CODE_VERSION
        return m

    # 课堂样例四组甘特图
    gantt_logs = [l for l in logs if l["meta"]["case"] == "C_AB" and
                  l["meta"]["phase"] == "classroom"]
    if gantt_logs:
        gantt_view = []
        for l in gantt_logs:
            lv = copy.deepcopy(l)
            lv["meta"] = view_meta(l["meta"])
            gantt_view.append(lv)
        draw_gantt(gantt_view, os.path.join(OUT, "gantt_CAB_four.png"))

    # 课堂样例四组三指标柱状图
    bar_rows = [r for r in rows if r["case"] == "C_AB" and r["phase"] == "classroom"]
    if bar_rows:
        bar_view = []
        for r in bar_rows:
            rv = copy.deepcopy(r)
            rv["strategy"] = short_label(r["params"])
            bar_view.append(rv)
        draw_bars(bar_view, os.path.join(OUT, "bars_CAB_four.png"))

    identity_ok = all(c["identity_ok"] for c in cross_all)
    engine_match = all(all(ch["ok"] for ch in c["checks"]) for c in cross_all)
    expect_ok = all(all(ch["ok"] for ch in c["checks"]) for c in expect_all)

    report = OrderedDict([
        ("code_version", CODE_VERSION),
        ("engine_version", raw_runs[0]["engine_version"] if raw_runs else "-"),
        ("unit", "tick"),
        ("runs", len(rows)),
        ("frozen_weight", OrderedDict([
            ("weight", frozen["weight"]), ("status", frozen["status"]),
            ("version", frozen["version"]),
            ("is_temporary", frozen["status"] != "FROZEN"),
        ])),
        ("all_identity_ok", identity_ok),
        ("engine_metrics_match", engine_match),
        ("handcheck_passed", expect_ok),
        ("cross_check", cross_all),
        ("expected_check", expect_all),
        ("outputs", ["engine_raw.json", "engine_logs.json", "metrics.json",
                     "metrics.csv", "per_process.csv", "first_divergence.csv",
                     "gantt_CAB_four.png", "bars_CAB_four.png"]),
    ])
    with open(os.path.join(OUT, "verification.json"), "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    print(json.dumps({k: report[k] for k in
                      ("code_version", "engine_version", "runs", "frozen_weight",
                       "all_identity_ok", "engine_metrics_match", "handcheck_passed")},
                     ensure_ascii=False, indent=2))
    print("CSV:", csv_files)


if __name__ == "__main__":
    main()
