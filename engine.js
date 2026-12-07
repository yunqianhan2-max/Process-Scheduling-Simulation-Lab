"use strict";
function createScheduler() {
  const version = "single-core-1.0";
  const quotas = [2, 4, 8];
  const shortest = (a, b) => a.left - b.left;
  const priority = (a, b) => (a.priority ?? 0) - (b.priority ?? 0);
  const rank = {
    SJF: {compare: shortest, reason: "shortestBurst"},
    SRTF: {compare: shortest, reason: "shortestRemaining", preempt: true},
    HRRN: {compare: (a, b, tick) => (tick - b.readySince) * a.left - (tick - a.readySince) * b.left,
      reason: "highestResponseRatio"},
    PRIO: {compare: priority, reason: "highestPriority"},
    PPRIO: {compare: priority, reason: "highestPriority", preempt: true},
    MLQ: {compare: (a, b) => a.level - b.level, reason: "fixedQueue", preempt: true, resumeAtFront: true},
    EDF: {compare: (a, b) => (a.deadline ?? Infinity) - (b.deadline ?? Infinity), reason: "earliestDeadline", preempt: true},
    RM: {compare: (a, b) => (a.period ?? Infinity) - (b.period ?? Infinity), reason: "shortestPeriod", preempt: true}
  };
  const policies = Object.freeze(["FCFS", "SJF", "SRTF", "HRRN", "PRIO", "PPRIO", "RR", "MLQ", "MLFQ", "LOTTERY", "EDF", "RM", "加权"]);
  function validate(rows) {
    if (!Array.isArray(rows) || !rows.length || rows.length > 32)
      throw Error("请输入 1 至 32 个进程。");
    const ids = new Set();
    let duration = 0, latest = 0;
    for (const [i, row] of rows.entries()) {
      const fail = message => { throw Error("进程第 " + (i + 1) + " 行：" + message); };
      if (!row || typeof row.id !== "string" || !row.id.trim() || ids.has(row.id))
        fail("编号为空或重复。");
      if (!Number.isSafeInteger(row.arrival) || row.arrival < 0) fail("到达须为非负整数。");
      if (![0, 1].includes(row.urgent)) fail("紧急标记须为 0 或 1。");
      if (row.priority !== undefined && (!Number.isSafeInteger(row.priority) || row.priority < 0))
        fail("优先级须为非负整数，数值越小越优先。");
      if (row.queue !== undefined && ![0, 1].includes(row.queue)) fail("固定队列须为 0 或 1。");
      if (row.deadline !== undefined && (!Number.isSafeInteger(row.deadline) || row.deadline < row.arrival))
        fail("绝对截止时刻须为不早于到达的整数。");
      if (row.period !== undefined && (!Number.isSafeInteger(row.period) || row.period < 1))
        fail("周期须为正整数。");
      if (row.tickets !== undefined && (!Number.isSafeInteger(row.tickets) || row.tickets < 1 || row.tickets > 1000000))
        fail("彩票票数须为 1 至 1000000 的整数。");
      if (!Array.isArray(row.bursts) || row.bursts.length % 2 !== 1 ||
          !row.bursts.every(n => Number.isSafeInteger(n) && n > 0))
        fail("CPU、I/O 段须交替填写正整数，并以 CPU 段结束。");
      duration += row.bursts.reduce((a,b) => a+b, 0);
      latest = Math.max(latest, row.arrival);
      ids.add(row.id);
    }
    if (duration + latest > 4000) throw Error("交互实验的总段长加最晚到达时刻须在 4000 tick 内。");
  }

  function weighted(candidates, config) {
    const scores = Object.create(null), parts = Object.create(null);
    for (const c of candidates) {
      const urgent = config.weight * c.urgent;
      const wait = (1-config.weight) * Math.min(c.readyTotal/4, 1);
      parts[c.id] = {urgent, wait};
      scores[c.id] = urgent + wait;
    }
    const protectedJobs = config.protection === false ? [] : candidates.filter(c => c.readyStreak >= 8);
    const pool = protectedJobs.length ? protectedJobs : candidates;
    const rank = c => protectedJobs.length ? c.readyStreak : scores[c.id];
    const winner = pool.slice().sort((a,b) => rank(b)-rank(a) || a.readySince-b.readySince ||
      (a.id < b.id ? -1 : a.id > b.id ? 1 : 0))[0];
    return {selected:winner.id, reason:protectedJobs.length ? "protection" : "highestScore",
      protectedIds:protectedJobs.map(c=>c.id), scores, parts};
  }

  // An optional selector receives only public candidate fields and a copy of the settings.
  function simulate(rows, options = {}, selector) {
    validate(rows);
    const config = {policy:"RR", quantum:2, boost:20, weight:0.6, protection:true, ...options};
    if (typeof config.protection !== "boolean") throw Error("久候保护须为布尔值。");
    if (!policies.includes(config.policy) ||
        !Number.isSafeInteger(config.quantum) || config.quantum < 1 || config.quantum > 4000 ||
        !Number.isSafeInteger(config.boost) || config.boost < 0 ||
        !Number.isFinite(config.weight) || config.weight < 0 || config.weight > 1)
      throw Error("请检查策略、正整数时间片、提升周期与 0 至 1 的权重。");
    const mlfq = config.policy === "MLFQ";
    const mlq = config.policy === "MLQ";
    const rule = rank[config.policy];
    const jobs = rows.map(r => ({...r, stage:0, left:r.bursts[0], status:"new", level:mlq ? (r.queue ?? 1) : 0,
      spent:0, readySince:0, total:0, longest:0, first:null, finish:null}));
    const events = [], timeline = [], frames = [], queue = [];
    let cpu = null, slice = 0, tick = 0, segment = 0, complete = 0, drawState = 2026;
    const event = (type, id) => events.push({tick,type,id});
    function enqueue(job, front = false) {
      job.status = "ready";
      job.readySince = tick;
      if (front) queue.unshift(job); else queue.push(job);
    }
    function closeSegment() {
      if (segment < tick) timeline.push([segment,tick,cpu?.id ?? null]);
      segment = tick;
    }
    function lottery() {
      const total = queue.reduce((sum, job) => sum + (job.tickets ?? 1), 0);
      drawState = (48271 * drawState) % 2147483647;
      const ticket = Math.floor(total * (drawState / 2147483647)) + 1;
      let end = 0;
      const winner = queue.find(job => (end += job.tickets ?? 1) >= ticket);
      return {selected:winner.id, reason:"lotteryDraw", ticket, totalTickets:total};
    }
    while (true) {
      const previous = cpu?.id ?? null;
      const start = events.length;
      let trigger = "idle";
      if (cpu) {
        if (mlfq && cpu.spent === quotas[cpu.level]) {
          cpu.level = Math.min(2, cpu.level+1);
          cpu.spent = 0;
        }
        if (!cpu.left || !slice) {
          closeSegment();
          if (!cpu.left && cpu.stage+1 === cpu.bursts.length) {
            cpu.status = "done"; cpu.finish = tick; complete++; trigger = "complete";
          } else if (!cpu.left) {
            cpu.status = "blocked"; cpu.wake = tick+cpu.bursts[cpu.stage+1];
            cpu.stage += 2; cpu.left = cpu.bursts[cpu.stage]; trigger = "block";
          } else {
            enqueue(cpu); trigger = "quantumExpired";
          }
          event(trigger,cpu.id);
          cpu = null;
        }
      }
      for (const job of jobs) {
        if (job.status === "new" && job.arrival === tick) {
          event("arrival",job.id); enqueue(job);
        } else if (job.status === "blocked" && job.wake === tick) {
          event("wake",job.id); enqueue(job);
        }
        if (job.deadline === tick && job.status !== "done") event("deadlineMiss",job.id);
      }
      const boost = mlfq && config.boost && tick > 0 && tick % config.boost === 0 && complete < jobs.length;
      if (boost) {
        for (const j of jobs) { j.level = 0; j.spent = 0; }
        event("boost",null);
      }
      const preempt = cpu && (
        (mlfq && (boost || queue.some(j => j.level < cpu.level))) ||
        (!selector && rule?.preempt && queue.some(j => rule.compare(j,cpu,tick) < 0))
      );
      if (preempt) {
        closeSegment();
        trigger = boost ? "boost" : "preempt";
        enqueue(cpu, (mlfq && !boost) || rule?.resumeAtFront); event("requeue", cpu.id); cpu = null;
      }
      if (!cpu && queue.length) {
        closeSegment();
        const candidates = queue.map(j => ({id:j.id, urgent:j.urgent, level:j.level,
          readySince:j.readySince, readyStreak:tick-j.readySince, readyTotal:j.total+tick-j.readySince}));
        let decision;
        if (selector || config.policy === "加权") decision = (selector || weighted)(candidates.map(c=>({...c})), {...config}, tick);
        else if (mlfq) decision = {selected:candidates.reduce((a,b)=>a.level<=b.level?a:b).id, reason:"highestQueue"};
        else if (rule) decision = {selected:queue.reduce((a,b)=>rule.compare(b,a,tick)<0?b:a).id, reason:rule.reason};
        else if (config.policy === "LOTTERY") decision = lottery();
        else decision = {selected:candidates[0].id, reason:"fifo"};
        const index = queue.findIndex(j => j.id === decision.selected);
        if (index < 0) throw Error("策略选择了就绪队列以外的进程。");
        cpu = queue.splice(index,1)[0];
        cpu.status = "running"; cpu.first ??= tick;
        const wait = tick-cpu.readySince;
        cpu.total += wait; cpu.longest = Math.max(cpu.longest,wait);
        if (mlfq) slice = quotas[cpu.level]-cpu.spent;
        else if (selector || ["RR","LOTTERY","加权"].includes(config.policy) || (mlq && cpu.level === 0)) slice = config.quantum;
        else slice = cpu.left;
        events.push({tick,type:"dispatch",previous,trigger,candidates,...decision});
      }
      frames.push({tick,cpu:cpu?.id ?? null, level:cpu?.level ?? null,
        remainingQuota:mlfq && cpu ? slice : null,
        ready:queue.map(j=>({id:j.id,level:j.level})),blocked:jobs.filter(j=>j.status==="blocked").map(j=>j.id),
        eventStart:start,eventEnd:events.length});
      if (complete === jobs.length) break;
      if (cpu) { cpu.left--; slice--; if (mlfq) cpu.spent++; }
      tick++;
    }
    const metrics = jobs.map(j=>({id:j.id,firstRun:j.first,finish:j.finish,response:j.first-j.arrival,
      turnaround:j.finish-j.arrival,readyTotal:j.total,maxReadyStreak:j.longest}));
    return {version,config,events,timeline,frames,metrics,end:tick};
  }
  return {simulate,validate,version,policies};
}
const Scheduler = createScheduler();
if (typeof module !== "undefined") module.exports = Scheduler;

