# LabQueue 课程收尾进度

更新于 2026-12-10（UTC+8）。核对的 `main` 为 `80414a0c13bb767fc8905b10ca5a6ac1bfda8bae`。保留原分工供追溯，本轮由队长统一核对证据。[交付核对](closeout/final-delivery.md)

4 个 Epic 下的 16 个模拟 Story 已实现，Sprint 中均为 `done`。实验 A 两路已于 2026-12-07 首次交付并归档，队长已按共同标准补做首审。[Sprint 状态](../_bmad-output/implementation-artifacts/sprint-status.yaml) · [实验 A 结果](closeout/experiment-a-results.md) · [历史交接](remaining-tasks.md)

108Rocket 维护本表。任务具备产物、验证记录、他人复核且可从 `main` 访问后，才标记已完成。条件任务如未触发，记录依据和复核结果。

| 完成 | 编号 | 任务 | 主责 | 复核 | 状态 | 回执/验证/复核依据 | 已合入 PR 或生效条件 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| [ ] | G-C | 准备自己的工作区并确认领取 | Clever | 108Rocket | 未开始 | 待本人回执 | 待提供 |
| [ ] | G-R | 准备自己的工作区并确认领取 | rare | 108Rocket | 未开始 | 待本人回执 | 待提供 |
| [ ] | G-I | 准备自己的工作区并确认领取 | 108Rocket | Clever | 待合并 | 环境通过，本人确认领取，Clever 已签收。[G-I 回执](closeout/receipts/G-I.md) | [P1 PR #23](https://github.com/108Rocket/LabQueue/pull/23) |
| [ ] | F01 | 建立进度入口并接收未提交材料 | 108Rocket | Clever | 待合并 | Clever 已签收。[F01 回执](closeout/receipts/F01.md) · [八份草稿接收清单](closeout/intake.md) | [P1 PR #23](https://github.com/108Rocket/LabQueue/pull/23) |
| [ ] | F02 | 复核产品综合验收和安装证据 | Clever | 108Rocket | 未开始 | 待提供 | 待提供 |
| [ ] | F03 | 亲自完成浏览器体验补验 | rare | 108Rocket（Clever 核验行为） | 未开始 | 待提供 | 待提供 |
| [ ] | F04 | 补真实用户依据并处理回队说明 | rare | 108Rocket（Clever 核验） | 未开始 | 待提供 | 待提供 |
| [ ] | F05 | 复核决策日志和早期来源 | 108Rocket | Clever | 待合并 | 队长复核可定位 17 项决策、6 项人工实质修改。[决策核对](closeout/final-delivery.md#决策核对) | 收尾候选 |
| [ ] | F06 | 关闭延期事项并处理旧 PR | 108Rocket | Clever | 未开始 | 待提供 | 待提供 |
| [ ] | F07-C | 提交本人的贡献与 AI 使用事实 | Clever | 108Rocket | 未开始 | 待提供 | 待提供 |
| [ ] | F07-R | 提交本人的贡献与 AI 使用事实 | rare | 108Rocket | 未开始 | 待提供 | 待提供 |
| [ ] | F07-I | 提交本人的贡献与 AI 使用事实 | 108Rocket | Clever | 未开始 | 待提供 | 待提供 |
| [ ] | F08 | 独立首审实验 X：本人任务列表 | Clever | 108Rocket | 待合并 | 队长统筹首审通过。[首审记录](closeout/experiment-a-results.md) | 收尾候选 |
| [ ] | F09 | 独立首审实验 Y：本人任务详情 | Clever | 108Rocket | 待合并 | 队长统筹首审发现详情缺快照版本。[首审记录](closeout/experiment-a-results.md) | 收尾候选 |
| [ ] | F10 | 复核两路首审与实验方法 | 108Rocket | Clever（核对复核是否准确引用原结果） | 待合并 | 同一规则和宿主复审，已记录历史操作的控制局限。[实验结果](closeout/experiment-a-results.md) | 收尾候选 |
| [ ] | F11 | 完成条件返工与独立复验 | Clever | 108Rocket | 待合并 | 队长在 Y 副本修正并重跑验证。[补丁与复验](closeout/experiment-a-results.md#y-首交后修复) | 收尾候选 |
| [ ] | F12 | 计算五项指标并写实验结论 | Clever | 108Rocket | 待合并 | [实验五项度量](closeout/experiment-a-results.md) | 收尾候选 |
| [ ] | F13 | 统一项目文档、规则和团队状态 | 108Rocket | Clever（rare 核对使用部分） | 进行中 | README、课程要求和项目上下文均指向[交付核对](closeout/final-delivery.md)。个人声明沿用已有记录。 | 收尾候选 |
| [ ] | F14 | 完成课程复盘和真实过程说明 | Clever | 108Rocket（rare 核对用户反馈） | 待合并 | 保留两轮实施和 UX 证据，补入实验结果及方法局限。[复盘](../retrospective.md) | 收尾候选 |
| [ ] | F15 | 在最终候选版本做技术验收 | Clever | 108Rocket | 待合并 | 队长复跑产品测试和页面测试。[验证记录](closeout/final-delivery.md#里程碑和最终验证) | 收尾候选 |
| [ ] | F16 | 复核最终版本的实际使用入口 | rare | Clever | 未开始 | 待提供 | 待提供 |
| [ ] | F17 | 核对十类产物与最终交付门槛 | 108Rocket | Clever | 进行中 | 十类产物、决策门槛及剩余证据已列入[交付核对](closeout/final-delivery.md) | 收尾候选 |
| [ ] | F18 | 合入最终成果并核对远端 main | 108Rocket | Clever | 未开始 | 待提供 | 待提供 |
| [ ] | F19 | 完成最终进度核对与交付回执 | 108Rocket | Clever | 未开始 | 待提供 | 待提供 |

范围内缺陷以 `父编号-FIX-01` 这类编号追加，记录主责、复核、范围、证据和合入 PR。修复闭环前，父任务保持未完成。F19 的最终勾选在对应状态 PR 合入 `main` 后生效。
