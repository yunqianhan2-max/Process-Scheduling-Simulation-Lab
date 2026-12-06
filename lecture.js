"use strict";
(() => {
  const guide=el("lecture"), picker=el("lecture-chapter"), toggle=el("open-lecture");
  let page=0, target, activeTrack;
  const shade=el("lecture-shade"), cutouts=el("lecture-cutouts");
  let spots=[], frame=0;
  const observer=new ResizeObserver(queuePaint);
  function queuePaint(){
    if(guide.hidden || frame)return;
    frame=requestAnimationFrame(paint);
  }
  function paint(){
    frame=0;
    spots.forEach((element,i)=>{
      const box=element.getBoundingClientRect(), rect=cutouts.children[i];
      rect.setAttribute("x",box.left-4);rect.setAttribute("y",box.top-4);
      rect.setAttribute("width",box.width+8);rect.setAttribute("height",box.height+8);
    });
  }
  function setHighlights(elements){
    observer.disconnect();
    cancelAnimationFrame(frame);frame=0;
    for(const spot of spots)spot.classList.remove("lecture-lit");
    spots=elements;
    cutouts.replaceChildren(...spots.map(spot=>{
      spot.classList.add("lecture-lit");
      observer.observe(spot);
      const rect=document.createElementNS("http://www.w3.org/2000/svg","rect");
      rect.setAttribute("rx","6");return rect;
    }));
    shade.style.display=spots.length?"block":"none";
    if(spots.length){observer.observe(document.body);paint();queuePaint()}
  }
  document.addEventListener("scroll",queuePaint,{capture:true,passive:true});
  window.addEventListener("resize",queuePaint);
  document.addEventListener("animationend",queuePaint);
  const experiment=[
    [".experiment-modes","一个工位，谁先用？",()=> "想象云仓里只有一把扫码枪。一张大单已经开工，一张只扫一本书的小单刚到。你会让谁先用？选「经典调度算法」看轮流使用工位，选「云仓优化算法」看加急与等待怎样改变派单。"],
    ["#scenario-tabs","选择一个场景",()=>el("question").textContent],
    [".workload","读懂这批工作",()=> "每一行是一位进程。到达时刻表示它何时可以排队，工作段记录它需要多少 CPU 和设备时间。可以直接改表格，点击「应用输入」重算。"],
    [".replay-position","推进一拍，观察变化",()=>el("clue-text").textContent+" 可以拖动这里的时刻滑块，或用上方的「单步」。"],
    [".matrix-toolbar","沿着同一列读图",()=> "用观察策略切换左右两侧。每一列是一拍，实色格是运行，斜纹是等 CPU，点纹是等设备。点击派发色条可以回到该轮开头。"],
    ["#queue-lines","谁还在等 CPU？",()=> "队列从左向右显示正在等待的进程。进程拿到 CPU 后会离开队列。观察 MLFQ 时，Q0 最高，逐拍对照层级与剩余配额。"],
    ["#code-caption","对照规则与实现",()=>el("lesson-takeaway").textContent+" 阅读旁边的引擎代码，找到做出这项选择的条件。"],
    ["#solution","验证你的预测",()=> "展开实验结论，先找同一进程在两侧的首次运行时刻，再减去它的到达时刻。前往「优化效果对比」可以继续比较不同订单的得失。"]
  ];
  const effects=[experiment[0],
    ["#effect-panel .tools","固定负载与基线",()=> "选择同一批订单和经典基线，然后改变云仓加急权重或久候保护。图表会随参数即时重算。"],
    ["#effect-chart","按订单类型看收益",()=> "逐项比较两根条。先看加急任务的响应，再看普通任务的等待，最后用平均周转衡量整批订单。"],
    ["#effect-note","找到第一次分歧",()=>el("effect-note").textContent]];
  function display(index,scroll){
    const steps=el("effect-panel").hidden?experiment:effects;
    if(activeTrack!==steps){
      picker.replaceChildren(...steps.map((s,i)=>new Option((i+1)+". "+s[1],i)));
      activeTrack=steps;
    }
    page=Math.max(0,Math.min(index,steps.length-1));
    const [selector,,explain]=steps[page];
    target?.classList.remove("tour-target");
    target=document.querySelector(selector);
    target.classList.add("tour-target");
    if(guide.previousElementSibling!==target)target.after(guide);
    guide.hidden=false;toggle.setAttribute("aria-expanded","true");toggle.textContent="退出讲座";
    picker.value=page;el("lecture-count").textContent=(page+1)+" / "+steps.length+" 节";
    el("lecture-text").textContent=explain();
    const action=el("lecture-action");
    action.hidden=true;action.onclick=null;
    if(steps===experiment && [3,4,5].includes(page)){
      action.hidden=false;action.textContent=el("seek").textContent;
      action.onclick=()=>{
        el("seek").click();
        el("lecture-text").textContent=explain()+" 此刻观察侧显示："+el("step-title").textContent+"。"+el("beat-caption").textContent;
      };
    }else if(steps===experiment && page===7){
      action.hidden=false;action.textContent="展开本次结论";
      action.onclick=()=>{el("solution").open=true;el("solution").scrollIntoView({block:"center"})};
    }
    el("lecture-prev").disabled=!page;
    el("lecture-next").textContent=page===steps.length-1?"完成讲座":"下一节 →";
    const illuminated={
      ".workload":target,
      ".matrix-toolbar":target.closest(".process-view"),
      "#code-caption":target.closest(".implementation"),
      "#solution":target.closest(".results-panel")
    };
    const spotsForPage=[guide,illuminated[selector]||target];
    if(selector===".replay-position")spotsForPage.push(document.querySelector(".replay-toolbar"),document.querySelector(".step-card"));
    setHighlights(spotsForPage);
    if(scroll){
      guide.scrollIntoView({block:"center"});
      picker.focus({preventScroll:true});
    }
  }
  function close(focus){
    setHighlights([]);guide.hidden=true;target?.classList.remove("tour-target");
    toggle.textContent="电子讲座模式";toggle.setAttribute("aria-expanded","false");
    if(focus)toggle.focus({preventScroll:true});
  }
  function enter(){
    if(location.hash==="#experiment")display(0,false);
    else close(false);
  }
  toggle.onclick=()=>{
    if(location.hash!=="#experiment"){location.hash="experiment";return}
    if(guide.hidden)display(0,true);else close(true);
  };
  el("lecture-close").onclick=()=>close(true);
  el("lecture-prev").onclick=()=>display(page-1,true);
  el("lecture-next").onclick=()=>page===activeTrack.length-1?close(true):display(page+1,true);
  picker.onchange=()=>display(Number(picker.value),true);
  document.addEventListener("experiment-mode",()=>queueMicrotask(()=>{
    if(!guide.hidden && location.hash==="#experiment")display(activeTrack===(el("effect-panel").hidden?experiment:effects)?page:0,false);
  }));
  document.addEventListener("keydown",e=>{
    if(e.defaultPrevented||e.altKey||e.ctrlKey||e.metaKey||location.hash!=="#experiment")return;
    if(e.key==="Escape"&&!guide.hidden){e.preventDefault();close(true);return}
    if(e.target.closest?.("input,select,textarea") && !(e.target===picker && ["PageDown","PageUp"].includes(e.key)))return;
    if(!guide.hidden && ["PageDown","PageUp"].includes(e.key)){
      e.preventDefault();display(page+(e.key==="PageDown"?1:-1),true);
    }else if(!el("lesson-workbench").hidden && ["ArrowRight","ArrowLeft"].includes(e.key)){
      e.preventDefault();el(e.key==="ArrowRight"?"next":"prev").click();
    }else if(!el("lesson-workbench").hidden && e.code==="Space"&&!e.target.closest("button,a,summary")){
      e.preventDefault();el(timer?"pause":"play").click();
    }
  });
  window.addEventListener("hashchange",enter);
  enter();
})();
