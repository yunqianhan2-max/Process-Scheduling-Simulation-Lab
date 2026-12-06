"use strict";
const el = id => document.getElementById(id);
const processRow = (id,arrival,bursts,urgent=0) => ({id,arrival,bursts,urgent});
const classroom = [processRow("A",0,[6],1),processRow("B",1,[1])];
const warehouseLesson={title:"云仓拣单 · 轮转与加权派发",processes:classroom,policies:["RR","加权"]};
const presets = [
  {title:"时间片轮转 · 长短作业", question:"B 在时刻 1 到达。把 RR 时间片从 2 增至 4，它第一次获得 CPU 会推迟多久？",
    processes:classroom, policies:["RR","RR"], quanta:[2,4]},
  {title:"阻塞与唤醒 · CPU 和 I/O 重叠", question:"A 在时刻 1 发起 I/O。谁能在它阻塞时运行？时刻 3 唤醒后，A 是否立即运行？",
    processes:[processRow("A",0,[1,2,1]),processRow("B",1,[4])], policies:["RR","MLFQ"]},
  {title:"多级反馈队列 · 高优先级抢占", question:"长作业降到 Q1 后，短作业在时刻 3 到达。比较 RR 和 MLFQ 的下一次派发，再观察长作业回到 CPU 时的剩余配额。",
    processes:[processRow("A",0,[10]),processRow("B",3,[1])], policies:["RR","MLFQ"]},
  {title:"特色对照 · 加急与久候", question:"时刻 2，A 刚用完时间片，B 已等 1 tick。先预测谁会运行，再把 w 从 0.6 改为 0.1 核对 B 的响应。",
    processes:classroom,policies:["MLFQ","加权"], boost:0},
  {title:"久候保护 · 同权重对照", question:"两个进程同时到达。逐步观察时刻 8，比较哪一侧让普通进程 B 首次获得 CPU。",
    processes:[processRow("A",0,[12],1),processRow("B",0,[1])],policies:["加权","加权"],protection:[true,false],weight:1},
  warehouseLesson
];
const reasons = {fifo:"按就绪队列先后",highestQueue:"最高优先级队列先派发",highestScore:"候选总分最高（同分按入队时刻、编号）",protection:"久候保护，最长连续等待优先"};
const eventMeaning = {
  arrival:"到达，进入就绪队列",wake:"等到了 I/O 结果，回到就绪队列",
  complete:"完成了全部工作",block:"让出 CPU，开始等待 I/O",
  quantumExpired:"用完本轮时间，回到队尾",boost:"达到提升周期，各进程回到最高层，配额重置",
  requeue:"让出 CPU，回到就绪队列"
};
const idleColor="#dce6f5", cursorColor="#ae3128";
let processColors=new Map();
function updateLegend(){
  const palette=["#aa6518","#326c80","#6548a8","#207258"];
  processColors=new Map(current.processes.map((p,i)=>[p.id,palette[i]??("hsl("+((i*137.5)%360)+" 60% 34%)")]));
  const items=[...Array.from(processColors,([id,color])=>["进程 "+id,color]),["CPU 空闲",idleColor],["当前时刻",cursorColor]];
  el("chart-legend").replaceChildren(...items.map(([label,color],i)=>{
    const item=node("span",""),swatch=node("i","");
    swatch.className=i===items.length-1?"line-key":"color-key";
    swatch.style.backgroundColor=color;item.append(swatch,document.createTextNode(label));
    return item;
  }));
}
const sides = ["左","右"];
let current, results, tick=0, timer=null, frozen=null, runId;
function node(tag,text) {
  const n=document.createElement(tag);
  n.textContent=text;
  return n;
}
function experimentFamily(policies){
  return policies.includes("加权")?"warehouse":"classic";
}
function showExperimentMode(mode){
  stop();
  for(const name of ["classic","warehouse","effect"]){
    el(name+"-mode").setAttribute("aria-pressed",String(name===mode));
  }
  el("lesson-workbench").hidden=mode==="effect";
  el("effect-panel").hidden=mode!=="effect";
  document.dispatchEvent(new Event("experiment-mode"));
}
function setLessonChoices(family){
  const select=el("preset");
  if(select.dataset.family!==family){
    select.replaceChildren();
    for(const [i,p] of presets.entries()){
      if(experimentFamily(p.policies)===family)select.add(new Option(p.title,i));
    }
    select.add(new Option("自定义实验","custom"));
    select.dataset.family=family;
  }
  showExperimentMode(family);
}
for(const [i,side] of sides.entries()){
  const group=node("div",""); group.className="tools";
  const policy=node("select",""), quantum=node("input","");
  policy.id="policy"+i; quantum.id="q"+i; quantum.type="number"; quantum.min=1; quantum.max=4000; quantum.className="short";
  for(const name of ["RR","MLFQ","加权"]) policy.add(new Option(name,name));
  for(const [title,control] of [[side+"侧策略",policy],["时间片（MLFQ 固定 2/4/8）",quantum]]){
    const label=node("label",title);label.append(control);group.append(label);
  }
  const protection=node("input",""); protection.type="checkbox"; protection.id="protection"+i;
  const label=node("label",side+"侧久候保护（加权）"); label.append(protection); group.append(label);
  el("settings").append(group);
  const lane=node("article","");lane.className="lane";el("lanes").append(lane);
}
function presetConfig(p){
  return {processes:p.processes,policies:p.policies,quanta:p.quanta||[2,2],boost:p.boost??20,
    source:"manual",weight:p.weight??0.6,frozen:null,protection:p.protection??[true,true]};
}
function validFrozen(f) {
  if (!f || !Number.isFinite(f.weight) || f.weight<0 || f.weight>1 ||
      typeof f.version!=="string" || !f.version.trim()) throw Error("冻结 JSON 需要 weight（0 至 1）和 version（版本字符串）。");
  return {weight:f.weight,version:f.version};
}
function syncControls(){
  const locked=el("source").value==="frozen";
  el("weight").disabled=locked;
  if(locked && frozen) el("weight").value=frozen.weight;
  sides.forEach((_,i)=>{el("protection"+i).disabled=el("policy"+i).value!=="加权";el("q"+i).disabled=el("policy"+i).value==="MLFQ"});
}
function updateEditorNumbers(){
  const editor=el("rows"), gutter=el("json-numbers");
  const lines=editor.value.split("\n").length;
  gutter.textContent=Array.from({length:lines},(_,i)=>i+1).join("\n");
  gutter.scrollTop=editor.scrollTop;
}
el("rows").addEventListener("input",updateEditorNumbers);
el("rows").addEventListener("scroll",()=>{el("json-numbers").scrollTop=el("rows").scrollTop});
function showSettings(c){
  el("rows").value="[\n"+c.processes.map(r=>"  "+JSON.stringify(r)).join(",\n")+"\n]";
  updateEditorNumbers();
  sides.forEach((_,i)=>{el("protection"+i).checked=c.protection[i];el("policy"+i).value=c.policies[i];el("q"+i).value=c.quanta[i]});
  el("boost").value=c.boost;
  if(c.frozen) frozen=c.frozen;
  const option=el("source").options[1];option.disabled=!frozen;option.textContent=frozen?"冻结 · "+frozen.version:"冻结配置（待导入）";
  el("source").value=c.source;el("weight").value=c.weight;syncControls();
}
function readSettings(){
  let processes;
  try {processes=JSON.parse(el("rows").value)}catch(e){throw Error("进程 JSON 格式错误："+e.message)}
  return {processes, protection:sides.map((_,i)=>el("protection"+i).checked), policies:sides.map((_,i)=>el("policy"+i).value),quanta:sides.map((_,i)=>el("q"+i).valueAsNumber),
    boost:el("boost").valueAsNumber,source:el("source").value,weight:el("weight").valueAsNumber,
    frozen:el("source").value==="frozen"?frozen:null};
}
function stop(){clearInterval(timer);timer=null}
function report(text,error=false){el("message").textContent=text;el("message").className=error?"error":"help"}
function guard(fn){return async()=>{try{await fn()}catch(e){report(e.message,true)}}}
function install(c,position=0,lesson=el("preset").value) {
  if (!Array.isArray(c?.policies)||c.policies.length!==2||!Array.isArray(c.quanta)||c.quanta.length!==2 ||
      !["manual","frozen"].includes(c.source)) throw Error("双侧策略或权重来源无效。");
  if(c.source==="frozen"){
    c={...c,frozen:validFrozen(c.frozen)};
    if(c.weight!==c.frozen.weight) throw Error("回放权重与冻结配置不一致。");
  }
  if(c.protection===undefined) c={...c,protection:[true,true]};
  if(!Array.isArray(c.protection)||c.protection.length!==2||c.protection.some(p=>typeof p!=="boolean"))
    throw Error("左右两侧久候保护须为布尔值。");
  const next=c.policies.map((policy,i)=>Scheduler.simulate(c.processes,{policy,quantum:c.quanta[i],weight:c.weight,boost:c.boost,protection:c.protection[i]}));
  const hash=Array.from(JSON.stringify([Scheduler.version,c])).reduce((h,ch)=>Math.imul(h^ch.charCodeAt(0),16777619),2166136261);
  stop();results=next;current=c;runId=Scheduler.version+"-"+(hash>>>0).toString(16);
  el("effect-weight").value=c.weight;
  const weightedSide=c.policies.indexOf("加权");
  el("effect-protect").checked=weightedSide<0||c.protection[weightedSide];
  const end=Math.max(...results.map(r=>r.end));el("cursor").max=end;
  tick=Number.isSafeInteger(position)?Math.max(0,Math.min(end,position)):0;
  updateLegend();
  editWorkload(c.processes);
  el("matrix-side").value=String(Math.max(0,c.policies.indexOf(c.policies.includes("加权")?"加权":"MLFQ")));
  showSettings(c);updateGuide(lesson);renderMetrics();render();
  report("已应用当前配置。");
}
function editWorkload(jobs){
  const body=el("workload-rows");
  body.replaceChildren(...jobs.map(job=>{
    const row=node("tr",""),name=node("th",job.id+(job.urgent?" · 加急":""));
    name.style.setProperty("--job-color",processColors.get(job.id)||"#788596");
    row.dataset.id=job.id;row.dataset.urgent=job.urgent;
    row.append(name);
    for(const [label,value,type] of [["到达时刻",job.arrival,"number"],["工作段",job.bursts.join(","),"text"]]){
      const field=node("input","");field.type=type;field.value=value;
      if(type==="number"){field.min=0;field.step=1}
      field.setAttribute("aria-label",job.id+" "+label);
      row.insertCell().append(field);
    }
    return row;
  }));
  el("remove-job").disabled=jobs.length<=1;el("add-job").disabled=jobs.length>=32;
  el("input-status").textContent="";
}
function editedJobs(){
  return Array.from(el("workload-rows").rows,row=>{
    const [arrival,bursts]=row.querySelectorAll("input");
    return processRow(row.dataset.id,arrival.valueAsNumber,bursts.value.split(/[,，]/).map(Number),Number(row.dataset.urgent));
  });
}
function changeJobs(action){
  try{
    const jobs=editedJobs();
    if(action==="remove")jobs.pop();
    if(action==="add"){
      let i=1;while(jobs.some(p=>p.id==="P"+i))i++;
      jobs.push(processRow("P"+i,0,[2]));
    }
    Scheduler.validate(jobs);
    install({...readSettings(),processes:jobs});
    el("input-status").textContent="已使用表中进程重新计算。";
  }catch(err){el("input-status").textContent=err.message}
}
for(const [id,action] of [["apply-jobs","apply"],["add-job","add"],["remove-job","remove"]]){
  el(id).onclick=()=>changeJobs(action);
}
function laneName(i){const c=results[i].config;return sides[i]+" · "+c.policy+(c.policy==="MLFQ"?"":(" q="+c.quantum))}

function updateGuide(lesson) {
  const p=presets[lesson];
  const rows=current.processes;
  const matches=p && p.policies.every((policy,i)=>policy===current.policies[i])
    && rows.length===p.processes.length && p.processes.every((job,i)=>{
      const row=rows[i];
      return row.id===job.id && row.arrival===job.arrival && row.urgent===job.urgent
        && row.bursts.join(",")===job.bursts.join(",");
    });
  const topic=matches?Number(lesson):-1;
  setLessonChoices(experimentFamily(current.policies));
  el("preset").value=matches?String(topic):"custom";
  lessonNotes.show(topic);
  const job=matches?rows[1]:rows.find((row,i)=>
    results[0].metrics[i].response!==results[1].metrics[i].response
  )||rows[0];
  const metrics=results.map(r=>r.metrics.find(m=>m.id===job.id));
  let at=job.arrival;
  let question="进程 "+job.id+" 到达后，在哪一侧先获得 CPU？两侧也可能同时开始。";
  let clue="到达只表示可以竞争 CPU。找到它第一次出现在 CPU 行的时刻，再减去到达时刻。";
  const findings=[];
  switch(topic){
    case presets.indexOf(warehouseLesson): {
      const [roundRobin,weighted]=results;
      const decision=weighted.events.find(e=>e.type==="dispatch" && e.tick>=1);
      at=decision.tick;
      question="加急单 A 在时刻 0 到达，需要 6 tick；普通单 B 在时刻 1 到达，需要 1 tick。左侧轮转，右侧按权重 "+current.weight+" 派单。先预测时刻 "+at+" 两个工位分别处理谁。";
      clue="在时刻 "+at+" 看左侧工位轮到了谁，再看右侧候选订单的加急分和等待分。调低紧急权重后，可以回到同一时刻再比较。";
      findings.push("时刻 "+at+"，左侧工位处理 "+roundRobin.frames[at].cpu+"。右侧候选订单的分数为"+decision.candidates.map(c=>c.id+" 单 "+Number(decision.scores[c.id].toFixed(3))).join("、")+"，按“"+reasons[decision.reason]+"”选择 "+decision.selected+" 单。");
      const firstDifference=roundRobin.frames.find(f=>f.cpu!==weighted.frames[f.tick]?.cpu);
      findings.push(firstDifference?"两侧第一次处理不同订单是在时刻 "+firstDifference.tick+"。":"本次两侧每一拍处理的订单都相同。");
      findings.push("加急单 A 在左侧时刻 "+roundRobin.metrics[0].finish+" 拣完，在右侧时刻 "+weighted.metrics[0].finish+" 拣完。对照下面 B 首次开工前的等待，可以看出这次派单怎样影响两张订单。");
      break;
    }
    case 0:
      question="A 从时刻 0 开始，需要运行 6 tick。B 在时刻 1 到达，只需要 1 tick。左侧时间片为 "+current.quanta[0]+"，右侧为 "+current.quanta[1]+"。B 在哪侧先运行，相差多久？";
      clue="在时刻 1 找到 B，再看 A 的这一轮何时结束。用单步跟到 B 第一次占用 CPU。";
      findings.push("轮转按就绪队列顺序派发。B 到达时，如果 A 的时间片还有余额，A 可以继续运行。");
      break;
    case 1:
      at=3;question=p.question;
      clue="先看时刻 1 谁接过 CPU，再到时刻 3 查找“唤醒”。分别在 CPU 行和就绪行找 A。";
      for(const [i,r] of results.entries()){
        const first=r.frames[1].cpu, wake=r.frames[3].cpu;
        findings.push(sides[i]+"侧：A 等待 I/O 时，"+first+" 在时刻 1 运行。A 在时刻 3 唤醒，此时 CPU 上是 "+wake+"，因此 A "+(wake==="A"?"立即运行。":"先回到就绪队列等待。"));
      }
      break;
    case 2:{
      at=3;question="短作业 B 在时刻 3 到达。两侧怎样选择？观察右侧 A 再次获得 CPU 时所在的队列与剩余配额。";
      clue="在时刻 3 对照 CPU 和就绪行。向后单步，在 A 运行的那一拍读右侧的队列编号与本层剩余额度。";
      const frame=results[1].frames.find(f=>f.tick>=at && f.cpu==="A");
      findings.push("B 到达这一拍，左侧运行 "+results[0].frames[at].cpu+"，右侧运行 "+results[1].frames[at].cpu+"。右侧从此刻起首次观察到 A 运行是在时刻 "+frame.tick+"，位于 Q"+frame.level+"，本层还可用 "+frame.remainingQuota+" tick。");
      break;
    }
    case 3:{
      at=current.quanta[1]<6?current.quanta[1]:6;
      question="右侧紧急权重为 "+current.weight+"。预测下一次派发会选谁，再改变权重，观察 B 的响应时间。";
      clue="看右侧候选进程的加急分、等待分和最终派发原因。改变权重后，再核对同一次派发。";
      const d=results[1].events.find(e=>e.type==="dispatch" && e.tick===at);
      findings.push("右侧在时刻 "+at+" 选择 "+d.selected+"。"+d.candidates.map(c=>c.id+" 得分 "+Number(d.scores[c.id].toFixed(3))).join("，")+"。派发依据为"+reasons[d.reason]+"。");
      break;
    }
    case 4:
      at=8;question="比较两侧 B 第一次获得 CPU 的时间。有没有一次派发是由久候保护触发的？";
      clue="从时刻 8 开始看派发原因。保护在调度器选择进程时判断，注意 B 已连续等待多久。";
      for(const [i,r] of results.entries()){
        const d=r.events.find(e=>e.reason==="protection" && e.selected==="B");
        findings.push(sides[i]+"侧久候保护"+(r.config.protection?"开启":"关闭")+"。"+(d?"时刻 "+d.tick+"，B 由久候保护选中。":"本次运行中 B 没有通过久候保护获得 CPU。"));
      }
      break;
  }
  const diff=metrics[1].response-metrics[0].response;
  if(topic!==1) findings.push(job.id+" 在时刻 "+job.arrival+" 到达。"+metrics.map((m,i)=>sides[i]+"侧在 "+m.firstRun+" 首次运行，响应时间为 "+m.firstRun+" − "+job.arrival+" = "+m.response+" tick").join("；")+"。"+(diff===0?"两侧响应时间相同。":(diff>0?"右":"左")+"侧多等了 "+Math.abs(diff)+" tick。"));
  if(topic===0) findings.push("全部进程完成的时刻分别为左侧 "+results[0].end+"、右侧 "+results[1].end+"。可以用这组数字区分 B 的首次响应与整批任务的完成时间。");
  el("question").textContent=question;
  el("clue-text").textContent=clue;
  el("seek").textContent="观察时刻 "+at;
  el("seek").onclick=()=>move(at);
  el("findings").replaceChildren(...findings.map(s=>node("p",s)));
  el("clue").open=false;el("solution").open=false;
}
function renderLane(i){
  const lane=el("lanes").children[i],r=results[i],f=r.frames[Math.min(tick,r.end)];
  const mlfq=r.config.policy==="MLFQ";
  lane.replaceChildren(node("h3",laneName(i)));
  const p=t=>lane.append(node("p",t));
  const events=tick<=r.end?r.events.slice(f.eventStart,f.eventEnd):[];
  const d=events.find(e=>e.type==="dispatch");
  const changes=events.filter(e=>e.type!=="dispatch").map(e=>(e.id??"")+eventMeaning[e.type]);
  if(tick>=r.end){
    changes.push("本侧在时刻 "+r.end+" 全部完成");
  }else if(d){
    if(d.trigger==="preempt")changes.push("更高层的就绪进程触发抢占");
    changes.push("调度器选中 "+d.selected+"，依据是"+reasons[d.reason]);
  }else if(f.cpu===null){
    changes.push("没有已就绪的进程，本拍 CPU 空闲");
  }else{
    changes.push(f.cpu+" 本轮还有时间，继续占用 CPU");
  }
  const narration=node("p",changes.join("。")+"。");
  narration.className="beat-story";lane.append(narration);
  const warehouse=presets[el("preset").value]===warehouseLesson;
  p((warehouse?"拣货工位（CPU）　":"CPU　")+(f.cpu===null?(tick>=r.end?"已结束":"空闲"):f.cpu+(mlfq?" · Q"+f.level+"，本层余 "+f.remainingQuota+" tick":"")));
  const ready=mlfq?f.ready.slice().sort((a,b)=>a.level-b.level):f.ready;
  p((warehouse?"待拣订单（就绪）　":"就绪　")+(ready.map(c=>c.id+(mlfq?" (Q"+c.level+")":"")).join("、")||"空"));
  p("阻塞　"+(f.blocked.join("、")||"空"));
  if(!d)return;
  for(const c of d.candidates){
    if(d.parts){const parts=d.parts[c.id];p(c.id+"　加急 "+parts.urgent.toFixed(3)+" + 等待 "+parts.wait.toFixed(3)+" = "+d.scores[c.id].toFixed(3)+"；连续等待 "+c.readyStreak);}
    else if(mlfq)p(c.id+"　Q"+c.level+"，连续等待 "+c.readyStreak);
  }
}
function drawChart(canvas,position,exporting=false){
  const displayWidth=canvas.clientWidth;
  if (!displayWidth) return;
  const displayHeight=canvas.clientHeight;
  const ratio=window.devicePixelRatio || 1;
  const pixelWidth=Math.round(displayWidth*ratio), pixelHeight=Math.round(displayHeight*ratio);
  if (canvas.width!==pixelWidth || canvas.height!==pixelHeight) {
    canvas.width=pixelWidth;
    canvas.height=pixelHeight;
  }
  const g=canvas.getContext("2d"),left=displayWidth<600?122:158,width=displayWidth-left-26;
  g.setTransform(pixelWidth/displayWidth,0,0,pixelHeight/displayHeight,0,0);
  const end=Math.max(...results.map(r=>r.end)),x=t=>left+width*t/end;
  g.fillStyle="#fff";g.fillRect(0,0,displayWidth,displayHeight);g.font="13.5px "+getComputedStyle(el("lesson-code")).fontFamily;
  const minStep=Math.max(1,end/Math.max(1,Math.floor(width/48)));
  const magnitude=10**Math.floor(Math.log10(minStep));
  const step=[1,2,5,10].find(n=>n*magnitude>=minStep)*magnitude;
  g.textAlign="center";
  for(let t=0;t<=end;t+=step){
    g.fillStyle="#c6d3e2";g.fillRect(x(t),22,1,80);
    if(t===end || t===0 || x(end)-x(t)>32){g.fillStyle="#253650";g.fillText(String(t),x(t),122)}
  }
  if(end%step){g.fillStyle="#253650";g.fillText(String(end),x(end),122);g.fillRect(x(end),98,1,5)}
  g.textAlign="left";
  results.forEach((r,i)=>{
    const y=25+i*42;g.fillStyle="#162a47";g.fillText(laneName(i),6,y+21,left-10);
    for(const [a,b,id] of r.timeline){
      const visibleEnd=el("solution").open?b:Math.min(b,position+1);
      if(a>=visibleEnd)break;
      const w=x(visibleEnd)-x(a);g.fillStyle=processColors.get(id)||idleColor;g.fillRect(x(a),y,Math.max(0.5,w-1),29);
      const label=id??"空闲";if(w>g.measureText(label).width+6){g.fillStyle=id===null?"#172942":"#fff";g.fillText(label,x(a)+3,y+20);}
    }
  });
  g.fillStyle=cursorColor;g.fillRect(x(position)-1,15,2,85);g.fillText("t = "+position,Math.min(x(position),displayWidth-70),14);
  g.fillStyle="#415673";
  const axis="模拟时间（tick） · 主刻度每 "+step+" 拍";
  g.fillText(exporting?axis+"   ·   "+runId+"   ·   w="+current.weight+"   ·   久候保护（左 / 右）"+results.map(r=>r.config.policy==="加权"?(r.config.protection?"开":"关"):"—").join(" / ")+"   ·   提升周期 "+current.boost+"   ·   进程数 "+current.processes.length:axis,6,149,displayWidth-12);
}
function render(){
  document.querySelector(".results-panel").classList.toggle("run-complete",tick===Number(el("cursor").max));
  el("cursor").value=tick;el("time").value=tick+" / "+el("cursor").max+" tick";
  el("prev").disabled=tick===0;el("next").disabled=tick===Number(el("cursor").max);
  el("pause").disabled=!timer;el("play").disabled=!!timer;
  el("cursor").setAttribute("aria-valuetext","时刻 "+tick+"，共 "+el("cursor").max+" 拍");
  sides.forEach((_,i)=>renderLane(i));processView.render();drawChart(el("chart"),tick);
}
const fields=["id","firstRun","finish","response","turnaround","readyTotal","maxReadyStreak"];
function renderMetrics(){
  el("result-overview").replaceChildren(...results.map((r,i)=>{
    const group=node("div","");
    const average=field=>Number((r.metrics.reduce((sum,m)=>sum+m[field],0)/r.metrics.length).toFixed(2));
    group.append(node("h3",laneName(i)),node("p","平均响应 "+average("response")+" 拍"),node("p","平均周转 "+average("turnaround")+" 拍"));
    return group;
  }));
  el("metrics").replaceChildren();results.forEach((r,i)=>r.metrics.forEach(m=>{
    const tr=node("tr","");for(const value of [laneName(i),...fields.map(k=>m[k])]) {const cell=node("td","");cell.append(node("span",value));tr.append(cell)}el("metrics").append(tr);
  }));
  el("run").textContent="完整运行指标 · 单位 tick · "+runId;
}
function move(to){stop();tick=to;render()}
el("next").onclick=()=>move(Math.min(tick+1,Number(el("cursor").max)));
el("prev").onclick=()=>move(Math.max(0,tick-1));
el("cursor").oninput=()=>move(+el("cursor").value);el("reset").onclick=()=>move(0);el("pause").onclick=()=>move(tick);
el("play").onclick=()=>{
  if(tick===+el("cursor").max)tick=0;
  timer=setInterval(()=>{tick++;if(tick===+el("cursor").max)stop();render()},Number(el("speed").value));render();
};
el("speed").onchange=()=>{if(timer){stop();el("play").onclick()}};
el("solution").ontoggle=()=>{processView.render();drawChart(el("chart"),tick)};
el("apply").onclick=guard(()=>install(readSettings()));
el("preset").onchange=guard(()=>{
  const p=presets[el("preset").value];
  if(p)install(presetConfig(p));
  else {updateGuide("custom");el("settings-panel").open=true;render()}
});
for(const id of ["rows","source","weight","boost","policy0","policy1","q0","q1","protection0","protection1"])
  el(id).addEventListener("input",()=>{stop();render();syncControls();report("参数已编辑，点击「应用并复位」运行。")});
el("load").onchange=guard(async()=>{
  const f=el("load").files[0];if(!f)return;el("load").value="";
  const doc=JSON.parse(await f.text());
  if(doc.format){
    if(doc.format!=="schedule-replay-1"||doc.engine!==Scheduler.version)throw Error("回放文件版本不匹配。");
    install(doc.settings,doc.tick,"custom");
  }else install({...presetConfig(presets[3]),processes:Array.isArray(doc)?doc:doc.processes},0,"custom");
});
el("loadWeight").onchange=guard(async()=>{
  const f=el("loadWeight").files[0];if(!f)return;el("loadWeight").value="";
  const cfg=validFrozen(JSON.parse(await f.text()));
  install({...readSettings(),source:"frozen",weight:cfg.weight,frozen:cfg});
});
function download(blob,ext){
  const a=document.createElement("a"),url=URL.createObjectURL(blob);a.href=url;a.download=runId+"."+ext;a.click();
  setTimeout(()=>URL.revokeObjectURL(url),2000);
}
el("png").onclick=()=>{
  const canvas=el("chart");
  drawChart(canvas,tick,true);
  canvas.toBlob(blob=>download(blob,"png"),"image/png");
  drawChart(canvas,tick);
};
el("json").onclick=()=>{
  const doc={format:"schedule-replay-1",engine:Scheduler.version,runId,settings:current,tick,
    runs:results.map(({config,timeline,events,metrics,end})=>({config,timeline,events,metrics,end}))};
  download(new Blob([JSON.stringify(doc,null,2)],{type:"application/json"}),"json");
};
el("csv").onclick=()=>{
  const quote=v=>{let s=String(v);if(/^[=+@\-\s]/.test(s))s="'"+s;return '"'+s.replaceAll('"','""')+'"'};
  const rows=[["runId","engine","side","policy","quantum","weight","boost","weightSource","weightVersion","protection",...fields]];
  results.forEach((r,i)=>r.metrics.forEach(m=>rows.push([runId,Scheduler.version,sides[i],r.config.policy,
    r.config.policy==="MLFQ"?"2/4/8":r.config.quantum,current.weight,current.boost,current.source,current.frozen?.version??"",r.config.policy==="加权"?r.config.protection:"",...fields.map(k=>m[k])])));
  download(new Blob(["\uFEFF"+rows.map(row=>row.map(quote).join(",")).join("\r\n")],{type:"text/csv;charset=utf-8"}),"csv");
};
install(presetConfig(presets[0]),0,"0");
for(const family of ["classic","warehouse"]){
  el(family+"-mode").onclick=()=>{
    if(experimentFamily(current.policies)===family){
      showExperimentMode(family);render();return;
    }
    const lesson=family==="classic"?0:presets.indexOf(warehouseLesson);
    install(presetConfig(presets[lesson]),0,String(lesson));
  };
}
function renderEffects(){
  const weight=el("effect-weight").valueAsNumber;
  const chart=el("effect-chart"),note=el("effect-note");
  chart.replaceChildren();
  if(!Number.isFinite(weight)||weight<0||weight>1){
    el("effect-conditions").textContent="";
    note.textContent="请输入 0 至 1 的加急权重，再查看对比。";return;
  }
  const jobs=el("effect-input").value==="current"?current.processes:[
    processRow("普通 A",0,[8]),processRow("普通 B",0,[5]),processRow("加急 C",1,[2],1)
  ];
  const base=el("effect-base").value;
  const protection=el("effect-protect").checked;
  const baseline=Scheduler.simulate(jobs,{policy:base,quantum:2,boost:20});
  const optimized=Scheduler.simulate(jobs,{policy:"加权",quantum:2,weight,protection});
  const urgent=jobs.filter(j=>j.urgent).length;
  const sourceNote=el("effect-input").value==="late"?"普通 A、B 在时刻 0 到达，分别需 8、5 拍；加急 C 在时刻 1 到达，需 2 拍。":"使用课堂实验中已应用的输入。";
  el("effect-conditions").textContent=sourceNote+"同一单核 · 加急 "+urgent+" 个，普通 "+(jobs.length-urgent)+" 个。"+
    (base==="RR"?"两种策略的时间片均为 2 拍，只改变派发规则。":"MLFQ 使用 2 / 4 / 8 拍配额，每 20 拍提升；云仓使用 2 拍时间片。");
  const labels=[base,"云仓"];
  const measures=[
    ["加急任务平均响应","response",1],["普通任务平均响应","response",0],
    ["普通任务最长连续等待","maxReadyStreak",0],["全体平均周转","turnaround",null]
  ];
  const values=measures.map(([title,field,group])=>{
    const times=[baseline,optimized].map(r=>{
      const samples=r.metrics.filter((_,i)=>group===null||jobs[i].urgent===group).map(m=>m[field]);
      if(!samples.length)return null;
      return field==="maxReadyStreak"?Math.max(...samples):samples.reduce((a,b)=>a+b,0)/samples.length;
    });
    return {title,times};
  });
  const max=Math.max(1,...values.flatMap(v=>v.times));
  const fmt=n=>Number(n.toFixed(2));
  for(const {title,times} of values){
    const card=node("section","");card.append(node("h3",title));chart.append(card);
    if(times[0]===null){card.append(node("p","本组没有这类任务。"));continue}
    for(const [i,value] of times.entries()){
      const row=node("div",""),track=node("span",""),bar=node("i","");
      row.className="effect-row";track.className="effect-track";bar.style.width=(100*value/max)+"%";
      track.setAttribute("aria-hidden","true");track.append(bar);
      row.append(node("span",labels[i]),track,node("b",fmt(value)+" 拍"));card.append(row);
    }
    const delta=times[1]-times[0];
    card.append(node("p",delta===0?"两种策略持平。":"云仓策略"+(delta<0?"缩短 ":"增加 ")+fmt(Math.abs(delta))+" 拍。"));
  }
  const split=baseline.frames.find(f=>f.cpu!==(optimized.frames[f.tick]?.cpu??null));
  note.textContent=split?"首次运行分歧在时刻 "+split.tick+"。"+base+" 运行 "+(split.cpu??"空闲")+"，云仓运行 "+(optimized.frames[split.tick]?.cpu??"空闲")+"。请结合各类任务的等待和整体周转判断取舍。":"本次两套策略的 CPU 运行轨迹相同，各项耗时持平。";
}
el("effect-mode").onclick=()=>{
  showExperimentMode("effect");renderEffects();
};
for(const id of ["effect-base","effect-input","effect-weight","effect-protect"]){
  el(id).addEventListener("input",renderEffects);
}
el("start-story").onclick=()=>install(presetConfig(presets[0]),0,"0");
function previewWarehouseScore(){
  const weight=el("score-weight").valueAsNumber;
  const run=Scheduler.simulate(classroom,{policy:"加权",weight,quantum:2});
  const decision=run.events.find(e=>e.tick===2 && e.type==="dispatch");
  el("score-w").textContent=weight.toFixed(2);
  for(const id of ["A","B"]){
    const parts=decision.parts[id];
    const number=n=>Number(n.toFixed(4));
    el("score-"+id.toLowerCase()).textContent=id+" 单　加急 "+number(parts.urgent)+" + 等待 "+number(parts.wait)+" = "+number(decision.scores[id]);
  }
  const tied=decision.scores.A===decision.scores.B;
  el("score-choice").textContent="本轮派给 "+decision.selected+" 单。"+(tied?"同分时，先入队的 B 优先。":"该单在当前权重下得分更高。");
}
el("score-weight").oninput=previewWarehouseScore;
previewWarehouseScore();
el("start-warehouse").onclick=()=>install({...presetConfig(warehouseLesson),weight:el("score-weight").valueAsNumber},0,String(presets.indexOf(warehouseLesson)));

function showPage() {
  const pages=["learn","warehouse","experiment"];
  const target=location.hash.slice(1);
  const active=pages.includes(target)?target:"learn";
  for(const page of pages){
    el(page).hidden=page!==active;
    const link=el(page+"-link");
    if(page===active)link.setAttribute("aria-current","page");
    else link.removeAttribute("aria-current");
  }
  if (active==="experiment") render();
  else stop();
  if (location.hash==="#concepts") el("concepts").scrollIntoView();
  else {
    window.scrollTo(0,0);
    el(active).querySelector("h1").focus({preventScroll:true});
  }
}
window.addEventListener("hashchange",showPage);
window.addEventListener("resize",()=>drawChart(el("chart"),tick));
showPage();
document.fonts.ready.then(()=>drawChart(el("chart"),tick));
