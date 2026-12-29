# `browser-float-layout-clear-22793` (ClawHunt Order #22793 · Bid #93482)

**选题**：《左右浮动环绕和 `clear`，推进到最近释放边界，避免丢失、循环与重叠》（B6 Feature Implementation · 浏览器引擎 · 专家 · `#13780`）  
**运行环境**：Python 3.12 纯标准库离线 Harbor v1.0 工程（`network = false`），Linux & Docker 离线复验。

## 仓库结构
- `task.toml`, `instruction.md`, `task.md`: 完整规范（覆盖左右浮动排除区间、异高双侧浮动下同段逐行文字绕排、`start/end/text/baseline/available_interval`、严格字符守恒、最近释放边界推进、`clear: left/right/both/none`、空段/超宽字/边界接触、BFC 避让与父容器高度包裹）
- `environment/Dockerfile`, `ENVIRONMENT.md`: 离线 `python:3.12-slim` 容器
- `starter/`: 仅含普通块与无浮动段落排版的起始工程 `engine.py`、`sample.json`、`SEED.txt` 与 8 项基线测试 `test_base.py`
- `solution/`: 规范对齐参考解 `engine.py`、20 项自测 `test.py`、`answer.patch`、`solve.sh`、`notes.md`
- `tests/`: 独立整数网格占用模型与不变量 Oracle (`oracle.py`，输出首个冲突行与可读 ASCII 布局对照图)、44 项隐藏评测场景 (`cases.py`)、10 项语义变异体 (`mutation.json`，含边界差一、错误清除、零宽停滞三项必选故障对照)、四维可执行 Rubric 与 9 项阻断评测器 (`runner.py`)、Harbor 入口 (`test.sh`)
- `RUBRIC.md`, `BLOCKING.md`, `SOURCES.md`, `verify.py`, `SHA256SUMS`
- `evidence/`: 宿主机 + 离线 Docker 容器双对照及 10/10 变异测试实跑日志

## 一键复现命令
```bash
python3 verify.py --all --report-out evidence/report.json
bash tests/test.sh solution
sha256sum -c SHA256SUMS
```
