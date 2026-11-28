# 翻译操作记录

- 工作流：custom
- 后端：api
- 原文：项目根目录 `queens-wish-the-conqueror_text.csv`
- 正式译文：项目根目录 `queens-wish-the-conqueror_text_translated.csv`
- 中间产物：`TranslateFiles/`

由 game-translate 技能调用流程程序，使用已授权的直连接口或无头 CLI。正文前完成全文术语整理及冻结。
试译：固定随机样本 → pilot_translate → pilot-report → 主 AI pilot-decide；按需 pilot-retry。
试译用于校准流程和风格，不要求逐句零错误；正式译文仍须完整独立审校和导出验收。
正文翻译 → 草稿校验 → 独立润色 → 独立审校 → 验收导出。

常规文本 23,823 条经上述流程正式导出，结构、冻结术语及独立审校门槛均通过。原始批次与返修回复由工作流保存在本机，正式报告绑定源文、译文及冻结词表的 SHA-256。四处最终语境修订和五项保留结论记录在 [裁决记录](reports/standard_rounds/round_00001.main_decisions.json)。
