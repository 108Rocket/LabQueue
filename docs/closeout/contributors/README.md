# 四人贡献与 AI 使用记录核对稿

2026-12-13，依据 `7eb1577` 中的提交、验收记录和成员声明，以及 Vamsinger 当日的补充说明整理。仅将模型设置归于有来源的会话。该表供核对，不代替成员本人声明或复核签字。

| 成员 | 可追溯的工作 | 工具和记录范围 |
| --- | --- | --- |
| Vamsinger | [人工决策与修订](../../../decision-log.md)、16 个模拟 Story 的实施与评审统筹、[实验 A 两路实际操作](../experiment-a-verification.md)、[浏览器走查](../../ux-review/manual-2026-12-12/README.md)及收尾集成。 | Vamsinger 于 12 月 13 日确认，项目规划、架构设计及 Story 开发期间一直使用 Codex 的 GPT6-Astra，推理强度为高，配合 BMAD 开展工作。12 月 7 日实验 A 两路也由本人声明使用相同配置。[Story 2.4 历史日志](../../decision-log-history.md#story-24-实施记录--2026-11-26)另记为 `GPT-6.2 Astra`。两处保留各自的名称，无法据此确认底层版本完全一致。 |
| 108Rocket | [初始化课程环境](https://github.com/108Rocket/LabQueue/commit/8090b2b763ff070780b7573e241b8895d34193bf)、[汇总 M2 评审材料与 UX 设计](https://github.com/108Rocket/LabQueue/commit/78a90612f0c3c1433ec7ced0c74a89e5dbc860dd)、[梳理 Story 准入依赖](https://github.com/108Rocket/LabQueue/commit/0300e7b37c47651f5e872ddfa1395a62f8dba866)、[旧 M3 设计草稿](../receipts/F06.md)、[收尾材料接收](../receipts/F01.md)、[实验 A 补丁及修订过程](../experiment-a-verification.md)。 | [G-I 回执](../receipts/G-I.md)分别记录统筹会话 `gpt-6.2-sol`、`medium` 与 G-I 执行会话 `gpt-6.2-sol`、`xhigh`。补丁由其 Codex 会话在实验副本上修订，模型设置没有从其他会话推定。 |
| rare | [浏览器复核与焦点修复](../../ux-review/README.md)、使用指南和复盘反馈。 | [个人声明](rare.md)列出 A1–A4 的 Codex 设置、用途和来源。已按[F07-R 回执](../receipts/F07-R.md)保留本人确认与未观察的边界。12 月 12 日补验归 Vamsinger。 |
| Clever | [预注册实验 A 取证方案与五项指标](https://github.com/108Rocket/LabQueue/commit/0e41a7c3a8623c87f51da7ceb88e88163f0aba8f)、[固定两项起始需求](https://github.com/108Rocket/LabQueue/commit/5a87e9a8b7fdd55eaf2de80d51196d64e57d9c70)、[综合验收与安装复现](../../clever-acceptance.md)、[测试收据](../../clever-test-results.json)、[项目复盘证据稿](../../../retrospective.md)。 | [12 月 4 日原始声明](https://github.com/108Rocket/LabQueue/blob/92e8fe09bee70607c0138faf4826f71fda5044aa/retrospective.md#L52)随 [PR #21](https://github.com/108Rocket/LabQueue/pull/21) 合入。Clever 在该验收分支使用 OpenAI Codex（GPT-6）整理需求与测试的追溯关系、补写并运行自动化检查、整理复盘。 |

## 尚待核实

- 12 月 13 日，Vamsinger 转述 Clever 表示与 108Rocket 使用相同模型。转述未指明对应会话，Clever 的精确模型标识、推理强度及其他阶段的配置尚未核实。108Rocket 的会话配置仅归于其本人。
- 108Rocket 已有记录的配置限于对应会话，其余阶段的模型和用途仍需本人核对。
- rare 的个人声明有本人确认。原分工的复核情况见[收尾进度表](../../course-closeout-status.md)。课程登记信息沿用本人提供的材料，不在此表重复。
