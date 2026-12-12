# F16 · 最终使用入口基线核对

2026-12-13 的[候选入口与截图](acceptance-de6bafd/README.md#f16-浏览器与使用入口)已更新，已完成独立 AI 复审及脚本复跑，成员交叉签收另列。以下为历史记录。

2026-12-12 更新：Vamsinger 已在 `660f19d` 完成[六批人工走查](../ux-review/manual-2026-12-12/README.md)。最终候选核对仍见 [F16 回执](receipts/F16.md)。下文保留当时的检查范围和结论。

## 12 月 11 日基线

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

## Chrome 历史缓存补测 · 2026-12-11

对象为已合入 PR #25 的 `417d0ff2a5e3d4043d91a9b8069a0264f3da5950`。在 Windows、Chrome 158.0.8127.108（无头模式）、Playwright 1.62.1、Python 3.12.14、Uvicorn 0.54.0 单进程下运行。测试使用本机回环服务、合成账号和独立临时 SQLite 库。浏览器诊断记录了每次历史导航是否恢复原文档、是否重新请求主文档，以及 Chrome 报告的原因。[逐项诊断数据](../ux-review/closeout/f16-history-diagnostics.json)

| 场景 | 实际结果 |
| --- | --- |
| 独立静态页对照 | 后退触发一次历史缓存恢复，`pageshow.persisted=true`，文档标识相同，主文档重新请求为 0。 |
| LabQueue 同账号返回 | 后退重新请求主文档 1 次，`pageshow.persisted=false`。页面随后显示本人任务。Chrome 报告主资源及脚本请求资源的 `Cache-Control: no-store` 和浏览上下文未切换。 |
| 换号后后退或前进至旧任务 | 两次均重新请求主文档 1 次，分别采样 22 次，旧任务名及合成私有输出可见次数均为 0。Chrome 的前进诊断另记录 `CacheControlNoStoreHTTPOnlyCookieModified`。 |

启动命令退出 0，临时服务已停止，临时数据库目录已清理。这一轮证实测试浏览器能恢复静态对照页，也确认了本轮 LabQueue 为什么走重新加载。LabQueue 详情直接由历史缓存恢复的表现及本人最终使用观察仍待验证。

~~~powershell
$f16History = Join-Path ([IO.Path]::GetTempPath()) 'labqueue-f16-history-btkpyvk4.oml'
$env:NODE_PATH = Join-Path ([IO.Path]::GetTempPath()) 'labqueue-f03-automation-g04ep3kg.2mo/node_modules'
$env:F03_EDGE = 'C:/Program Files/Google/Chrome/Application/chrome.exe'
. ./scripts/env.ps1
uv run --locked python (Join-Path $f16History 'f03_automated.py')
~~~
