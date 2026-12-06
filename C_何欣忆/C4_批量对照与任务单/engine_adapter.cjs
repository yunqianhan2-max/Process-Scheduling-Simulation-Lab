"use strict";
// C4 Node 适配器：调用 A 组主引擎 engine.js，批量运行并返回真实日志。
// 用法：node engine_adapter.cjs <job.json> <out.json>
// 工作目录须为仓库根目录（c4_batch.py 已设置）。

const fs = require("fs");
const path = require("path");
const { simulate, version } = require(path.join(process.cwd(), "engine.js"));

const jobPath = process.argv[2];
const outPath = process.argv[3];
if (!jobPath || !outPath) {
  console.error("usage: node engine_adapter.cjs <job.json> <out.json>");
  process.exit(2);
}

const jobs = JSON.parse(fs.readFileSync(jobPath, "utf8"));
const out = [];

for (const job of jobs) {
  const cfg = job.config || {};
  // C4 清单用 protect；引擎 config 用 protection。
  const options = {
    policy: cfg.policy,
    quantum: cfg.quantum,
    weight: cfg.weight === undefined || cfg.weight === null ? 0.6 : cfg.weight,
    protection: cfg.protect === undefined ? true : cfg.protect,
  };
  if (cfg.boost !== undefined) options.boost = cfg.boost;
  // 引擎输入字段：id/arrival/urgent/bursts
  const rows = job.processes.map(p => ({
    id: p.pid,
    arrival: p.arrival,
    urgent: p.urgency,
    bursts: p.burst,
  }));
  const result = simulate(rows, options);
  out.push({
    run_id: job.run_id,
    case: job.case,
    phase: job.phase,
    engine_version: version,
    config_used: options,
    timeline: result.timeline,
    events: result.events,
    frames: result.frames,
    metrics: result.metrics,
    end: result.end,
  });
}

fs.writeFileSync(outPath, JSON.stringify(out, null, 2));
console.error("engine runs:", out.length);
