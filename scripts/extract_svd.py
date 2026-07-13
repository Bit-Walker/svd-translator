#!/usr/bin/env python3
"""
从 SVD 文件中提取所有可翻译文本，按外设分组。
用法: python extract_svd.py <输入.svd> [输出目录]

输出: <输出目录>/source/ 下每外设一个 JSON 文件
      <输出目录>/manifest.json 外设索引与统计
"""
import xml.etree.ElementTree as ET
import json
import os
import sys
from pathlib import Path

if len(sys.argv) < 2:
    print(f"用法: {sys.argv[0]} <输入.svd> [输出目录]")
    print(f"  输出目录默认为 'svd_translations'")
    sys.exit(1)

SVD_FILE = sys.argv[1]
BASE_DIR = Path(sys.argv[2]) if len(sys.argv) > 2 else Path("svd_translations")
OUT_DIR = BASE_DIR / "source"
MANIFEST_FILE = BASE_DIR / "manifest.json"


def strip_ns(tag):
    """去除 XML 命名空间前缀"""
    return tag.split("}")[-1] if "}" in tag else tag


def text_content(elem):
    """提取元素文本，合并多余空白"""
    if elem is None:
        return None
    t = elem.text
    if t is None:
        return None
    return " ".join(t.split())


def extract_peripheral(p_elem):
    """提取单个外设中所有可翻译文本"""
    pname = p_elem.find("name").text
    entries = {}

    # 外设描述
    desc_elem = p_elem.find("description")
    if desc_elem is not None and desc_elem.text:
        entries["peripheral.description"] = text_content(desc_elem)

    # 中断描述
    for intr in p_elem.findall("interrupt"):
        iname = intr.find("name").text
        idesc = intr.find("description")
        if idesc is not None and idesc.text:
            entries[f"interrupt.{iname}.description"] = text_content(idesc)

    # 寄存器
    registers_elem = p_elem.find("registers")
    if registers_elem is not None:
        for reg in registers_elem.findall("register"):
            rname = reg.find("name").text

            # 寄存器描述
            rdesc = reg.find("description")
            if rdesc is not None and rdesc.text:
                entries[f"register.{rname}.description"] = text_content(rdesc)

            # 寄存器显示名
            rdisp = reg.find("displayName")
            if rdisp is not None and rdisp.text:
                entries[f"register.{rname}.displayName"] = text_content(rdisp)

            # 位字段
            fields_elem = reg.find("fields")
            if fields_elem is not None:
                for field in fields_elem.findall("field"):
                    fname = field.find("name").text
                    fdesc = field.find("description")
                    if fdesc is not None and fdesc.text:
                        entries[f"register.{rname}.field.{fname}.description"] = text_content(fdesc)

                    # 枚举值
                    enums_elem = field.find("enumeratedValues")
                    if enums_elem is not None:
                        for ev in enums_elem.findall("enumeratedValue"):
                            ev_name = ev.find("name").text
                            ev_desc = ev.find("description")
                            if ev_desc is not None and ev_desc.text:
                                entries[f"register.{rname}.field.{fname}.enum.{ev_name}.description"] = text_content(ev_desc)

    return pname, entries


def main():
    print(f"正在解析 {SVD_FILE}...")
    tree = ET.parse(SVD_FILE)
    root = tree.getroot()

    # 创建输出目录
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    manifest = {
        "source": SVD_FILE,
        "peripherals": {},
        "total_entries": 0,
        "stats": {
            "peripheral_descriptions": 0,
            "interrupt_descriptions": 0,
            "register_descriptions": 0,
            "register_displayNames": 0,
            "field_descriptions": 0,
            "enum_descriptions": 0,
        },
    }

    for p_elem in root.findall(".//peripheral"):
        # 跳过派生外设——它们从基础外设继承描述
        if p_elem.get("derivedFrom"):
            pname = p_elem.find("name").text
            base = p_elem.get("derivedFrom")
            manifest["peripherals"][pname] = {
                "derivedFrom": base,
                "file": None,
                "entries": 0,
            }
            continue

        pname, entries = extract_peripheral(p_elem)

        # 统计各类条目数量
        counts = {
            "peripheral.description": 0,
            "interrupt": 0,
            "register.description": 0,
            "register.displayName": 0,
            "field.description": 0,
            "enum.description": 0,
        }

        for key in entries:
            if key == "peripheral.description":
                counts["peripheral.description"] += 1
            elif key.startswith("interrupt."):
                counts["interrupt"] += 1
            elif key.endswith(".displayName"):
                counts["register.displayName"] += 1
            elif key.startswith("register.") and key.endswith(".description") and ".field." not in key and ".enum." not in key:
                counts["register.description"] += 1
            elif ".field." in key and ".enum." not in key:
                counts["field.description"] += 1
            elif ".enum." in key:
                counts["enum.description"] += 1

        # 写入外设 JSON
        out_file = f"{pname}.json"
        out_path = OUT_DIR / out_file
        output = {
            "peripheral": pname,
            "original_description": entries.get("peripheral.description", ""),
            "entry_count": len(entries),
            "categories": counts,
            "entries": entries,
        }
        with open(out_path, "w", encoding="utf-8") as f:
            json.dump(output, f, ensure_ascii=False, indent=2)

        manifest["peripherals"][pname] = {
            "derivedFrom": None,
            "file": out_file,
            "entries": len(entries),
            "categories": counts,
        }
        manifest["total_entries"] += len(entries)

        # 将内部分类映射到统计键
        cat_to_stat = {
            "peripheral.description": "peripheral_descriptions",
            "interrupt": "interrupt_descriptions",
            "register.description": "register_descriptions",
            "register.displayName": "register_displayNames",
            "field.description": "field_descriptions",
            "enum.description": "enum_descriptions",
        }
        for cat, count in counts.items():
            if cat in cat_to_stat:
                manifest["stats"][cat_to_stat[cat]] += count

    # 写入 manifest
    with open(MANIFEST_FILE, "w", encoding="utf-8") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=2)

    # 打印汇总
    unique_count = sum(1 for p in manifest['peripherals'].values() if p['derivedFrom'] is None)
    derived_count = sum(1 for p in manifest['peripherals'].values() if p['derivedFrom'] is not None)
    print(f"\n=== 提取汇总 ===")
    print(f"独特外设: {unique_count}")
    print(f"派生外设: {derived_count}")
    print(f"可翻译条目总数: {manifest['total_entries']}")
    print(f"\n按类型:")
    for cat, count in manifest['stats'].items():
        print(f"  {cat}: {count}")
    print(f"\n输出目录: {OUT_DIR}/")
    print(f"清单文件: {MANIFEST_FILE}")

    # 列出条目最多的 10 个外设
    all_periphs = [(k, v) for k, v in manifest['peripherals'].items() if v['derivedFrom'] is None]
    all_periphs.sort(key=lambda x: -x[1]['entries'])
    print(f"\n=== 最大的 10 个外设 ===")
    for name, info in all_periphs[:10]:
        print(f"  {name}: {info['entries']} 条")

    # 列出条目最少的 10 个外设
    all_periphs.sort(key=lambda x: x[1]['entries'])
    print(f"\n=== 最小的 10 个外设 ===")
    for name, info in all_periphs[:10]:
        print(f"  {name}: {info['entries']} 条")


if __name__ == "__main__":
    main()
