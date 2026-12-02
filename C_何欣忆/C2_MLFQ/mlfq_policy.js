/*
 * C2 经典 MLFQ 派发策略（何欣忆 / C 组）
 *
 * 交给韩云倩接入 A2 单核引擎。职责边界：本模块只管层级、配额、队列与选人；
 * 时钟推进、CPU/I/O 段结算、进程状态由引擎负责。策略不读取剩余段长。
 *
 * 规则：Q0/Q1/Q2 配额 2/4/8；累计层内配额满额才降级；高层就绪可抢占，
 *       被抢占者回本层队首且保留剩余配额；默认每 20 tick 提升；I/O 唤醒
 *       保留层级与配额；同层 FIFO。
 *
 * 引擎调用时序（与工作台事件顺序一致）：
 *   tick 开始          -> maybeBoost(t)
 *   同刻到达/唤醒      -> onArrival(pid) / onWakeup(pid) -> pick(runningPid, '空闲派发')
 *   一个 CPU tick 结束 -> onCpuTick(pid)
 *       yield=true     -> onDeschedule(pid) -> pick(null, '片满重选')
 *       完成            -> onFinish(pid) -> pick(null, '执行完毕')
 *       阻塞            -> onBlock(pid)  -> pick(null, '阻塞让出')
 *   pick 返回 null 表示当前无就绪任务，引擎可让 CPU 空闲。
 */

'use strict';

const SLICES = [2, 4, 8];

function createPolicy(options) {
  const opts = options || {};
  const boostEnabled = opts.boost !== false;
  const boostPeriod = opts.boostPeriod || 20;

  const meta = new Map();      // pid -> { level, quotaUsed }
  const queues = [[], [], []]; // 每层 pid 数组，FIFO
  let seqCounter = 0;

  function ensure(pid) {
    if (!meta.has(pid)) meta.set(pid, { level: 0, quotaUsed: 0, seq: seqCounter++ });
    return meta.get(pid);
  }

  function pushTail(pid, level) {
    const m = ensure(pid);
    m.level = level;
    queues[level].push(pid);
  }

  function removeFromQueues(pid) {
    for (const q of queues) {
      const i = q.indexOf(pid);
      if (i !== -1) q.splice(i, 1);
    }
  }

  function onArrival(pid) {
    removeFromQueues(pid);
    const m = ensure(pid);
    m.level = 0;
    m.quotaUsed = 0;
    queues[0].push(pid);
  }

  function onWakeup(pid) {
    removeFromQueues(pid);
    const m = ensure(pid);
    let lvl = m.level;
    if (m.quotaUsed >= SLICES[lvl] && lvl < 2) {
      lvl += 1;
      m.quotaUsed = 0;
    }
    queues[lvl].push(pid);
  }

  function onBlock(pid) {
    // 保留层级与剩余配额；仅从就绪队列移除（若曾在队列中）
    removeFromQueues(pid);
  }

  function onFinish(pid) {
    removeFromQueues(pid);
    meta.delete(pid);
  }

  function onDeschedule(pid) {
    // 片满降级或片满重选后回队尾；层级与 quotaUsed 已由 onCpuTick 更新
    removeFromQueues(pid);
    pushTail(pid, ensure(pid).level);
  }

  function onCpuTick(pid) {
    const m = ensure(pid);
    m.quotaUsed += 1;
    if (m.quotaUsed >= SLICES[m.level]) {
      if (m.level < 2) {
        m.level += 1;
        m.quotaUsed = 0;
      } else {
        m.quotaUsed = 0; // Q2 不降级，回 Q2 队尾
      }
      return { yield: true, level: m.level, reason: '片满重选' };
    }
    return { yield: false, level: m.level, quotaUsed: m.quotaUsed };
  }

  function maybeBoost(t) {
    if (!boostEnabled || t === 0 || t % boostPeriod !== 0) return false;
    const all = [];
    for (const q of queues) all.push(...q);
    all.sort((a, b) => ensure(a).seq - ensure(b).seq);
    queues[0] = all;
    queues[1] = [];
    queues[2] = [];
    for (const pid of all) {
      const m = ensure(pid);
      m.level = 0;
      m.quotaUsed = 0;
    }
    // 运行中的进程不在队列内，直接清零其层级与配额
    for (const [pid, m] of meta) {
      if (queues[0].indexOf(pid) === -1 && queues[1].indexOf(pid) === -1 && queues[2].indexOf(pid) === -1) {
        m.level = 0;
        m.quotaUsed = 0;
      }
    }
    return true;
  }

  function highestReady() {
    for (let i = 0; i < 3; i++) if (queues[i].length) return i;
    return null;
  }

  function pick(runningPid, reason) {
    const hr = highestReady();
    if (hr === null || (runningPid != null && hr >= ensure(runningPid).level)) return null;
    const next = queues[hr].shift();

    const result = { pid: next, reason: reason || '空闲派发', level: hr };

    if (runningPid && runningPid !== next) {
      const runningLevel = ensure(runningPid).level;
      if (hr < runningLevel) {
        // 高层抢占：被抢占者回本层队首，保留剩余配额
        const m = ensure(runningPid);
        result.preempted = runningPid;
        result.preemptedLevel = runningLevel;
        result.preemptedQuotaLeft = SLICES[runningLevel] - m.quotaUsed;
        queues[runningLevel].unshift(runningPid);
        result.reason = '高层抢占';
      }
    }
    return result;
  }

  function snapshot() {
    return {
      Q0: queues[0].slice(),
      Q1: queues[1].slice(),
      Q2: queues[2].slice(),
      meta: Array.from(meta, function(entry) {
        return { pid: entry[0], level: entry[1].level, quotaUsed: entry[1].quotaUsed };
      })
    };
  }

  function info(pid) {
    const m = meta.get(pid);
    return m ? { level: m.level, quotaUsed: m.quotaUsed, quotaLeft: SLICES[m.level] - m.quotaUsed } : null;
  }

  return {
    onArrival, onWakeup, onBlock, onFinish, onDeschedule,
    onCpuTick, maybeBoost, pick, snapshot, info
  };
}

if (typeof module !== 'undefined' && module.exports) {
  module.exports = { createPolicy, SLICES };
}
