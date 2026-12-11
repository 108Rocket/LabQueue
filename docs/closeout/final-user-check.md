# F16 · 最终使用入口基线核对

2026-12-11。核对对象为 GitHub main 合并提交 0d41ff91ca8d7e0587f5a4fda02c57269c82b0a5。以下记录覆盖实际完成的基线检查与模拟入口测试，正式的本人最终使用核对待补。[最终交付 PR #24](https://github.com/108Rocket/LabQueue/pull/24)

| 范围 | 对象及实际结果 |
| --- | --- |
| 与最终技术验收对象比对 | 相对 4b68d232f16e764760e6391cd77bbb3b18abccb3，候选源码、测试、启动脚本、两个锁文件、项目配置和原使用指南一致。命令退出 0，差异为空。 |
| 启动及网页入口 | 当前候选的独立本机服务上，首页与健康接口均返回 HTTP 200。rare 本人交回提交后的任务详情、全局队位 1 和暂停派发提示。 |
| 取消与焦点、账号隔离、换号 | 同一候选的 Edge 158.0.437.0.45／Playwright 1.62.1 自动化通过 7 项。两次前进／后退重新加载的采样内未出现其他账号数据。历史缓存直接恢复与这些场景的本人观察仍待核对。 |
| 页面回归 | Windows、Node.js 24.22.3，项目 Python 3.12.14 供任务页夹具使用。两份页面测试共 77 项通过，0 失败、0 跳过，退出码 0。 |

~~~powershell
git diff --exit-code 4b68d232f16e764760e6391cd77bbb3b18abccb3 0d41ff91ca8d7e0587f5a4fda02c57269c82b0a5 -- src tests scripts uv.lock package-lock.json pyproject.toml docs/user-guide.md
node --test tests/submission_page.test.cjs tests/tasks_page.test.cjs
~~~

复盘已合入。F03 本人观察与 F04 真实用户依据仍有缺口，本次尚未取得 rare 对最终使用指南的完整操作确认及 Clever 交叉核对。指南本次的回队说明为文档补充。[课程复盘](../../retrospective.md) · [技术验收记录](final-delivery.md#里程碑和最终验证) · [F03 浏览器证据](receipts/F03.md) · [F04 回执](receipts/F04.md)

## PR #25 合并前核对 · 2026-12-11

| 检查 | 对象、方法和结果 |
| --- | --- |
| GitHub 合并预览 | 获取 refs/pull/25/merge，预览提交为 1f60c0d4461839e615a4a54d69517bbe39a29880。在本地对照 PR head 4525ca414e94afd7a2e1b68db3e89c3c48ed3377，git diff --exit-code 退出 0，文件树相同。该预览为检查时的 GitHub 临时对象。[PR #25](https://github.com/108Rocket/LabQueue/pull/25) |
| 本地启动烟测 | 在 PR head 上，Windows、Python 3.12.14、uv 0.13.0。加载 scripts/env.ps1 后运行 uv run --locked python scripts/check_install.py，退出码 0。独立临时库的健康、登录、提交、列表和详情共 5 个 HTTP 响应均为 200，任务队位为 1。默认用户库路径未纳入这次检查。 |
| Chrome 交叉核对 | PR head 上以 Chrome 158.0.8127.108（无头）、Playwright 1.62.1 复跑 7 个浏览器场景，退出码 0。确认键盘焦点、两账号任务隔离和旧页清屏。两次前进／后退均重新加载，每次 22 次采样未出现旧任务名或输出，直接从历史缓存恢复仍待验证。独立临时库已清理。[Chrome 逐项数据](../ux-review/closeout/f16-chrome-evidence.json) |

~~~powershell
. ./scripts/env.ps1
uv run --locked python scripts/check_install.py
$f16Run = Join-Path ([IO.Path]::GetTempPath()) 'labqueue-f16-chrome-2q5fsvrx.qkc'
$env:NODE_PATH = Join-Path ([IO.Path]::GetTempPath()) 'labqueue-f03-automation-g04ep3kg.2mo/node_modules'
$env:F03_EDGE = 'C:/Program Files/Google/Chrome/Application/chrome.exe'
uv run --locked python (Join-Path $f16Run 'f03_automated.py')
~~~

使用指南已补写键盘取消及换号后返回旧详情的操作说明。这些结果为合并前技术核对，F16 的本人最终使用确认仍待补充。[使用指南](../user-guide.md)
