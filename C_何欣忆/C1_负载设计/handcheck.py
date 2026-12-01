#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
C1 手算校验工具（何欣忆 / C 组）

用途：独立推演 C1 场景，核对课堂手算答案与指标，不替代 A 组引擎。
模型严格按工作台定案：
  - 单核、整数 tick、零切换开销
  - S = w*U + (1-w)*min(W/4, 1)，W 为累计就绪等待（不重置）
  - 时间片 2 tick；片内到达先入队；先结算完成/阻塞/片满，再接纳同刻到达与唤醒，最后派发
  - 久候保护：本次连续就绪等待 CW >= 8 优先，取 CW 最大者；CW 在派发时与重新入队时归零
  - 同分：按本次入队先后（seq），再按进程编号升序
  - J = 0.5*紧急平均响应 + 0.3*全体平均周转 + 0.2*普通任务最大连续就绪等待
"""

import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))


def simulate(case, w=0.6, protect=True, ref=4, thresh=8, quantum=2):
    procs = []
    for spec in case["processes"]:
        procs.append({
            "pid": spec["pid"],
            "arrival": spec["arrival"],
            "segs": list(spec["burst"]),   # [cpu, io, cpu, io, ..., cpu]
            "urgency": spec["urgency"],
            "state": "new",                # new / ready / running / blocked / done
            "seg_idx": 0,
            "cpu_left": spec["burst"][0],
            "w": 0,                        # 累计就绪等待（不重置）
            "cw": 0,                       # 本次连续就绪等待
            "max_cw": 0,
            "last_t": 0,
            "seq": None,
            "first_run": None,
            "finish": None,
            "wake": None,
            "slice": 0,
        })

    ready = []
    running = None
    seq_counter = 0
    decisions = []
    t = 0
    need_dispatch = True

    def enqueue(p, at):
        nonlocal seq_counter
        p["state"] = "ready"
        p["cw"] = 0
        p["last_t"] = at
        p["seq"] = seq_counter
        seq_counter += 1
        ready.append(p)

    def score(p):
        return w * p["urgency"] + (1 - w) * min(p["w"] / ref, 1.0)

    def select():
        if protect:
            protected = [p for p in ready if p["cw"] >= thresh]
            if protected:
                protected.sort(key=lambda p: (-p["cw"], p["seq"], p["pid"]))
                return protected[0], "protect"
        ordered = sorted(ready, key=lambda p: (-round(score(p), 10), p["seq"], str(p["pid"])))
        chosen = ordered[0]
        return chosen, "score"

    guard = 0
    while True:
        guard += 1
        if guard > 200000:
            raise RuntimeError("simulation did not terminate: " + case["id"])

        # 1) 结算 ready 等待（从上个事件时刻到当前 t）
        for p in ready:
            delta = t - p["last_t"]
            if delta > 0:
                p["w"] += delta
                p["cw"] += delta
                p["last_t"] = t
                p["max_cw"] = max(p["max_cw"], p["cw"])

        # 2) 接纳同刻到达与 I/O 唤醒
        for p in procs:
            if p["state"] == "new" and p["arrival"] == t:
                enqueue(p, t)
            elif p["state"] == "blocked" and p["wake"] == t:
                enqueue(p, t)

        # 3) 派发
        if need_dispatch and ready:
            chosen, reason = select()
            ready.remove(chosen)
            chosen["state"] = "running"
            chosen["cw"] = 0
            chosen["slice"] = 0
            if chosen["first_run"] is None:
                chosen["first_run"] = t
            running = chosen
            decisions.append({
                "t": t,
                "pid": chosen["pid"],
                "reason": reason,
                "S": round(score(chosen), 4),
                "W": chosen["w"],
                "CW": chosen["cw"],
            })
            need_dispatch = False

        # 4) 运行 [t, t+1)
        if running is not None:
            running["cpu_left"] -= 1
            running["slice"] += 1
            if running["cpu_left"] == 0:
                idx = running["seg_idx"]
                if idx + 1 < len(running["segs"]):
                    io_len = running["segs"][idx + 1]
                    running["state"] = "blocked"
                    running["wake"] = t + 1 + io_len
                    running["seg_idx"] = idx + 2
                    if running["seg_idx"] < len(running["segs"]):
                        running["cpu_left"] = running["segs"][running["seg_idx"]]
                    running["slice"] = 0
                else:
                    running["state"] = "done"
                    running["finish"] = t + 1
                running = None
                need_dispatch = True
            elif running["slice"] >= quantum:
                enqueue(running, t + 1)
                running = None
                need_dispatch = True
        else:
            if ready:
                need_dispatch = True

        if all(p["state"] == "done" for p in procs):
            break
        t += 1

    urgent = [p for p in procs if p["urgency"] == 1]
    normal = [p for p in procs if p["urgency"] == 0]
    urg_resp = sum(p["first_run"] - p["arrival"] for p in urgent) / len(urgent) if urgent else 0.0
    all_turn = sum(p["finish"] - p["arrival"] for p in procs) / len(procs)
    norm_maxcw = max((p["max_cw"] for p in normal), default=0)
    J = 0.5 * urg_resp + 0.3 * all_turn + 0.2 * norm_maxcw

    return {
        "case": case["id"],
        "w": w,
        "protect": protect,
        "J": round(J, 4),
        "urgent_avg_resp": round(urg_resp, 4),
        "all_avg_turn": round(all_turn, 4),
        "normal_max_cw": norm_maxcw,
        "finish_t": max(p["finish"] for p in procs),
        "per_proc": {
            p["pid"]: {
                "arrival": p["arrival"],
                "urgency": p["urgency"],
                "first_run": p["first_run"],
                "resp": p["first_run"] - p["arrival"],
                "finish": p["finish"],
                "turn": p["finish"] - p["arrival"],
                "max_cw": p["max_cw"],
            }
            for p in procs
        },
        "decisions": decisions,
    }


def main():
    with open(os.path.join(HERE, "cases.json"), "r", encoding="utf-8") as f:
        bundle = json.load(f)

    out = []
    for case in bundle["cases"]:
        runs = []
        for w in (0.6, 0.1):
            runs.append(simulate(case, w=w, protect=True))
        out.append({"id": case["id"], "use": case["use"], "runs": runs})

    # 机制对照：课堂样例在 w=0 / w=1 / 关保护下的表现
    classroom = next(c for c in bundle["cases"] if c["id"] == "C_AB")
    modes = []
    for w, protect, label in [(0.0, True, "w=0 开保护"), (1.0, True, "w=1 开保护"),
                              (0.6, False, "w=0.6 关保护"), (0.1, False, "w=0.1 关保护")]:
        r = simulate(classroom, w=w, protect=protect)
        r["label"] = label
        modes.append(r)
    out.append({"id": "C_AB_mech", "use": "mechanism", "runs": modes})

    # 高压样本才能真正看出久候保护的作用
    pressure = next(c for c in bundle["cases"] if c["id"] == "H_pressure")
    pm = []
    for w, protect, label in [(0.6, True, "w=0.6 开保护"), (0.6, False, "w=0.6 关保护"),
                              (0.1, True, "w=0.1 开保护"), (0.1, False, "w=0.1 关保护")]:
        r = simulate(pressure, w=w, protect=protect)
        r["label"] = label
        pm.append(r)
    out.append({"id": "H_pressure_mech", "use": "mechanism", "runs": pm})

    print(json.dumps(out, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
