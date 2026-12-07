"use strict";

function createWeightOptimization(engine, data) {
  const seeds = [20261211, 20261212, 20261213, 20261214, 20261215];
  const particles = 12;
  const rounds = 20;
  const manualWeight = 0.6;
  const common = {quantum: 2, boost: 20, protection: true};
  const metricKeys = ["urgentResponse", "turnaround", "normalWait"];
  const mean = values => values.reduce((total, value) => total + value, 0) / values.length;

  function evaluate(scene, options) {
    const {metrics} = engine.simulate(scene.processes, {...common, ...options});
    const urgent = metrics.filter((_, index) => scene.processes[index].urgent === 1);
    const normal = metrics.filter((_, index) => scene.processes[index].urgent === 0);
    const urgentResponse = mean(urgent.map(process => process.response));
    const turnaround = mean(metrics.map(process => process.turnaround));
    const normalWait = Math.max(...normal.map(process => process.maxReadyStreak));
    return {id: scene.id, urgentResponse, turnaround, normalWait,
      cost: (5 * urgentResponse + 3 * turnaround + 2 * normalWait) / 10};
  }

  function summarize(scenes) {
    return Object.fromEntries([...metricKeys, "cost"].map(key => [key, mean(scenes.map(scene => scene[key]))]));
  }

  function trainAt(weight) {
    const scenes = data.train.map(scene => evaluate(scene, {policy: "加权", weight}));
    return {weight, ...summarize(scenes), scenes};
  }

  function better(candidate, best) {
    if (!best) return true;
    // Mathematically equal costs can differ by a few floating-point ulps.
    const difference = candidate.cost - best.cost;
    return Math.abs(difference) <= 1e-12 ? candidate.weight < best.weight : difference < 0;
  }

  function seededRandom(seed) {
    // Park–Miller generator. Integer products stay within Number's exact range.
    let state = seed;
    return () => {
      state = (state * 48271) % 2147483647;
      return state / 2147483647;
    };
  }

  function searchSeed(seed) {
    if (!seeds.includes(seed)) throw Error("请选择实验提供的随机种子。");
    const random = seededRandom(seed);
    const swarm = Array.from({length: particles}, () => ({position: random(), velocity: 0.4 * random() - 0.2, best: null}));
    const history = [];
    let best = null;
    for (let round = 0; round <= rounds; round++) {
      const positions = [];
      for (const particle of swarm) {
        const candidate = trainAt(particle.position);
        if (better(candidate, particle.best)) particle.best = candidate;
        if (better(candidate, best)) best = {...candidate, round};
        positions.push({weight: candidate.weight, cost: candidate.cost, bestWeight: particle.best.weight});
      }
      const evaluations = particles * (round + 1);
      history.push({round, weight: best.weight, cost: best.cost, evaluations, simulations: evaluations * data.train.length,
        particles: positions});
      if (round === rounds) break;
      for (const particle of swarm) {
        // Inertia, pull toward the particle's own best, and pull toward the swarm's best.
        const velocity = 0.7 * particle.velocity
          + 1.5 * random() * (particle.best.weight - particle.position)
          + 1.5 * random() * (best.weight - particle.position);
        const position = particle.position + velocity;
        particle.position = Math.max(0, Math.min(1, position));
        particle.velocity = position === particle.position ? velocity : 0;
      }
    }
    return {seed, best, history};
  }

  function gridSearch() {
    const evaluations = Array.from({length: 21}, (_, index) => trainAt(index / 20));
    return {evaluations, best: evaluations.reduce((best, item) => better(item, best) ? item : best),
      simulations: evaluations.length * data.train.length};
  }

  function finishSearch(runs) {
    const winner = runs.reduce((best, run) => better(run.best, best.best) ? run : best);
    return {
      config: {weight: winner.best.weight, version: "WEB-PSO-v1-" + winner.seed},
      winner, runs,
      evaluations: runs.reduce((total, run) => total + run.history.at(-1).evaluations, 0),
      simulations: runs.reduce((total, run) => total + run.history.at(-1).simulations, 0)
    };
  }

  function holdout(config) {
    const variants = [
      {label: "RR", policy: "RR"},
      {label: "MLFQ", policy: "MLFQ"},
      {label: "云仓 · 经验权重", policy: "加权", weight: manualWeight},
      {label: "云仓 · PSO 权重", policy: "加权", weight: config.weight}
    ];
    return variants.map(({label, ...options}) => {
      const scenes = data.holdout.map(scene => evaluate(scene, options));
      return {label, ...options, ...summarize(scenes), scenes};
    });
  }

  return {seeds, particles, rounds, manualWeight, trainAt, searchSeed, finishSearch, gridSearch, holdout};
}

if (typeof module !== "undefined") module.exports = {createWeightOptimization};
