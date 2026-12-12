# BMAD 作业要求与流程

2026-12-10 交付核对见[队长收尾检查](closeout/final-delivery.md)、[Clever 综合验收与安装复现](clever-acceptance.md)、[实验 A 结果](closeout/experiment-a-results.md)和[项目复盘](../retrospective.md)。下表于 2026-12-13 按仓库证据更新。历史进度可在 [PR #31 合入版本](https://github.com/108Rocket/LabQueue/blob/602917a0ea27bb084b027634ddca10e6a4411dad/docs/course-requirements.md)查看。

依据用户提供的 `BMAD讲义+作业.pptx` 第 31–39 页和用户确认的交付范围整理。组内评审、技术验收及最终交付分别记录。

**本组交付口径**　仅通过 GitHub 仓库交付。不汇报、不录屏、不做实验 B，保留实验 A。

## 总体门槛（第 32 页）

3–4 人一组，四周、两轮 Sprint、四个里程碑；通过 GitHub 提交完整 Git 仓库，占课程总评 30%。选题需要真实用户、至少 3 个 Epic、12 个 Story、2 条可测 NFR，以及至少 1 个并发或一致性风险点。

LabQueue 可重点分析同卡重复分配、任务重复领取、取消与启动冲突、监测后外部任务抢卡。先界定普通权限下实际能保证的范围。

## 十类交付物（第 33 页）

| 交付物 | 硬性要求 | 当前状态 |
| --- | --- | --- |
| `product-brief.md` | 问题、用户、成功度量、范围外 | [产品简报](../_bmad-output/planning-artifacts/product-brief.md)保留原草稿标记。[排队经历来源](closeout/user-feedback.md)已核实，用户采用率未调查。 |
| `PRD.md` | FR 编号，至少 2 条可测 NFR，范围外 | [PRD](../_bmad-output/planning-artifacts/PRD.md) 已通过 M1 组内评审，含两项可测 NFR。 |
| `architecture.md` | 至少 5 条 ADR，每条有否决方案及理由 | [架构](../_bmad-output/planning-artifacts/architecture.md)已通过 M2 组内评审，包含 AD-1 至 AD-8。 |
| `epics.md` + Story | 至少 12 条；验收条件可直接转为断言 | [4 个 Epic](../_bmad-output/planning-artifacts/epics.md) 共 16 个 Story，均已完成模拟范围内的实现及验收。 |
| `project-context.md` | 栈和版本，至少 8 条具体实现规则 | [项目上下文](../_bmad-output/project-context.md)列出版本、13 条规则和真实执行限制。 |
| `sprint-status.yaml` | 纳入 Git，真实多次更新 | [Sprint 状态](../_bmad-output/implementation-artifacts/sprint-status.yaml)已多次提交。4 个 Epic 和 16 个 Story 标记完成，5 项复盘行动单列跟踪。 |
| 源码 + 测试 | README 可运行，每条 NFR 有测试证据 | [综合验收](clever-acceptance.md)覆盖 4 个模拟门槛和 2 项 NFR。[回队专项复验](closeout/a1-a2-assessment.md)及 [F15 候选复跑](closeout/acceptance-de6bafd/README.md#f15-技术验收)已完成，[独立复核与合入凭据](closeout/delivery-receipt.md)可查。 |
| `decision-log.md` | 至少 15 条，至少 5 条真实否决或实质修改 AI 输出 | [17 项正式决策](../decision-log.md)中有 6 项实质修改。[来源及证据限制](decision-evidence-early.md)已记录。 |
| `retrospective.md` | 度量表、实验 A 结论 | [复盘](../retrospective.md)按 Git 历史追溯两阶段实施，列出实验 A 五项度量和规划成本估算条件。两轮 Sprint 的独立计划及结项记录不完整。 |
| README | 启动、分工、AI 声明 | [README](../README.md)提供启动和检查命令、四人分工及工具说明。[贡献核对稿](closeout/contributors/README.md)列出尚未核实的配置。 |

规划文档默认在 `_bmad-output/planning-artifacts/`，实施产物在 `implementation-artifacts/`；`decision-log.md` 和 `retrospective.md` 位于根目录。BMAD 新技能可能按工作空间生成文件夹；最终应维护课程指定名称的提交入口与上游产物链接，避免多份失去同步。

四人角色、交付物负责人、实验与里程碑责任见 [任务分工方案](team-allocation.md)。该方案分配后续工作，不改变当前产物的实际完成状态。

## 工作流怎么走

每个工作流使用新对话（第 30 页），先在 Codex 打开本仓库，确认 `.agents/skills` 已加载。输入“使用 bmad-help，依据 docs/course-requirements.md 判断下一步”。这是 AI 对话中的技能调用。

| 顺序 | 本仓库实际安装的技能 | 人工评审重点 |
| --- | --- | --- |
| 1 | `bmad-product-brief` | 用户、问题、指标、真实权限和范围 |
| 2 | `bmad-prd`，创建后验证 | FR/NFR、身份、外部任务、显存未知、验收指标 |
| 3 | `bmad-ux`（按需要） | 提交、等待、冲突与失败如何向用户说明 |
| 4 | `bmad-architecture` | ≥5 ADR，否决方案，身份与并发机制 |
| 5 | `bmad-create-epics-and-stories` | ≥3 Epic/≥12 Story，追溯与可测试 AC |
| 6 | `bmad-project-context` | 与架构一致，≥8 具体规则 |
| 7 | `bmad-sprint-planning`，先 readiness 再规划 | 实施就绪门禁、真实 Sprint 状态 |
| 8 | `bmad-build`、`bmad-code-review` | 按故事实现、检查、修复，更新证据与状态 |
| 9 | `bmad-retrospective` | 实验 A、度量、人工决策与局限 |

本次安装有 29 个技能。讲义中某些旧命令名可能由新技能的 action 代替；以 `bmad-help` 和本地 `SKILL.md` 为准。特别是本版本 `bmad-sprint-planning` 本身包含实施就绪检查，不需要虚构另一个不存在的技能。

## 四周节点（第 38 页）

- 第 1 周：周三前登记选题；周五 M1，完成 PRD 评审。
- 第 2 周：架构/ADR、Epic/Story、上下文、就绪门禁；周五 M2，完成架构评审并将 Sprint 状态纳入仓库。
- 第 3 周：周五 M3，核心 Epic 可运行，验收证据纳入仓库。
- 第 4 周：完成剩余 Story、实验 A、复盘；周五 M4，通过 GitHub 交付并封存仓库，以最后一次提交为准。

原课件要求 M1/M2 通过后才能进入功能实施。模拟首版规划就绪已判为 PASS，M1/M2 已通过组内评审，项目成员已确认进入 M3；老师未明确是否另需签核，仓库未记录课程签核结果。见 [M2 就绪预检及组内评审记录](../_bmad-output/planning-artifacts/m2-readiness-preflight.md#m1m2-组内评审记录)。M3 的模拟实现及验证已有[验收证据](clever-acceptance.md)。M4 的 [GitHub 交付回执](closeout/delivery-receipt.md)和[进度表](course-closeout-status.md)记录版本及尚未核实的事项。课程开课日期未知，不能凭本机日期推算四个截止日。

## 实验 A（第 34 页）

选难度相当的两个 Story 并说明原因。X 使用 PRD、架构/ADR、项目上下文和 Story 卡，交给 `bmad-build`；Y 在干净对话中仅描述需求，不提供上游产物。两次必须同人、同日、同工具/宿主、同模型，完成后用相同 code-review 标准。

提前确认“干净对话”不会自动读取 X 的项目上下文或本仓库技能配置；必要时使用明确隔离的对照目录。不要用不同标准或故意弱化 Y。

记录五项指标：平均对话轮数、首次 review 通过率、project-context 违规次数、ADR 冲突次数、完成后返工次数。复盘分析差异来自需求、架构还是项目规则，并估算按 12 个故事是否抵得过规划投入。样本仅两个、无随机化，不能泛化为普遍因果结论；没有收益或负结果也必须如实记录。


## 决策与评分（第 36–39 页）

每条决策记录包括触发工作流/轮次、AI 建议与理由、人工判断及 FR/NFR/ADR 依据、改变的产物、后续验证。少于 15 条或少于 5 条真实否决/实质修改不满足门槛。初始化的用户约束不能直接伪装成已验证 ADR。

原讲义列出的分值涵盖决策质量、追溯一致性、实现质量、工作分解、实验和演示。本组交付范围见本页开头，调整后的评分细则待课程确认。原讲义列有自定义 BMB 工作流可选加分，最多 5 分。

持续保留适当的原始对话和提交证据；明确 AI 工具、确切模型/版本及用途。不要公开包含账号、密钥、任务私有命令或数据路径的完整会话。
