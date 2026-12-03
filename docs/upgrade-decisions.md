# 病案镜 · 运行归档与复核追溯

## 参考实现

- OpenMRS 将审计数据保留在持久存储，并提供按实体、日期和用户筛选的分页接口。病案镜借鉴按业务对象和操作查询的流程，在合成病例域上实现按病例、规则、状态、时间查询和同范围 CSV 导出。 [OpenMRS 审计管理源码](https://github.com/openmrs/openmrs-esm-audit-log-app) · [OpenMRS 审计模块](https://github.com/openmrs/openmrs-module-auditlog)
- HL7 FHIR 的 DetectedIssue 提供发现、证据及处理措施的表达，Provenance 描述资源由哪个活动产生。本项目将运行结果与人工复核分别保存。快照包含规则版本、病例指纹和每条规则的原文片段，操作日志保存决定及其适用版本。项目没有声明支持 FHIR 接口。 [HL7 FHIR 源码](https://github.com/HL7/fhir) · [DetectedIssue](https://hl7.org/fhir/R4/detectedissue.html) · [Provenance](https://hl7.org/fhir/R4/provenance.html)

## 落地决策

| 问题 | 实现与验证 |
| --- | --- |
| 查到旧批次时只见总数 | 单份或批量运行与病例索引在一个 SQLite 事务中写入。运行详情保存 JSON 证据快照，与后续复核分开。快照从数据库读取时校验 SHA-256，出现不一致返回冲突。 |
| 旧数据库不能恢复过去的证据 | 启动自动增加归档表与关联字段。旧运行按原有单案记录显示为旧版摘要，保留时间、规则版本、病例指纹和总数。 |
| 分散在不同文书的证据难以追到原始字段 | 文书索引聚合每份文书的关联发现和最高风险。所选发现展示可点击的原文证据，支持在两个文书间切换和准确定位字段。 |
| 复核过程中同时收到修改 | Web 写入携带最近已见事件编号、规则版本和病例指纹。在写事务内比对版本，冲突时保留原审计记录并刷新对应病例。新的复核决定绑定当时的病历摘要和规则版本。旧版未绑定版本的历史决定单独标注。 |
| 排查时难以重现筛选范围 | 审计页按状态、UTC 日期和关键字分页。CSV 导出沿用同一筛选条件，超过单次导出上限时提示缩小范围。运行详情与审计条目都可深链回当前病例的相关发现。 |

## 检查归档指纹

运行 JSON 文件中的 `payload_digest` 对应 `snapshot` 使用 Python `json.dumps(snapshot, ensure_ascii=False, sort_keys=True, separators=(",", ":"))` 编码后所得 UTF-8 字节的 SHA-256。该指纹用于发现本地快照不一致。生产环境的受信签名、留存期限、角色权限和真实病历接入需要单独设计和验证。
