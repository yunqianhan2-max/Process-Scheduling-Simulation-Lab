"use strict";
const assert = require("node:assert/strict");
const {test} = require("node:test");
const {simulate} = require("./engine");
const fixture = require("./examples/classroom-ab.json");
const experimentCases = require("./weight-experiment-cases");
const {createWeightOptimization} = require("./weight-optimization");
const sourceCases = require("./C_何欣忆/C1_负载设计/cases.json");
const row = (id,arrival,bursts,urgent=0) => ({id,arrival,bursts,urgent});

test("离线网页的训练与留出负载逐项匹配 C1", () => {
  for (const group of ["train", "holdout"]) {
    const expected = sourceCases.cases.filter(scene => scene.use === group).map(scene => ({
      id: scene.id, title: scene.title,
      processes: scene.processes.map(p => ({id: p.pid, arrival: p.arrival, urgent: p.urgency, bursts: p.burst}))
    }));
    assert.deepEqual(experimentCases[group], expected);
    assert.equal(experimentCases.seeds[group], sourceCases.seeds[group]);
  }
});

test("粒子群搜索可复现，按实际评估冻结权重，搜索与网格均只读取训练集", () => {
  const data = {train: experimentCases.train, get holdout() { throw Error("寻优读取了留出场景"); }};
  const study = createWeightOptimization({simulate}, data);
  const runs = study.seeds.map(study.searchSeed);
  assert.deepEqual(study.searchSeed(study.seeds[0]), runs[0]);
  const result = study.finishSearch(runs);
  const grid = study.gridSearch();
  assert.equal(result.evaluations, 1260);
  assert.equal(result.simulations, 5040);
  assert.equal(grid.simulations, 84);
  assert.equal(grid.best.weight, 0.45);
  assert.equal(result.config.weight, Math.min(...runs.map(run => run.best.weight)));
  assert.equal(result.winner.history.at(-1).weight, result.config.weight);
  assert.ok(Math.abs(result.winner.best.cost - 5609 / 1120) < 1e-12);
  assert.equal(result.winner.best.cost, grid.best.cost);
  for (const {history} of runs) {
    assert.equal(history.length, 21);
    assert.ok(history.every((item, index) => index === 0 || item.cost <= history[index - 1].cost + 1e-12));
    assert.ok(history.every(({particles}) => particles.length === 12));
    for (const {particles} of [history[0], history.at(-1)]) {
      for (const particle of particles) {
        assert.equal(study.trainAt(particle.weight).cost,particle.cost);
        assert.ok(study.trainAt(particle.bestWeight).cost <= particle.cost + 1e-12);
      }
    }
  }
});

test("团队冻结权重在四个独立场景参与四策略对照", () => {
  const study = createWeightOptimization({simulate}, experimentCases);
  const results = study.holdout(experimentCases.official);
  assert.deepEqual(results.map(item => item.policy), ["RR", "MLFQ", "加权", "加权"]);
  assert.equal(results[2].weight, 0.6);
  assert.equal(results[3].weight, experimentCases.official.weight);
  const sceneIds = experimentCases.holdout.map(scene => scene.id);
  for (const result of results) {
    assert.deepEqual(result.scenes.map(scene => scene.id), sceneIds);
    assert.equal(result.cost, result.scenes.reduce((sum, scene) => sum + scene.cost, 0) / sceneIds.length);
  }
  assert.ok(Math.abs(results[3].cost - 5.226041666666667) < 1e-12);
});

test("A/B 两个权重的逐次派发、得分及手算指标",()=>{
  for(const expected of fixture.cases){
    const r=simulate(fixture.processes,{policy:"加权",weight:expected.weight});
    assert.deepEqual(r.timeline,expected.timeline);
    const d=r.events.find(e=>e.type==="dispatch" && e.tick===2);
    assert.equal(d.selected,expected.dispatchAt2.selected);
    for(const c of d.candidates)assert.ok(Math.abs(d.scores[c.id]-expected.dispatchAt2.scores[c.id])<1e-12);
    for(const m of r.metrics)
      for(const [key,value] of Object.entries(expected.metrics[m.id]))assert.equal(m[key],value);
  }
});
test("FCFS、SJF、SRTF 在同一负载下遵守到达、段长与抢占规则",()=>{
  const jobs=[row("A",0,[8]),row("B",1,[2]),row("C",2,[5]),row("D",3,[1])];
  assert.deepEqual(simulate(jobs,{policy:"FCFS",quantum:1}).timeline,[[0,8,"A"],[8,10,"B"],[10,15,"C"],[15,16,"D"]]);
  assert.deepEqual(simulate(jobs,{policy:"SJF",quantum:1}).timeline,[[0,8,"A"],[8,9,"D"],[9,11,"B"],[11,16,"C"]]);
  const shortest=simulate(jobs,{policy:"SRTF"});
  assert.deepEqual(shortest.timeline,[[0,1,"A"],[1,3,"B"],[3,4,"D"],[4,9,"C"],[9,16,"A"]]);
  assert.equal(shortest.events.find(e=>e.type==="dispatch" && e.tick===1).trigger,"preempt");
  const tied=simulate([row("X",0,[4]),row("Y",2,[2])],{policy:"SRTF"});
  assert.deepEqual(tied.timeline,[[0,4,"X"],[4,6,"Y"]]);
});
test("HRRN 在当前就绪轮按响应比选中久候的长作业",()=>{
  const jobs=[row("A",0,[8]),row("B",1,[5]),row("C",2,[6]),row("D",7,[2])];
  const result=simulate(jobs,{policy:"HRRN"});
  assert.deepEqual(result.timeline,[[0,8,"A"],[8,13,"B"],[13,15,"D"],[15,21,"C"]]);
  const wake=simulate([row("X",0,[1,2,1]),row("Y",1,[5]),row("Z",2,[2])],{policy:"HRRN"});
  assert.equal(wake.events.find(e=>e.type==="dispatch" && e.tick===6).selected,"X");
  assert.equal(wake.frames[3].cpu,"Y");
});
test("优先级的抢占只由更高优先级触发，MLQ 保留后台队首",()=>{
  const jobs=[
    {...row("A",0,[6]),priority:3,queue:1},{...row("B",1,[2]),priority:0,queue:0},
    {...row("C",2,[2]),priority:0,queue:0},{...row("D",2,[1]),priority:2,queue:1}
  ];
  const whole=simulate(jobs,{policy:"PRIO"});
  assert.equal(whole.frames[1].cpu,"A");
  assert.equal(whole.frames[6].cpu,"B");
  const preempt=simulate(jobs,{policy:"PPRIO"});
  assert.equal(preempt.frames[1].cpu,"B");
  assert.equal(preempt.frames[2].cpu,"B");
  assert.equal(preempt.frames[5].cpu,"D");
  const queues=simulate(jobs,{policy:"MLQ"});
  assert.deepEqual(queues.timeline,[[0,1,"A"],[1,3,"B"],[3,5,"C"],[5,10,"A"],[10,11,"D"]]);
  assert.equal(queues.frames[1].level,0);
  assert.equal(queues.frames[5].level,1);
});
test("EDF 与 RM 用不同依据排序，恰好到期完成算按时",()=>{
  const jobs=[{...row("A1",0,[2]),period:5,deadline:5},{...row("B1",0,[4]),period:7,deadline:7},
    {...row("A2",5,[2]),period:5,deadline:10}];
  const edf=simulate(jobs,{policy:"EDF"});
  const rm=simulate(jobs,{policy:"RM"});
  assert.equal(edf.frames[5].cpu,"B1");
  assert.equal(rm.frames[5].cpu,"A2");
  assert.deepEqual(edf.events.filter(e=>e.type==="deadlineMiss"),[]);
  assert.deepEqual(rm.events.filter(e=>e.type==="deadlineMiss"),[{tick:7,type:"deadlineMiss",id:"B1"}]);
  assert.deepEqual(simulate([{...row("X",0,[2]),deadline:2}],{policy:"EDF"}).events.filter(e=>e.type==="deadlineMiss"),[]);
});
test("彩票调度按实际票区间派发且固定种子可复现",()=>{
  const jobs=[{...row("A",0,[8]),tickets:6},{...row("B",0,[8]),tickets:3},{...row("C",0,[8]),tickets:1}];
  const result=simulate(jobs,{policy:"LOTTERY",quantum:2});
  assert.deepEqual(simulate(jobs,{policy:"LOTTERY",quantum:2}),result);
  for(const d of result.events.filter(e=>e.type==="dispatch")){
    let end=0;
    const winner=d.candidates.find(c=>(end+=jobs.find(job=>job.id===c.id).tickets)>=d.ticket);
    assert.equal(winner.id,d.selected);
  }
  assert.throws(()=>simulate([{...jobs[0],queue:2}]),/固定队列/);
  assert.throws(()=>simulate([{...jobs[0],tickets:0}]),/票数/);
});
test("RR 时间片 2 和 4 的 B 响应分别为 1 和 3",()=>{
  for(const q of [2,4]){
    const r=simulate(fixture.processes,{quantum:q});
    assert.deepEqual(r.timeline[1],[q,q+1,"B"]);assert.equal(r.metrics[1].response,q-1);
  }
});
test("空闲、阻塞、唤醒及同刻到达",()=>{
  const r=simulate([row("A",0,[1,2,1])]);
  assert.deepEqual(r.timeline,[[0,1,"A"],[1,3,null],[3,4,"A"]]);
  assert.deepEqual(r.events.filter(e=>["block","wake","complete"].includes(e.type)).map(e=>[e.tick,e.type]),[[1,"block"],[3,"wake"],[4,"complete"]]);
  const later=simulate([row("A",3,[1])]);assert.deepEqual(later.timeline[0],[0,3,null]);
  const tied=simulate([row("A",0,[3]),row("B",2,[1])]);
  assert.deepEqual(tied.events.filter(e=>e.tick===2).map(e=>e.type),["quantumExpired","arrival","dispatch"]);
});
test("MLFQ 在时刻 3 抢占，恢复后继承层内配额",()=>{
  const r=simulate([row("A",0,[10]),row("B",3,[1])],{policy:"MLFQ"});
  assert.deepEqual(r.timeline,[[0,2,"A"],[2,3,"A"],[3,4,"B"],[4,7,"A"],[7,11,"A"]]);
  assert.equal(r.frames[7].level,2);
  const boosted=simulate([row("A",0,[26])],{policy:"MLFQ"});
  assert.equal(boosted.frames[20].level,0);assert.ok(boosted.events.some(e=>e.tick===20 && e.type==="boost"));
  const io=simulate([row("A",0,[1,2,1]),row("B",1,[4])],{policy:"MLFQ"});
  assert.equal(io.frames[3].cpu,"A");
});
test("保护阈值、并列裁决、特殊编号与字段隔离",()=>{
  const r=simulate([row("A",0,[15],1),row("__proto__",0,[1]),row("B",0,[1])],{policy:"加权",weight:1});
  const d=r.events.find(e=>e.tick===8 && e.type==="dispatch");
  assert.equal(d.reason,"protection");assert.equal(d.selected,"B");
  simulate(fixture.processes,{},candidates=>{
    for(const c of candidates)assert.deepEqual(Object.keys(c).sort(),["id","level","readySince","readyStreak","readyTotal","urgent"]);
    return {selected:candidates[0].id,reason:"fifo"};
  });
});
test("同负载开关久候保护及 7、8、9 tick 边界",()=>{
  const jobs=[row("A",0,[12],1),row("B",0,[1])];
  for(const quantum of [7,8,9]){
    for(const protection of [true,false]){
      const result=simulate(jobs,{policy:"加权",weight:1,quantum,protection});
      const dispatch=result.events.find(e=>e.tick===quantum && e.type==="dispatch");
      const eligible=protection && quantum>=8;
      assert.equal(dispatch.selected,eligible?"B":"A");
      assert.equal(dispatch.reason,eligible?"protection":"highestScore");
      assert.deepEqual(dispatch.protectedIds,eligible?["B"]:[]);
    }
  }
  for(const [protection,response] of [[true,8],[false,12]]){
    const result=simulate(jobs,{policy:"加权",weight:1,protection});
    assert.equal(result.metrics.find(m=>m.id==="B").response,response);
  }
  // B first waits eight ticks, runs for one, then blocks for two.
  const io=simulate([row("A",0,[16],1),row("B",0,[1,2,1])],{policy:"加权",weight:1});
  const afterWake=io.events.find(e=>e.tick===11 && e.type==="dispatch");
  const b=afterWake.candidates.find(c=>c.id==="B");
  assert.equal(b.readyStreak,0);
  assert.equal(b.readyTotal,8);
  assert.equal(afterWake.reason,"highestScore");
  assert.equal(afterWake.selected,"A");
  assert.throws(()=>simulate(jobs,{protection:"false"}),/布尔/);
});
test("进程行校验和无效配置",()=>{
  assert.throws(()=>simulate([row("A",0,[1]),row("A",0,[1])]),/第 2 行/);
  assert.throws(()=>simulate([row("A",0,[-1])]),/第 1 行/);
  assert.throws(()=>simulate(fixture.processes,{weight:Infinity}));
});
test("40 组可复现混合负载逐进程核算时间守恒",()=>{
  let seed=64;const random=n=>{seed=(Math.imul(seed,1664525)+1013904223)>>>0;return seed%n};
  for(let i=0;i<40;i++){
    const rows=Array.from({length:5},(_,j)=>row(String(j),random(8),[random(6)+1,random(4)+1,random(8)+1],random(2)));
    for(const policy of ["RR","MLFQ","加权"]){
      const r=simulate(rows,{policy});
      assert.equal(r.timeline[0][0],0);
      r.timeline.forEach(([a,b],k)=>{assert.ok(a<b);if(k)assert.equal(a,r.timeline[k-1][1])});
      rows.forEach((p,j)=>{
        const m=r.metrics[j], cpu=r.timeline.filter(s=>s[2]===p.id).reduce((n,[a,b])=>n+b-a,0);
        assert.equal(cpu,p.bursts[0]+p.bursts[2]);
        assert.equal(m.turnaround,cpu+p.bursts[1]+m.readyTotal);
        assert.equal(m.firstRun,r.timeline.find(s=>s[2]===p.id)[0]);
      });
    }
  }
});


test("C2 独立验算与主引擎一致，抢占后优先恢复原层进程",()=>{
  const base="./C_何欣忆/C2_MLFQ/";
  const cases=require(base+"mlfq_cases.json").cases;
  const expected=require(base+"mlfq_results.json");
  for(const scenario of cases){
    const jobs=scenario.processes.map(p=>row(p.pid,p.arrival,p.burst,p.urgency));
    for(const run of expected.find(c=>c.id===scenario.id).runs){
      const result=simulate(jobs,{policy:"MLFQ",boost:run.boost_period??0});
      for(const m of result.metrics){
        const p=run.per_proc[m.id];
        assert.deepEqual([m.firstRun,m.finish,m.readyTotal,m.maxReadyStreak],
          [p.first_run,p.finish,p.wait,p.max_cw],scenario.id+" / "+m.id);
      }
    }
  }
  const jobs=[row("A",0,[10]),row("B",0,[8]),row("C",5,[1])];
  const result=simulate(jobs,{policy:"MLFQ",boost:0});
  assert.deepEqual(result.timeline.slice(2,5),[[4,5,"A"],[5,6,"C"],[6,9,"A"]]);
  const policy=require(base+"mlfq_policy.js").createPolicy({boost:false});
  for(const pid of ["A","B"]) policy.onArrival(pid);
  for(const pid of ["A","B"]){
    assert.equal(policy.pick(null).pid,pid);
    policy.onCpuTick(pid);policy.onCpuTick(pid);policy.onDeschedule(pid);
  }
  assert.equal(policy.pick(null).pid,"A");
  policy.onCpuTick("A");
  assert.equal(policy.pick("A"),null);
  policy.onArrival("C");
  assert.equal(policy.pick("A").preemptedQuotaLeft,3);
  policy.onFinish("C");
  assert.equal(policy.pick(null).pid,"A");
});
