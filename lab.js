"use strict";
const el = id => document.getElementById(id);
const processRow = (id,arrival,bursts,urgent=0) => ({id,arrival,bursts,urgent});
const classroom = [processRow("A",0,[6],1),processRow("B",1,[1])];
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
    processes:[processRow("A",0,[12],1),processRow("B",0,[1])],policies:["加权","加权"],protection:[true,false],weight:1}
];
const reasons = {fifo:"按就绪队列先后",highestQueue:"最高优先级队列先派发",highestScore:"候选总分最高（同分按入队时刻、编号）",protection:"久候保护，最长连续等待优先"};
const eventNames = {arrival:"到达",wake:"唤醒",complete:"完成",block:"阻塞",quantumExpired:"片满",boost:"全局提升",requeue:"重新入队",dispatch:"派发"};
const sides = ["左","右"];
let current, results, tick=0, timer=null, frozen=null, runId;
function node(tag,text) {
  const n=document.createElement(tag);
  n.textContent=text;
  return n;
}
for(const [i,p] of presets.entries()) el("preset").add(new Option(p.title,i));
el("preset").add(new Option("自定义实验","custom"));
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
function showSettings(c){
  el("rows").value="[\n"+c.processes.map(r=>"  "+JSON.stringify(r)).join(",\n")+"\n]";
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
function install(c,position=0) {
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
  const end=Math.max(...results.map(r=>r.end));el("cursor").max=end;
  tick=Number.isSafeInteger(position)?Math.max(0,Math.min(end,position)):0;
  showSettings(c);renderMetrics();render();
  report("已应用当前配置。");
}
function laneName(i){const c=results[i].config;return sides[i]+" · "+c.policy+(c.policy==="MLFQ"?"":(" q="+c.quantum))}
function renderLane(i){
  const lane=el("lanes").children[i],r=results[i],f=r.frames[Math.min(tick,r.end)];
  const mlfq=r.config.policy==="MLFQ";
  lane.replaceChildren(node("h3",laneName(i)));
  const p=t=>lane.append(node("p",t));
  p("CPU　"+(f.cpu===null?(tick>=r.end?"已结束":"空闲"):f.cpu+(mlfq?" · Q"+f.level+"，本层余 "+f.remainingQuota+" tick":"")));
  const ready=mlfq?f.ready.slice().sort((a,b)=>a.level-b.level):f.ready;
  p("就绪　"+(ready.map(c=>c.id+(mlfq?" (Q"+c.level+")":"")).join("、")||"空"));
  p("阻塞　"+(f.blocked.join("、")||"空"));
  const events=tick<=r.end?r.events.slice(f.eventStart,f.eventEnd):[];
  p("本刻事件　"+(events.map(e=>(e.id??e.selected??"")+" "+eventNames[e.type]).join(" · ")||"无"));
  const d=events.find(e=>e.type==="dispatch");
  if(!d)return;
  p("派发　"+d.selected+" · "+reasons[d.reason]);
  for(const c of d.candidates){
    if(d.parts){const parts=d.parts[c.id];p(c.id+"　加急 "+parts.urgent.toFixed(3)+" + 等待 "+parts.wait.toFixed(3)+" = "+d.scores[c.id].toFixed(3)+"；连续等待 "+c.readyStreak);}
    else if(mlfq)p(c.id+"　Q"+c.level+"，连续等待 "+c.readyStreak);
  }
}
function drawChart(canvas,position){
  const g=canvas.getContext("2d"),left=125,width=canvas.width-left-24;
  const end=Math.max(...results.map(r=>r.end)),x=t=>left+width*t/end;
  const colors=["#27614f","#b25427","#365c82","#90629d","#84762a","#42787e"];
  const color=new Map(current.processes.map((p,i)=>[p.id,colors[i%colors.length]]));
  g.fillStyle="#fff";g.fillRect(0,0,canvas.width,canvas.height);g.font="15px sans-serif";
  results.forEach((r,i)=>{
    const y=25+i*42;g.fillStyle="#193d32";g.fillText(laneName(i),6,y+21);
    for(const [a,b,id] of r.timeline){
      const w=x(b)-x(a);g.fillStyle=color.get(id)||"#c9d1c9";g.fillRect(x(a),y,Math.max(0.5,w-1),29);
      const label=id??"空闲";if(w>g.measureText(label).width+6){g.fillStyle=id===null?"#314739":"#fff";g.fillText(label,x(a)+3,y+20);}
    }
  });
  g.fillStyle="#213f36";g.fillText("0",left,121);g.textAlign="right";g.fillText(end+" tick",x(end),121);g.textAlign="left";
  g.fillStyle="#a53223";g.fillRect(x(position)-1,15,2,85);g.fillText("t = "+position,Math.min(x(position),canvas.width-70),14);
  g.fillStyle="#52665b";g.fillText(runId+"   ·   w="+current.weight+"   ·   久候保护（左 / 右） "+results.map(r=>r.config.policy==="加权"?(r.config.protection?"开":"关"):"—").join(" / ")+"   ·   提升周期 "+current.boost+"   ·   进程数 "+current.processes.length,6,149);
}
function render(){
  el("cursor").value=tick;el("time").value=tick+" / "+el("cursor").max+" tick";
  el("prev").disabled=tick===0;el("next").disabled=tick===Number(el("cursor").max);
  el("pause").disabled=!timer;el("play").disabled=!!timer;
  sides.forEach((_,i)=>renderLane(i));drawChart(el("chart"),tick);
}
const fields=["id","firstRun","finish","response","turnaround","readyTotal","maxReadyStreak"];
function renderMetrics(){
  el("metrics").replaceChildren();results.forEach((r,i)=>r.metrics.forEach(m=>{
    const tr=node("tr","");for(const value of [laneName(i),...fields.map(k=>m[k])]) tr.append(node("td",value));el("metrics").append(tr);
  }));
  el("run").textContent="完整运行指标 · 单位 tick · "+runId;
}
function move(to){stop();tick=to;render()}
el("next").onclick=()=>move(Math.min(tick+1,Number(el("cursor").max)));
el("prev").onclick=()=>move(Math.max(0,tick-1));
el("cursor").oninput=()=>move(+el("cursor").value);el("reset").onclick=()=>move(0);el("pause").onclick=()=>move(tick);
el("play").onclick=()=>{
  if(tick===+el("cursor").max)tick=0;
  timer=setInterval(()=>{tick++;if(tick===+el("cursor").max)stop();render()},600);render();
};
const customQuestion="选择同一时刻，对照两侧的队列、派发原因与响应时间。";
el("apply").onclick=guard(()=>{install(readSettings());el("preset").value="custom";el("question").textContent=customQuestion});
el("preset").onchange=guard(()=>{
  const p=presets[el("preset").value];if(p)install(presetConfig(p));el("question").textContent=p?.question||customQuestion;
});
for(const id of ["rows","source","weight","boost","policy0","policy1","q0","q1","protection0","protection1"])
  el(id).addEventListener("input",()=>{stop();render();syncControls();report("参数已编辑，点击「应用并复位」运行。")});
el("load").onchange=guard(async()=>{
  const f=el("load").files[0];if(!f)return;el("load").value="";
  const doc=JSON.parse(await f.text());
  if(doc.format){
    if(doc.format!=="schedule-replay-1"||doc.engine!==Scheduler.version)throw Error("回放文件版本不匹配。");
    install(doc.settings,doc.tick);
  }else install({...presetConfig(presets[3]),processes:Array.isArray(doc)?doc:doc.processes});
  el("preset").value="custom";el("question").textContent=customQuestion;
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
el("png").onclick=()=>el("chart").toBlob(blob=>download(blob,"png"),"image/png");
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
install(presetConfig(presets[0]));el("question").textContent=presets[0].question;

