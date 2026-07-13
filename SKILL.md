---
name: svd-translator
description: >
  Translate embedded hardware description XML files (CMSIS-SVD, register maps, peripheral
  descriptions) from English to professional Chinese. Use whenever the user needs to translate,
  localize, or Chinese-ify SVD files, hardware register XMLs, or any embedded system description
  files organized by peripheral/module. Triggers on "translate SVD", "SVD 翻译", "Chinese SVD",
  "hardware register translation", "外设描述翻译", "寄存器描述汉化", "硬件 XML 翻译",
  "STM32 中文 SVD", "register description localization", or any request to batch-convert
  technical XML descriptions to Chinese.
---

# SVD Translator — Embedded Hardware Description Localization

Translate CMSIS-SVD files (or similar hardware-description XML) from English to Chinese
at production quality. The workflow extracts translatable text per peripheral, fans out
translation to independent sub-agents, applies translations back to the source XML, and
validates the result.

## Why This Approach

SVD files are large (STM32H743 has 108K lines, 71 unique peripherals, ~15,700 translatable
entries). A single agent can't hold the entire file in context, and batch machine translation
produces stiff, inconsistent results. The key insight: **each peripheral is a self-contained
domain** — translating it independently with a dedicated agent preserves contextual coherence
and allows parallelism.

## Three Non-Negotiable Rules

Before starting any phase, internalize these. They govern every decision in the workflow.

**1. Never provide a terminology glossary to translation agents.**
Glossaries create 翻译腔 — stiff, unnatural output where every "enable" becomes 使能
regardless of context. Instead, tell agents to write like a Chinese embedded engineer would.
The result: "计数器使能" where appropriate, "开启定时器" where natural, "使能该位" where concise.

**2. Preserve all identifiers.**
Register names (`CR1`), field names (`CEN`), signal names (`nCS`), and `displayName` values
remain in English. Only translate `description` text.

**3. One agent per peripheral. Never batch multiple peripherals into one agent.**
Contextual coherence comes from the agent understanding one peripheral deeply. Batching
dilutes focus and produces inconsistent terminology within a peripheral.

### Good vs. Bad Translation

| Original | ❌ Stiff (glossary-driven) | ✅ Natural (context-driven) |
|----------|---------------------------|----------------------------|
| Counter enable | 计数器使能位 | 计数器使能 |
| This bit is set by software to enable... | 此位被软件设置以使能... | 此位由软件置 1，使能... |
| Voltage reference buffer ready | 电压参考缓冲器就绪标志 | 电压基准缓冲器已就绪 |
| High impedance mode | 高阻抗模式位 | 高阻抗模式 |
| Note: X | 注意：X | 注意：X |

The natural versions consistently drop redundant "位"/"标志" suffixes and avoid 被-constructions.
They sound like documentation, not translation.

## Workflow

The process has four phases. Execute them in order.

### Phase 1 — Extract

Parse the SVD XML and extract all translatable text, grouped by peripheral, into JSON files.

Run `scripts/extract_svd.py <input.svd> <output_dir>` (see script for details).

This produces:
- One JSON file per unique (non-derived) peripheral in `<output_dir>/source/`
- A manifest at `<output_dir>/manifest.json` with peripheral index and stats

The extraction keys follow a hierarchical dot-notation:
`peripheral.description`, `register.CR1.description`, `register.CR1.field.CEN.description`,
`register.CR1.field.CEN.enum.Enabled.description`, `interrupt.TIM1_BRK.description`

Peripherals marked `derivedFrom` in the SVD inherit descriptions from a base peripheral —
they don't need separate translation. The extraction script handles this automatically.

### Phase 2 — Translate

Fan out translation to sub-agents. **One agent per peripheral.** Use the Agent tool with
`run_in_background: true` to maximize parallelism.

**Agent prompt template** (keep it concise — the key is setting the right tone, not
listing vocabulary):

```
你是嵌入式领域资深技术翻译。请将 {MCU_NAME} 的外设 {PERIPHERAL_NAME}（{功能描述}）的硬件描述从英文翻译成中文。

核心要求：译文应像中文技术文档，通顺自然，拒绝机翻腔。术语根据语境灵活选择。保留寄存器名、位字段名的英文标识。

翻译完成后，将结果写入 {translated_dir}/{PERIPHERAL_NAME}.json，格式与源文件一致。

源文件路径：{source_dir}/{PERIPHERAL_NAME}.json
请先读取该文件，翻译所有 entries 中的英文描述，然后写入翻译目录。
```

**Critical translation principles to convey in the prompt:**

1. **Natural fluency over glossary compliance.** The translation should read like it was
   originally written in Chinese by an embedded engineer. No 翻译腔 (translation-ese).
2. **Flexible terminology.** The same English term may have different Chinese equivalents
   depending on context (e.g., "enable" could be 使能, 启用, or 开启). Do NOT provide
   a rigid glossary — it produces stiff output.
3. **Preserve identifiers.** Register names, field names, signal names, and display names
   stay in English. Only translate `description` text.
4. **Fix source errors silently.** Many SVD files contain typos, truncated descriptions,
   or copy-paste errors (e.g., "LPTIM2 timer interrupt" in an LPTIM3 peripheral). Fix
   these in the translation without fanfare.
5. **Handle long descriptions gracefully.** Some register/field descriptions span
   multiple sentences with technical detail. Preserve all information but restructure
   into natural Chinese paragraph flow.

**Batching strategy:**
- Launch 5 agents at a time to keep load manageable
- Start with the smallest peripherals first (they finish quickly and build momentum)
- Move to medium, then large peripherals
- The largest peripherals (MDMA 1332 entries, RCC 833 entries) will take longest —
  launch them early alongside batches of smaller ones

### Phase 3 — Apply

Write translations back to the SVD XML.

Run `scripts/apply_translations.py <input.svd> <translated_dir> <output.svd>`.

The script navigates the XML tree using the dot-notation keys from the translation JSONs
and replaces each element's text content with the Chinese translation. Derived peripherals
automatically inherit their base peripheral's translated descriptions — no extra work needed.

### Phase 4 — Validate

Run `scripts/validate_translations.py` for comprehensive checks:

1. **JSON integrity** — all translation files parse correctly, no missing keys
2. **Untranslated English** — scan for common English patterns that should have been translated
3. **Terminology consistency** — spot-check key terms across a sample of peripherals
4. **XML validity** — verify the output SVD parses correctly and all peripherals have descriptions
5. **Spot checks** — verify specific register/field translations against expected keywords

## Quality Standards

A good translation meets these criteria, in order of importance:

1. **Technically accurate.** No information added, removed, or distorted.
2. **Reads naturally in Chinese.** A native speaker wouldn't guess it's translated.
3. **Terminologically appropriate.** Uses terms an embedded engineer would actually use,
   not dictionary translations. "Capture/Compare" → 捕获/比较 is fine; "break function"
   → 刹车功能 is correct for timer break; "dead-time" → 死区 not 死时间.
4. **Consistent within a peripheral.** Same concept, same wording within one peripheral.
   Cross-peripheral consistency is less critical — different agents may have slightly
   different styles, and that's acceptable.

## Bundled Scripts

Three Python scripts handle the mechanical parts of the workflow. Read them when needed rather
than loading them all upfront.

- `scripts/extract_svd.py` — Parse SVD XML, extract descriptions per peripheral, output JSON
- `scripts/apply_translations.py` — Read translated JSONs, write translations back to SVD XML
- `scripts/validate_translations.py` — Multi-dimensional quality checks on the output

All scripts require only Python 3 standard library (`xml.etree.ElementTree`, `json`, `os`, `sys`).
No external dependencies.

## Before You Finish — Re-check the Three Rules

After applying translations, pause and verify:

1. **No glossary was used.** Scan a few random field descriptions. Do they read like
   natural Chinese or like term-for-term substitution? If every "enable" is 使能,
   every "flag" is 标志, and every sentence uses 被-constructions — that's a glossary
   artifact. Accept it only if it still reads naturally.

2. **Identifiers are preserved.** Spot-check 3-4 registers — are all register names
   and field names still in English? `CR1` should never become `控制寄存器1` unless
   that text is in a description field, not a name field.

3. **Source errors were fixed, not propagated.** If the original said "LPTIM2 timer
   interrupt" in an LPTIM3 peripheral, the Chinese output should say LPTIM3. If a field
   description was truncated mid-word, it should be completed.

## Common Pitfalls

- **JSON quote corruption.** Chinese text may contain ASCII `"` characters used as Chinese-style
  quotation marks inside JSON string values. These break JSON parsing. The apply script should
  handle this, but if you encounter JSON decode errors, check for unescaped inner quotes first.
  Fix by replacing inner `"..."` with `"..."` (Unicode curly quotes, U+201C/U+201D).

- **Register name prefixes.** Some SVD files prefix register names with the peripheral name
  (e.g., `RTC_CR` not `CR`, `FDCAN_CCCR` not `CCCR`). The extraction key uses the full name
  as it appears in the XML — don't strip prefixes.

- **Multi-line descriptions.** Many field descriptions span multiple lines in the JSON due to
  their length. The apply script must handle this. The bundled script uses ElementTree's text
  replacement which handles multi-line content correctly.

- **Agent timeout on large peripherals.** Peripherals with 500+ entries may take 3-5 minutes
  per agent. Launch them early and don't wait synchronously — use background execution.
