# 第七阶段 · 候选版本验收

**2026-12-13，候选代码通过本地双卡模拟技术检查。** 本次验收对象为 [PR #32](https://github.com/108Rocket/LabQueue/pull/32) 合入后的 [main @ de6bafd](https://github.com/108Rocket/LabQueue/commit/de6bafdae0c833b675eea6ca55d529a37674182f)。合并提交与 PR 最终提交 `0fbd21c` 的文件树一致。本记录由 Codex 执行自动化检查后整理。组员复核和最终交付分别在[课程进度表](../../course-closeout-status.md)跟踪。

## F15 技术验收

| 核对内容 | 实测结果 | 证据 |
| --- | --- | --- |
| Python 全量 | 346 项通过，0 失败、0 跳过。派发 191、提交 72、取消 71、崩溃重放 12，耗时 242.95 秒 | [摘要](pytest.txt) · [逐项结果](pytest.xml) |
| 页面全量 | Node 119 项通过，0 跳过，包含回队异常展示的 24 条路径 | [用例及结果](node.txt) |
| NFR-01 故障恢复 | 全量中 8 个进程场景和 4 个计数器对照通过。另核对原 8 例的重复启动、同卡租约重叠、取消后启动计数，均为 0 | [当前测试](../../../tests/test_crash_replay.py) · [历史逐例记录](../../../_bmad-output/implementation-artifacts/story-4-6-crash-replay.jsonl) |
| NFR-02 本人权限 | 全量中的 `test_nfr02_read_and_cancel_matrix` 12 组通过，检查本人读取及取消、非本人拒绝和写入状态 | [权限用例](../../../tests/test_cancellations.py) · [逐项结果](pytest.xml) |
| 安装及启动 | 安装、Ruff、环境检查通过。临时库的登录、提交、列表、详情及重启后回执核对通过 | [安装摘录](installation-excerpt.txt) · [本地 HTTP 输出](http.txt) · [复跑输出及退出码](recheck.txt) |

测试使用合成账号，真实 GPU 监测及执行关闭。NFR 专项属于全量测试，不重复累加。F1-D1 的等待原因和 D2 的查询可用性仍有限制，见[延期风险补查](risk-check.md)。回队事务提交时强制退出的扩展验证仍待完成。

### 环境与复跑

Windows、Python 3.12.15、uv 0.13.0、Node 24.18.0、npm 11.16.0、BMAD 6.12.1。Python 全量在合并后工作区执行。另用相同提交的 Git 归档解压到独立目录，运行完整安装、环境检查、Ruff、页面全量和使用入口验证。安装使用了本机缓存。BMAD 安装刷新了副本内六份工具文件，产品源码、测试和依赖锁与归档一致。

在包含本验收包的交付版本独立副本根目录运行。下列命令使用 PowerShell。若终端找不到 `python`，与本次相同，使用脚本的 `-PythonCommand` 参数传入本机 Python 解释器完整路径。安装时 uv 跨盘复制，npm 提示 glob 11.1.0 已弃用，Python 测试保留 Starlette/httpx 弃用警告。未修改锁定版本。

```powershell
.\scripts\bootstrap.ps1
.\.tools\python\bin\uv.exe run --locked python scripts/check_env.py
.\.tools\python\bin\uv.exe run --locked python scripts/check_install.py
.\.tools\python\bin\uv.exe run --locked ruff check .
.\.tools\python\bin\uv.exe run --locked pytest -q --tb=short --junitxml="$env:TEMP\labqueue-replay.xml"
node --test --test-reporter=spec tests/submission_page.test.cjs tests/tasks_page.test.cjs
```

XML 生成在临时目录，不覆盖归档。重跑时用例名称与结果可比较，时间、机器信息及耗时会变化。安装检查脚本仅验证单账号登录、提交、列表、详情和队首。双账号、取消和重启由下方脚本单独验证。

### 复跑 HTTP、浏览器及回队检查

[扩展检查](check_live.py)生成临时密码和数据库，在回环地址随机端口启动模拟服务，验证两个账号的队位、权限和取消。停止服务后用同一数据库重启并核对回执。单独运行时只检查 HTTP。添加 `--chrome` 会再启用一个新库并调用[浏览器驱动](F16.cjs)，需要本机已安装 Google Chrome。下面把 Playwright Core 安装在独立的临时目录，项目依赖锁保持不变。

```powershell
$uv = ".\.tools\python\bin\uv.exe"
$dir = "docs/closeout/acceptance-de6bafd"
& $uv run --locked python "$dir/check_risk.py"
$pw = Join-Path $env:TEMP ("labqueue-ui-" + [guid]::NewGuid())
npm install --prefix "$pw" --no-save --no-package-lock playwright-core@1.62.1
$env:NODE_PATH = Join-Path $pw "node_modules"
& $uv run --locked python "$dir/check_live.py" --chrome
```

复审后使用已有的独立 Playwright 安装复跑。见[五组命令的标准输出和退出码](recheck.txt)，每组退出码均为 0。Starlette 弃用提示来自标准错误流。浏览器应输出 `PASS 24 UI views with fixture data`，并通过真实本地服务的键盘取消检查。新截图随临时目录清理，原截图保持不变。两项全量测试沿用候选实测结果，补查未重复计数。

## F16 浏览器与使用入口

从 `660f19d` 到 `de6bafd`，使用路径涉及的变更为 3 个生产文件、5 个测试文件和使用指南。启动脚本、项目配置与依赖锁没有变化。使用 Chrome 158.0.8127.109 和独立安装的 Playwright Core 1.62.1 进行自动化检查。以下观测与[成员人工走查](../../ux-review/manual-2026-12-12/README.md)及 [A3 焦点观察](../../ux-review/a3-2026-12-13/README.md)分开记录。

1. **本地服务。** 两个独立浏览器上下文登录合成账号，先后提交任务，确认本人列表和全局队位 1、2。按 Enter 确认取消 A，状态获得焦点。刷新 B 后队位前移至 1，B 打开 A 的详情未看到其内容。[队位截图](F16-queue.png)
2. **接口快照回放。** 使用[模拟器脚本](../../../tests/requeue_snapshots.py)生成响应，在浏览器内替换任务查询结果。两种回滚和另卡保留的两种回队结果，分别组合三种监测异常和两个页面，共 24 条路径通过。核对结束后监测异常仍可见。监测恢复后异常提示消失，原卡保留说明只出现一次。[详情截图](F16-retained.png) · [浏览器记录](browser.txt)
3. **交付边界。** “正在核对回队结果”说明系统仍在确认一次操作，不能据此推断本人任务刚完成回队。[UX-02 独立回队提示](../ux02-decision.md)保持延期。这里验证了键盘取消后的焦点，旧列表链接隐藏时的焦点改善仍待处理。

## F17 课程产物与可追溯性

| 课程产物 | 可核对的对象 |
| --- | --- |
| [产品简报](../../../_bmad-output/planning-artifacts/product-brief.md) | [真实经历及试用反馈](../user-feedback.md)，未调查用户采用率 |
| [PRD](../../../_bmad-output/planning-artifacts/PRD.md) | 两项可测 NFR 和四个模拟验收门槛 |
| [架构](../../../_bmad-output/planning-artifacts/architecture.md) | AD-1 至 AD-8，共 8 项 |
| [Epic 与 Story](../../../_bmad-output/planning-artifacts/epics.md) | 4 个 Epic，共 16 份已完成故事卡 |
| [项目上下文](../../../_bmad-output/project-context.md) | 13 条规则及真实运行限制 |
| [Sprint](../../../_bmad-output/implementation-artifacts/sprint-status.yaml) | 截至候选版本有 33 次文件提交，可追溯两阶段实施。两轮 Sprint 的独立计划及结项记录不完整 |
| [源码](../../../src/labqueue/app.py)及[测试](../../../tests/test_dispatch.py) | F15 与 F16 的测试记录见上文 |
| [决策日志](../../../decision-log.md) | 17 条五要素记录，含 6 项实质修改，见[来源与局限](../../decision-evidence-early.md) |
| [项目复盘](../../../retrospective.md) | [实验 A 五项指标](../experiment-a-results.md)及样本、工时局限 |
| [README](../../../README.md) | 启动、分工及 AI 声明。Clever 与 108Rocket 仍有[未核实配置](../contributors/README.md#尚待核实) |

重新核对实验 A 清单 41 项、人工走查 16 张截图、A3 的 5 张截图，SHA-256 全部一致。原 PRD 验证报告改引仓库内的需求决策依据。历史故事卡和交接回执中的 20 处私人会话链接改引对应 PR、文件变更或成员声明。公开材料可核对实际交付，不提供私人会话全文。历史初稿和首交快照的状态以当时记录为准。[实验 A 锁文件说明](../experiment-a-verification.md#首交依赖锁文件)提供冻结材料中失效相对路径的替代入口，未改首交文件。

## 独立复审与修正

2026-12-13，独立 Codex 会话「复审 LabQueue 最终验收归档」只读核对 22 份修改和当时新增的 11 份材料。未发现新增技术阻塞，建议修正三项问题后再合并。该次复审核对了结果、源码、哈希及公开入口，未另跑全量测试，未代替组员签收。

| 编号 | 修正和验证 |
| --- | --- |
| P1-01 | [区分 D2 两条路径](risk-check.md)，补跑回滚后独立清除回执丢失。两页返回 503，新增领取仍被拒绝，重试后恢复。 |
| P1-02 | 补入实际浏览器驱动、可复跑的服务和故障脚本、JUnit XML 命令及[定向检查输出](recheck.txt)。 |
| P1-03 | [课程索引](../../course-requirements.md)及[交付核对](../final-delivery.md)按 Git 历史区分两阶段实施与两轮 Sprint 原始记录。 |

实验 A 和历史截图无改动。Clever 的确切模型、108Rocket 其他阶段的使用范围仍待本人确认。原分工的领取、签收与课程声明分开记录，见[进度表](../../course-closeout-status.md)。

## 归档说明

原始测试输出仅清理了本机路径、主机名和行尾空白，JUnit XML 另作缩进。安装仅摘录版本、关键结果和警告。浏览器截图为自动化观测原件。文件校验见 [SHA256SUMS](SHA256SUMS)。本目录未打包机器环境、账号密码、数据库或完整会话。后续若仅更改交付文档，须核对交付版本与候选的代码差异。若运行文件发生变化，补验受影响的检查后再登记最终版本。
