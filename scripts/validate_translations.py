#!/usr/bin/env python3
"""
SVD 翻译质量综合校验。
检查项: JSON 完整性、未翻译英文残留、术语一致性、XML 有效性、抽查。
"""
import json, os, re, sys
from collections import Counter, defaultdict
import xml.etree.ElementTree as ET

if len(sys.argv) < 2:
    print(f"用法: {sys.argv[0]} <中文.svd> [翻译目录]")
    print(f"  翻译目录默认为 'svd_translations'")
    sys.exit(1)

SVD_ZH = sys.argv[1]
BASE_DIR = sys.argv[2] if len(sys.argv) > 2 else "svd_translations"
SRC = os.path.join(BASE_DIR, "source")
TRANS = os.path.join(BASE_DIR, "translated")
MANIFEST = os.path.join(BASE_DIR, "manifest.json")
REPORT_FILE = os.path.join(BASE_DIR, "validation_report.json")

ISSUES = []


def report(category, peripheral, detail):
    """记录一个校验问题"""
    ISSUES.append((category, peripheral, detail))


# ══════════════════════════════════════════════════════════════
# 1. JSON 结构完整性检查
# ══════════════════════════════════════════════════════════════
print("=" * 60)
print("1. JSON 结构完整性检查")
print("=" * 60)

with open(MANIFEST, 'r', encoding='utf-8') as f:
    manifest = json.load(f)

unique_peripherals = {k: v for k, v in manifest['peripherals'].items() if v['derivedFrom'] is None}

for pname, info in unique_peripherals.items():
    src_file = os.path.join(SRC, info['file'])
    trans_file = os.path.join(TRANS, info['file'])

    if not os.path.exists(trans_file):
        report("MISSING", pname, "缺少翻译文件")
        continue

    try:
        with open(src_file, 'r', encoding='utf-8') as f:
            src_data = json.load(f)
    except Exception as e:
        report("JSON", pname, f"源 JSON 无效: {e}")
        continue

    try:
        with open(trans_file, 'r', encoding='utf-8') as f:
            trans_data = json.load(f)
    except Exception as e:
        report("JSON", pname, f"译文 JSON 无效: {e}")
        continue

    # 检查条目数量
    src_entries = src_data.get('entries', {})
    trans_entries = trans_data.get('entries', {})

    if len(trans_entries) != len(src_entries):
        missing = set(src_entries.keys()) - set(trans_entries.keys())
        extra = set(trans_entries.keys()) - set(src_entries.keys())
        if missing:
            report("MISSING_KEY", pname, f"缺少 {len(missing)} 个键: {list(missing)[:5]}...")
        if extra:
            report("EXTRA_KEY", pname, f"多余 {len(extra)} 个键: {list(extra)[:5]}...")

    # 检查 entry_count 元数据一致
    if trans_data.get('entry_count', 0) != src_data.get('entry_count', 0):
        report("COUNT", pname, f"条目数不匹配: 源={src_data['entry_count']} 译文={trans_data['entry_count']}")

json_issues = sum(1 for i in ISSUES if i[0] in ('MISSING', 'JSON', 'MISSING_KEY', 'EXTRA_KEY', 'COUNT'))
print(f"  JSON 完整性问题: {json_issues}")

# ══════════════════════════════════════════════════════════════
# 2. 未翻译英文检测
# ══════════════════════════════════════════════════════════════
print("\n" + "=" * 60)
print("2. 未翻译英文检测")
print("=" * 60)

# 不应在中文译文中出现的英文模式
ENGLISH_PATTERNS = [
    (r'\bregister\b', 'register'),
    (r'\bcontrol register\b', 'control register'),
    (r'\bstatus register\b', 'status register'),
    (r'\bconfiguration register\b', 'configuration register'),
    (r'\binterrupt\b.*\benable\b', 'interrupt enable'),
    (r'\bThis bit is\b', 'This bit is'),
    (r'\bThese bits are\b', 'These bits are'),
    (r'\bSet and cleared by\b', 'Set and cleared by'),
    (r'\bsoftware to\b', 'software to'),
    (r'\bhardware when\b', 'hardware when'),
    (r'\bread-only\b', 'read-only'),
    (r'\bwrite-only\b', 'write-only'),
    (r'\breserved\b', 'reserved'),
    (r'\bNote:', 'Note:'),
    (r'\bRefer to\b', 'Refer to'),
    (r'\bclock cycles\b', 'clock cycles'),
    (r'\bdata bits\b', 'data bits'),
]

untranslated_count = 0
for pname, info in unique_peripherals.items():
    trans_file = os.path.join(TRANS, info['file'])
    if not os.path.exists(trans_file):
        continue
    with open(trans_file, 'r', encoding='utf-8') as f:
        trans_data = json.load(f)

    entries = trans_data.get('entries', {})
    for key, value in entries.items():
        if not value or key.endswith('.displayName'):
            continue

        for pattern, label in ENGLISH_PATTERNS:
            if re.search(pattern, value, re.IGNORECASE):
                report("UNTRANSLATED", pname, f"{key}: 含英文 '{label}' → \"{value[:80]}\"")
                untranslated_count += 1
                break  # 每个条目只报告一次

print(f"  未翻译英文: {untranslated_count} 处")

# ══════════════════════════════════════════════════════════════
# 3. 核心术语一致性检查
# ══════════════════════════════════════════════════════════════
print("\n" + "=" * 60)
print("3. 核心术语一致性检查")
print("=" * 60)

# 待检查的术语及其预期中文译法（非强制，但应有较高一致性）
TERM_CHECKS = {
    'enable': ['使能', '启用'],
    'disable': ['禁止', '禁用'],
    'interrupt': ['中断'],
    'register': ['寄存器'],
    'control register': ['控制寄存器'],
    'status register': ['状态寄存器'],
    'prescaler': ['预分频器'],
    'counter': ['计数器'],
    'capture/compare': ['捕获/比较'],
    'trigger': ['触发'],
    'filter': ['滤波器', '滤波'],
    'polarity': ['极性'],
    'dead.?time': ['死区'],
    'overrun': ['溢出'],
    'underrun': ['欠载', '下溢'],
    'calibration': ['校准'],
    'break.*timer': ['刹车'],
    'read.?only': ['只读'],
    'write.?only': ['只写'],
}

# 抽取 15 个外设统计术语使用情况
term_usage = defaultdict(lambda: defaultdict(int))

for pname in list(unique_peripherals.keys())[:15]:
    trans_file = os.path.join(TRANS, unique_peripherals[pname]['file'])
    if not os.path.exists(trans_file):
        continue
    with open(trans_file, 'r', encoding='utf-8') as f:
        trans_data = json.load(f)

    entries = trans_data.get('entries', {})
    for key, value in entries.items():
        if not value:
            continue
        for en_term, cn_options in TERM_CHECKS.items():
            if re.search(en_term, value, re.IGNORECASE):
                found = False
                for cn in cn_options:
                    if cn in value:
                        term_usage[en_term][cn] += 1
                        found = True
                        break
                if not found and en_term in value.lower():
                    term_usage[en_term]['[其他]'] += 1

# 报告偏差超过 15% 的术语
inconsistencies = 0
for en_term, cn_counts in term_usage.items():
    if len(cn_counts) > 1 and cn_counts.get('[其他]', 0) == 0:
        total = sum(cn_counts.values())
        others = [(k, v) for k, v in cn_counts.items() if k != cn_counts.most_common(1)[0][0]]
        if others and sum(v for _, v in others) > total * 0.15:
            report("TERM_VAR", "全局", f"'{en_term}' 译法不一致: {dict(cn_counts)}")
            inconsistencies += 1

print(f"  术语不一致（>15%）: {inconsistencies} 个")

# ══════════════════════════════════════════════════════════════
# 4. 输出 SVD XML 校验
# ══════════════════════════════════════════════════════════════
print("\n" + "=" * 60)
print("4. 输出 SVD XML 校验")
print("=" * 60)

if os.path.exists(SVD_ZH):
    try:
        tree = ET.parse(SVD_ZH)
        root = tree.getroot()

        all_p = root.findall('.//peripheral')
        unique_p = [p for p in all_p if not p.get('derivedFrom')]
        derived_p = [p for p in all_p if p.get('derivedFrom')]
        print(f"  总外设: {len(all_p)} (独特 {len(unique_p)}, 派生 {len(derived_p)})")

        # 抽查派生外设是否正确继承了翻译
        for dp in derived_p[:3]:
            name = dp.find('name').text
            base = dp.get('derivedFrom')
            desc = dp.find('description')
            desc_text = desc.text if desc is not None else '无'
            print(f"  派生外设 {name} (←{base}): {desc_text[:50]}")

        # 统计仍为纯英文的外设描述（通常是缩写标识符如 COMP1、CRC 等）
        english_desc_count = 0
        for p in unique_p:
            desc = p.find('description')
            if desc is not None and desc.text:
                name_elem = p.find('name')
                if name_elem is not None and desc.text == name_elem.text:
                    english_desc_count += 1
        print(f"  保留原名的外设描述: {english_desc_count} (缩写标识符)")

        print(f"  XML 有效性: 通过")

    except Exception as e:
        report("XML", "全局", f"XML 解析错误: {e}")
        print(f"  XML 有效性: 失败 - {e}")
else:
    report("MISSING", "全局", f"{SVD_ZH} 不存在")
    print(f"  {SVD_ZH} 不存在!")

# ══════════════════════════════════════════════════════════════
# 5. 翻译质量抽查
# ══════════════════════════════════════════════════════════════
print("\n" + "=" * 60)
print("5. 翻译质量抽查")
print("=" * 60)

# 格式: (外设, 寄存器, 位字段, [必须出现的关键词])
spot_checks = [
    ("RCC", "CR", "HSION", ['内部高速时钟', '使能']),
    ("TIM1", "BDTR", "MOE", ['主输出', '使能']),
    ("GPIOA", "MODER", "MODE0", ['端口', '配置', 'I/O']),
    ("USART1", "CR1", "UE", ['使能']),
    ("DMA1", "S0CR", "EN", ['使能', '流']),
    ("ADC3", "CR", "ADEN", ['使能']),
    ("SPI1", "CR1", "SPE", ['使能']),
    ("Flash", "ACR", "LATENCY", ['等待', '延迟']),
    ("PWR", "CR1", "LPDS", ['深度睡眠', '低功耗']),
    ("EXTI", "RTSR1", "TR0", ['上升沿', '触发']),
    ("I2C1", "CR1", "PE", ['使能']),
    ("WWDG", "CR", "WDGA", ['激活', '看门狗']),
    ("CRC", "CR", "RESET", ['复位']),
]

spot_issues = 0
try:
    tree = ET.parse(SVD_ZH)
    root = tree.getroot()
    for pname, rname, fname, keywords in spot_checks:
        p = root.find(f'.//peripheral[name="{pname}"]')
        if p is None:
            report("SPOT", pname, "外设在 SVD 中未找到")
            spot_issues += 1
            continue

        # 某些 SVD 寄存器名带外设前缀（如 FDCAN_CCCR 而非 CCCR）
        reg = p.find(f'.//register[name="{rname}"]') or p.find(f'.//register[contains(name,"{rname}")]')
        if reg is None:
            report("SPOT", pname, f"寄存器 {rname} 未找到")
            spot_issues += 1
            continue

        field = reg.find(f'.//field[name="{fname}"]')
        if field is None:
            report("SPOT", pname, f"位字段 {rname}.{fname} 未找到")
            spot_issues += 1
            continue

        fdesc = field.find('description')
        if fdesc is None or not fdesc.text:
            report("SPOT", pname, f"位字段 {rname}.{fname} 无描述")
            spot_issues += 1
            continue

        text = fdesc.text
        missing_kw = [kw for kw in keywords if kw not in text]
        if missing_kw:
            report("SPOT", pname, f"{rname}.{fname}: 缺少关键词 {missing_kw}，当前: \"{text[:60]}\"")
            spot_issues += 1
        else:
            print(f"  ✓ {pname}.{rname}.{fname}: {text[:60]}")

except Exception as e:
    report("SPOT", "全局", f"抽查出错: {e}")

print(f"  抽查问题: {spot_issues}")

# ══════════════════════════════════════════════════════════════
# 校验总结
# ══════════════════════════════════════════════════════════════
print("\n" + "=" * 60)
print("校验总结")
print("=" * 60)

total_issues = len(ISSUES)
severity = {
    'MISSING': 0, 'JSON': 0, 'MISSING_KEY': 0, 'EXTRA_KEY': 0, 'COUNT': 0,
    'UNTRANSLATED': 0, 'TERM_VAR': 0, 'XML': 0, 'SPOT': 0
}
for cat, pname, detail in ISSUES:
    severity[cat] = severity.get(cat, 0) + 1

print(f"总问题数: {total_issues}")
print(f"\n分类统计:")
for cat in ['MISSING', 'JSON', 'MISSING_KEY', 'EXTRA_KEY', 'COUNT', 'UNTRANSLATED', 'TERM_VAR', 'XML', 'SPOT']:
    if severity[cat] > 0:
        print(f"  {cat}: {severity[cat]}")

if total_issues == 0:
    print("\n  === 翻译质量校验通过！零问题 === ")
elif total_issues < 20:
    print(f"\n  {total_issues} 个小问题，翻译质量良好")
else:
    print(f"\n  {total_issues} 个问题需要关注")

# 保存详细报告
with open(REPORT_FILE, "w", encoding="utf-8") as f:
    report_data = [{"category": c, "peripheral": p, "detail": d} for c, p, d in ISSUES]
    json.dump(report_data, f, ensure_ascii=False, indent=2)
print(f"\n详细报告: {REPORT_FILE}")
