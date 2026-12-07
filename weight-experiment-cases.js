"use strict";

// C1 cases.json, with the process fields mapped to the offline browser engine.
// B4 frozen_config.json from commit 6b72d16.
const WeightExperimentCases = {
  official: {"weight":0.42859904384739983,"version":"B4-20261206-PSO-20261212"},
  seeds: {"train":20261202,"holdout":20261203},
  train: [
    {id: "T_mixed", title: "长短混合（训练）", processes: [
      {"id":"P1","arrival":0,"urgent":0,"bursts":[10]},
      {"id":"P2","arrival":1,"urgent":0,"bursts":[2]},
      {"id":"P3","arrival":3,"urgent":1,"bursts":[2]},
      {"id":"P4","arrival":4,"urgent":0,"bursts":[3]}
    ]},
    {id: "T_burst", title: "急单突发（训练）", processes: [
      {"id":"P1","arrival":0,"urgent":0,"bursts":[9]},
      {"id":"P2","arrival":0,"urgent":0,"bursts":[7]},
      {"id":"P3","arrival":2,"urgent":1,"bursts":[2]},
      {"id":"P4","arrival":3,"urgent":1,"bursts":[2]},
      {"id":"P5","arrival":4,"urgent":1,"bursts":[2]},
      {"id":"P6","arrival":6,"urgent":0,"bursts":[4]}
    ]},
    {id: "T_io", title: "I/O 唤醒（训练）", processes: [
      {"id":"P1","arrival":0,"urgent":0,"bursts":[2,2,2]},
      {"id":"P2","arrival":1,"urgent":1,"bursts":[3]},
      {"id":"P3","arrival":2,"urgent":0,"bursts":[3]},
      {"id":"P4","arrival":5,"urgent":0,"bursts":[2]}
    ]},
    {id: "T_pressure", title: "持续高压（训练）", processes: [
      {"id":"P1","arrival":0,"urgent":0,"bursts":[14]},
      {"id":"P2","arrival":0,"urgent":0,"bursts":[14]},
      {"id":"P3","arrival":1,"urgent":1,"bursts":[2]},
      {"id":"P4","arrival":3,"urgent":1,"bursts":[2]},
      {"id":"P5","arrival":5,"urgent":1,"bursts":[2]},
      {"id":"P6","arrival":7,"urgent":1,"bursts":[2]},
      {"id":"P7","arrival":9,"urgent":1,"bursts":[2]}
    ]}
  ],
  holdout: [
    {id: "H_mixed", title: "长短混合（留出）", processes: [
      {"id":"P1","arrival":0,"urgent":0,"bursts":[8]},
      {"id":"P2","arrival":2,"urgent":0,"bursts":[3]},
      {"id":"P3","arrival":2,"urgent":1,"bursts":[2]},
      {"id":"P4","arrival":5,"urgent":0,"bursts":[4]},
      {"id":"P5","arrival":7,"urgent":1,"bursts":[1]}
    ]},
    {id: "H_burst", title: "急单突发（留出）", processes: [
      {"id":"P1","arrival":0,"urgent":0,"bursts":[11]},
      {"id":"P2","arrival":1,"urgent":0,"bursts":[6]},
      {"id":"P3","arrival":3,"urgent":1,"bursts":[2]},
      {"id":"P4","arrival":4,"urgent":1,"bursts":[2]},
      {"id":"P5","arrival":5,"urgent":1,"bursts":[2]},
      {"id":"P6","arrival":6,"urgent":1,"bursts":[2]}
    ]},
    {id: "H_io", title: "I/O 唤醒（留出）", processes: [
      {"id":"P1","arrival":0,"urgent":0,"bursts":[2,3,2]},
      {"id":"P2","arrival":1,"urgent":1,"bursts":[4]},
      {"id":"P3","arrival":3,"urgent":0,"bursts":[2]},
      {"id":"P4","arrival":6,"urgent":1,"bursts":[2]}
    ]},
    {id: "H_pressure", title: "持续高压（留出）", processes: [
      {"id":"P1","arrival":0,"urgent":0,"bursts":[16]},
      {"id":"P2","arrival":1,"urgent":0,"bursts":[13]},
      {"id":"P3","arrival":1,"urgent":1,"bursts":[2]},
      {"id":"P4","arrival":3,"urgent":1,"bursts":[2]},
      {"id":"P5","arrival":5,"urgent":1,"bursts":[2]},
      {"id":"P6","arrival":7,"urgent":1,"bursts":[2]},
      {"id":"P7","arrival":9,"urgent":1,"bursts":[2]},
      {"id":"P8","arrival":11,"urgent":1,"bursts":[2]}
    ]}
  ]
};

if (typeof module !== "undefined") module.exports = WeightExperimentCases;
