# 病案镜整改复查

## 目标与实现

质控复核员从实际命中的证据出发，在内置模拟病例的副本上试改已有文书字段。原样例和副本由服务端的同一规则版本重跑。对照按规则 ID 分为新增触发、不再触发、证据有变化和仍触发。每项结果保存两个记录版本的对应字段。即使某一边跳过了该规则，仍可看到那一侧的原始值。

- 复查的结构参考 OHDSI 的行级调查。该项目从汇总检查深入到发生问题的源记录。本地工作台用文书和字段作为证据坐标，可以从结果定位至副本编辑器。 [MiimansaDQD 源码](https://github.com/OHDSI/MiimansaDQD)
- Great Expectations Checkpoint 将检查配置、运行和可保存的结果联系起来。当前实现冻结具体规则版本、两侧病例摘要和字段证据。用户可以复开原快照或显式启动新的复查。 [运行 Checkpoint](https://docs.greatexpectations.io/docs/core/trigger_actions_based_on_results/run_a_checkpoint/) · [GX Core 源码](https://github.com/great-expectations/great_expectations)

## 数据往返

1. 从「整改复查」选择一条合成病例。接口返回可编辑的已存在模拟文书字段，以及原始病例的 SHA-256。身份、署名和入出院事件字段只作对照。
2. 预览请求提供 `case_id`、`baseline_digest`、`synthetic_only: true` 和从字段路径到文本的 `edits` 对象。空字符串表示清空字段。最多 40 项改动，每项 1000 字。`GET /api/rechecks/cases/{id}` 提供字段列表。
3. 保存请求使用相同参数，额外提供预览响应的 `payload_digest`。服务器重新计算结果和摘要。旧预览、基线改动或版本变化会返回 HTTP 409。重复保存完全相同的对照返回原档案。
4. 冻结后通过 `D-编号` 重开。JSON 的 `payload_digest` 对应 `comparison` 对象按 `json.dumps(ensure_ascii=False, sort_keys=True, separators=(",", ":"))` 序列化后的 UTF-8 字节。该 SHA-256 用于检查本地快照是否一致。

模拟副本的档案单独存于 SQLite 的 `recheck_comparisons` 表。原病历、运行归档和人工复核状态各自保留，既有 Nexent MCP 工具的检索范围仍限内置病例和原运行归档。项目未部署用户权限，工作台仅在本机使用。请只填写虚构内容。

## 验收场景

用 RX-001 载入四项示例改动。两端的总发现数均为 3，但新增触发 2 项、不再触发 2 项、证据有变化 1 项。点开跨文书差异可以核对具体字段的旧值和新值。清空参与比对的字段也可能让规则不再触发，仍须人工核对原始依据。界面结果用于模拟质控演示。

新增测试覆盖纯复查预览、指出空字段导致的差异、重复保存、拒绝过期与无效改动、快照篡改检测与归档顺序。
