"""Versioned rules for the simulated inpatient record contract."""

VERSION = "1.1.0"
DOCS = {
    "meta": "入出院事件",
    "admission": "入院记录",
    "course": "首次病程记录",
    "procedure": "操作记录",
    "lab": "检验报告",
    "discharge": "出院记录",
}
FIELDS = {
    "dept": "科室", "ward": "病区", "age": "年龄", "sex": "性别", "admit_at": "入院时间",
    "discharge_at": "出院时间", "chief": "主诉", "illness": "现病史", "past": "既往史",
    "surgery_history": "手术史", "allergy": "过敏记录", "personal": "个人史", "family": "家族史",
    "physical": "查体记录", "temperature": "体温（℃）", "pulse": "脉搏（次/分）",
    "breath": "呼吸（次/分）", "pressure": "血压（mmHg）", "specialty": "专科检查",
    "tests": "辅助检查", "diagnosis": "记录中的判断", "side": "记录中的部位", "onset_at": "记录的起病时间",
    "clinician": "署名", "created_at": "文书完成时间", "features": "病例特点", "differential": "鉴别记录",
    "plan": "计划记录", "reference": "判断依据记录", "result_value": "记录数值", "result_unit": "数值单位",
    "test": "检验项目", "planned": "计划操作", "performed": "实际操作", "started_at": "操作开始",
    "ended_at": "操作结束", "consent_at": "同意文件签署时间", "complication": "操作情况",
    "specimen": "标本类型", "sample_at": "采样时间", "report_at": "报告时间", "recorded_by": "登记人",
    "reason": "入院原因", "hospital_course": "住院经过", "instructions": "出院注意事项记录",
    "review_plan": "复核安排记录", "status": "出院状态记录", "actual_discharge": "记录的离院时间",
    "procedure_performed": "转述操作", "procedure_side": "转述操作部位", "operation_performed": "是否记录为已操作",
}

BASIC = "病历书写基本规范（卫医政发〔2010〕11号）"
BASIC_URL = "https://www.nhc.gov.cn/wjw/gfxwj/201002/79d42b9c8b3f47ee91000d31de116784.shtml"
SOURCE = {
    "B06": {"title": BASIC, "clause": "第六条 · 书写用语与表述", "url": BASIC_URL, "kind": "公开规范"},
    "B08": {"title": BASIC, "clause": "第八条 · 病历署名", "url": BASIC_URL, "kind": "公开规范"},
    "B17": {"title": BASIC, "clause": "第十七条 · 入院记录完成时限", "url": BASIC_URL, "kind": "公开规范"},
    "B18": {"title": BASIC, "clause": "第十八条 · 入院记录内容及要求", "url": BASIC_URL, "kind": "公开规范"},
    "B22": {"title": BASIC, "clause": "第二十二条第（一）项 · 首次病程记录", "url": BASIC_URL, "kind": "公开规范"},
    "DEMO-F": {"title": "病案镜模拟数据规范 v1.0", "clause": "第 1 节 · 模拟字段和记录完整性", "url": "/guide#form", "kind": "模拟约定"},
    "DEMO-Q": {"title": "病案镜模拟数据规范 v1.0", "clause": "第 2 节 · 跨文书一致性及人工复核", "url": "/guide#content", "kind": "模拟约定"},
}

RULES = []


def add(rule_id, layer, title, op, targets, *, source, severity="medium", params=None, advice=None):
    """Register an explicit condition with exact anchor paths."""
    RULES.append({
        "id": rule_id, "layer": layer, "title": title, "op": op,
        "targets": targets, "severity": severity, "source_id": source,
        "source": SOURCE[source], "params": params or {},
        "advice": advice or "核对所示字段的原始记录，确认后按科室流程补录或说明差异。",
    })


def required(doc, prefix, fields, source):
    for key in fields.split():
        add("F-" + prefix + "-" + key.upper(), "form", DOCS[doc] + "缺少" + FIELDS[key],
            "required", [doc + "." + key], source=source,
            severity="high" if key in {"chief", "allergy", "clinician"} else "medium",
            advice="核对原文后补录" + FIELDS[key] + "。如不适用，请按科室规范标注原因。")


required("meta", "CASE", "dept ward age sex admit_at discharge_at", "DEMO-F")
required("admission", "ADM", "chief illness past surgery_history allergy personal family physical temperature pulse breath pressure specialty tests diagnosis", "B18")
required("admission", "ADM", "onset_at", "DEMO-F")

required("course", "CRS", "features plan", "B22")
required("course", "CRS", "differential", "DEMO-F")
required("procedure", "PRC", "planned performed side started_at ended_at consent_at complication", "DEMO-F")
required("lab", "LAB", "test specimen sample_at report_at result_value result_unit recorded_by", "DEMO-F")
required("discharge", "DSC", "reason diagnosis hospital_course instructions review_plan status actual_discharge", "DEMO-F")
for doc, prefix in [("admission", "ADM"), ("course", "CRS"), ("procedure", "PRC"), ("discharge", "DSC")]:
    required(doc, prefix, "clinician", "B08")
    required(doc, prefix, "created_at", "DEMO-F")
for doc, prefix in [("admission", "ADM"), ("course", "CRS"), ("discharge", "DSC")]:
    add("F-DOC-" + prefix, "form", "缺少" + DOCS[doc], "document", [doc], source="DEMO-F", severity="high")
add("F-ADM-DEADLINE", "form", "入院记录超过 24 小时", "deadline",
    ["admission.created_at", "meta.admit_at"], source="B17", severity="high", params={"hours": 24})
add("F-CRS-DEADLINE", "form", "首次病程超过 8 小时", "deadline",
    ["course.created_at", "meta.admit_at"], source="B22", severity="high", params={"hours": 8})
add("F-CASE-AGE_RANGE", "form", "年龄超出模拟字段范围", "number_range", ["meta.age"],
    source="DEMO-F", severity="low", params={"floor": 0, "ceil": 130, "integer": True})
add("F-ADM-PRESSURE_FORMAT", "form", "血压字段书写格式不符", "pattern", ["admission.pressure"],
    source="DEMO-F", severity="low", params={"pattern": r"[0-9]{2,3}/[0-9]{2,3}"})
TIMESTAMP_ADVICE = "核对原文后填写包含日期和时分的模拟本地时间，例如 2026-10-06T08:00。"
add("F-CASE-DATE_FORMAT", "form", "入院时间格式无法解析", "date_format", ["meta.admit_at"],
    source="DEMO-F", severity="high", advice=TIMESTAMP_ADVICE)
for document, prefix, fields in (
    ("meta", "CASE", "discharge_at"),
    ("admission", "ADM", "created_at onset_at"),
    ("course", "CRS", "created_at"),
    ("procedure", "PRC", "created_at started_at ended_at consent_at"),
    ("lab", "LAB", "sample_at report_at"),
    ("discharge", "DSC", "created_at actual_discharge"),
):
    for field in fields.split():
        add(f"F-{prefix}-{field.upper()}_FORMAT", "form", f"{DOCS[document]}的{FIELDS[field]}格式无法解析",
            "date_format", [f"{document}.{field}"], source="DEMO-F", advice=TIMESTAMP_ADVICE)

MISMATCH = [
    ("AGE", "首页与入院记录年龄不一致", "meta.age", "admission.age", "medium"),
    ("SEX", "首页与入院记录性别不一致", "meta.sex", "admission.sex", "medium"),
    ("ADM_CRS_SIDE", "入院记录与首次病程部位不一致", "admission.side", "course.side", "high"),
    ("PRC_DSC_SIDE", "操作记录与出院转述部位不一致", "discharge.procedure_side", "procedure.side", "high"),
    ("CRS_DSC_SIDE", "首次病程与出院记录部位不一致", "course.side", "discharge.side", "high"),
    ("ADM_CRS_ALLERGY", "入院记录与首次病程过敏记录不一致", "admission.allergy", "course.allergy", "high"),
    ("ADM_DSC_ALLERGY", "入院记录与出院过敏记录不一致", "admission.allergy", "discharge.allergy", "high"),
    ("PLANNED_PRC", "同一操作文书计划与实际名称不一致", "procedure.planned", "procedure.performed", "medium"),
    ("PRC_DSC_NAME", "操作记录与出院转述的操作不一致", "procedure.performed", "discharge.procedure_performed", "high"),
]
for ident, title, first, second, severity in MISMATCH:
    add("C-" + ident, "content", title, "mismatch", [first, second], source="DEMO-Q", severity=severity,
        advice="对照两个原文记录及签署时间，确认是否为真实变更。保留变更背景或按流程修正转述。")
add("C-DSC_DATETIME", "content", "离院事件时间与出院记录不一致", "time_mismatch",
    ["meta.discharge_at", "discharge.actual_discharge"], source="DEMO-Q",
    advice="对照两处记录的实际离院时间，核对原文及入出院事件登记。")

CHRONOLOGY = [
    ("DSC_BEFORE_ADM", "出院事件早于入院", "meta.discharge_at", "meta.admit_at"),
    ("ADM_DONE_EARLY", "入院记录完成时间早于入院", "admission.created_at", "meta.admit_at"),
    ("CRS_EARLY", "首次病程完成时间早于入院", "course.created_at", "meta.admit_at"),
    ("PRC_BEFORE_ADM", "住院操作早于入院", "procedure.started_at", "meta.admit_at"),
    ("PRC_ORDER", "操作结束早于开始", "procedure.ended_at", "procedure.started_at"),
    ("CONSENT_ORDER", "同意文件签署晚于操作开始", "procedure.started_at", "procedure.consent_at"),
    ("LAB_ORDER", "检验报告时间早于采样", "lab.report_at", "lab.sample_at"),
    ("ONSET_ORDER", "起病记录晚于入院事件", "meta.admit_at", "admission.onset_at"),
    ("DSC_BEFORE_PRC", "出院事件早于住院操作结束", "meta.discharge_at", "procedure.ended_at"),
]
for ident, title, later, earlier in CHRONOLOGY:
    add("C-" + ident, "content", title, "earlier", [later, earlier], source="DEMO-Q", severity="high",
        advice="核对事件日期、记录时区和相应签署记录。请在确认实际事件后补充时序说明。")
for field, label in [("result_value", "数值"), ("result_unit", "单位")]:
    add("C-LAB-" + field.upper(), "content", "首次病程转述的检验" + label + "与原报告不一致",
        "mismatch", ["course." + field, "lab." + field], source="DEMO-Q", severity="medium",
        params={"match": ["course.test", "lab.test"]},
        advice="以检验报告原文为核对对象，检查是否引用了同一检验项目和同一报告。")
add("C-DX-TRACE", "content", "首次病程记有判断但缺少依据文本", "conditional_empty",
    ["course.reference", "course.diagnosis"], source="DEMO-Q",
    advice="请核对已有临床文书后补充判断依据的来源。")
add("C-DX-CHANGE", "content", "入院和出院记录判断有变更但未说明", "change_unexplained",
    ["admission.diagnosis", "discharge.diagnosis", "discharge.hospital_course"], source="DEMO-Q",
    advice="请人工区分正常诊疗演变与转述错误，必要时在住院经过补充变更缘由。")
add("C-PRC-RECORD", "content", "出院记录显示已操作但缺少操作记录", "declared_missing",
    ["discharge.operation_performed", "procedure"], source="DEMO-Q", severity="high",
    params={"value": "是"}, advice="查找操作记录或核对出院文书中操作状态的记录。")
