#!/usr/bin/env python3
"""
将翻译后的 JSON 描述回写到 SVD 文件中。
用法: python apply_translations.py <输入.svd> [翻译目录] [输出.svd]

从 <翻译目录>/translated/ 读取翻译，写入带中文描述的 SVD 文件。
"""
import xml.etree.ElementTree as ET
import json
import os
import sys
from pathlib import Path

if len(sys.argv) < 2:
    print(f"用法: {sys.argv[0]} <输入.svd> [翻译目录] [输出.svd]")
    print(f"  翻译目录默认为 'svd_translations'")
    print(f"  输出.svd 默认为 '<输入>_zh.svd'")
    sys.exit(1)

SVD_FILE = sys.argv[1]
BASE_DIR = Path(sys.argv[2]) if len(sys.argv) > 2 else Path("svd_translations")
TRANSLATED_DIR = BASE_DIR / "translated"
MANIFEST_FILE = BASE_DIR / "manifest.json"

if len(sys.argv) > 3:
    OUTPUT_SVD = sys.argv[3]
else:
    stem = Path(SVD_FILE).stem
    OUTPUT_SVD = f"{stem}_zh.svd"


def find_or_create_text(elem, tag, new_text):
    """替换子元素的文本。如子元素不存在则创建。"""
    child = elem.find(tag)
    if child is None:
        child = ET.SubElement(elem, tag)
    child.text = new_text
    return child


def apply_peripheral_translation(p_elem, trans_data):
    """将翻译应用到单个外设元素。"""
    entries = trans_data.get("entries", {})
    pname = trans_data["peripheral"]
    applied = 0
    errors = []

    for key, translation in entries.items():
        if not translation:
            continue  # 跳过空翻译

        parts = key.split(".")

        try:
            if parts[0] == "peripheral" and parts[1] == "description":
                find_or_create_text(p_elem, "description", translation)
                applied += 1

            elif parts[0] == "interrupt":
                # 键格式: interrupt.名称.description
                intr_name = parts[1]
                intr_elem = None
                for intr in p_elem.findall("interrupt"):
                    name_elem = intr.find("name")
                    if name_elem is not None and name_elem.text == intr_name:
                        intr_elem = intr
                        break
                if intr_elem is not None:
                    find_or_create_text(intr_elem, "description", translation)
                    applied += 1
                else:
                    errors.append(f"中断 '{intr_name}' 在外设 {pname} 中未找到")

            elif parts[0] == "register":
                # 键格式: register.名称.{description|displayName}
                #     或: register.名称.field.字段名.{description|enum.枚举名.description}
                reg_name = parts[1]
                reg_elem = None
                registers_elem = p_elem.find("registers")
                if registers_elem is not None:
                    for reg in registers_elem.findall("register"):
                        name_elem = reg.find("name")
                        if name_elem is not None and name_elem.text == reg_name:
                            reg_elem = reg
                            break
                if reg_elem is None:
                    errors.append(f"寄存器 '{reg_name}' 在外设 {pname} 中未找到")
                    continue

                if len(parts) == 3:
                    # register.名称.description 或 register.名称.displayName
                    if parts[2] == "description":
                        find_or_create_text(reg_elem, "description", translation)
                        applied += 1
                    elif parts[2] == "displayName":
                        find_or_create_text(reg_elem, "displayName", translation)
                        applied += 1
                    else:
                        errors.append(f"未知的寄存器键: {key}")

                elif len(parts) >= 5 and parts[2] == "field":
                    # register.名称.field.字段名.description 或 ...enum.枚举名.description
                    field_name = parts[3]
                    field_elem = None
                    fields_elem = reg_elem.find("fields")
                    if fields_elem is not None:
                        for field in fields_elem.findall("field"):
                            name_elem = field.find("name")
                            if name_elem is not None and name_elem.text == field_name:
                                field_elem = field
                                break
                    if field_elem is None:
                        errors.append(f"字段 '{field_name}' 在 {pname}/{reg_name} 中未找到")
                        continue

                    if parts[4] == "description":
                        find_or_create_text(field_elem, "description", translation)
                        applied += 1

                    elif parts[4] == "enum" and len(parts) >= 7:
                        # register.名称.field.字段名.enum.枚举名.description
                        enum_name = parts[5]
                        enum_elem = None
                        enums_elem = field_elem.find("enumeratedValues")
                        if enums_elem is not None:
                            for ev in enums_elem.findall("enumeratedValue"):
                                name_elem = ev.find("name")
                                if name_elem is not None and name_elem.text == enum_name:
                                    enum_elem = ev
                                    break
                        if enum_elem is not None:
                            find_or_create_text(enum_elem, "description", translation)
                            applied += 1
                        else:
                            errors.append(f"枚举 '{enum_name}' 在 {pname}/{reg_name}/{field_name} 中未找到")
                    else:
                        errors.append(f"未知的字段键: {key}")
                else:
                    errors.append(f"未知的寄存器键: {key}")
            else:
                errors.append(f"未知的键格式: {key}")
        except Exception as e:
            errors.append(f"应用 '{key}' 时出错: {e}")

    return applied, errors


def main():
    # 加载清单
    if not MANIFEST_FILE.exists():
        print(f"错误: 未找到清单文件 {MANIFEST_FILE}")
        print("请先运行 extract_svd.py。")
        sys.exit(1)

    with open(MANIFEST_FILE, "r", encoding="utf-8") as f:
        manifest = json.load(f)

    # 检查翻译目录
    if not TRANSLATED_DIR.exists():
        print(f"错误: 未找到翻译目录 {TRANSLATED_DIR}")
        print("请将翻译后的 JSON 文件放入 svd_translations/translated/")
        sys.exit(1)

    # 解析 SVD
    print(f"正在解析 {SVD_FILE}...")
    ET.register_namespace('', '')
    tree = ET.parse(SVD_FILE)
    root = tree.getroot()

    # 构建外设查找表
    peripheral_map = {}
    for p_elem in root.findall(".//peripheral"):
        pname = p_elem.find("name").text
        peripheral_map[pname] = p_elem

    # 应用翻译
    total_applied = 0
    total_errors = []
    translated_count = 0
    skipped_count = 0

    for pname, info in manifest["peripherals"].items():
        if info["derivedFrom"] is not None:
            # 派生外设从基础外设继承翻译，无需单独处理
            skipped_count += 1
            continue

        trans_file = TRANSLATED_DIR / info["file"]
        if not trans_file.exists():
            print(f"  [跳过] {pname} - 未找到翻译文件")
            skipped_count += 1
            continue

        with open(trans_file, "r", encoding="utf-8") as f:
            trans_data = json.load(f)

        if pname not in peripheral_map:
            print(f"  [错误] {pname} - 在 SVD 中未找到")
            continue

        p_elem = peripheral_map[pname]
        applied, errors = apply_peripheral_translation(p_elem, trans_data)
        total_applied += applied
        total_errors.extend([f"{pname}: {e}" for e in errors])
        translated_count += 1

        if errors:
            print(f"  [警告] {pname}: 已应用 {applied} 条, {len(errors)} 个错误")
        else:
            print(f"  [完成] {pname}: 已应用 {applied} 条翻译")

    # 写入翻译后的 SVD
    print(f"\n正在写入 {OUTPUT_SVD}...")

    # 使用 minidom 格式化输出，保留 XML 声明
    import xml.dom.minidom as minidom

    rough_string = ET.tostring(root, encoding="unicode", xml_declaration=False)
    rough_string = rough_string.replace(" />", "/>")

    dom = minidom.parseString(rough_string)
    pretty = dom.toprettyxml(indent="  ", encoding="utf-8")
    pretty_str = pretty.decode("utf-8")

    # 清理多余空行
    lines = pretty_str.split("\n")
    cleaned_lines = []
    for line in lines:
        if line.strip() or line == "":
            cleaned_lines.append(line)

    with open(OUTPUT_SVD, "w", encoding="utf-8") as f:
        f.write('<?xml version="1.0" encoding="utf-8"?>\n')
        body_started = False
        for line in cleaned_lines:
            stripped = line.strip()
            if stripped.startswith("<?xml"):
                continue
            if not body_started and stripped == "":
                continue
            if stripped:
                body_started = True
            f.write(line + "\n")

    # 汇总
    print(f"\n=== 翻译应用汇总 ===")
    print(f"已翻译外设: {translated_count}")
    print(f"已跳过外设: {skipped_count}")
    print(f"已应用条目: {total_applied}")
    print(f"错误总数: {len(total_errors)}")
    if total_errors:
        print("\n错误详情:")
        for err in total_errors[:20]:
            print(f"  - {err}")
        if len(total_errors) > 20:
            print(f"  ... 还有 {len(total_errors) - 20} 条")
    print(f"\n输出文件: {OUTPUT_SVD}")


if __name__ == "__main__":
    main()
