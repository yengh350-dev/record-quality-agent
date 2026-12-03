# <img src="static/assets/record-lens.png" width="72" height="72" alt="" align="middle"> 病案镜 · 病历质控智能体

病案镜是面向病案质控员的本地工作台，实现 ModelEngine 第 12 题「病历质控（形式 + 内涵）」。质控员可以从一项发现回到病历字段、比较两份文书、登记人工判断，再把待复查或待补证的事项交给下一班。仓库带有可重跑的合成病案与整改复查单样件。

![病案镜工作台实拍。首页的病案索引用于检索合成病历、按科室筛选和调阅交班底单](docs/navigation-home.png)

## 三分钟走一份合成病例

在项目目录使用 Python 3.9 或更新版本运行 `python3 -B app.py`。Mac 也可以双击「打开工作台.command」。在工作台检索 `RX-001`，从「操作记录与出院转述部位不一致」打开关联摘录，看同一部位在两份文书中如何记录。进入人工复核登记意见，或打开整改复查，在副本中试改字段并观察新增、消失和证据变化。[本机工作台](http://127.0.0.1:8012/) · [原文对照实拍](docs/shift-round-review.png) · [复查单 PDF](docs/recheck-signed.pdf)

## 一项发现如何办到结案

[![病历质控主流程。输入病案后运行规则、定位证据、人工复核，再按场景进行整改复查和接班](docs/github/clinical-workflow.svg)](docs/github/clinical-workflow.svg)

| 使用情境 | 工作台里的操作 | 可以回查的证据 |
| --- | --- | --- |
| 单份病历需逐条复核 | 运行质控，打开发现并查看原文，登记采纳或申诉 | 规则版本、字段位置、原文摘录与人工记录 |
| 某项发现需要整改 | 编辑字段副本，复算前后差异，归档后交整改任务复核 | 新增、消失、证据变化及前后版本 |
| 换班，还有事项未办 | 冻结待办取得 H 编号。接班人按风险追查，证据不足时留便笺 | 原底单、接班当时的对照、便笺与复核决定 |
| 调整规则后准备试运行 | 在合成样本批量回归，查看适用性和发布门禁 | 可判定情况、回归差异和冻结报告 |

[交班工作流及实拍](docs/shift-book.md) · [发布门禁](docs/release-gate.md) · [本地工作区备份与恢复](docs/workspace-recovery.md)

## 后端怎样保留证据

[![病案镜后端架构。Web 工作台经本地 HTTP 服务调用规则、人工复核、交班与批次复测模块，并将业务档案保存在 SQLite](docs/github/clinical-architecture.svg)](docs/github/clinical-architecture.svg)

[规则引擎](engine.py)负责输出形式和内涵发现，[适用性模块](applicability.py)区分通过、命中、证据不足和不适用。[交班簿](shift_book.py)保存底单，再参照当前状态分组。[接班阅办](shift_round.py)按文书风险排序，同风险优先显示新进待办。[整改复查](recheck.py)构建副本与证据差异。[Nexent 接入](integrations/nexent/README.md)提供 MCP 服务与导入候选，可按部署环境配置。

[界面与流程图索引](docs/github/README.md) · [版本记录](CHANGELOG.md) · [MIT 许可证](LICENSE)

[查看文书证据与状态流转图解](docs/github/clinical-evidence.svg)

---

## 完整操作与开发文档

ModelEngine 开发者激励首期，第 12 题「病历质控（形式 + 内涵）」的本地可运行参赛原型。

病案索引按科室、风险或编号定位文书，持交班号也能直接重开底单。接班人从当前应办事项进原文，证据不足时可以写便笺、先看下一项。[病案索引实拍](docs/navigation-home.png) · [接班阅办说明](docs/shift-book.md)

采购方可在现场核验后记录试点决定、适用范围、跟进人和下一步。依据有变化时，页面会提示复议。[采购评审说明](docs/pilot-meeting.md)

## 从 Finder 打开

本机需要 Python 3.9 或更新版本。两种工作区可以同时打开。

| 用途 | 从项目文件夹进入 | 停止与排查 |
| --- | --- | --- |
| 日常工作 | 双击「打开工作台.command」继续使用原工作库 | 在同一目录双击「停止工作台」或「试用自检」 |
| 现场演练 | 在「现场试用」文件夹双击「打开试用工作台.command」，页顶会显示「现场试用库」 | 在「现场试用」内双击「停止试用工作台」或「试用库自检」 |

试用库首次打开会载入随包样例，重开可继续上次演练。关闭浏览器后服务仍会运行。 [打开本机试用库](http://127.0.0.1:8112/)

从病案索引的「待复核交班单」冻结一个科室的待办，记下 H 编号。接班人可从交班簿重开原单，核对仍待办、已登记、版本需查证和后来新增的待办，再保存接班时的对照。 [操作与样例](docs/shift-book.md)

采购方可以从页面底部打开「试用验收」，运行固定样例、记录实际用时和问题，导出 JSON 或打印。下一位评估者可导入上轮记录，重新核验并对照两轮意见。 [试用验收](http://127.0.0.1:8112/static/pilot.html) · [复验实拍](docs/pilot-comparison.png)

## 本地运行

需要 Python 3.9 或以上，系统自带 SQLite 即可。进入本项目目录，执行：

```sh
python3 -B app.py
```

打开 [http://127.0.0.1:8012](http://127.0.0.1:8012)。首页是 32 份合成病历的检索入口。打开病例后可依次进入发现、证据原文或人工复核。批次工作与质控管理各自设有目录。[新版操作路径与实拍](docs/navigation.md)。首次运行时会创建 `.local/reviews.sqlite3` 保存质控运行和人工处理记录。通过环境变量 `RECORD_QUALITY_DB` 可指定数据库路径。使用 `--port` 可以修改端口。默认仅监听本机回环地址。联调时若使用自定义局域网主机名，可通过 `RECORD_QUALITY_ALLOWED_HOSTS` 添加逗号分隔的主机名。工作台的写入接口接受 JSON 请求并检查浏览器同源访问。

### 现场演示用例

1. 从首页打开 **RX-001**，运行质控。在「质控发现」选内涵，进入「操作记录与出院转述部位不一致」，打开出院记录或操作记录的摘录，核对高亮原文字段。返回该发现进入「人工复核」采纳或申诉。在「质控管理 → 历史档案 → 审计记录」可筛选处理结果，导出 CSV。
2. 在批量质控全选 32 份合成病例，运行批量，查看科室汇总。点击「查看运行快照」，展开病例和历史证据，核对规则版本与摘要指纹并导出 JSON。用 **RX-005** 展示首次病程在 8 小时边界内正确通过。
3. 在规则库查阅首次病程时限与模拟字段约定。在使用说明点击复算评测，可以核对合成样本上的检出率、定位和来源映射。
4. 从 **RX-001** 的病例页进入「整改复查」。点击「载入示例改动」再运行，查看新增 2 项、不再触发 2 项、证据变化 1 项的混合结果。两个版本的发现总数均为 3。展开任一发现对照字段原文，可再编辑副本，或保存本次结果后复开档案并下载 JSON。此流程使用内置模拟病历与虚构文字。
5. 打开「冲突推演」，选 **RX-900** 检查 12 项同源候选和最多 4 处字段的联合试改。选 **RX-901** 对照贪心与联合搜索。锁定关联字段可重新求解。把选中的方案载入可撤回的复查副本后，再显式运行复查和保存档案。
6. 打开「规则覆盖」，查看 32 份样例与 98 条规则的四态矩阵。点击证据不足项，核对缺字段、缺文书或日期格式。选择「载入演练对照」，在「仅看变化」打开 RX-003 的检验数值规则，核对它为什么变为不适用。也可选取不同病例的已存复查档案，在同一规则版本下批量复算并导出当前筛选的 CSV。
7. 打开「发布门禁」。先看基线对照，再选择「压力演练」运行门禁。在复现样本组点击 B-10，展开不同检验项触发误报的证据。冻结报告后，可校验重跑或导出带指纹的 JSON。
8. 打开「整改任务」，载入模拟任务与复查样例。选择 RX-001 的部位冲突任务，分派整改席后开始处理。提交该病例已冻结的复查档案，核对原文及规则状态，再复核关闭或重开。也可从任一有证据的质控快照建立任务。
9. 打开「病历接入」，载入四例虚构样本并确认来源，运行预检。点击「入院时间」对应的取证点 `meta.admit_at`，筛出受该时间影响的病例。在病例证据中切换字段映射、规则发现和覆盖状态。确认后归档整批，重开 `I-1` 并下载带指纹的报告。
10. 打开「批次复测」，载入教学对照。按同编号对照三例与 98 条规则。先查看「可判断且不再触发」的左右部位，再点「证据不足」核对年龄空值。新增一例、退出一例在病例构成中单列。支持导出带指纹的报告，或复制仅含匿名计数的智能体摘要。
11. 打开「双人仲裁」，载入教学审阅并凭独立代码打开 A、B 两席。两席各自核对 7 个配对项并提交。仲裁席刷新后可查看 4/7 的一致性、分歧和两侧证据，记录最终标签与理由。冻结后可以导出参考集或复制匿名一致性矩阵。

右上角「查找功能」支持中文任务词、方向键和回车。用 ⌘K 或 Ctrl+K 打开，Esc 关闭。 [盲审意见点选实录](docs/adjudication-choice.mp4) · [复验脚本](tools/verify_blind_review.py)

[病例内的操作路径](docs/navigation.md) · [下载整改复查单 PDF，含模拟人工复核登记](docs/recheck-signed.pdf)

## 项目结构

| 位置 | 内容 |
|---|---|
| `app.py` | 本地工作台 API、SQLite 运行记录和人工审计 |
| `engine.py` 与 `rules.py` | 双层质控引擎、版本化条件、证据锚点、来源映射 |
| `data/cases.json` | 32 份纯合成病历 |
| `data/golden.json` | 逐病例的规则命中和主要证据位置标注 |
| `data/build_fixtures.py` | 不依赖质控引擎的样例与基准构建脚本 |
| [设计与提示词](docs/design-and-prompts.md) | 实施设计、主智能体提示词、结果校验要求 |
| [评测报告](docs/evaluation.md) | 复算方式、指标结果和适用边界 |
| [运行归档与复核追溯](docs/upgrade-decisions.md) | GitHub 设计参考、改动决策与快照校验 |
| [整改复查设计](docs/recheck-workflow.md) | 字段副本、规则变化分类、归档指纹和开源参考 |
| [冲突推演与算法验证](docs/planner.md) | 规则依赖、同源候选、约束搜索和可复现对照 |
| [规则覆盖与批量复查](docs/applicability.md) | 判定条件、分母、对照指纹、CSV 范围与公开参考 |
| [规则发布门禁](docs/release-gate.md) | 试验规则包、锁定标注、最小复现样本组和冻结验收 |
| [整改任务台](docs/taskdesk.md) | 席位、流转约束、关闭证据和精确双席排程 |
| [病历接入与批量核查](docs/intake.md) | 虚构批次契约、字段状态、取证优先级及归档校验 |
| [接入示例 JSON](data/intake-example.json) | 四例可运行的虚构批次，含多种字段状态与原文证据 |
| [接入批次复测对照](docs/intake-compare.md) | 逐条配对、四态转换、前后证据与匿名摘要 |
| [复测示例 JSON](data/intake-followup.json) | 修正、缺证、不适用、新触发和病例构成变化的样本 |
| [双人盲审与仲裁](docs/adjudication.md) | 角色隔离、分歧处理、κ 计算及有来源的参考集 |

## 接口

| 方法 | 路径 | 用途 |
|---|---|---|
| GET | `/api/health` | 健康检查 |
| GET | `/api/cases` | 病例和待复核列表 |
| GET | `/api/cases/{id}` | 合成病历、质控结果与处理记录 |
| POST | `/api/cases/{id}/review` | 运行质控。传入 `{"preview_only": true}` 可预览 |
| POST | `/api/batch` | 批量质控。传入 `{"case_ids":["RX-001","RX-005"]}` |
| GET | `/api/rules?q=病程&layer=form` | 搜索规则 |
| GET | `/api/knowledge?q=时限` | 搜索规则来源 |
| POST | `/api/cases/{id}/feedback` | 提交发现 ID、复核状态、说明和可选的 `expected_event_id`、`expected_rule_version`、`expected_record_digest` |
| GET | `/api/runs?kind=batch&case_id=RX-001` | 归档分页，支持运行类型和病例筛选 |
| GET | `/api/runs/{run_key}` 与 `/api/export/runs/{run_key}` | 带来源和摘要指纹的证据快照及 JSON 下载 |
| GET | `/api/audit` 与 `/api/export/audit` | 支持 `case_id`、`q`、`decision`、UTC `since` 与 `until` 的人工审计分页和同范围 CSV |
| GET | `/api/evaluation` | 复算合成质控基准 |
| GET | `/api/rechecks/cases/RX-001` | 读取内置模拟样例、可编辑字段和原始指纹 |
| POST | `/api/rechecks/preview` 与 `/api/rechecks/save` | 重跑原样例和副本，预览或冻结对照。参见复查文档的请求参数 |
| GET | `/api/rechecks?case_id=RX-001`、`/api/rechecks/{key}`、`/api/export/rechecks/{key}` | 分页查询、打开并导出已保存的模拟复查快照 |
| GET | `/api/planner` 与 `/api/planner/RX-900?budget=4` | 查看演练场景、规则依赖和全量重跑方案，支持逗号分隔的 `locked` 字段 |
| GET | `/api/applicability`、`/api/applicability/cell`、`/api/export/applicability` | 四态批量矩阵、具体字段依据与同范围导出。可复算指定整改档案 |
| GET / POST | `/api/release-gate`、`/api/release-gate/preview`、`/api/release-gate/save` | 试验配置、只读预览与冻结报告 |
| GET / POST | `/api/release-gate/{key}`、`/api/release-gate/{key}/replay`、`/api/export/release-gate/{key}` | 重开报告、校验重跑与导出 JSON |
| GET / POST | `/api/tasks`、`/api/tasks/{key}`、`/api/tasks/from-run`、`/api/tasks/demo`、`/api/tasks/{key}/transition` | 队列和双席排程、快照导入、版本化任务流转 |
| GET | `/api/intake`、`/api/intake/example` | 分组字段表、最近归档及可直接载入的虚构样例 |
| POST | `/api/intake/preview`、`/api/intake/archive` | 结构预检与批量核查，确认指纹后整批归档 |
| GET | `/api/intake/{key}`、`/api/export/intake/{key}` | 重开并验证冻结报告与下载 JSON |
| GET / POST | `/api/intake/compare`、`/api/intake/compare/demo` | 查看可选归档或运行配对对照，加载两份教学归档 |
| GET | `/api/intake/compare/cell`、`/api/export/intake/compare` | 带对照指纹的逐项原文和复测报告导出 |
| GET / POST | `/api/adjudication`、`/api/adjudication/create`、`/api/adjudication/demo` | 可选归档、固定证据与新席位 |
| POST | `/api/adjudication/read`、`/api/adjudication/submit`、`/api/adjudication/finalize`、`/api/adjudication/export` | 读本席、提交独立意见、逐项仲裁、导出参考集 |

Nexent 集成使用相同的本地规则引擎与模拟病例接口。将平台导出的配置、模型及对应知识库和 MCP 配置放在同一联调环境，确认平台能实际调用并返回带原文的证据后，才能作为平台验收材料。使用平台接入文档中的步骤生成原生导出文件。

## 复核边界

该工作台为结构化模拟住院文书提供辅助质控。跨文书检查说明是潜在文书差异，人工核对可以解释正常变化。病例库使用内置合成病例，病历接入支持用户自行编写的全虚构样例。接入报告使用独立归档，且规则证据须经人工确认。规则输出和合成评测不可作为临床诊断、患者处理意见或临床真实样本性能证据。比赛中使用的规则和示例均须由质控专家与科室复核。

## 浏览器实测与演示

- [Nexent 集成说明](integrations/nexent/README.md)
- 2.1 工作区的[病历库](docs/navigation-home.png)、[病例](docs/navigation-case.png)、[发现](docs/navigation-finding.png)、[证据](docs/navigation-evidence.png)和[移动端](docs/navigation-mobile.png)
- [运行台账](docs/runs.png)、[历史证据快照](docs/snapshot.png)、[审计筛选](docs/audit.png)
- [副本编辑](docs/recheck-edit.png)、[复查对照](docs/recheck-result.png)、[复查档案](docs/recheck-archive.png)、[移动端复查](docs/recheck-mobile.png)
- [多文书推演](docs/planner-dense.png)、[联合搜索与贪心对照](docs/planner-joint.png)、[移动端原文关系](docs/planner-mobile.png)
- [规则覆盖矩阵](docs/applicability-matrix.png)、[批量前后对照](docs/applicability-comparison.png)、[移动端档案证据](docs/applicability-mobile.png)
- [发布门禁阻断](docs/release-blocked.png)、[冻结报告与重跑](docs/release-archive.png)、[移动端差异证据](docs/release-mobile.png)
- [整改队列与排程](docs/taskdesk-queue.png)、[复核证据](docs/taskdesk-review.png)、[任务关闭](docs/taskdesk-closed.png)、[移动端任务](docs/taskdesk-mobile.png)
- [文件与契约](docs/intake-example.png)、[批次预检](docs/intake-preview.png)、[归档证据](docs/intake-archive.png)、[移动端核查](docs/intake-mobile.png)
- [选择复测归档](docs/intake-compare-select.png)、[配对转换矩阵](docs/intake-compare-matrix.png)、[首测复测证据](docs/intake-compare-evidence.png)、[移动端缺证复核](docs/intake-compare-mobile.png)
- [选择审阅证据](docs/adjudication-select.png)、[独立盲审席](docs/adjudication-blind.png)、[仲裁前一致性](docs/adjudication-agreement.png)、[冻结参考集](docs/adjudication-final.png)、[移动仲裁](docs/adjudication-mobile.png)
- [三分钟主流程演示](docs/demo.mp4)与[字幕导览](docs/demo-transcript.md)

三分钟演示使用新版工作台，从病例列表进入质控发现、证据原文和人工复核。 [逐层操作说明](docs/navigation.md)

代码采用 MIT 许可。

工作库可在应用运行中创建带校验的备份包，再恢复为独立 SQLite 文件。 [备份与恢复演练](docs/workspace-recovery.md)

## 视觉素材

- [新版病历库](docs/navigation-home.png)在主页使用病历扫描场景摄影。[演示封面](docs/cover.png)展示医学文书与模拟病例对照。
- [产品效果图](docs/product-render.png)在临床背景中展示真实运行的复核页面。
- [素材说明](docs/visual-asset.md)记录图像来源。
