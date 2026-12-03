# 病历质控审阅的 Nexent 接入

本目录包含可运行的 MCP 服务、智能体系统提示词、Nexent 导入候选和独立验证脚本。目标环境里的模型、工具和知识库资源需绑定后，再由平台导出提交版 `agent.json`。

## 本地验证

单独验收时，在项目根目录执行以下命令。验证会在临时端口启动应用和 MCP，自动使用一次性数据库和随机令牌。脚本验证认证、跨站请求拒绝和快照权限，退出时关闭服务并清理临时文件。

```bash
python3 -B integrations/nexent/smoke.py --isolated
```

从项目根目录按主 README 启动工作台，默认服务地址为 `127.0.0.1:8012`。另开终端启动 MCP 服务：

```bash
python3 -B integrations/nexent/mcp_server.py
```

保留两个服务，运行：

```bash
python3 -B integrations/nexent/smoke.py
```

脚本检查候选结构和提示词一致性，通过 Streamable HTTP 握手发现工具，再调用真实工作台 API。只核对候选时可使用 `--candidate-only`。工作台改端口后，启动 MCP 时用 `--app-url` 指向对应地址。

MCP 默认监听 `http://127.0.0.1:8112/mcp`。工作台与 MCP 测试均使用项目提供的虚构病历。复核、采纳和申诉在工作台完成。

## 在 Nexent 导入并绑定

1. 确认 Nexent 已配置一个支持工具调用的聊天模型。用 **智能体仓库 → 我的智能体 → 导入**，选择 `agent.import-candidate.json`。确认智能体名称为 `record_quality_review`，并在智能体编辑页配置所选模型。
2. 进入 **MCP 仓库 → 我的 MCP → 添加 MCP 服务**。选择「远程」，服务名填 `record-quality-review`，URL 填平台可访问的 MCP 地址。若部署页面提供传输方式选择，选 Streamable HTTP；如设置了令牌，填写对应的 Bearer 认证。执行连通性校验后保存。
3. 在智能体编辑页绑定 MCP 工具，供读取合成病例、预览质控、查询规则、浏览运行索引、查询历史证据及固定演练的算法比较。
4. 创建名为「病历质控审阅知识库」的知识库并上传 `knowledge-seed.md`。索引完成后，在智能体配置中连接该知识库。工具返回的业务字段与引用以工作台的数据为准。
5. 在编辑页验证系统提示词与 `system-prompt.md` 一致。若目标版本在导入时转换了结构化提示词，按同一文件补齐编辑页的职责、约束和示例。测试「列出可供选择的虚构病例。请选择一份并运行质控预览，按工具结果展示证据与依据。」并查看工具调用详情。
6. 在验证成功的实例中保存配置，从 **我的智能体 → 导出** 取得平台生成的 JSON 或 ZIP。提交前移除其中可能出现的私有地址、认证头和密钥。配套保留工具代码、知识文档、部署说明和真实测试记录。

### Nexent 在 Docker 时

仅在自有、可信的本机网络开放 MCP。先在当前终端设置随机且至少 24 字符的 `NEXENT_MCP_TOKEN`，再启动服务：

```bash
python3 -B integrations/nexent/mcp_server.py --host 0.0.0.0
```

在 Docker Desktop 的 Nexent 中，服务 URL 可填 `http://host.docker.internal:8112/mcp`，认证填相同令牌。若更换为反向代理或自有域名，使用 `--allowed-host 你的主机名`，并在可信网络或 TLS 代理下开放 MCP。业务 API 继续只监听本地。

### 北向验证

普通发布后，可在同一终端预先设置 `NEXENT_API_KEY`，用以下命令从本地客户端调用已发布版本：

```bash
python3 -B integrations/nexent/smoke.py --nexent-url http://127.0.0.1:5013
```

脚本向 `POST /nb/v1/chat/run` 发起流式对话并检查最终回复。通过网关时补充其 `/api` 前缀；智能体名称改变时加 `--agent-name`。若服务端不返回工具过程事件，平台调试页可用来核对真实的工具轨迹。

## 实测记录与范围

- 候选通过 Nexent v2.8.3 发布源码中导入数据模型的校验。v2.8.5 的模型源码文件与 v2.8.3 逐字节一致。候选保留待配置的目标实例资源。
- 本地用真实工作台、独立 SQLite 数据库和官方 MCP Python SDK 1.30.0 联测，确认 Streamable HTTP 2025-11-25 可用。基础流程读取虚构病例 RX-001，预览规则并查询来源。SQLite 的运行与审计行数保持不变。跨站 Origin 被拒绝，缺少编号的请求返回明确错误。
- 写入一条合成运行与人工复核后，MCP 能按病例取回冻结证据。检查返回文本和结构化数据一致，同时保留操作备注在本地审计中。查询不创建运行或人工决定。
- 第 7 个工具 `compare_training_repair_methods` 仅接受固定演练 RX-900 或 RX-901 和 1 至 4 处字段预算。只返回贪心与联合搜索的统计、规则版本和搜索范围。具体证据、方案与复查档案通过本地网页查看。
- 第 8 个工具 `summarize_rule_applicability` 汇总原始内置模拟病例，可选择形式或内涵规则。返回四类数量、分母和比率。档案复算、原文和逐项矩阵在本地网页完成。
- 第 9 个工具 `explain_paired_retest` 接受操作者在批次复测页选择复制或下载的匿名摘要。把 JSON 交给智能体后，可得到共同可评估分母、已验证解决数、缺证和新增触发的复核顺序。本工具根据提供的计数复算，逐病例证据留在本机。 [工作台使用说明](../../docs/intake-compare.md)
- 第 10 个工具 `explain_review_agreement` 接受仲裁席主动复制的双人复核矩阵。复算观察一致率、机会一致率、分歧数量和未加权 Cohen κ，并标注小样本或退化原因。 [双人盲审与仲裁](../../docs/adjudication.md)

- 真实病历未参与测试。目标实例上线前，由授权质控人员复核规则、业务口径和数据使用边界。

当前开发环境的 Docker daemon 未运行，也未提供可用的 Nexent 实例或模型凭据。平台导入、模型和知识库绑定、北向对话及正式导出需要在目标实例验证。

## 参考

- [Nexent v2.8.3 导入数据模型](https://github.com/ModelEngine-Group/nexent/blob/v2.8.3/backend/consts/model.py) · [v2.8.5 源码](https://github.com/ModelEngine-Group/nexent/blob/v2.8.5/backend/consts/model.py)
- [Nexent MCP 服务接入](https://modelengine-group.github.io/nexent/zh/integration/integration-in/mcp.html)
- [Nexent 智能体导出](https://modelengine-group.github.io/nexent/zh/integration/integration-out/agents-export.html)
- [Nexent 北向 API](https://modelengine-group.github.io/nexent/zh/integration/integration-out/northbound-api.html)
- [MCP Streamable HTTP 传输规范](https://modelcontextprotocol.io/specification/2025-11-25/basic/transports)
