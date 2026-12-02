"use strict";
const assert = require("node:assert/strict");
const {test} = require("node:test");
const {simulate} = require("./engine");
const fixture = require("./examples/classroom-ab.json");
const row = (id,arrival,bursts,urgent=0) => ({id,arrival,bursts,urgent});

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
