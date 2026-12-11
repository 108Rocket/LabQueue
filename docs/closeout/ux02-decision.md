# UX-02 · 回队说明核对

2026-12-11，核对对象为 0d41ff91ca8d7e0587f5a4fda02c57269c82b0a5。建议本次交付保留现有队位与等待原因，并在指南里解释页面能确认的事实。独立回队提示作为待评议的体验改进，最终取舍待组内确认。

设计稿在原序回队后示例写入「已按原排队顺序返回队列」。FR-02、FR-03、FR-04、AC-14、AC-15 和 Story 4.2 要求保留原序号，显示当前队位、等待原因和相应取消资格。独立提示属于设计稿提出的补充表达。历史 Edge 复测已看到较新回队快照更新队位和原因，并拒绝较旧响应。[设计稿](../../_bmad-output/planning-artifacts/ux-designs/ux-LabQueue-2026-11-19/EXPERIENCE.md) · [PRD](../../_bmad-output/planning-artifacts/prds/prd-LabQueue-2026-11-18/prd.md) · [Story 4.2](../../_bmad-output/implementation-artifacts/spec-4-2-核实未启动后原序回队.md) · [历史 Edge 记录](../ux-review/states.md)

现有任务快照提供当前状态、队位、入队序号、等待原因和取消资格。其中 `requeue_required` 表示更早的任务须先回队，是当前派发阻塞原因。现有快照没有可证明本任务已完成回队的字段。[快照定义](../../src/labqueue/submissions.py) · [页面状态映射](../../src/labqueue/static/tasks.js) · [使用指南](../user-guide.md)

如决定增加提示，列表与详情应共用服务端已提交的回队事实，并明确提示在刷新、重开和终态时的显示条件。相应验证需覆盖首次入队、取消先提交、较旧响应晚到以及两页一致。真实用户反馈与组内裁决当前均待补充。
