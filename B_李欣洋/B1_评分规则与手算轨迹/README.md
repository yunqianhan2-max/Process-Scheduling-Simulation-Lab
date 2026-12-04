# B1：评分规则与手算轨迹

本目录集中存放 B1 的规则说明、手算轨迹、评分实现和核对测试，便于逐项检查。

| 文件 | 内容 |
|---|---|
| `B1_验收说明.md` | 评分公式、手算过程、时刻 7 事件标记、A1 接口字段和 C1 交叉核对结论 |
| `scoring.py` | B1 评分实现；B2 派发模块也复用此实现 |
| `test_scoring.py` | 工作台课堂样例的评分核对 |
| `test_scoring_boundaries.py` | 权重端点、等待封顶和非法输入边界 |
| `MANIFEST.sha256` | 本目录交付文件的 SHA-256 清单 |

对外调用入口仍为 `src/b_sched`：

```python
from b_sched import score_candidate

score = score_candidate(urgency=1, cumulative_ready_wait=0, weight=0.6)
```

从仓库根目录运行 B 组全部测试：

```powershell
$env:PYTHONPATH = (Join-Path (Get-Location) 'src')
python -m unittest discover -s B_李欣洋 -p "test_*.py" -v
```

与 C1 的独立核对记录见 [交叉核对_B1_C1.md](../../C_何欣忆/C1_负载设计/交叉核对_B1_C1.md)。
