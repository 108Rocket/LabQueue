# LabQueue 课程收尾进度

2026-12-12（北京时间）接手时基线为 [main @ 5d18c80](https://github.com/108Rocket/LabQueue/commit/5d18c80749ee7ad9f9d8b45f5343e883fba087c2)，实验 A 复验基线为 [main @ 62420da](https://github.com/108Rocket/LabQueue/commit/62420da5e8389af9c73e4538ebbd0293a6ebc2c0)。**16 个模拟 Story 均已完成，GitHub 交付版本及核对依据见[最终交付回执](closeout/delivery-receipt.md)。** [Sprint 状态](../_bmad-output/implementation-artifacts/sprint-status.yaml) · [课程要求](course-requirements.md) · [第七阶段候选验收及十类产物](closeout/acceptance-de6bafd/README.md)

**本轮由 Vamsinger 接手剩余工作。** 表中保留原分工，实际执行人以各项证据为准。新做的检查按真实操作者和日期另记。个人声明、真实用户意见和他人复核只引用已有记录或本人新提供的事实。

24 项内部任务中，4 项已完成，16 项待复核，3 项进行中，1 项待核实。原分工下的成员验收仍按实际签收记录统计。F18、F19 由 Vamsinger 接手，勾选记录 GitHub 交付操作、独立 Codex 复核和远端核对，不代表原分工中的成员已签字。F19 在 [PR #34](https://github.com/108Rocket/LabQueue/pull/34) 合入并核对后生效。已合入的材料可直接复用。缺少原分工的接单记录时保留缺口，不要求重做已验证的工作。组内复核与课程硬性要求分开判断。

| 完成 | 编号 | 任务 | 原主责 | 原复核 | 状态 | 已有成果及合入记录 | 接手后还要做什么 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| [ ] | G-C | 工作区准备与领取 | Clever | 108Rocket | 待核实 | 有[综合验收](clever-acceptance.md)，未找到单独的 G-C 回执 | 查已有领取记录。无记录则保留说明，无须重建他人环境 |
| [ ] | G-R | 工作区准备与领取 | rare | 108Rocket | 待复核 | [#25][p25] 已收[本人确认及环境检查](closeout/receipts/G-R.md) | 核对回执的基线、版本及退出码，记录复核人 |
| [x] | G-I | 工作区准备与领取 | 108Rocket | Clever | 已完成 | [环境检查及确认](closeout/receipts/G-I.md) · [Clever 签收][review23] · [#23][p23] | 已核对 main 可访问 |
| [x] | F01 | 进度入口与交接材料接收 | 108Rocket | Clever | 已完成 | [回执](closeout/receipts/F01.md) · [八份草稿清单](closeout/intake.md) · [Clever 签收][review23] · [#23][p23] | 接收完成。正文取舍见 F05、F13、F14 |
| [ ] | F02 | 综合验收与安装复现 | Clever | 108Rocket | 待复核 | [原综合验收](clever-acceptance.md)及 [候选技术复跑][tech7]均保留 | 核对两个版本的安装和测试范围，组员签收待核实 |
| [ ] | F03 | 浏览器本人补验 | rare | 108Rocket、Clever | 待复核 | [#25][p25] [#26][p26] [原回执](closeout/receipts/F03.md) · Vamsinger 在 `660f19d` 的[六批人工走查](ux-review/manual-2026-12-12/README.md) | [独立 AI 复审通过](ux-review/manual-2026-12-12/README.md#独立复审记录)，0 项阻塞。[PR #29][p29] 已合入 `ad67b96`，原分工的组员签收待核实 |
| [ ] | F04 | 真实用户依据与回队说明 | rare | 108Rocket、Clever | 待复核 | [#25][p25] [匿名经历和成员试用](closeout/user-feedback.md) · [UX-02 决定](closeout/ux02-decision.md) · [回执及 10 项定向测试](closeout/receipts/F04.md) | [独立 AI 复审通过](closeout/receipts/F04.md#独立复审记录)，[PR #30][p30] 已合入 `7eb1577`，组员签收待核实。暂无外部用户试用意见 |
| [ ] | F05 | 决策日志与早期来源 | 108Rocket | Clever | 待复核 | [#24][p24] 提供抽核依据。接手整理的[正式日志](../decision-log.md)含 17 条五要素记录，其中 6 项实质修改，见[证据索引](decision-evidence-early.md)和[原文存档](decision-log-history.md) | [独立 AI 复验通过](#f05-决策日志复验)。[PR #27](https://github.com/108Rocket/LabQueue/pull/27) 已合入 `62420da`，原分工的组员签收待核实 |
| [ ] | F06 | 延期事项与旧 PR | 108Rocket | Clever | 待复核 | [#24][p24] [Epic 4 复盘](../_bmad-output/implementation-artifacts/epic-4-retro-2026-12-10.md) F8 已明确延期。[旧 PR #4](https://github.com/108Rocket/LabQueue/pull/4) 已关闭，未合并 | 已更新[延期清单](../_bmad-output/implementation-artifacts/deferred-work.md)并核对[旧稿六个文件](closeout/receipts/F06.md)。[PR #31][p31] 已合入，原分工的组员签收待核实 |
| [ ] | F07-C | 贡献与 AI 使用声明 | Clever | 108Rocket | 进行中 | [PR #21](https://github.com/108Rocket/LabQueue/pull/21) 的[原始声明](https://github.com/108Rocket/LabQueue/blob/92e8fe09bee70607c0138faf4826f71fda5044aa/retrospective.md#L52)记录了 OpenAI Codex（GPT-6）用于追溯整理、补写和运行自动化检查及复盘 | [核对稿](closeout/contributors/README.md#尚待核实)另列同模型转述。精确标识、推理强度、对应会话和其他阶段配置待核实 |
| [ ] | F07-R | 贡献与 AI 使用声明 | rare | 108Rocket | 待复核 | [#25][p25] [个人声明](closeout/contributors/rare.md)及[本人确认](closeout/receipts/F07-R.md) | README 已接入个人声明，保留观察限制，待原分工复核 |
| [ ] | F07-I | 贡献与 AI 使用声明 | 108Rocket | Clever | 进行中 | [G-I](closeout/receipts/G-I.md)有设置记录，[#24][p24] 有收尾成果 | 已区分统筹与 G-I 会话配置，待本人核对其余阶段的使用范围 |
| [ ] | F08 | X 列表首审 | Clever | 108Rocket | 待复核 | [#24][p24] 108Rocket 统筹的[共同首审][exp]判定通过 | 已按[冻结标准][rubric]复跑，[X 核对记录][recheck]经独立 AI 复审通过 |
| [ ] | F09 | Y 详情首审 | Clever | 108Rocket | 待复核 | [#24][p24] [共同首审][exp]发现缺少快照版本，首审退回 | [复跑][recheck]确认 Y 首交缺字段，维持退回结论，修复归 F11 |
| [ ] | F10 | 两路评审方法 | 108Rocket | Clever | 待复核 | [#24][p24] [评审记录][exp]和[首交归档][archive]已在 main | 已核对[操作记录和方法局限][recheck]，历史首审隔离和底层模型一致性无法补证 |
| [ ] | F11 | 条件返工与独立复验 | Clever | 108Rocket | 待复核 | [#24][p24] 108Rocket 在 Y 副本应用[修复补丁](closeout/experiment-a-y-repair.patch)并自测。见下方复跑记录 | [独立副本复跑][recheck]通过，已说明修订人变更，补丁已交叉核验 |
| [ ] | F12 | 实验五项指标与结论 | Clever | 108Rocket | 待复核 | [#24][p24] [五项指标及规划成本局限][exp] | [复算][recheck]确认两项计数同源。Y 修复交互轮数及投入人时缺测，已披露 |
| [ ] | F13 | 文档、规则与团队状态 | 108Rocket | Clever、rare | 进行中 | [PR #32][p32] 已合入第六阶段文档修正，项目上下文、使用指南和 Sprint 已同步 | 核对[贡献声明缺口](closeout/contributors/README.md#尚待核实)，不代填配置 |
| [ ] | F14 | 课程复盘 | Clever | 108Rocket、rare | 待复核 | [项目复盘](../retrospective.md)已补规划成本、实验分工和行动状态，见 [PR #32][p32] | 原分工的组员签收待核实，保留延期边界 |
| [ ] | F15 | 最终技术验收 | Clever | 108Rocket | 待复核 | [候选技术验收][tech7] · Python 346/346、页面 119/119，安装、启动、Ruff 及两项 NFR 对应用例通过 | [定向复核](closeout/delivery-receipt.md)通过，运行文件无变化，原分工组员签收待核实 |
| [ ] | F16 | 最终使用入口 | rare | Clever | 待复核 | [使用入口回执](closeout/receipts/F16.md) · [Chrome 自动化及 24 条故障路径][ui7] | 独立复核已区分自动化和本人走查，组员交叉签收待核实 |
| [ ] | F17 | 十类产物与交付门槛 | 108Rocket | Clever | 待复核 | [十类产物及证据][docs7] · 已核对实验 A、截图、历史链接及来源限制 | 已核对公开入口和声明局限，组员签收待核实 |
| [x] | F18 | 最终合入与远端核对 | 108Rocket | Clever | 已完成 | [PR #33](https://github.com/108Rocket/LabQueue/pull/33) 合入 `825c59d`，[F18 回执](closeout/delivery-receipt.md) | 已核对远端 main、文件树、8 个公开入口及运行文件差异 |
| [x] | F19 | 最终进度与交付回执 | 108Rocket | Clever | 已完成 | [PR #34](https://github.com/108Rocket/LabQueue/pull/34) · [版本定位及交付限制](closeout/delivery-receipt.md#f19-最终进度与版本定位) | 以合并记录和远端核验为准，未确认的事实单列 |

## 第七阶段核对 · 2026-12-13

第六阶段的三类修订已随 [PR #32][p32] 合入。以 [de6bafd](https://github.com/108Rocket/LabQueue/commit/de6bafdae0c833b675eea6ca55d529a37674182f) 为技术候选，Codex 复跑安装、全量测试及 Chrome 自动化。F15–F17 的[证据包](closeout/acceptance-de6bafd/README.md)已完成[独立复审和三项修正](closeout/acceptance-de6bafd/README.md#独立复审与修正)，交付合入另见 F18、F19。历史验收数字保留在原记录中。

本轮复核了三类问题。第一，已补查 [D1 提示偏差和 D2 暂时不可读](closeout/acceptance-de6bafd/risk-check.md) 的适用边界。第二，已核对实验 A 的[锁文件替代入口](closeout/experiment-a-verification.md#首交依赖锁文件)及历史引用。第三，保留 G-C、F07-C、F07-I 及组员签收中仍无法核实的事实。GitHub 交付记录不能代替组员签收或教师认定。

## 第六阶段核对 · 2026-12-13

[PR #31][p31] 已合入 `602917a`。对照 16 份故事卡和 [Sprint 状态](../_bmad-output/implementation-artifacts/sprint-status.yaml)，四个 Epic 分别完成 3、4、3、6 个 Story。[A3 的焦点实测](ux-review/a3-2026-12-13/README.md)和 UX-02 裁决已完成，原链接隐藏后的焦点可见性问题已记录。A4 仍在进行，A1、A2 和 A5 仍开放。

[A1-F1 第三轮独立复验](../_bmad-output/implementation-artifacts/spec-a1-f1-requeue-wait.md#第三轮独立复验)通过。24 条路径在旧条件下均能复现漏显，当前实现全部通过。[A1、A2 专项评估](closeout/a1-a2-assessment.md)和[延期事项](../_bmad-output/implementation-artifacts/deferred-work.md#回队专项后续工作)已整理。第六阶段独立文档复审有条件通过。F15–F19 需按最终候选与真实回执分别核对。

### 第六阶段复审修订

| 复审项 | 修订依据及范围 |
| --- | --- |
| P1-01 历史引用 | [A3](ux-review/a3-2026-12-13/README.md)、[人工走查](ux-review/manual-2026-12-12/README.md)及 [Epic 4 复盘](../_bmad-output/implementation-artifacts/epic-4-retro-2026-12-10.md) 的 12 处代码引用按对应历史提交固定。 |
| P1-02 实验贡献 | [项目复盘](../retrospective.md)分别说明 Clever 的方案预注册、Vamsinger 的两路操作、108Rocket 的方法与技术复核及 Y 副本修订。 |
| P1-03 专项证据 | [专项评估](closeout/a1-a2-assessment.md)补充基线 72 项、11 项观测范围和第三轮独立复验的 85 项与 14 项命令。构建阶段 83 项另列。 |

[PR #32][p32] 的 28 份文件包含专项规格、评估和 A3 全部 7 份材料。候选全量检查和风险补查见上方第七阶段记录。

## 第五阶段核对 · 2026-12-13

[PR #30][p30] 合入后，以 `7eb1577` 为基线整理 [F06 历史设计与延期事项](closeout/receipts/F06.md)和[四人贡献与 AI 使用核对稿](closeout/contributors/README.md)。成员未确认的记录保留待核实。

独立 Codex 复审结论为有条件通过。F06 通过，F07-C 遗漏 Clever 验收分支的 AI 声明（P1-01）。复审后已对照原始提交 `92e8fe0` 补回工具、模型及用途，并保留未核实部分。此次修订未代替组员签收。

## F08–F12 实验 A 归档复审

[PR #28][p28] 已合入 `660f19d`，该提交也是 F03 人工补验的基线。

2026-12-12，[独立 Codex 复审](closeout/experiment-a-verification.md#独立复审结论)核对首交、评审标准、补丁和五项指标，结论为通过，0 项阻塞。X 首交通过，Y 首交退回，Y 补丁副本通过。表中“待复核”保留原分工的组员签收状态，独立 AI 复审已完成。

## F05 决策日志复验

2026-12-12，独立 Codex 会话「复审 LabQueue 决策日志」对基线 `5d18c80` 上的六份文档完成定向复验，结论为 **通过，建议提交**。复验轮次为 `01a26abf-8756-7e20-98cc-5093a601bd72`。

- P1-01 已解除。[本人确认和五组修订记录](decision-evidence-early.md#实施阶段的五项修订)区分了智能体发现问题、起草指令、人工决定退回和后续实施复验。
- P1-02 已解除。D-001、D-002 的原始选择与判断依据均可追溯，原始决策日期保留。
- 17 条决策均有五要素，其中 6 项涉及人工否决或实质修改。D-012 的初稿理由仍未查到，即便排除此条，仍有 16 条决策、5 项实质修改。

本次仅复核文档和既有验证证据。未重跑产品测试，未代替 Clever 签收，也未判定 M4 整体通过。

## 12 月 12 日接手核对

- [#23][p23]、[#24][p24]、[#25][p25]、[#26][p26] 对应合并提交依次为 `f2bdf52`、`0d41ff9`、`417d0ff`、`5d18c80`。G-I、F01 回执写于签收前，以 [Clever 对 4b68d23 的签收][review23]及合并记录更新状态。
- Codex 在临时目录校验[归档清单](experiments/experiment-a-2026-12-07/SHA256.json)中 41 个文件，哈希均一致。原始 X 和 Y 分别解压后运行[同一检查脚本](closeout/experiment-a-probe.py)，预期版本 2，X 返回 2，Y 缺字段。仅对另一份 Y 副本应用补丁后返回 2，Python 34 项、页面 8 项通过。保留首次评审结果。以上是自动化复跑，未代签组员复核。
- 主项目本地工作树缺少 `.venv`，直接运行页面集成测试时找不到 Python。临时副本按锁定依赖准备环境后，页面测试 77 项通过，Ruff 检查 src、tests、scripts 通过。与 `4b68d23` 对比，产品源码、测试、脚本和依赖清单及锁文件无变化。317 项 Python 测试沿用 12 月 10 日记录。
- 范围内新增缺陷按 `父编号-FIX-01` 记录实际负责人、修复、复验和合入 PR。未触发的条件项写明依据与复核结果。F19 的勾选在状态 PR 合入并核对后生效。

[p23]: https://github.com/108Rocket/LabQueue/pull/23
[p24]: https://github.com/108Rocket/LabQueue/pull/24
[p25]: https://github.com/108Rocket/LabQueue/pull/25
[p26]: https://github.com/108Rocket/LabQueue/pull/26
[p28]: https://github.com/108Rocket/LabQueue/pull/28
[p29]: https://github.com/108Rocket/LabQueue/pull/29
[p30]: https://github.com/108Rocket/LabQueue/pull/30
[p31]: https://github.com/108Rocket/LabQueue/pull/31
[p32]: https://github.com/108Rocket/LabQueue/pull/32
[tech7]: closeout/acceptance-de6bafd/README.md#f15-技术验收
[ui7]: closeout/acceptance-de6bafd/README.md#f16-浏览器与使用入口
[docs7]: closeout/acceptance-de6bafd/README.md#f17-课程产物与可追溯性
[review23]: https://github.com/108Rocket/LabQueue/pull/23#issuecomment-7550386825
[exp]: closeout/experiment-a-results.md
[archive]: experiments/experiment-a-2026-12-07/README.md
[rubric]: experiments/experiment-a-2026-12-07/first-delivery/review-rubric.md
[recheck]: closeout/experiment-a-verification.md
