#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
C2 经典 MLFQ 独立验算器（何欣忆 / C 组）

用途：独立实现三级 MLFQ，产出可复核的派发轨迹、队列快照与规则验算，
      交给韩云倩联调、交给李欣洋核对数字。不调用 A 组引擎，不写平台代码。

规则（按工作台 C2 定案）：
  - 三级 Q0/Q1/Q2，层内配额 2/4/8 tick
  - 累计层内配额：进程在某层累计运行满该层配额才降级；被抢占时保留剩余配额
  - 高层就绪可抢占：就绪队列最高层严格高于运行进程层级时抢占，被抢占者回本层队首
  - 周期提升：默认每 20 tick 将全部进程提到 Q0 并清零配额；课堂样例关闭
  - I/O 唤醒：保留层级与剩余配额，连续就绪等待归零
  - 同层 FIFO，按本次入队先后（seq）排序
  - 事件顺序：先结算完成/阻塞/片满，再接纳同刻到达与唤醒，最后派发

派发原因（供界面显示）：
  空闲派发 / 高层抢占 / 片满重选 / 执行完毕 / 阻塞让出
"""

import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
SLICES = (2, 4, 8)


def simulate(case, boost=True, boost_period=20, slices=SLICES):
    procs = []
    for spec in case["processes"]:
        segs = list(spec["burst"])
        procs.append({
            "pid": spec["pid"],
            "arrival": spec["arrival"],
            "urgency": spec["urgency"],
            "segs": segs,
            "cpu_total_expected": sum(segs[0::2]),
            "io_total_expected": sum(segs[1::2]),
            "state": "new",
            "seg_idx": 0,
            "cpu_left": segs[0],
            "cpu_done": 0,
            "level": 0,
            "quota_used": 0,
            "w": 0,          # 累计就绪等待（含每次入队）
            "cw": 0,         # 本次连续就绪等待
            "max_cw": 0,
            "last_t": 0,
            "seq": None,
            "first_run": None,
            "finish": None,
            "wake": None,
        })

    queues = [[], [], []]
    by_pid = {p["pid"]: p for p in procs}
    running = None
    seq_counter = 0
    decisions = []
    t = 0
    need_dispatch = True
    pending_reason = "空闲派发"

    def enqueue(p, level, at):
        nonlocal seq_counter
        p["state"] = "ready"
        p["level"] = level
        p["cw"] = 0
        p["last_t"] = at
        p["seq"] = seq_counter
        seq_counter += 1
        queues[level].append(p)

    def highest_ready():
        for i, q in enumerate(queues):
            if q:
                return i
        return None

    def snap():
        return {
            "Q0": [p["pid"] for p in queues[0]],
            "Q1": [p["pid"] for p in queues[1]],
            "Q2": [p["pid"] for p in queues[2]],
            "running": running["pid"] if running else None,
        }

    def log(t_at, pid, reason, level, extra=None):
        rec = {
            "t": t_at,
            "pid": pid,
            "reason": reason,
            "level": level,
            "quota_used": by_pid[pid]["quota_used"],
            "queues": snap(),
        }
        if extra:
            rec.update(extra)
        decisions.append(rec)

    guard = 0
    while True:
        guard += 1
        if guard > 200000:
            raise RuntimeError("not terminating: " + case["id"])

        # 1) 就绪等待累计（只针对队列内进程）
        for q in queues:
            for p in q:
                delta = t - p["last_t"]
                if delta > 0:
                    p["w"] += delta
                    p["cw"] += delta
                    p["last_t"] = t
                    p["max_cw"] = max(p["max_cw"], p["cw"])

        # 2) 接纳同刻到达与 I/O 唤醒
        for p in procs:
            if p["state"] == "new" and p["arrival"] == t:
                enqueue(p, 0, t)
            elif p["state"] == "blocked" and p["wake"] == t:
                lvl = p["level"]
                if p["quota_used"] >= slices[lvl] and lvl < 2:
                    lvl += 1
                    p["quota_used"] = 0
                enqueue(p, lvl, t)

        # 3) 周期提升
        if boost and t > 0 and t % boost_period == 0:
            for p in procs:
                if p["state"] in ("ready", "running", "blocked"):
                    p["level"] = 0
                    p["quota_used"] = 0
            moved = [p for q in queues for p in q]
            queues[0] = sorted(moved, key=lambda p: p["seq"])
            queues[1] = []
            queues[2] = []

        # 4) 派发（含高层抢占）
        hr = highest_ready()
        if need_dispatch and running is None and hr is not None:
            chosen = queues[hr].pop(0)
            chosen["state"] = "running"
            if chosen["first_run"] is None:
                chosen["first_run"] = t
            running = chosen
            log(t, chosen["pid"], pending_reason, chosen["level"])
            need_dispatch = False
            pending_reason = "空闲派发"
        elif running is not None and hr is not None and hr < running["level"]:
            old = running
            old_left = slices[old["level"]] - old["quota_used"]
            old["state"] = "ready"
            old["cw"] = 0
            old["last_t"] = t
            queues[old["level"]].insert(0, old)
            chosen = queues[hr].pop(0)
            chosen["state"] = "running"
            if chosen["first_run"] is None:
                chosen["first_run"] = t
            running = chosen
            log(t, chosen["pid"], "高层抢占", chosen["level"],
                {"preempted": old["pid"],
                 "preempted_level": old["level"],
                 "preempted_quota_left": old_left,
                 "preempted_cpu_done": old["cpu_done"]})

        # 5) 运行 [t, t+1)
        if running is not None:
            running["cpu_left"] -= 1
            running["cpu_done"] += 1
            running["quota_used"] += 1
            lvl = running["level"]

            if running["cpu_left"] == 0:
                idx = running["seg_idx"]
                if idx + 1 < len(running["segs"]):
                    io_len = running["segs"][idx + 1]
                    running["state"] = "blocked"
                    running["wake"] = t + 1 + io_len
                    running["seg_idx"] = idx + 2
                    if running["seg_idx"] < len(running["segs"]):
                        running["cpu_left"] = running["segs"][running["seg_idx"]]
                    pending_reason = "阻塞让出"
                else:
                    running["state"] = "done"
                    running["finish"] = t + 1
                    pending_reason = "执行完毕"
                running = None
                need_dispatch = True
            elif running["quota_used"] >= slices[lvl]:
                if lvl < 2:
                    running["level"] = lvl + 1
                    running["quota_used"] = 0
                    enqueue(running, lvl + 1, t + 1)
                else:
                    running["quota_used"] = 0
                    enqueue(running, 2, t + 1)
                pending_reason = "片满重选"
                running = None
                need_dispatch = True

        if all(p["state"] == "done" for p in procs):
            break
        t += 1

    # 结果 + 逐进程恒等式验算：周转 = CPU + I/O + 就绪等待
    per_proc = {}
    checks = []
    for p in procs:
        wait = p["w"]
        cpu = p["cpu_total_expected"]
        io = p["io_total_expected"]
        turn = p["finish"] - p["arrival"]
        ok = (turn == cpu + io + wait)
        per_proc[p["pid"]] = {
            "arrival": p["arrival"],
            "urgency": p["urgency"],
            "segs": p["segs"],
            "level_final": p["level"],
            "first_run": p["first_run"],
            "resp": p["first_run"] - p["arrival"],
            "finish": p["finish"],
            "turn": turn,
            "cpu": cpu,
            "io": io,
            "wait": wait,
            "max_cw": p["max_cw"],
            "identity_ok": ok,
        }
        checks.append({"pid": p["pid"], "turn": turn, "cpu+io+wait": cpu + io + wait, "ok": ok})

    return {
        "case": case["id"],
        "boost": boost,
        "boost_period": boost_period if boost else None,
        "finish_t": max(p["finish"] for p in procs),
        "all_identity_ok": all(c["ok"] for c in checks),
        "checks": checks,
        "per_proc": per_proc,
        "decisions": decisions,
    }


def main():
    with open(os.path.join(HERE, "mlfq_cases.json"), "r", encoding="utf-8") as f:
        bundle = json.load(f)

    out = []
    for case in bundle["cases"]:
        runs = []
        for cfg in case["configs"]:
            runs.append(simulate(case, boost=cfg["boost"],
                                 boost_period=cfg.get("boost_period", 20)))
            runs[-1]["label"] = cfg["label"]
        out.append({"id": case["id"], "title": case["title"], "runs": runs})

    print(json.dumps(out, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
