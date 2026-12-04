# B2：加权派发与久候保护

本目录集中存放 B2 的规则说明、派发实现和核对测试，便于与 A1 接口及 C 组场景互查。

| 文件 | 内容 |
|---|---|
| `B2_验收说明.md` | 规则、A1 字段接口、返回结构、验收用例和测试记录 |
| `dispatch.py` | 加权派发与 8 tick 久候保护实现 |
| `test_dispatch.py` | 空队列、单候选、评分派发、平分和保护选择测试 |
| `test_dispatch_boundaries.py` | 7/8/9 tick、I/O 唤醒、保护开关及输入边界测试 |
| `MANIFEST.sha256` | 本目录交付文件的 SHA-256 清单 |

评分函数和 B2 派发继续通过 `src/b_sched` 提供给 A 组：

```python
from b_sched import choose_weighted

decision = choose_weighted(candidates, {"weight": 0.6, "protection": True})
```

B2 使用 B1 的 `scoring.py`，评分公式只维护一份实现。运行全部 B 组测试的命令见 [B1 README](../B1_评分规则与手算轨迹/README.md)。

## B2 交付内容

1. **算法实现**：`dispatch.py` 实现加权派发、同分裁决、8 tick 久候保护和保护开关。
2. **A 组调用接口**：通过 `src/b_sched` 的 `choose_weighted(candidates, config)` 调用；候选字段、返回值和接入约定见 `B2_验收说明.md`。
3. **测试与验收**：`test_dispatch.py` 有 6 项功能测试，`test_dispatch_boundaries.py` 有 7 项边界测试；B 组全部 20 项测试均通过。
4. **复查资料**：`B2_验收说明.md` 记录规则、验收用例和运行方式，`MANIFEST.sha256` 用于核对本目录文件。
