# UX-02 · 原序回队后的页面说明

## 本次交付决定

2026-12-13，Vamsinger 确认保留列表与详情中的全局队位、等待原因和入队序号，在[使用指南](../user-guide.md#为什么任务又显示排队中)解释回队规则。单独显示「已按原排队顺序返回队列」的提示[延期](../../_bmad-output/implementation-artifacts/deferred-work.md#ux-02-独立回队提示)。原序回队功能继续保留。

**选择依据。** 单看「排队中」无法区分首次排队和重新回队。队位变化也可能来自前方任务取消，[本次人工走查](user-feedback.md#vamsinger-的试用感受)就出现了这种情况。如果页面仅凭队位变化显示「已回队」，可能误导使用者。当前方案的局限是，中途打开页面的人无法从当前状态还原任务的历史。

在 `ad67b96` 上，[10 项定向测试](receipts/F04.md#回队与页面核对)覆盖了原序回队、先后次序、任务归属和页面更新等行为。回队提示的取舍由 Vamsinger 作出。现有材料没有提供其他实验室使用者对该提示的试用评价。

## 实现与设计依据

2026-12-11，原核对基线为 `0d41ff91ca8d7e0587f5a4fda02c57269c82b0a5`。

设计稿在原序回队后示例写入「已按原排队顺序返回队列」。FR-02、FR-03、FR-04、AC-14、AC-15 和 Story 4.2 要求保留原序号，显示当前队位、等待原因和相应取消资格。独立提示属于设计稿提出的补充表达。历史 Edge 复测已看到较新回队快照更新队位和原因，并拒绝较旧响应。[设计稿](../../_bmad-output/planning-artifacts/ux-designs/ux-LabQueue-2026-11-19/EXPERIENCE.md) · [PRD](../../_bmad-output/planning-artifacts/prds/prd-LabQueue-2026-11-18/prd.md) · [Story 4.2](../../_bmad-output/implementation-artifacts/spec-4-2-核实未启动后原序回队.md) · [历史 Edge 记录](../ux-review/states.md)

现有任务快照提供当前状态、队位、入队序号、等待原因和取消资格。其中 `requeue_required` 表示更早的任务须先回队，是当前派发阻塞原因。[服务端回队记录](../../src/labqueue/leases.py)保存在 `verified_requeues` 表中，但列表和详情使用的快照没有可证明本任务已完成回队的字段。[快照定义](../../src/labqueue/submissions.py) · [页面状态映射](../../src/labqueue/static/tasks.js) · [使用指南](../user-guide.md)

## 后续增加提示的条件

服务端需要在列表和详情共用的数据中明确标出本任务确已回队，并约定提示在刷新、重开和进入终态时何时消失。复验应覆盖首次入队、其他任务取消引起的队位前移、本人取消先提交、旧响应迟到和两页显示一致性。
