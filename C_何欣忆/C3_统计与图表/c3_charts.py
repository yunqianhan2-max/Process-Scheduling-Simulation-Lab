#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
C3 图表模块（何欣忆 / C 组）
甘特图、并列柱状图、负载折线。全部标注单位、样本数、参数与策略版本。
"""

import os

COLOR = {
    "urgent": "#c0392b",
    "normal": "#2471a3",
    "resp": "#c0392b",
    "turn": "#2471a3",
    "cw": "#d68910",
}


def setup_font():
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    for name in ("Microsoft YaHei", "SimHei", "SimSun", "DejaVu Sans"):
        try:
            plt.rcParams["font.sans-serif"] = [name]
            break
        except Exception:
            continue
    plt.rcParams["axes.unicode_minus"] = False


def _footer(fig, meta_text):
    fig.text(0.01, 0.005, meta_text, fontsize=7, color="#555555", va="bottom")


def draw_gantt(logs, out_path):
    """logs: 同一场景、不同配置的事件日志列表；横轴 tick，纵轴为配置。"""
    if not logs:
        return
    import matplotlib.pyplot as plt

    configs = []
    for log in logs:
        m = log["meta"]
        label = m["strategy"] + (" w=" + str(m["params"]["w"]) if "w" in m["params"] else "")
        configs.append((label, log))

    n = len(configs)
    fig, axes = plt.subplots(n, 1, figsize=(11, max(2.6, 1.9 * n)), squeeze=False)
    top = max(log["meta"]["end_tick"] for _, log in configs)

    for idx, (label, log) in enumerate(configs):
        ax = axes[idx][0]
        procs = log["processes"]
        for row, p in enumerate(procs):
            y = len(procs) - 1 - row
            color = COLOR["urgent"] if p["urgency"] == 1 else COLOR["normal"]
            for a, b in p["cpu_intervals"]:
                ax.barh(y, b - a, left=a, height=0.55, color=color, edgecolor="white")
            for a, b in p["io_intervals"]:
                ax.barh(y, b - a, left=a, height=0.22, color="#95a5a6", edgecolor="white")
            ax.text(-0.35, y, p["pid"], ha="right", va="center", fontsize=9)
        ax.set_yticks([])
        ax.set_xlim(-1.2, top + 0.5)
        ax.set_ylabel(label, fontsize=9)
        ax.grid(axis="x", linestyle=":", alpha=0.4)
        if idx == n - 1:
            ax.set_xlabel("tick（整数时刻，左闭右开）")

    from matplotlib.patches import Patch
    legend = [Patch(color=COLOR["urgent"], label="紧急 CPU"),
              Patch(color=COLOR["normal"], label="普通 CPU"),
              Patch(color="#95a5a6", label="I/O 阻塞")]
    fig.legend(handles=legend, loc="upper right", fontsize=8, ncol=3)
    meta = logs[0]["meta"]
    fig.suptitle("课堂样例甘特图 · %s · 单位=%s · 样本数=%d · 版本=%s" %
                 (meta["case"], meta["unit"], meta["sample_count"], meta["code_version"]),
                 fontsize=11)
    fig.subplots_adjust(top=0.88, bottom=0.14, left=0.16, right=0.97, hspace=0.5)
    _footer(fig, "参数: %s" % meta["params"])
    fig.savefig(out_path, dpi=150)
    plt.close(fig)


def draw_bars(rows, out_path):
    """rows: compute_metrics 结果列表；并列柱状图显示三指标。"""
    import matplotlib.pyplot as plt
    import numpy as np

    labels = []
    for r in rows:
        s = r["strategy"]
        if "w" in r["params"]:
            s += " w=" + str(r["params"]["w"])
        labels.append(s)
    x = np.arange(len(labels))
    width = 0.24

    fig, ax = plt.subplots(figsize=(max(8, 1.4 * len(labels) + 4), 5))
    series = [
        ("紧急平均响应", "urgent_avg_resp", COLOR["resp"]),
        ("全体平均周转", "all_avg_turn", COLOR["turn"]),
        ("普通最大连续等待", "normal_max_cw", COLOR["cw"]),
    ]
    for i, (name, key, color) in enumerate(series):
        vals = [r[key] for r in rows]
        bars = ax.bar(x + (i - 1) * width, vals, width, label=name, color=color)
        for b, v in zip(bars, vals):
            ax.text(b.get_x() + b.get_width() / 2, b.get_height() + 0.15,
                    "%.2f" % v, ha="center", va="bottom", fontsize=7)

    ax.set_xticks(x)
    ax.set_xticklabels(labels, rotation=20, ha="right", fontsize=9)
    ax.set_ylabel("tick")
    ax.set_title("三指标并列对照 · 单位=tick · 样本数=%d · 版本=%s" %
                 (len(rows), "C3-v1-2026-12-02"), fontsize=11)
    ax.legend(fontsize=8)
    ax.grid(axis="y", linestyle=":", alpha=0.4)
    fig.subplots_adjust(bottom=0.24, left=0.1, right=0.97)
    _footer(fig, "样本数: %s" % ", ".join("%s=%d" % (r["case"], r["sample_count"]) for r in rows))
    fig.savefig(out_path, dpi=150)
    plt.close(fig)


def draw_trend(rows, out_path):
    """rows: 同一负载族（仅紧急比例不同）的指标列表。"""
    import matplotlib.pyplot as plt

    def ratio_of(case):
        s = case.split("_r")[-1]
        return {"0": 0, "25": 25, "50": 50, "75": 75, "100": 100}.get(s, None)

    points = []
    for r in rows:
        v = ratio_of(r["case"])
        if v is not None:
            points.append((v, r))
    points.sort(key=lambda z: z[0])
    if not points:
        return

    xs = [v for v, _ in points]
    fig, ax = plt.subplots(figsize=(8, 5))
    series = [
        ("紧急平均响应", "urgent_avg_resp", COLOR["resp"]),
        ("全体平均周转", "all_avg_turn", COLOR["turn"]),
        ("普通最大连续等待", "normal_max_cw", COLOR["cw"]),
    ]
    for name, key, color in series:
        ax.plot(xs, [r[key] for _, r in points], marker="o", label=name, color=color)
    ax.set_xlabel("紧急任务比例 (%)")
    ax.set_ylabel("tick")
    ax.set_xticks(xs)
    ax.set_title("负载趋势 · 仅改变紧急比例 · 单位=tick · 样本数=%d · 版本=%s" %
                 (points[0][1]["sample_count"], "C3-v1"), fontsize=11)
    ax.legend(fontsize=8)
    ax.grid(linestyle=":", alpha=0.4)
    fig.subplots_adjust(left=0.1, right=0.97, bottom=0.16)
    _footer(fig, "固定参数: %s" % points[0][1]["params"])
    fig.savefig(out_path, dpi=150)
    plt.close(fig)
