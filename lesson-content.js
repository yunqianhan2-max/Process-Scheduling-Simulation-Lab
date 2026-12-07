"use strict";

const lessonNotes = (() => {
  const rules = {
    rr: ["轮转怎样选人", "取就绪队首。每轮最多运行一个时间片，用完后还有工作就回到队尾。", "const best = mlfq\n  ? candidates.reduce((a, b) => a.level <= b.level ? a : b)\n  : candidates[0];\n\n// 时间片用完且工作未完成\nenqueue(cpu);\ntrigger = \"quantumExpired\";"],
    io: ["等待设备与唤醒", "工作段按 CPU、I/O、CPU 交替。设备完成时，进程重新进入就绪队列，再由策略决定何时运行。", "cpu.status = \"blocked\"; \ncpu.wake = tick + cpu.bursts[cpu.stage + 1];"],
    mlfq: ["按已用配额调整层级", "Q0 优先级最高，三层配额依次为 2、4、8 拍。用满本层配额就降一级，最低层继续轮转。", "if (mlfq && cpu.spent === quotas[cpu.level]) {\n  cpu.level = Math.min(2, cpu.level+1);\n  cpu.spent = 0;\n}"],
    preempt: ["高层就绪时重新派发", "更高层出现就绪进程时，运行者让出 CPU。本层未用完的配额留给下次运行。", "if (cpu && mlfq &&\n    (boost || queue.some(j => j.level < cpu.level))) {\n  closeSegment();\n  trigger = boost ? \"boost\" : \"preempt\";\n  enqueue(cpu, !boost);\n  event(\"requeue\", cpu.id);\n  cpu = null;\n}"],
    score: ["合并加急分与等待分", "派发时计算每位候选者的加急分和累计等待分。等待满 4 拍后，等待分达到上限。", "const urgent = config.weight * c.urgent;\nconst wait = (1-config.weight) * Math.min(c.readyTotal/4, 1);\nscores[c.id] = urgent + wait;"],
    protect: ["先检查久候候选人", "开启保护时，连续就绪满 8 拍的进程进入优先候选组，连续等待最久者先运行。", "const protectedJobs = config.protection === false\n  ? []\n  : candidates.filter(c => c.readyStreak >= 8);\nconst pool = protectedJobs.length ? protectedJobs : candidates;"]
  };
  for(const [key,details] of Object.entries(classicAlgorithms)){
    if(!["RR","MLFQ"].includes(key))rules[key]=[details.name+"的派发规则",details.rule,"// 伪代码\n"+details.code];
  }
  const topics = [
    ["轮转与响应", "时间片拉长，长任务能连续工作更久。对照 B 从到达到第一次运行之间有几个等待格。", ["rr"]],
    ["阻塞与唤醒", "设备处理请求期间，CPU 可以交给另一个进程。观察 A 唤醒后在哪一拍重新获得 CPU。", ["io","mlfq"]],
    ["高优先级抢占", "找到 B 到达的那一列，再看 A 恢复时的队列和剩余配额。一次让位可能发生在时间片中途。", ["mlfq","preempt"]],
    ["加急与久候", "同一时刻，反馈队列看任务在哪一层，云仓策略看订单得分。打开派发明细，比较两侧选择的依据。", ["mlfq","score"]],
    ["久候保护", "把两侧权重设为相同，只切换保护开关。看普通订单首次开工的时刻，判断兜底规则何时起作用。", ["protect","score"]],
    ["云仓拣单", "把 CPU 看作一个扫码工位。比较轮流拣单与按分派单时，加急单完成时间和普通单首次开工时间各变了多少。", ["rr","score"]]
  ];
  function showCode(container,source){
    container.replaceChildren(...source.split("\n").map((line,index)=>{
      const row=node("div",""), number=node("span",String(index+1));
      row.className="code-line";row.setAttribute("role","listitem");
      number.setAttribute("aria-hidden","true");
      row.append(number,node("code",line));return row;
    }));
  }
  document.getElementById("full-engine").addEventListener("toggle",()=>{
    const container=el("engine-code");
    if(el("full-engine").open && !container.hasChildNodes())showCode(container,createScheduler.toString());
  });
  function show(index){
    const activeRules=new Set(current.policies.flatMap(p=>p==="MLFQ"?["mlfq","preempt"]:p==="加权"?["score","protect"]:p==="RR"?["rr"]:[p]));
    const classic=experimentFamily(current.policies)==="classic"?classicAlgorithms[current.policies[1]]:null;
    const [name,takeaway,keys]=topics[index] || [classic?"经典算法对照":"自定义实验",
      classic?.tradeoff??"先预测当前两套策略各会选谁，再核对首次运行和累计等待。",Array.from(activeRules)];
    el("scenario-name").textContent=name;
    el("policy-pair").textContent=laneName(0)+"　/　"+laneName(1);
    el("lesson-takeaway").textContent=takeaway;
    el("lesson-rules").replaceChildren(...keys.map(key=>node("li",rules[key][1])));
    el("code-caption").textContent=keys.map(key=>rules[key][0]).join(" · ");
    const source=keys.map(key=>"// "+rules[key][0]+"\n"+rules[key][2]).join("\n\n");
    showCode(el("lesson-code"),source);
    const choices=Array.from(el("preset").options).filter(option=>!classic||option.value!=="custom");
    el("scenario-tabs").replaceChildren(...choices.map(option=>{
      const button=node("button",topics[option.value]?.[0]||"自定义");
      button.setAttribute("aria-pressed",String(option.selected));
      button.onclick=()=>{el("preset").value=option.value;el("preset").dispatchEvent(new Event("change"))};
      return button;
    }));
  }
  return {show};
})();
