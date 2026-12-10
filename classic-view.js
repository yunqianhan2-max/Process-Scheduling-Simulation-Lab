"use strict";

const classicView = (() => {
  let lastRuns;
  const decisionCards = [];
  const requiredFields = {
    PRIO:["priority","优先级"],PPRIO:["priority","优先级"],MLQ:["queue","固定队列"],
    EDF:["deadline","截止时刻"],RM:["period","周期"],LOTTERY:["tickets","票数"]
  };

  function nextBurst(job, used) {
    for (let index=0; index<job.bursts.length; index+=2) {
      const length=job.bursts[index];
      if (used<length) return length-used;
      used-=length;
    }
    return 0;
  }

  function candidateValues(run, dispatch, rows, used) {
    const policy=run.config.policy;
    if(policy==="LOTTERY") return "抽中第 "+dispatch.ticket+" 张，共 "+dispatch.totalTickets+" 张。";
    const values=[];
    for(const candidate of dispatch.candidates){
      const job=rows.get(candidate.id), burst=nextBurst(job,used.get(job.id)||0);
      let text="";
      if(["SJF","SRTF"].includes(policy))text=burst+" 拍";
      else if(policy==="HRRN")text="R="+((candidate.readyStreak+burst)/burst).toFixed(2);
      else if(["PRIO","PPRIO"].includes(policy))text="优先级 "+(job.priority??0);
      else if(["MLQ","MLFQ"].includes(policy))text="Q"+candidate.level;
      else if(policy==="EDF")text="截止 "+(job.deadline??"—");
      else if(policy==="RM")text="周期 "+(job.period??"—");
      if(text)values.push(job.id+" "+text);
    }
    return values.join(" · ");
  }

  function showRule(target, policy, prefix = "") {
    target.textContent = prefix;
    if (policy === "HRRN") {
      target.append(el("hrrn-formula").content.cloneNode(true), "。");
    }
    target.append(classicAlgorithms[policy].rule);
  }

  function setup(){
    for (const _ of comparisonRoles) {
      const card = node("details", ""), title = node("summary", ""), body = node("div", "");
      card.className = "classic-decision";
      body.className = "classic-decision-body";
      card.append(title, body);
      el("classic-decisions").append(card);
      decisionCards.push({title, body});
    }
    const tabs=el("classic-algorithms"), source=el("classic-example"), baseline=el("classic-baseline");
    source.options[0].disabled=true;
    for(const [key,example] of Object.entries(classicExamples))source.add(new Option(example.name,key));
    const groups=new Map();
    for(const [policy,details] of Object.entries(classicAlgorithms)){
      const button=node("button",policy==="LOTTERY"?"彩票":policy);
      button.title=details.name;
      button.setAttribute("aria-label",policy+" "+details.name);button.dataset.policy=policy;
      button.type="button";button.onclick=()=>selectClassic(policy);
      tabs.append(button);
      baseline.add(new Option(policyLabel(policy),policy));

      if(!groups.has(details.group)){
        const section=node("section","");
        const grid=node("div","");
        grid.className="course-policy-grid";
        section.append(node("h3",details.group),grid);
        el("course-algorithms").append(section);
        groups.set(details.group,grid);
      }
      const card=node("article",""), title=node("h4",details.name), tag=node("span",policy);
      tag.className="mono";title.append(tag);
      const timing=node("p","");
      showRule(timing, policy, details.kind+" · ");
      const action=node("a","在实验中运行 "+policy);
      action.href="#experiment";action.dataset.classicDemo=policy;
      card.append(title,timing,node("p",details.tradeoff),action);
      groups.get(details.group).append(card);
    }
    source.onchange=()=>selectClassic(current.policies[1],source.value);
    baseline.onchange=()=>selectClassic(current.policies[1],null,baseline.value);
    el("classic-edit").onclick=()=>{
      const editor=document.querySelector(".workload");
      editor.scrollIntoView({block:"start"});
      editor.querySelector("input").focus({preventScroll:true});
    };
    el("learn").addEventListener("click",event=>{
      const link=event.target.closest("[data-classic-demo]");
      if(link){
        const policy=link.dataset.classicDemo;
        selectClassic(policy,classicAlgorithms[policy].scene,policy==="FCFS"?"RR":"FCFS");
      }
    });
  }

  function updateComparison(runs, processes){
    const [baseline, policy]=runs.map(run=>run.config.policy);
    el("classic-title").textContent="当前算法 · "+policyLabel(policy);
    showRule(el("classic-rule"), policy);
    el("classic-baseline").value=baseline;
    el("classic-example").value=Object.keys(classicExamples).find(key=>
      JSON.stringify(classicExamples[key].processes)===JSON.stringify(processes))??"";
    for(const button of el("classic-algorithms").children)button.setAttribute("aria-pressed",String(button.dataset.policy===policy));

    const missing=[policy,baseline].find(key=>requiredFields[key] &&
      !processes.some(job=>job[requiredFields[key][0]]!==undefined));
    el("classic-sample-note").hidden=!missing;
    if(missing){
      el("classic-sample-text").textContent="当前进程未填写 "+classicAlgorithms[missing].name+" 使用的"+requiredFields[missing][1]+"。";
      el("classic-suggested").onclick=()=>selectClassic(policy,classicAlgorithms[missing].scene);
    }

    const different=firstDifferentTick(runs);
    const jump=el("classic-jump");
    jump.hidden=different===undefined;
    if(different===undefined)el("classic-difference").textContent="本组进程在两种算法下的 CPU 运行顺序相同。";
    else{
      const [before,after]=runs.map(run=>run.frames[different]?.cpu??"空闲");
      el("classic-difference").textContent="首次分歧在时刻 "+different+"。"+baseline+"："+before+" · "+policy+"："+after;
      jump.onclick=()=>move(different);
    }
  }

  function decision(run, rows, tick, index) {
    const policy=run.config.policy;
    const at=Math.min(tick,run.end), frame=run.frames[at], used=new Map();
    const events=at===tick?run.events.slice(frame.eventStart,frame.eventEnd):[];
    const dispatch=events.find(event=>event.type==="dispatch");
    const missed=events.filter(event=>event.type==="deadlineMiss").map(event=>event.id);
    const queuePolicy=policy==="MLQ"||policy==="MLFQ";
    const {title, body} = decisionCards[index];
    const state=at>=run.end?"已于时刻 "+run.end+" 完成":frame.cpu===null?"CPU 空闲":frame.cpu+" 占用 CPU";
    const detail=dispatch?(dispatch.trigger==="preempt"?"发生抢占，":"")+"选择 "+dispatch.selected+"，"+reasons[dispatch.reason]+"。":
      frame.cpu===null?"没有就绪进程。":frame.cpu+" 继续运行。";
    title.textContent=laneName(index);
    body.replaceChildren(node("p",state));
    if(at<run.end)body.append(node("p",detail));
    if(missed.length)body.append(node("p","到期未完成："+missed.join("、")+"。"));
    if(dispatch){
      if(["SJF","SRTF","HRRN"].includes(policy)){
        for(const [start,end,id] of run.timeline){
          if(start>=at)break;
          if(id!==null)used.set(id,(used.get(id)||0)+Math.min(at,end)-start);
        }
      }
      const candidates=candidateValues(run,dispatch,rows,used);
      if(candidates)body.append(node("p","候选："+candidates));
    }
    if(at<run.end){
      const ready=frame.ready.map(job=>job.id+(queuePolicy?"（Q"+job.level+"）":"")).join("、")||"空";
      const status=node("dl","");
      status.append(node("dt","就绪"),node("dd",ready),node("dt","I/O 阻塞"),node("dd",frame.blocked.join("、")||"空"));
      body.append(status);
    }
  }

  function render(runs, processes, tick) {
    if(lastRuns!==runs){updateComparison(runs,processes);lastRuns=runs;}
    const end=Math.max(...runs.map(run=>run.end));
    el("classic-step-time").textContent=tick===end?"调度结束 · 时刻 "+tick:"本拍调度 · "+tick+" → "+(tick+1)+" tick";
    const rows=new Map(processes.map(job=>[job.id,job]));
    runs.forEach((run,index)=>decision(run,rows,tick,index));
  }
  return {setup,render};
})();
