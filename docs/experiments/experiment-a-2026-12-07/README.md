# 实验 A：首次交付证据与首审入口

状态：X、Y 已于 2026-12-07 同日首次交付；共同外部首审、必要修复、五项指标和实验结论待完成。归档进入 main 不代表实验验收通过或 M4 完成。

## 接手时先看

1. 阅读[统一首审交接说明](first-delivery/README.md)和[共同评审标准](first-delivery/review-rubric.md)。
2. 可直接[下载完整首审包](first-review.zip)，也可浏览下方已展开的证据。两份 source.zip 分别解压到仓库外的独立评审目录；不要覆盖主项目或原始实验目录。
3. 两路各自完成同标准首审并保存报告，再统一反馈修复；首审结果不得用实现者自测或 X 的内部评审替代。

## 已保存的对象

| 路线 | 输入与任务 | 初始提交 | 首次交付提交 | 首次交付时间（UTC+8） | 实现会话自测 |
| --- | --- | --- | --- | --- | --- |
| X | 完整规划 + BMAD；本人任务列表 | d03f4c25ef10af7ba38a21007fd83762341b8517 | 23ab352f6f3839b4b8bf88eebfeb8bc4e89d6c4e | 2026-12-07 18:29:19 | Python 39 项、Node 8 项；Ruff 通过 |
| Y | 自然语言需求；本人任务详情 | c48eda749d0a904656a728543f802e4dc0bb46ac | dee6b5a8cd491649433766c384a902955af7b903 | 2026-12-07 17:07:29 | Python 34 项、Node 8 项；Ruff 通过 |

这些提交属于隔离实验的本地仓库，不是主项目历史中的提交；初始输入及首次交付通过 Git 归档 ZIP 保存，完整提交号也保留在收据和 ZIP 注释中。归档过程没有改动实验实现，也没有重跑应用测试。

| 证据 | X | Y |
| --- | --- | --- |
| 初始输入 | [baseline.zip](first-delivery/X/baseline.zip) | [baseline.zip](first-delivery/Y/baseline.zip) |
| 首交源码与测试 | [source.zip](first-delivery/X/source.zip) | [source.zip](first-delivery/Y/source.zip) |
| 首交收据 | [receipt.json](first-delivery/X/receipt.json) | [receipt.json](first-delivery/Y/receipt.json) |
| 会话导出 | [chat-export.json](first-delivery/X/chat-export.json) | [chat-export.json](first-delivery/Y/chat-export.json) |
| 原测试命令证据 | [test-command-evidence.json](first-delivery/X/test-command-evidence.json) | [test-command-evidence.json](first-delivery/Y/test-command-evidence.json) |
| 派题提示词 | [X-L.md](preparation/prompts/X-L.md) | [Y-D.md](preparation/prompts/Y-D.md) |

## 当前指标与局限

- [过程记录](first-delivery/control/process-record.csv)：两路首交各 2 轮人工交互。Y 保留附件澄清，X 保留 uv 启动失败与恢复；工具和子代理往返不另算人工轮数。后续如有修复，另加真实轮次。
- 首审通过率、项目规则违规、ADR 冲突和完成后返工结论仍待外部首审及后续处理，不填零或通过。
- X 的 5 项内部评审改进发生在首次交付前，不是外部首审失败或完成后返工。
- 操作人 Vamsinger，先 Y 后 X；模型 GPT6-Astra / 高为用户声明，界面证据及底层精确版本未提供。X 报告使用继承设置的子代理，Y 未用子代理，不能把实际模型完全一致写成已验证事实。
- 历史题重做，操作者已熟悉相关实现；固定题目、固定顺序、两例样本及题目差异均须在分析中披露。线程墙钟时间不是主动投入人时，不能据此估填规划收益。
- 会话导出不含推理内容，保留工具输出截断标记；它是可追溯记录，不保证未暴露的宿主自动上下文可完全核实。

## 目录与校验

- first-delivery/：原交接包逐字节展开，原 SHA256.json 覆盖其中 24 个内容文件。
- preparation/：原派题、准备检查、依赖清单、启动异常及输入冻结清单。
- first-review.zip：原交接 ZIP，内容未修改。
- SHA256.json：本次仓库归档中除该清单自身外全部文件的 SHA-256。

冻结输入清单记录的是 Windows 工作区字节，Git 归档记录的是提交对象字节。逐项核对发现 X 的 4 个、Y 的 3 个文件仅有 LF/CRLF 换行转换；其余文件字节一致。转换后均与原冻结哈希精确匹配，具体路径及两个哈希见[输入校验记录](input-verification.json)。本次未重写原始清单或归档内容。

原 JSON 中的本机绝对路径仅作为来源记录，不是接手者的运行路径。INPUT-FREEZE.json 指向的冻结清单已放在 preparation/frozen-inputs/20261207T164048+0800/；X/Y-checks.json 位于 preparation/；run-status.json 的 receipt 对应 first-delivery/X/receipt.json 和 first-delivery/Y/receipt.json。准备阶段的“未运行”和收据中的 pushed=false 是当时事实，当前进度以本页为准。

在本目录运行下列 Python 代码可核对所有已归档文件：

```python
import hashlib
import json
from pathlib import Path

root = Path('.')
manifest = json.loads((root / 'SHA256.json').read_text(encoding='utf-8'))
for name, expected in manifest.items():
    assert hashlib.sha256((root / name).read_bytes()).hexdigest() == expected, name
print(f'PASS: {len(manifest)} files')
```

本次归档未包含虚拟环境、工具安装目录、数据库、真实用户任务或凭据。源码仅在 ZIP 内保留，不参与主项目测试发现，也不改变主项目业务功能。

## 下一步与责任

Clever 为统一首审与统计的建议负责人，108Rocket 复核方法和统计口径；尚未记录领取。双方首审结论保存后，需要修复时由 Vamsinger 在原实验会话操作。最后将真实五项指标、结论与局限写入[实验方案](../../experiment-a.md)和[项目复盘](../../../retrospective.md)。
