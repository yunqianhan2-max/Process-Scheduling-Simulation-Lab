"use strict";

const processView = (() => {
  const table = document.getElementById("state-matrix");
  const sheet = document.getElementById("matrix-sheet");
  const viewport = sheet.parentElement;
  const strip = document.getElementById("dispatch-strip");
  const side = document.getElementById("matrix-side");
  const minimumWindowSize = 14;
  let windowSize = minimumWindowSize, lastWidth = 0;
  let lastRun, lastStart, lastCount, lastTick, lastReveal;

  function buildWindow(run, start, count) {
    table.replaceChildren();
    const header = table.createTHead().insertRow();
    header.append(node("th","进程 / 拍"));
    for (let k=0; k<count; k++) header.append(node("th",start+k));
    const body = table.createTBody();
    for (const job of current.processes) {
      const row = body.insertRow();
      row.style.setProperty("--job-color",processColors.get(job.id));
      const name = node("th",job.id);
      name.scope="row";
      row.append(name);
      for (let k=0; k<count; k++) row.insertCell();
    }
    sheet.style.setProperty("--columns",count);
    lastRun=run; lastStart=start; lastCount=count;
  }

  function paintColumn(run,t,k,visible) {
    const f=run.frames[t];
    const events=run.events.slice(f.eventStart,f.eventEnd);
    const dispatch=events.find(e=>e.type==="dispatch");
    const yielded=events.find(e=>e.type==="requeue" || e.type==="quantumExpired");
    current.processes.forEach((job,i)=>{
      const cell=table.tBodies[0].rows[i].cells[k+1];
      let style="inactive", symbol="—", description="未到达或已完成";
      if (!visible) {style="future";symbol="…";description="待揭示"}
      else if (f.cpu===job.id) {style="running";symbol="●";description="占用 CPU"}
      else if (f.blocked.includes(job.id)) {style="blocked";symbol="I/O";description="阻塞，等待设备"}
      else if (f.ready.some(p=>p.id===job.id)) {style="waiting";symbol="等";description="已就绪，等待 CPU"}
      const arrived=visible && job.arrival===t;
      const preempted=visible && yielded?.id===job.id && dispatch && dispatch.selected!==job.id;
      if(preempted){symbol="↳";description+=dispatch.trigger==="quantumExpired"?"，时间片用完后让位":"，被抢占后让位"}
      cell.className=style+(arrived?" arrived":"");
      cell.textContent=symbol;
      const label=job.id+" · 时刻 "+t+" · "+(arrived?"刚到达，":"")+description;
      cell.title=label; cell.setAttribute("aria-label",label);
    });
  }

  function updateStrip(run,t,reveal) {
    // Only show nearby dispatches, even for a many-thousand-tick replay.
    const index=t===run.end?run.timeline.length:run.timeline.findIndex(([a,b])=>a<=t && t<b);
    const first=Math.max(0,index-4);
    const last=Math.min(run.timeline.length,index+(reveal?4:1));
    const pieces=[];
    function piece(label,color,at,active){
      const button=node("button",label);
      button.dataset.at=at; button.style.setProperty("--job-color",color);
      if(active)button.setAttribute("aria-current","step");
      pieces.push(button);
    }
    if(first===0)piece("起点","#798495",0,false);
    for(let i=first;i<last;i++){
      const [a,b,id]=run.timeline[i];
      piece((id??"空闲")+" · "+a+"–"+(reveal?b:Math.min(b,t+1)),processColors.get(id)||idleColor,a,i===index);
    }
    if(t===run.end||reveal)piece("结束 · "+run.end,"#798495",run.end,t===run.end);
    const focused=strip.contains(document.activeElement)?document.activeElement.dataset.at:null;
    strip.replaceChildren(...pieces);
    const active=strip.querySelector("[aria-current]");
    if(active && strip.clientWidth){
      const rect=active.getBoundingClientRect(), bounds=strip.getBoundingClientRect();
      if(rect.right>bounds.right)strip.scrollLeft+=rect.right-bounds.right+4;
      else if(rect.left<bounds.left)strip.scrollLeft-=bounds.left-rect.left+4;
    }
    if(focused!=null)pieces.find(b=>b.dataset.at===focused)?.focus({preventScroll:true});
  }

  function drawQueues(run,t){
    const frame=run.frames[t], mlfq=run.config.policy==="MLFQ", mlq=run.config.policy==="MLQ";
    const badge=id=>{
      const item=node("span",id);item.className="job-badge";
      item.style.setProperty("--job-color",processColors.get(id));return item;
    };
    el("queue-lines").replaceChildren(...(mlfq?[0,1,2]:mlq?[0,1]:[0]).map(level=>{
      const line=node("div",""), rail=node("div","");
      line.className="queue-line";rail.className="queue-rail";
      const entries=frame.ready.filter(job=>!(mlfq||mlq)||job.level===level);
      rail.append(...(entries.length?entries.map(job=>badge(job.id)):[node("em","空")]));
      line.append(node("strong",mlfq?"Q"+level+" · "+[2,4,8][level]+" 拍":mlq?["Q0 · 前台","Q1 · 后台"][level]:"就绪"),rail);
      return line;
    }));
    const used=new Map();
    for(const [start,end,id] of run.timeline){
      if(start>=t)break;
      if(id!==null)used.set(id,(used.get(id)||0)+Math.min(t,end)-start);
    }
    el("job-state").replaceChildren(...current.processes.map(job=>{
      const row=node("tr",""),work=job.bursts.reduce((sum,n,i)=>sum+(i%2?0:n),0)-(used.get(job.id)||0);
      const name=node("th","");name.append(badge(job.id));row.append(name,node("td",work));
      const ready=frame.ready.find(p=>p.id===job.id);
      let state="未到达";
      if(frame.cpu===job.id)state=mlfq?"Q"+frame.level+" 运行 · 余 "+frame.remainingQuota+" 拍":"运行";
      else if(ready)state=mlfq?"Q"+ready.level+" 就绪":"就绪";
      else if(frame.blocked.includes(job.id))state="等待 I/O";
      else if(work===0)state="已完成";
      row.append(node("td",state));return row;
    }));
  }
  function drawLevels(run,t,start,count,reveal){
    const history=el("level-history");
    history.hidden=run.config.policy!=="MLFQ";el("level-key").hidden=history.hidden;
    if(history.hidden)return;
    history.replaceChildren();
    for(let level=0;level<3;level++){
      const row=history.insertRow();row.append(node("th","Q"+level+" · "+[2,4,8][level]+" 拍"));
      for(let k=0;k<count;k++){
        const f=run.frames[start+k], cell=row.insertCell();
        if(f.level===level && (f.tick<=t || reveal)){
          cell.textContent=f.cpu;cell.style.backgroundColor=processColors.get(f.cpu);
          cell.title="时刻 "+f.tick+" · "+f.cpu+" 在 Q"+level+" 运行";
        }
      }
    }
  }
  function describeStep(run,t){
    const f=run.frames[t],events=run.events.slice(f.eventStart,f.eventEnd);
    const dispatch=events.find(e=>e.type==="dispatch");
    const sideName=laneName(Number(side.value)), finished=t===run.end;
    el("step-kicker").textContent=sideName+"　·　时刻 "+t+" / "+run.end;
    el("step-title").textContent=finished?"所有进程已完成":f.cpu===null?"这一拍 CPU 空闲":f.cpu+" 在 "+t+"–"+(t+1)+" 拍使用 CPU";
    let explanation;
    if(finished)explanation="已经走到结束边界。展开实验结果，用首次运行和到达时刻核对响应时间。";
    else if(dispatch)explanation="本次派发依据是"+reasons[dispatch.reason]+"。"+(run.config.policy==="MLFQ"?"当前在 Q"+f.level+"，本层还可用 "+f.remainingQuota+" 拍。":"");
    else if(f.cpu===null)explanation=f.blocked.length?"当前就绪队列为空，正在等待设备或后续进程到达。":"还没有可以运行的进程。";
    else explanation="当前工作段继续执行。"+(f.remainingQuota!==null?"本层还可用 "+f.remainingQuota+" 拍。":"下一拍再检查时间片和工作段是否结束。");
    el("beat-caption").textContent=explanation;
    el("step-progress").max=run.end;el("step-progress").value=t;
    const logs=events.map(e=>e.type==="dispatch"?"派发 → "+e.selected:(e.id==null?"":e.id+" ")+eventMeaning[e.type]);
    el("step-events").replaceChildren(...(logs.length?logs:["本拍没有队列变动"]).map(msg=>node("li",msg)));
  }
  function renderView(){
    const width = viewport.clientWidth;
    const resized = width > 0 && width !== lastWidth;
    if(resized){
      const style = getComputedStyle(sheet);
      const labelWidth = parseFloat(style.getPropertyValue("--row-label"));
      const tickWidth = parseFloat(style.getPropertyValue("--tick-min"));
      windowSize = Math.max(minimumWindowSize,Math.floor((width-labelWidth)/tickWidth));
      lastWidth = width;
    }
    const run=results[Number(side.value)], t=Math.min(tick,run.end);
    const reveal=el("solution").open;
    const start=Math.min(Math.floor(t/windowSize)*windowSize,Math.max(0,run.end+1-windowSize));
    const count=Math.min(windowSize,run.end+1-start);
    const rebuild=lastRun!==run || lastStart!==start || lastCount!==count;
    if(rebuild)buildWindow(run,start,count);
    for(let k=0;k<count;k++){
      const time=start+k, visible=reveal||time<=t;
      if(rebuild || visible!==(lastReveal||time<=lastTick))paintColumn(run,time,k,visible);
    }
    sheet.style.setProperty("--column",t-start);
    const cell=table.tHead.rows[0].cells[t-start+1];
    if(width && (rebuild || t!==lastTick || resized)){
      const left=cell.offsetLeft, right=left+cell.offsetWidth;
      if(left<viewport.scrollLeft+table.rows[0].cells[0].offsetWidth || right>viewport.scrollLeft+width){
        viewport.scrollLeft=Math.max(0,left-width/2);
      }
    }
    describeStep(run,t);drawQueues(run,t);drawLevels(run,t,start,count,reveal);
    updateStrip(run,t,reveal);
    el("matrix-readout").textContent=t===run.end?"时刻 "+t+" · 本侧已完成，最后一列是结束边界。":
      "时刻 "+t+" → "+(t+1)+"　"+(run.frames[t].cpu===null?"CPU 空闲":"进程 "+run.frames[t].cpu+" 运行");
    side.options[0].textContent=laneName(0);side.options[1].textContent=laneName(1);
    lastTick=t; lastReveal=reveal;
  }
  side.onchange=renderView;
  strip.onclick=e=>{const button=e.target.closest("button");if(button)move(Number(button.dataset.at))};
  document.getElementById("shade-ready").onchange=e=>sheet.classList.toggle("no-stripes",!e.target.checked);
  new ResizeObserver(()=>{
    if(viewport.clientWidth && viewport.clientWidth!==lastWidth)renderView();
  }).observe(viewport);
  return {render:renderView};
})();
