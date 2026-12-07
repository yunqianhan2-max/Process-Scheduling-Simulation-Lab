"use strict";

const fs = require("fs");
const path = require("path");
const readline = require("readline");
const Scheduler = require(path.resolve(__dirname, "../../engine.js"));
const bundle = JSON.parse(fs.readFileSync(path.join(__dirname, "train_cases.json"), "utf8"));

if (!Array.isArray(bundle.cases) || bundle.cases.length !== 4 ||
    bundle.cases.some(item => item.use !== "train" || !item.id.startsWith("T_"))) {
  throw new Error("B3 evaluator accepts only the four C1 T_* training cases.");
}
if (bundle.model.quantum_tick !== 2 || bundle.model.ref_wait_tick !== 4 ||
    bundle.model.protect_cw_threshold_tick !== 8) {
  throw new Error("B3 input model does not match the frozen scheduling rules.");
}

function evaluateWeight(weight) {
  if (!Number.isFinite(weight) || weight < 0 || weight > 1) {
    throw new Error("weight must be a finite number in [0, 1]");
  }
  const scenes = bundle.cases.map(item => {
    const processes = item.processes.map(p => ({
      id: p.pid,
      arrival: p.arrival,
      urgent: p.urgency,
      bursts: p.burst,
    }));
    const output = Scheduler.simulate(processes, {
      policy: "加权",
      quantum: bundle.model.quantum_tick,
      weight,
      protection: true,
    });
    return {
      case_id: item.id,
      version: output.version,
      end: output.end,
      metrics: output.metrics,
    };
  });
  return {weight, scenes};
}

const input = readline.createInterface({input: process.stdin, crlfDelay: Infinity});
process.stdout.write(JSON.stringify({ready: true}) + "\n");
input.on("line", line => {
  try {
    const request = JSON.parse(line);
    if (request.close === true) {
      input.close();
      return;
    }
    if (!Array.isArray(request.weights)) throw new Error("weights must be an array");
    const evaluations = request.weights.map(evaluateWeight);
    const version = evaluations[0]?.scenes[0]?.version ?? null;
    process.stdout.write(JSON.stringify({ok: true, version, evaluations}) + "\n");
  } catch (error) {
    process.stdout.write(JSON.stringify({ok: false, error: String(error.message || error)}) + "\n");
  }
});
