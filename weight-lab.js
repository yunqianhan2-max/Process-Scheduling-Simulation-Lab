"use strict";

{
  const data = WeightExperimentCases;
  const study = createWeightOptimization(Scheduler, data);
  const source = el("pso-config");
  const caseSelect = el("pso-case");
  const seedSelect = el("pso-seed");
  const traceSelect = el("pso-trace");
  const roundInput = el("pso-round");
  const demoWeight = el("pso-demo-weight");
  const replayBaseline = el("pso-replay-baseline");
  const runButton = el("pso-run");
  const exportButton = el("pso-export");
  let search = null;
  let grid = null;
  let holdout = null;
  const weightText = value => Number(value.toFixed(8)).toString();
  const costText = value => value.toFixed(4);
  const countText = value => value.toLocaleString("zh-CN");
  const configForSelection = () => source.value === "browser" ? search.config : data.official;
  const metricLabels = [["urgentResponse", "加急平均响应"], ["turnaround", "全体平均周转"],
    ["normalWait", "普通最长连续等待"], ["cost", "代价 J"]];
  const tied = delta => Math.abs(delta) <= 1e-12;
  const deltaText = delta => tied(delta) ? "持平" : (delta > 0 ? "+" : "−") + costText(Math.abs(delta));

  el("pso-budget").textContent = study.particles + " 个粒子 · " + study.rounds
    + " 轮更新 · " + study.seeds.length + " 个固定种子。训练场景等权，J 越小越好，同代价取实际评估过的较小权重。";
  for (const scene of data.holdout) caseSelect.add(new Option(scene.title, scene.id));
  el("pso-train-cases").replaceChildren(...data.train.map(scene => {
    const urgent = scene.processes.filter(job => job.urgent).length;
    return node("li", scene.title + " · " + urgent + " 个加急，" + (scene.processes.length - urgent) + " 个普通");
  }));
  for (const seed of study.seeds) seedSelect.add(new Option(String(seed), String(seed)));
  roundInput.max = study.rounds;
  roundInput.value = study.rounds;

  function renderDemo() {
    const weight = demoWeight.valueAsNumber;
    const run = Scheduler.simulate(classroom, {policy: "加权", quantum: 2, weight});
    const dispatch = run.events.find(event => event.type === "dispatch" && event.tick === 2);
    el("pso-demo-value").textContent = weight.toFixed(2);
    el("pso-demo-choice").textContent = "本拍选择 " + dispatch.selected;
    const score = value => Number(value.toFixed(4));
    for (const id of ["A", "B"]) {
      const {urgent, wait} = dispatch.parts[id];
      el("pso-demo-" + id.toLowerCase()).textContent = score(urgent) + " + " + score(wait) + " = " + score(dispatch.scores[id]);
    }
    const b = run.metrics.find(job => job.id === "B");
    el("pso-demo-response").textContent = "B 在时刻 " + b.firstRun + " 首次运行，响应 " + b.response + " tick。"
      + (tied(dispatch.scores.A - dispatch.scores.B) ? " 两者同分，B 先入队。" : "");
  }

  function metricRow(label, values) {
    const tr = node("tr", "");
    const heading = node("th", label);
    heading.scope = "row";
    tr.append(heading, ...values.map(value => node("td", value)));
    return tr;
  }

  function renderHoldout() {
    const config = configForSelection();
    const index = data.holdout.findIndex(scene => scene.id === caseSelect.value);
    if (holdout?.version !== config.version) holdout = {version: config.version, results: study.holdout(config)};
    const values = holdout.results.map(strategy => index < 0 ? strategy : strategy.scenes[index]);
    const sourceLabel = source.value === "browser" ? "本页搜索权重" : "团队 B4 冻结权重";
    el("pso-active-config").textContent = sourceLabel + " = " + config.weight + " · " + config.version;
    el("pso-holdout-metrics").replaceChildren(...holdout.results.map((strategy, i) => {
      const metric = values[i];
      return metricRow(strategy.label, [strategy.weight === undefined ? "—" : weightText(strategy.weight),
        ...[metric.urgentResponse, metric.turnaround, metric.normalWait, metric.cost].map(costText)]);
    }));
    const paired = holdout.results[3].scenes.map((scene, i) => scene.cost - holdout.results[2].scenes[i].cost);
    const improved = paired.filter(delta => !tied(delta) && delta < 0).length;
    const same = paired.filter(tied).length;
    el("pso-holdout-note").textContent = "四个独立场景中，PSO 的 J 相对经验权重有 " + improved + " 个改善，" + same
      + " 个持平，" + (paired.length - improved - same) + " 个升高。耗时单位为 tick。";
    el("pso-deltas").replaceChildren(...metricLabels.map(([key, label]) => {
      const card = node("div", "");
      const delta = values[3][key] - values[2][key];
      card.append(node("dt", label), node("dd", deltaText(delta)));
      return card;
    }));
    el("pso-replay").disabled = index < 0;
    el("pso-replay-note").textContent = index < 0 ? "请选择一个具体留出场景，再进入逐拍回放。"
      : "回放会加载该场景，并排展示所选对照策略与云仓 PSO 权重。";
  }

  function selectedRound() {
    return search.runs.find(run => run.seed === Number(seedSelect.value)).history[roundInput.valueAsNumber];
  }

  function renderParticleRows() {
    if (!search || !el("pso-particle-details").open) return;
    el("pso-particle-rows").replaceChildren(...selectedRound().particles.map((particle, i) =>
      metricRow(String(i + 1), [weightText(particle.weight), costText(particle.cost), weightText(particle.bestWeight)])));
  }

  function renderTrace() {
    if (!search) return;
    const {history} = search.runs.find(run => run.seed === Number(seedSelect.value));
    const selected = selectedRound();
    el("pso-round-detail").textContent = (selected.round === 0 ? "初始群体" : "第 " + selected.round + " 轮")
      + " · J = " + costText(selected.cost) + " · w = " + weightText(selected.weight)
      + " · 累计 " + countText(selected.simulations) + " 次仿真";
    renderParticleRows();
    const field = traceSelect.value;
    const swarm = field === "swarm";
    el("pso-chart-key").textContent = swarm ? "灰点是网格试过的权重，蓝点是本轮粒子，橙色标记是截至本轮的最佳试验。"
      : "曲线记录这个随机种子截至每一轮找到的最佳值。同代价时，记录实际试过的较小权重。";
    const canvas = el("pso-chart");
    const width = canvas.clientWidth;
    const height = canvas.clientHeight;
    if (!width || !height) return;
    const pixelRatio = window.devicePixelRatio || 1;
    canvas.width = Math.round(width * pixelRatio);
    canvas.height = Math.round(height * pixelRatio);
    const ctx = canvas.getContext("2d");
    ctx.scale(pixelRatio, pixelRatio);
    const left = 62, right = width - 16, top = 20, bottom = height - 34;
    const values = swarm ? [...grid.evaluations, ...selected.particles, selected].map(item => item.cost)
      : history.map(item => item[field]);
    const min = Math.min(...values), max = Math.max(...values);
    const padding = Math.max(0.0001, (max - min) * 0.16);
    const x = value => left + (right - left) * value / (swarm ? 1 : study.rounds);
    const y = value => bottom - (bottom - top) * (value - min + padding) / (max - min + 2 * padding);
    const numericFont = "12px " + getComputedStyle(canvas).fontFamily;
    const caption = getComputedStyle(el("pso-chart-key"));
    const captionFont = caption.fontWeight + " " + caption.fontSize + " " + caption.fontFamily;
    ctx.font = captionFont;
    ctx.textBaseline = "middle";
    ctx.fillStyle = "#465568";
    ctx.fillText(field === "weight" ? "权重 w" : "代价 J", 4, 7);
    ctx.font = numericFont;
    for (const value of max === min ? [min] : [min, (min + max) / 2, max]) {
      ctx.fillText(value.toFixed(field === "weight" ? 5 : 4), 4, y(value));
      ctx.strokeStyle = "#d8dfe9";
      ctx.beginPath(); ctx.moveTo(left, y(value)); ctx.lineTo(right, y(value)); ctx.stroke();
    }
    ctx.textAlign = "center";
    const ticks = swarm ? [0, 0.25, 0.5, 0.75, 1] : [0, 5, 10, 15, 20];
    for (const value of ticks) ctx.fillText(String(value), x(value), height - 22);
    ctx.font = captionFont;
    ctx.fillText(swarm ? "候选权重 w" : "轮次", (left + right) / 2, height - 7);
    if (swarm) {
      const dot = (item, color, radius) => {
        ctx.fillStyle = color;
        ctx.beginPath(); ctx.arc(x(item.weight), y(item.cost), radius, 0, 2 * Math.PI); ctx.fill();
      };
      for (const item of grid.evaluations) dot(item, "#9aa8b9", 3);
      for (const item of selected.particles) dot(item, "#3458b0", 4);
      ctx.strokeStyle = "#a4511b";
      ctx.lineWidth = 2;
      ctx.beginPath(); ctx.arc(x(selected.weight), y(selected.cost), 7, 0, 2 * Math.PI); ctx.stroke();
      return;
    }
    ctx.strokeStyle = "#3458b0";
    ctx.lineWidth = 2;
    ctx.beginPath();
    ctx.moveTo(x(0), y(history[0][field]));
    for (const item of history.slice(1)) ctx.lineTo(x(item.round), y(item[field]));
    ctx.stroke();
    ctx.fillStyle = "#3458b0";
    ctx.beginPath(); ctx.arc(x(selected.round), y(selected[field]), 5, 0, 2 * Math.PI); ctx.fill();
  }

  function showTrainingResults() {
    const manual = grid.evaluations.find(item => item.weight === study.manualWeight);
    const browser = search.winner.best;
    el("pso-training-metrics").replaceChildren(
      metricRow("经验设置", [weightText(manual.weight), costText(manual.cost), "—"]),
      metricRow("网格搜索", [weightText(grid.best.weight), costText(grid.best.cost), countText(grid.simulations)]),
      metricRow("本页粒子群", [weightText(browser.weight), costText(browser.cost), countText(search.simulations)])
    );
    const delta = browser.cost - grid.best.cost;
    el("pso-training-summary").textContent = "本页 PSO 搜索权重 w = " + weightText(browser.weight) + " · " + search.config.version + " · 训练 J = " + costText(browser.cost)
      + "。与网格最低代价相比，" + (tied(delta) ? "两者持平。" : "粒子群的差值为 " + deltaText(delta) + "。");
    el("pso-grid-note").textContent = "网格按 0.05 步长评估 21 个权重，作为训练集基准。本页搜索使用固定种子，便于复跑。";
    seedSelect.value = search.winner.seed;
    roundInput.value = 0;
    el("pso-training-results").hidden = false;
    source.options[1].disabled = false;
    source.value = "browser";
    renderTrace();
    renderHoldout();
  }

  el("pso-mode").onclick = () => {
    showExperimentMode("pso");
    renderDemo();
    renderHoldout();
    renderTrace();
  };
  el("pso-jumps").onclick = event => {
    const button = event.target.closest("[data-title]");
    if (!button) return;
    document.dispatchEvent(new CustomEvent("pso-step", {detail: Number(button.dataset.step)}));
    const title = el(button.dataset.title);
    title.tabIndex = -1;
    title.focus({preventScroll: true});
    title.closest("section").scrollIntoView({block: "start"});
  };
  runButton.onclick = async () => {
    runButton.disabled = exportButton.disabled = true;
    const status = el("pso-status");
    const progress = el("pso-progress");
    status.className = "help";
    progress.max = study.seeds.length + 1;
    progress.value = 0;
    progress.hidden = false;
    const runs = [];
    try {
      for (const seed of study.seeds) {
        status.textContent = "正在运行粒子群 " + (runs.length + 1) + " / " + study.seeds.length + " · 种子 " + seed;
        await new Promise(resolve => setTimeout(resolve, 0));
        runs.push(study.searchSeed(seed));
        progress.value = runs.length;
      }
      status.textContent = "正在计算网格基准。";
      await new Promise(resolve => setTimeout(resolve, 0));
      grid = study.gridSearch();
      search = study.finishSearch(runs);
      showTrainingResults();
      progress.value = progress.max;
      status.textContent = "寻优完成。留出结果已切换为本页 PSO 搜索权重。";
    } catch (error) {
      status.className = "error";
      status.textContent = error.message;
    } finally {
      runButton.disabled = exportButton.disabled = false;
    }
  };
  demoWeight.oninput = renderDemo;
  source.onchange = caseSelect.onchange = renderHoldout;
  seedSelect.onchange = traceSelect.onchange = roundInput.oninput = renderTrace;
  el("pso-particle-details").ontoggle = renderParticleRows;
  new ResizeObserver(renderTrace).observe(el("pso-chart"));

  el("pso-replay").onclick = () => {
    const scene = data.holdout.find(item => item.id === caseSelect.value);
    const config = configForSelection();
    const baseline = replayBaseline.value;
    install({...presetConfig(warehouseLesson), processes: scene.processes, policies: [baseline, "加权"],
      ...(baseline === "加权" ? {comparisonWeight: study.manualWeight} : {}),
      source: "frozen", weight: config.weight, frozen: config}, 0, "custom");
    el("settings-panel").open = true;
    const configSource = source.value === "browser" ? "本页搜索权重" : "团队 B4 冻结权重";
    report("已载入 " + scene.id + " · " + scene.title + "，右侧固定使用" + configSource + " " + config.version + "。");
    el("warehouse-mode").focus();
  };
  exportButton.onclick = () => {
    const config = configForSelection();
    const report = {
      format: "weight-experiment-1", engine: Scheduler.version,
      datasets: {seeds: data.seeds, train: data.train, holdout: data.holdout},
      settings: {seeds: study.seeds, particles: study.particles, rounds: study.rounds,
        coefficients: {inertia: 0.7, personal: 1.5, swarm: 1.5},
        objective: {urgentResponse: 0.5, turnaround: 0.3, normalWait: 0.2},
        quantum: 2, protection: true, protectionThreshold: 8, mlfqBoost: 20},
      official: data.official, usedWeight: config, selectedHoldout: caseSelect.value, replayBaseline: replayBaseline.value,
      browserSearch: search, grid, holdout: holdout.results
    };
    download(new Blob([JSON.stringify(report, null, 2)], {type: "application/json"}), "json", config.version + "-experiment");
  };
}
