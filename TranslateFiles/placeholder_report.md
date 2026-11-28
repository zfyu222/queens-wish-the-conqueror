# 占位符分析报告

- 文件：`queens-wish-the-conqueror_text.csv`
- 逻辑行：23823，物理行：23823

## square_bracket — 1333 次出现
- 方括号标记（变量占位符/BBCode/富文本标签，如 [Player:Name] [i] [color="red"]）
- 建议禁翻正则：`\[[^\[\]\s]{1,60}\]`
- 高频样本：
  - `[P]` ×769
  - `[N]` ×232
  - `[F0]` ×90
  - `[F3]` ×44
  - `[F5]` ×44
  - `[F1]` ×35
  - `[F4]` ×32
  - `[F6]` ×29
  - `[B]` ×29
  - `[F2]` ×27
  - `[PopDaddyGames]` ×1
  - `[Empty]` ×1

## printf — 159 次出现
- printf 格式化符（如 %s %d %.1f %1$s %%）
- 建议禁翻正则：`%(?:\d+\$)?[0-9.+#-]*[sdfoxXeEfgGcr%]`
- 高频样本：
  - `%s` ×106
  - `%d` ×41
  - `%%` ×12

## dollar_var — 33 次出现
- 美元变量（如 ${name} $player）
- 建议禁翻正则：`\$\{[A-Za-z_][A-Za-z0-9_]*\}|\$[A-Za-z_][A-Za-z0-9_]*`
- 高频样本：
  - `$The` ×3
  - `$Use` ×3
  - `$Theft` ×2
  - `$Choosing` ×1
  - `$Start` ×1
  - `$Buy` ×1
  - `$Place` ×1
  - `$Edit` ×1
  - `$Get` ×1
  - `$Quick` ×1
  - `$Journal` ×1
  - `$World` ×1
