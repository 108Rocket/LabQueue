# F01 补充材料接收清单

2026-12-08（UTC+8）已核对八份外部草稿。教程包基线与实查的远端 `main` 均为 `80414a0c13bb767fc8905b10ca5a6ac1bfda8bae`。六份同名文件在 `main` 已存在，内容与包内基线逐字节相同，草稿均修改了同名文件。两份新文件在包内基线与 `main` 均缺失。八份材料的内容均待复核。[F01 回执](receipts/F01.md)

## 归属与处理阶段

接收副本保存在仓库外教程的 `补充交接材料/本地未提交材料/<项目路径>`。下表的项目路径同时用于定位副本和对应的项目落点。各阶段处理正文前，再与当时的 `main` 比较。

| 项目路径 | 归属 | 相对当前 `main` | 处理阶段与依赖 |
| --- | --- | --- | --- |
| `decision-log.md` | 108Rocket，Clever 复核 | 已存在，有同文件修改。草稿重排编号和证据结构 | F05 逐条核对并决定是否采用，和早期索引、历史存档一起处理。 |
| `docs/decision-evidence-early.md` | 108Rocket | 缺失，草稿新增早期来源索引 | F05 核对来源可访问性及摘录，供决策日志与 F14 复盘引用。 |
| `docs/decision-log-history.md` | 108Rocket | 缺失，草稿新增整理前的历史存档 | F05 核对与历史正文的对应关系，与决策日志同步处理。 |
| `retrospective.md` | Clever。108Rocket 先交接决策来源依赖 | 已存在，有同文件修改。草稿调整决策抽核段落及证据表 | F01 登记对前述三份决策材料的依赖，F05 核对决策来源，F14 由 Clever 处理复盘正文和结论。 |
| `docs/course-requirements.md` | 108Rocket | 已存在，有同文件修改。草稿只更改决策日志一行 | F13 按 F05 的复核结果及已有证据更新交付状态。 |
| `docs/remaining-tasks.md` | 108Rocket | 已存在，有同文件修改。草稿包含 2026-12-07 的 T0–T10 规划和不同时间截面的实验状态 | F01 核对现行 Sprint 与归档后更新入口，保留有日期的历史规划。当前收尾按 G/F 任务编号推进。 |
| `docs/collaborator-handoff.md` | 108Rocket | 已存在，有同文件修改。草稿增加指向 T0–T10 的派工说明 | F13 统一交接文档入口，使用当前进度表的编号。 |
| `docs/team-allocation.md` | 108Rocket | 已存在，有同文件修改。草稿增加指向 T0–T10 的分工说明 | F13 核对分工和成员确认，使用当前进度表的编号。 |

F01 依据教程草稿定位 T0–T10 的历史出处。草稿内的本机交接包路径和准备期“尚未执行”描述属于当时记录；当前实验入口来自已归档的两路首交。决策日志、课程要求和复盘中的草稿结论留待对应任务核验。[课程收尾进度](../course-closeout-status.md) · [实验 A 归档](../experiments/experiment-a-2026-12-07/README.md)

## SHA-256 核对

对照教程的 `补充交接材料/基线、差异及文件哈希/文件哈希.json`，使用原始文件字节核对草稿和包内基线，并从 Git 读取包内基线提交和最新 `main` 的文件内容。下表列出实算哈希。六份已有文件的基线副本、基线提交及 `main` 哈希逐项一致。两份新增文件的基线哈希为 `null`。八份差异文件也通过教程外层清单校验。

| 项目路径 | 草稿 SHA-256（均与清单一致） | 基线副本与 `main` SHA-256 |
| --- | --- | --- |
| `decision-log.md` | `3cc84ec592bf83790c762ac06abd3cd5c4e8708772db3d986ca1653244abe1a2` | `658c02ee6e6aadaf1f13a4c07b78e3a512d59d3b14065a5cb70e3f9daa1193b5` |
| `docs/decision-evidence-early.md` | `dd011341187f54221edb9ac3e20aff322564478655f1042e4b4af81f8aa4787e` | 缺失 |
| `docs/decision-log-history.md` | `e5ea818b51f074ecff6344ee9ec5b788e1463768e79875375232d56842b8560e` | 缺失 |
| `retrospective.md` | `8fd4e611318343b63458f1d88fb7d02b5ee98df013258c0808d6d196bfd39d77` | `8fe78ca27944e69da8cc900ecc6ed800614020302effa587e01768cf9b330148` |
| `docs/course-requirements.md` | `4ad091aa75e141b7ee5acc62780a984af1303dee7a133671e78fbe1de0a23454` | `ab768740340ffbf7384cb97f510ac35aaef6a6eee0d9cd8fc27f088b736d4986` |
| `docs/remaining-tasks.md` | `55267af8a6571d91511dd2004ceed46ce92463cdb179ebc839eb5acf89217392` | `c96d1a810e335cdd2075126c876400b3165da1688956c3c3699e763cbe069c47` |
| `docs/collaborator-handoff.md` | `ada44c37c2d30c079df6a98f42a947921c928e1be57809c16c8df455a0e55a25` | `85e0a9bb7c93dceb9ca4f2740bf5248c75acac408cb7a9be7c96b59c07d3bb23` |
| `docs/team-allocation.md` | `4890c45e93f50235decda386f4b28c1e97204476a9cd9aaf1e525a9bace88d5b` | `8ac97d29248c31fcbe6e50bacfcf938011d10e851a89587c72851b7612fbc09c` |
