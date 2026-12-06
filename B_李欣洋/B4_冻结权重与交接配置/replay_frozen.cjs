"use strict";

const crypto = require("crypto");
const fs = require("fs");
const path = require("path");
const {execFileSync} = require("child_process");
const Scheduler = require(path.resolve(__dirname, "../../engine.js"));

const repoRoot = path.resolve(__dirname, "../..");
const taskDir = __dirname;
const configPath = path.join(taskDir, "frozen_config.json");
const inputPath = path.join(taskDir, "T_mixed_a5_input.json");
const trainPath = path.join(repoRoot, "B_李欣洋", "B3_粒子群与网格校核", "train_cases.json");
const referencePath = path.join(
  repoRoot,
  "B_李欣洋",
  "B3_粒子群与网格校核",
  "results",
  "20261205T094935890173Z_pso_seed_20261212.json",
);

function readJson(filePath) {
  return JSON.parse(fs.readFileSync(filePath, "utf8"));
}

function sha256(filePath) {
  return crypto.createHash("sha256").update(fs.readFileSync(filePath)).digest("hex");
}

const config = readJson(configPath);
if (!Number.isFinite(config.weight) || config.weight < 0 || config.weight > 1 ||
    typeof config.version !== "string" || !config.version.trim()) {
  throw new Error("冻结配置必须包含 [0,1] 内的数值 weight 和非空 version。");
}

const input = readJson(inputPath);
const train = readJson(trainPath);
if (input.case_id !== "T_mixed" || input.use !== "train" ||
    input.source_sha256 !== sha256(trainPath) ||
    train.cases.length !== 4 || train.cases.some(item => item.use !== "train" || !item.id.startsWith("T_"))) {
  throw new Error("回放输入不是与当前 B3 训练文件一致的 T_mixed 场景。");
}

const sourceCase = train.cases.find(item => item.id === input.case_id);
const expectedInput = sourceCase.processes.map(process => ({
  id: process.pid,
  arrival: process.arrival,
  urgent: process.urgency,
  bursts: process.burst,
}));
if (JSON.stringify(expectedInput) !== JSON.stringify(input.processes)) {
  throw new Error("A5 输入字段映射与 B3 的 T_mixed 训练实例不一致。");
}

const result = Scheduler.simulate(input.processes, {
  policy: "加权",
  quantum: 2,
  weight: config.weight,
  protection: true,
});
const reference = readJson(referencePath);
if (reference.best_on_training.weight !== config.weight) {
  throw new Error("冻结权重与种子 20261212 的 B3 搜索记录不一致。");
}
const expectedScene = reference.best_on_training.scenes.find(scene => scene.case_id === input.case_id);
const urgencyById = Object.fromEntries(input.processes.map(process => [process.id, process.urgent]));
const observedMetrics = result.metrics.map(metric => ({
  pid: metric.id,
  urgency: urgencyById[metric.id],
  response: metric.response,
  turnaround: metric.turnaround,
  max_ready_streak: metric.maxReadyStreak,
}));
const matchesB3 = Boolean(expectedScene) && result.end === expectedScene.end &&
  JSON.stringify(observedMetrics) === JSON.stringify(expectedScene.per_process);

const stamp = new Date().toISOString().replace(/[-:.]/g, "");
const runId = `${stamp}_T_mixed_local_replay`;
const resultsDir = path.join(taskDir, "results");
const logsDir = path.join(taskDir, "logs");
fs.mkdirSync(resultsDir, {recursive: true});
fs.mkdirSync(logsDir, {recursive: true});

const output = {
  schema_version: 1,
  experiment: "B4_frozen_config_replay",
  run_id: runId,
  timestamp_utc: new Date().toISOString(),
  executor: "李欣洋（B组本地回放）",
  case_id: input.case_id,
  training_seed: input.training_seed,
  input: {
    file: path.relative(repoRoot, inputPath).replaceAll(path.sep, "/"),
    sha256: sha256(inputPath),
    source_file: input.source_file,
    source_sha256: input.source_sha256,
  },
  configuration: {
    file: path.relative(repoRoot, configPath).replaceAll(path.sep, "/"),
    sha256: sha256(configPath),
    weight: config.weight,
    version: config.version,
    policy: "加权",
    quantum_tick: 2,
    protection: true,
  },
  reference: {
    file: path.relative(repoRoot, referencePath).replaceAll(path.sep, "/"),
    sha256: sha256(referencePath),
  },
  checks: {
    a5_config_fields_valid: true,
    input_matches_b3_training_case: true,
    matches_b3_per_process_result: matchesB3,
  },
  a2_engine: {
    version: result.version,
    git_commit: execFileSync("git", ["rev-parse", "HEAD"], {
      cwd: repoRoot,
      encoding: "utf8",
    }).trim(),
  },
  output: result,
  compared_metrics: {
    expected_from_b3: expectedScene?.per_process ?? null,
    observed_from_a2: observedMetrics,
  },
};

const resultPath = path.join(resultsDir, `${runId}.json`);
const logPath = path.join(logsDir, `${runId}.log`);
fs.writeFileSync(resultPath, `${JSON.stringify(output, null, 2)}\n`, {encoding: "utf8", flag: "wx"});
fs.writeFileSync(logPath, [
  `run_id=${runId}`,
  `case_id=${input.case_id}`,
  `frozen_weight=${config.weight}`,
  `version=${config.version}`,
  `engine_version=${result.version}`,
  `matches_b3_per_process_result=${matchesB3}`,
  `result=${path.relative(repoRoot, resultPath).replaceAll(path.sep, "/")}`,
].join("\n") + "\n", {encoding: "utf8", flag: "wx"});

console.log(`run_id=${runId}`);
console.log(`case_id=${input.case_id}`);
console.log(`weight=${config.weight}`);
console.log(`version=${config.version}`);
console.log(`engine_version=${result.version}`);
console.log(`matches_b3_per_process_result=${matchesB3}`);
console.log(`result=${path.relative(repoRoot, resultPath).replaceAll(path.sep, "/")}`);
console.log(`log=${path.relative(repoRoot, logPath).replaceAll(path.sep, "/")}`);
if (!matchesB3) process.exitCode = 2;
