"use strict";

const classicAlgorithms = {
  FCFS: {name:"先来先服务", group:"基础算法", kind:"非抢占", scene:"convoy",
    rule:"按进入就绪队列的先后派发，运行到本段结束或主动阻塞。",
    tradeoff:"实现简单。长任务占住 CPU 时，后到的短任务可能一起排长队，形成车队效应。",
    question:"先到的长作业 A 会让后到的短作业 B 晚几拍首次运行？",
    code:"next = readyQueue[0]"},
  SJF: {name:"短作业优先", group:"基础算法", kind:"非抢占", scene:"convoy",
    rule:"CPU 空闲时，从就绪进程中挑选下一段 CPU 需求最短的一项。",
    tradeoff:"当所有作业同时到达且服务时间已知时，缩短平均等待。执行时间通常须估计，连续到达的短作业也可能让长作业久等。",
    question:"A 正在运行时 B 到达，SJF 会立即交换它们吗？",
    code:"next = min(readyQueue, remainingBurst)"},
  SRTF: {name:"最短剩余时间优先", group:"基础算法", kind:"抢占", scene:"convoy",
    rule:"比较当前 CPU 段的剩余长度。更短的就绪进程可以抢占，剩余时间相同则继续当前进程。",
    tradeoff:"短任务到来时可更快开始，可能增加上下文切换。实验直接使用已知段长。",
    question:"B 到达时，A 还要运行几拍？在相等时是否抢占？",
    code:"if (bestReady.left < running.left) preempt()"},
  HRRN: {name:"高响应比优先", group:"基础算法", kind:"非抢占", scene:"waiting",
    rule:"取响应比 R 最大者。响应比是 W 与 S 之和除以 S，其中 W 是当前连续就绪等待，S 是下一段 CPU 服务量。",
    tradeoff:"等待会抬高响应比，兼顾短作业与久候作业。每次派发前需要重算。",
    question:"在 A 完成时，长作业 B 累积的等待能让它超过后到的短作业吗？",
    code:"next = max(readyQueue, (wait + burst) / burst)"},
  PRIO: {name:"非抢占优先级", group:"基础算法", kind:"非抢占", scene:"mixed",
    rule:"CPU 空闲时派发优先级最高的进程。本实验用较小的数字表示较高优先级。",
    tradeoff:"高优先级能在下次派发时先运行。持续到来的高优先级工作可能让低优先级进程饥饿。",
    question:"高优先级 B 到来后，什么时刻才能获得 CPU？",
    code:"next = min(readyQueue, priority)"},
  PPRIO: {name:"抢占式优先级", group:"基础算法", kind:"抢占", scene:"mixed",
    rule:"更高优先级的就绪进程可抢占当前进程。数字相同时保留当前进程。",
    tradeoff:"适合要求迅速运行的高优先级工作。老化可以缓解长期低优先级等待。",
    question:"将 B 的优先级调到与 A 相同，再观察它到达时是否抢占。",
    code:"if (bestReady.priority < running.priority) preempt()"},
  RR: {name:"时间片轮转", group:"队列与公平", kind:"片满抢占", scene:"mixed",
    rule:"就绪队列按 FIFO 取首。用完时间片仍可运行的进程回到队尾。",
    tradeoff:"缩短时间片通常能改善交互响应，同时增加切换频率。时间片足够长时，行为接近 FCFS。",
    question:"把时间片从 2 改到 4，短作业的首次响应和派发次数怎样变化？",
    code:"next = readyQueue.shift(); if (sliceExpired) readyQueue.push(running)"},
  MLQ: {name:"多级队列", group:"队列与公平", kind:"跨队列抢占", scene:"mixed",
    rule:"前台 Q0 用 RR，后台 Q1 用 FCFS。队列固定，前台可抢占后台，后台恢复时保留本队列位置。",
    tradeoff:"可明确定义不同类型进程的服务规则。严格优先的上层队列在高压时可能让下层久候。",
    question:"前台 B 到达后会不会打断后台 A？A 恢复后在后台队列的哪个位置？",
    code:"next = foreground.length ? roundRobin(foreground) : background[0]"},
  MLFQ: {name:"多级反馈队列", group:"队列与公平", kind:"动态提升与降级", scene:"mixed",
    rule:"新进程进入 Q0，同层轮转。用完本层 CPU 配额就降级，最底层继续轮转；周期性提升回 Q0。",
    tradeoff:"根据已观察的 CPU 使用行为区分交互任务和长计算任务。层数、配额和提升周期影响取舍。",
    question:"长作业在哪一拍降级？短作业到达后，下层作业剩余配额是否保留？",
    code:"if (spent === quota[level]) { level = Math.min(2, level + 1); spent = 0; }"},
  LOTTERY: {name:"彩票调度", group:"队列与公平", kind:"片满抽签", scene:"share",
    rule:"每次派发按票数抽签，进程的中奖概率等于它的票数除以当前就绪总票数。",
    tradeoff:"票数可表达期望的 CPU 份额，短时间内实际份额会波动。本实验固定随机种子，便于复现。",
    question:"在三个进程都还可运行的前几轮，实际获派次数是否精确符合票数比例？",
    code:"ticket = draw(1, totalTickets); next = ownerOf(ticket)"},
  EDF: {name:"最早截止时间优先", group:"实时调度", kind:"抢占", scene:"periodic",
    rule:"按作业的绝对截止时刻排序。截止更早的就绪作业可抢占当前作业。",
    tradeoff:"优先级随作业的截止时刻变化。过载时仍会错过期限，应直接检查失约。",
    question:"周期较长的 B 是否会在某一拍优先于周期较短的 A？",
    code:"if (bestReady.deadline < running.deadline) preempt()"},
  RM: {name:"速率单调调度", group:"实时调度", kind:"固定优先级抢占", scene:"periodic",
    rule:"周期越短的任务优先级越高。同一周期任务每次释放的作业使用同一优先级。",
    tradeoff:"适合规则明确的周期任务。教材中的可调度性界限依赖单核、可抢占、独立任务等前提。",
    question:"与 EDF 使用同一批周期作业，哪一个作业在截止时仍未完成？",
    code:"if (bestReady.period < running.period) preempt()"}
};

const classicExamples = {
  mixed: {name:"混合负载 · 计算、I/O 与优先级", processes:[
    {id:"A",arrival:0,bursts:[9],urgent:0,priority:3,queue:1},
    {id:"B",arrival:3,bursts:[2,3,2],urgent:0,priority:0,queue:0},
    {id:"C",arrival:4,bursts:[3],urgent:0,priority:1,queue:0},
    {id:"D",arrival:6,bursts:[4],urgent:0,priority:2,queue:1}
  ]},
  convoy: {name:"长作业在先 · 短作业陆续到达", processes:[
    {id:"A",arrival:0,bursts:[8],urgent:0},
    {id:"B",arrival:1,bursts:[2],urgent:0},
    {id:"C",arrival:2,bursts:[5],urgent:0},
    {id:"D",arrival:3,bursts:[1],urgent:0}
  ]},
  waiting: {name:"等得够久 · 高响应比手算", processes:[
    {id:"A",arrival:0,bursts:[8],urgent:0},
    {id:"B",arrival:1,bursts:[5],urgent:0},
    {id:"C",arrival:2,bursts:[6],urgent:0},
    {id:"D",arrival:7,bursts:[2],urgent:0}
  ]},
  share: {name:"CPU 份额 · 票数 6 / 3 / 1", processes:[6,3,1].map((tickets,index) =>
    ({id:"P"+(index+1),arrival:0,bursts:[16],urgent:0,tickets}))},
  periodic: {name:"周期作业 · 截止时刻等于下次释放", processes:[
    {task:"A",period:5,cpu:2,count:3}, {task:"B",period:7,cpu:4,count:2}
  ].flatMap(({task,period,cpu,count})=>Array.from({length:count},(_,job)=>({
    id:task+(job+1),arrival:job*period,bursts:[cpu],urgent:0,period,deadline:(job+1)*period
  })))}
};
