# LabQueue · 课程交付核对

2026-12-10。以课程 PPT 第 33、34、38 页和小组已确认的交付范围为准。GitHub 仓库为交付入口，范围包括双卡模拟与实验 A。教师签核、真实 GPU 部署、录屏及实验 B 的交付范围见[课程要求](../course-requirements.md)。

## 十类产物

| PPT 产物 | 仓库证据 | 本轮核对 |
| --- | --- | --- |
| 产品简报 | [产品简报](../../_bmad-output/planning-artifacts/product-brief.md) | 有实际排队经历、目标用户、首版边界、成功标准及排除范围。研究生采用率和等待频率仍缺额外调查。 |
| PRD | [PRD](../../_bmad-output/planning-artifacts/PRD.md) | 有编号 FR、两项带阈值和取证方法的 NFR，并明确首版范围外。 |
| 架构与 ADR | [架构](../../_bmad-output/planning-artifacts/architecture.md) | AD-1 至 AD-8 逐条写明方案、绑定需求、一致性风险与否决理由。 |
| Epic、Story | [工作拆分](../../_bmad-output/planning-artifacts/epics.md) | 4 个 Epic、16 个 Story，每项连接独立或联调验收，验收覆盖见综合验证。 |
| 项目上下文 | [项目上下文](../../_bmad-output/project-context.md) | 有版本与 13 条实现、验证规则，覆盖事务、权限和队列一致性。 |
| Sprint 跟踪 | [Sprint](../../_bmad-output/implementation-artifacts/sprint-status.yaml) | 31 次路径提交，16 个 Story 标记完成。两轮实现可按 PR 追溯，各轮计划容量及教师签收记录缺失。 |
| 源码、测试 | [启动与检查](../../README.md#检查) · [综合验收](../clever-acceptance.md) | NFR-01 和 NFR-02 有对应测试和测量证据。最终候选使用同一实现和锁文件复跑验证。 |
| 决策日志 | [日志](../../decision-log.md) · [下方核对](#决策核对) | 可定位 17 项不同的决策，其中 6 项有明确的人工实质修改记录。 |
| 复盘 | [复盘](../../retrospective.md) · [实验 A 结果](experiment-a-results.md) | 已写入首交轮数、共同首审、规则与 ADR 差异。Y 的复验结果另记。 |
| README | [README](../../README.md) · [使用指南](../user-guide.md) | 提供启动、复现、分工、AI 工具与用途。模型仅按有证据的会话或声明记录。课程登记信息以实际提交为准。 |

## 决策核对

D-001 至 D-011 对应 11 个编号的原判断。D-001 的全局 FIFO 选择与 D-003 的持久排序键是两个先后发生的决定。下列 6 项按触发和实际改动单列，同一改动引用多个来源时只计一次。初始化约束、模板与仅有代理建议的条目不计。

| 人工实质修改 | 被修改的建议或实现 | 后续证据 |
| --- | --- | --- |
| M2 UX Q3 | 将取消未确认限定为已有取消请求 | [PR #2 人工评审](https://github.com/108Rocket/LabQueue/pull/2#issuecomment-7009392929) |
| Story 3.2 独立复审退回 | 取消恢复故障由延期改为当轮隔离并持续阻断不安全派发 | [故事卡](../../_bmad-output/implementation-artifacts/spec-3-2-裁决已领取任务的取消与启动竞争.md) |
| Story 3.2 第二个失败窗口 | 增加服务实例互斥，覆盖写锁释放后的失败处理窗口 | [原判断](../../decision-log.md#c2f5011-的失败关闭窗口) |
| Story 3.3 双卡隔离 | 用双卡独立取证替代单笔覆盖，逐领取持久隔离 | [故事卡](../../_bmad-output/implementation-artifacts/spec-3-3-启动事实未知时保留原卡.md) |
| Story 4.2 第二次复验 | 将历史提交回读和当前写入资格分开核验 | [故事卡](../../_bmad-output/implementation-artifacts/spec-4-2-核实未启动后原序回队.md) |
| Story 4.3 心跳资格 | 心跳延迟核对前增加当前领取回队回执和终态检查 | [故事卡](../../_bmad-output/implementation-artifacts/spec-4-3-旧领取在原租约保留和重新领取后都不可重放.md) |

## BMAD 技能证据

最终检查使用本仓库 BMAD 6.12.1 的 `bmad-help`，实际运行配置解析并核对技能目录。优先采用原工作流报告、执行输出、故事卡和会话。历史会话有访问限制时，以仓库留下的证据为准。

| 工作流 | 可核对证据 |
| --- | --- |
| 产品简报 | [产品简报](../../_bmad-output/planning-artifacts/product-brief.md)记录用户确认的范围与验收条件，原草稿留有 `bmad-product-brief` 的过程状态。 |
| PRD、架构与 UX | 有 [PRD 验证报告](../../_bmad-output/planning-artifacts/prds/prd-LabQueue-2026-11-18/validation-report.md)、[架构验证报告](../../_bmad-output/planning-artifacts/architecture-validation-2026-11-18/validation-report.md)及 [UX 文档](../../_bmad-output/planning-artifacts/ux-designs/ux-LabQueue-2026-11-19/EXPERIENCE.md)。 |
| 工作拆分、项目上下文、Sprint 规划 | [D-008、D-009](../../decision-log.md#epic-与-story-评审裁决)记录拆分及就绪反馈，[预检](../../_bmad-output/planning-artifacts/m2-readiness-preflight.md#规划就绪结论--2026-11-22)记录实际执行 Sprint 生成和验证。 |
| 构建和独立代码复审 | [实验 X 会话](../experiments/experiment-a-2026-12-07/first-delivery/X/chat-export.json)记录 `bmad-build`，[Story 4.6](../../_bmad-output/implementation-artifacts/spec-4-6-用崩溃重放验证一致性门槛.md)记录独立复审对象、方法和通过证据。 |
| 末轮复盘 | [Epic 4 复盘](../../_bmad-output/implementation-artifacts/epic-4-retro-2026-12-10.md)记录本轮 `bmad-retrospective -H 4`、`bmad-review`、专项测试与 HTTP 双账号演练。根目录[课程复盘](../../retrospective.md)保留两轮过程和实验 A 结论。 |

## 里程碑和最终验证

- M1、M2 有组内通过和 M2 就绪记录。教师签核是否另行要求尚无可核对记录。[组内评审](../../_bmad-output/planning-artifacts/m2-readiness-preflight.md)
- 第一轮功能可按 PR #5–#11 及 Story 1.1–2.4 重现。第二轮 PR #12–#20 补齐取消和故障恢复，PR #21、#22 增补综合验收和使用证据。[综合验收](../clever-acceptance.md) · [使用指南](../user-guide.md)
- 2026-12-10，在 `4b68d232f16e764760e6391cd77bbb3b18abccb3` 的同一产品树上，`uv run --locked pytest -q` 通过 317 项，`uv run --locked ruff check .` 通过。两份 Node 页面测试全部通过，共 77 项。Python 运行报告一条 Starlette TestClient 弃用提示。
- [PR #23](https://github.com/108Rocket/LabQueue/pull/23) 的 G-I/F01 版本 `4b68d23` 已收到 [Clever 签收](https://github.com/108Rocket/LabQueue/pull/23#issuecomment-7550386825)。本地收尾分支建立在该对象上，GitHub 最终合并提交和课程交付回执须以实际操作后查到的信息为准。
