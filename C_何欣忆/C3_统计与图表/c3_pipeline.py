#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
C3 统计与可导出图表（何欣忆 / C 组）

自包含：输入场景 -> 事件日志 -> 指标（从日志计算）-> 甘特图/柱状图/折线
         -> PNG/CSV/JSON 导出 -> 与手算值核对。

事件日志是 C 组交给 A 组的标准接口样例：A2 引擎只要产出符合该 schema 的日志，
本模块即可直接统计与绘图，不需要改代码。schema 见 README.md 第 2 节。

注意：本模块的推演器只用于生成"样例事件日志"以验证统计口径；
正式实验应使用 A2 引擎日志，不应用本推演器代替引擎。
"""

import json
import os
import sys
from collections import OrderedDict

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from c3_charts import draw_gantt, draw_bars, draw_trend, setup_font


CODE_VERSION = "C3-v1-2026-12-02"
UNIT = "tick"


# ---------------------------------------------------------------------------
# 事件日志生成器（仅用于样例与口径验证）
# ---------------------------------------------------------------------------

def generate_log(case, strategy="weighted", w=0.6, protect=True, boost=True,
                 boost_period=20, slices=(2, 4, 8), ref=4, thresh=8, quantum=2):
    procs = []
    for spec in case["processes"]:
        segs = list(spec["burst"])
        procs.append({
            "pid": spec["pid"], "arrival": spec["arrival"], "urgency": spec["urgency"],
            "segs": segs, "state": "new", "seg_idx": 0, "cpu_left": segs[0],
            "cpu_done": 0, "level": 0, "quota_used": 0,
            "w": 0, "cw": 0, "seq": None, "last_t": 0,
            "cpu_intervals": [], "ready_intervals": [], "io_intervals": [],
            "ready_since": None, "io_since": None, "run_since": None,
            "first_run": None, "finish": None, "wake": None,
            "max_cw": 0,
        })
    by_pid = {p["pid"]: p for p in procs}
    queues = [[], [], []] if strategy == "mlfq" else []
    ready = []
    running = None
    events = []
    seq_counter = 0
    t = 0
    need_dispatch = True

    def emit(kind, pid, **kw):
        rec = {"t": t, "kind": kind, "pid": pid}
        rec.update(kw)
        events.append(rec)

    def enqueue(p, level=0, at=None):
        nonlocal seq_counter
        at = t if at is None else at
        p["state"] = "ready"
        if strategy == "mlfq":
            p["level"] = level
        p["cw"] = 0
        p["ready_since"] = at
        p["last_t"] = at
        p["seq"] = seq_counter
        seq_counter += 1
        if strategy == "mlfq":
            queues[level].append(p)
        else:
            ready.append(p)

    def dequeue(p):
        if strategy == "mlfq":
            queues[p["level"]].remove(p)
        else:
            ready.remove(p)
        if p["ready_since"] is not None:
            p["ready_intervals"].append([p["ready_since"], t])
            p["ready_since"] = None

    def score(p):
        return w * p["urgency"] + (1 - w) * min(p["w"] / ref, 1.0)

    def choose_weighted():
        protected = [p for p in ready if p["cw"] >= thresh] if protect else []
        if protected:
            protected.sort(key=lambda p: (-p["cw"], p["seq"], str(p["pid"])))
            return protected[0], "protect", None
        ordered = sorted(ready, key=lambda p: (-round(score(p), 10), p["seq"], str(p["pid"])))
        chosen = ordered[0]
        return chosen, "score", round(score(chosen), 4)

    def highest_ready():
        for i, q in enumerate(queues):
            if q:
                return i
        return None

    guard = 0
    while True:
        guard += 1
        if guard > 200000:
            raise RuntimeError("not terminating: " + case["id"])

        # 1) 就绪等待累计
        pool = [p for q in queues for p in q] if strategy == "mlfq" else ready
        for p in pool:
            delta = t - p["last_t"]
            if delta > 0:
                p["w"] += delta
                p["cw"] += delta
                p["last_t"] = t
                p["max_cw"] = max(p["max_cw"], p["cw"])

        # 2) 到达与 I/O 唤醒
        for p in procs:
            if p["state"] == "new" and p["arrival"] == t:
                emit("arrival", p["pid"])
                enqueue(p, 0)
            elif p["state"] == "blocked" and p["wake"] == t:
                emit("wakeup", p["pid"])
                if p["io_since"] is not None:
                    p["io_intervals"].append([p["io_since"], t])
                    p["io_since"] = None
                lvl = p["level"]
                if strategy == "mlfq" and p["quota_used"] >= slices[lvl] and lvl < 2:
                    lvl += 1
                    p["quota_used"] = 0
                enqueue(p, lvl)

        # 3) MLFQ 提升
        boosted = False
        if strategy == "mlfq" and boost and t > 0 and t % boost_period == 0:
            moved = [p for q in queues for p in q]
            moved.sort(key=lambda p: p["seq"])
            queues[0] = moved
            queues[1] = []
            queues[2] = []
            for p in procs:
                if p["state"] in ("ready", "running", "blocked"):
                    p["level"] = 0
                    p["quota_used"] = 0
            boosted = True
            emit("boost", "-")

        # 4) 派发
        if strategy == "mlfq":
            hr = highest_ready()
            if need_dispatch and running is None and hr is not None:
                chosen = queues[hr].pop(0)
                if chosen["ready_since"] is not None:
                    chosen["ready_intervals"].append([chosen["ready_since"], t])
                    chosen["ready_since"] = None
                reason = "idle_dispatch"
                sc = None
                chosen["state"] = "running"
                chosen["run_since"] = t
                if chosen["first_run"] is None:
                    chosen["first_run"] = t
                running = chosen
                emit("dispatch", chosen["pid"], reason=reason, level=hr, score=sc)
                need_dispatch = False
            elif running is not None and hr is not None and hr < running["level"]:
                old = running
                old["cpu_intervals"].append([old["run_since"], t])
                old["state"] = "ready"
                old["ready_since"] = t
                old["last_t"] = t
                old["cw"] = 0
                queues[old["level"]].insert(0, old)
                emit("preempt", old["pid"], level=old["level"],
                     quota_left=slices[old["level"]] - old["quota_used"])
                chosen = queues[hr].pop(0)
                if chosen["ready_since"] is not None:
                    chosen["ready_intervals"].append([chosen["ready_since"], t])
                    chosen["ready_since"] = None
                chosen["state"] = "running"
                chosen["run_since"] = t
                if chosen["first_run"] is None:
                    chosen["first_run"] = t
                running = chosen
                emit("dispatch", chosen["pid"], reason="high_level_preempt", level=hr, score=None)
        else:
            if need_dispatch and ready:
                chosen, reason, sc = choose_weighted()
                dequeue(chosen)
                chosen["state"] = "running"
                chosen["run_since"] = t
                if chosen["first_run"] is None:
                    chosen["first_run"] = t
                running = chosen
                emit("dispatch", chosen["pid"], reason=reason, level=None, score=sc)
                need_dispatch = False

        # 5) 运行一个 tick
        if running is not None:
            running["cpu_left"] -= 1
            running["cpu_done"] += 1
            if strategy == "mlfq":
                running["quota_used"] += 1
            lvl = running["level"]

            if running["cpu_left"] == 0:
                running["cpu_intervals"].append([running["run_since"], t + 1])
                running["run_since"] = None
                idx = running["seg_idx"]
                if idx + 1 < len(running["segs"]):
                    io_len = running["segs"][idx + 1]
                    running["state"] = "blocked"
                    running["wake"] = t + 1 + io_len
                    running["io_since"] = t + 1
                    running["seg_idx"] = idx + 2
                    if running["seg_idx"] < len(running["segs"]):
                        running["cpu_left"] = running["segs"][running["seg_idx"]]
                    if strategy == "mlfq":
                        running["quota_used"] = 0
                    emit("block", running["pid"], wake_at=t + 1 + io_len)
                else:
                    running["state"] = "done"
                    running["finish"] = t + 1
                    emit("finish", running["pid"])
                running = None
                need_dispatch = True
            elif strategy == "mlfq" and running["quota_used"] >= slices[lvl]:
                running["cpu_intervals"].append([running["run_since"], t + 1])
                running["run_since"] = None
                running["quota_used"] = 0
                new_lvl = lvl + 1 if lvl < 2 else 2
                running["level"] = new_lvl
                queues[new_lvl].append(running)
                running["state"] = "ready"
                running["ready_since"] = t + 1
                running["last_t"] = t + 1
                running["cw"] = 0
                emit("slice_full", running["pid"], level=new_lvl)
                running = None
                need_dispatch = True
            elif strategy == "weighted" and running["cpu_done"] % quantum == 0:
                running["cpu_intervals"].append([running["run_since"], t + 1])
                running["run_since"] = None
                enqueue(running, 0, at=t + 1)
                emit("slice_full", running["pid"], level=None)
                running = None
                need_dispatch = True

        if all(p["state"] == "done" for p in procs):
            break
        t += 1

    plist = []
    for p in procs:
        plist.append(OrderedDict([
            ("pid", p["pid"]), ("arrival", p["arrival"]), ("urgency", p["urgency"]),
            ("segments", p["segs"]),
            ("cpu_intervals", p["cpu_intervals"]),
            ("io_intervals", p["io_intervals"]),
            ("ready_intervals", p["ready_intervals"]),
        ]))

    params = {"w": w, "protect": protect, "quantum": quantum, "ref_wait": ref,
              "protect_threshold": thresh}
    if strategy == "mlfq":
        params = {"boost": boost, "boost_period": boost_period, "slices": list(slices)}

    return OrderedDict([
        ("meta", OrderedDict([
            ("run_id", "%s_%s_%s" % (case["id"], strategy, "w" + str(w).replace(".", "") if strategy == "weighted" else "mlfq")),
            ("case", case["id"]), ("title", case["title"]),
            ("strategy", strategy), ("params", params),
            ("seed", case.get("seed", 0)), ("unit", UNIT),
            ("code_version", CODE_VERSION),
            ("x_axis", "tick（整数时刻）"), ("sample_count", len(procs)),
            ("end_tick", max(p["finish"] for p in procs)),
        ])),
        ("processes", plist),
        ("events", events),
    ])


# ---------------------------------------------------------------------------
# 从事件日志计算指标（核心：不读生成器内部状态）
# ---------------------------------------------------------------------------

def compute_metrics(log):
    per_proc = OrderedDict()
    for p in log["processes"]:
        cpu = sum(b - a for a, b in p["cpu_intervals"])
        io = sum(b - a for a, b in p["io_intervals"])
        ready = sum(b - a for a, b in p["ready_intervals"])
        max_cw = max((b - a for a, b in p["ready_intervals"]), default=0)
        first = min((a for a, b in p["cpu_intervals"]), default=None)
        finish = max((b for a, b in p["cpu_intervals"]), default=None)
        if first is None or finish is None:
            continue
        resp = first - p["arrival"]
        turn = finish - p["arrival"]
        identity_ok = (turn == cpu + io + ready)
        per_proc[p["pid"]] = OrderedDict([
            ("arrival", p["arrival"]), ("urgency", p["urgency"]),
            ("first_run", first), ("resp", resp), ("finish", finish), ("turn", turn),
            ("cpu", cpu), ("io", io), ("ready_wait", ready), ("max_cw", max_cw),
            ("identity_ok", identity_ok),
        ])

    urgent = [v for v in per_proc.values() if v["urgency"] == 1]
    normal = [v for v in per_proc.values() if v["urgency"] == 0]
    urg_resp = sum(v["resp"] for v in urgent) / len(urgent) if urgent else 0.0
    all_turn = sum(v["turn"] for v in per_proc.values()) / len(per_proc)
    norm_maxcw = max((v["max_cw"] for v in normal), default=0)
    J = 0.5 * urg_resp + 0.3 * all_turn + 0.2 * norm_maxcw

    return OrderedDict([
        ("run_id", log["meta"]["run_id"]),
        ("case", log["meta"]["case"]),
        ("strategy", log["meta"]["strategy"]),
        ("params", log["meta"]["params"]),
        ("unit", UNIT),
        ("sample_count", len(per_proc)),
        ("urgent_count", len(urgent)),
        ("normal_count", len(normal)),
        ("urgent_avg_resp", round(urg_resp, 4)),
        ("all_avg_turn", round(all_turn, 4)),
        ("normal_max_cw", norm_maxcw),
        ("J", round(J, 4)),
        ("all_identity_ok", all(v["identity_ok"] for v in per_proc.values())),
        ("per_proc", per_proc),
    ])


# ---------------------------------------------------------------------------
# 导出
# ---------------------------------------------------------------------------

def export_csv(rows, out_dir):
    import csv
    path = os.path.join(out_dir, "metrics.csv")
    fields = ["run_id", "case", "strategy", "unit", "sample_count", "urgent_count",
              "normal_count", "urgent_avg_resp", "all_avg_turn", "normal_max_cw",
              "J", "all_identity_ok"]
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k) for k in fields})
    path2 = os.path.join(out_dir, "per_process.csv")
    fields2 = ["run_id", "pid", "arrival", "urgency", "first_run", "resp", "finish",
               "turn", "cpu", "io", "ready_wait", "max_cw", "identity_ok"]
    with open(path2, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=fields2)
        w.writeheader()
        for r in rows:
            for pid, v in r["per_proc"].items():
                w.writerow(dict(run_id=r["run_id"], pid=pid, **v))
    return [path, path2]


def main():
    setup_font()
    with open(os.path.join(HERE, "c3_cases.json"), "r", encoding="utf-8") as f:
        bundle = json.load(f)

    out_dir = os.path.join(HERE, "exports")
    os.makedirs(out_dir, exist_ok=True)
    logs = []
    rows = []

    for item in bundle["runs"]:
        case = {"id": item["case"], "title": item["title"],
                "processes": item["processes"], "seed": item.get("seed", 0)}
        log = generate_log(case, strategy=item["strategy"], w=item.get("w", 0.6),
                           protect=item.get("protect", True),
                           boost=item.get("boost", True))
        logs.append(log)
        rows.append(compute_metrics(log))

    with open(os.path.join(out_dir, "event_logs.json"), "w", encoding="utf-8") as f:
        json.dump(logs, f, ensure_ascii=False, indent=2)
    with open(os.path.join(out_dir, "metrics.json"), "w", encoding="utf-8") as f:
        json.dump(rows, f, ensure_ascii=False, indent=2)

    csv_files = export_csv(rows, out_dir)

    # 甘特图：课堂样例两组权重对照
    gantt_runs = [r for r in logs if r["meta"]["case"] == "C_AB"]
    gantt_path = os.path.join(out_dir, "gantt_CAB.png")
    draw_gantt(gantt_runs, gantt_path)

    # 柱状图：三策略三指标
    bar_path = os.path.join(out_dir, "bars_metrics.png")
    draw_bars(rows, bar_path)

    # 折线：紧急比例扫描（同输入只改 U）
    trend_rows = [r for r in rows if r["case"].startswith("S_r")]
    trend_path = os.path.join(out_dir, "trend_urgent_ratio.png")
    if trend_rows:
        draw_trend(trend_rows, trend_path)

    # 与手算值核对
    checks = []
    expected = bundle["handcheck_expected"]
    for r in rows:
        key = r["run_id"]
        if key in expected:
            exp = expected[key]
            got = {k: r[k] for k in ("urgent_avg_resp", "all_avg_turn", "normal_max_cw", "J")}
            checks.append({"run_id": key, "expected": exp, "actual": got,
                           "ok": all(abs(got[k] - exp[k]) < 1e-6 for k in exp)})

    report = OrderedDict([
        ("code_version", CODE_VERSION),
        ("unit", UNIT),
        ("runs", len(rows)),
        ("handcheck_passed", all(c["ok"] for c in checks)),
        ("checks", checks),
        ("all_identity_ok", all(r["all_identity_ok"] for r in rows)),
        ("outputs", ["event_logs.json", "metrics.json", "metrics.csv",
                     "per_process.csv", "gantt_CAB.png", "bars_metrics.png",
                     "trend_urgent_ratio.png"]),
    ])
    with open(os.path.join(out_dir, "verification.json"), "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)

    print(json.dumps(report, ensure_ascii=False, indent=2))
    print("CSV:", csv_files)


if __name__ == "__main__":
    main()
