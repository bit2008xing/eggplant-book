#!/usr/bin/env python3
"""从官方原始下载包筛出茄子数据，保留标志、年份和统计地域。"""

import argparse
import csv
import hashlib
import io
import json
from pathlib import Path
import xml.etree.ElementTree as ET
import zipfile
from decimal import Decimal


ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "tmp/第四章数据"


def sha256(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def write_csv(name, rows, fields=None):
    if fields is None:
        fields = list(rows[0])
    with (OUT / name).open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def extract_item(path, output):
    # 只筛选官方项目代码399，不改原始数值、名称或缺失标志。
    with zipfile.ZipFile(path) as archive:
        name = next(n for n in archive.namelist() if n.endswith("(Normalized).csv"))
        with archive.open(name) as raw:
            reader = csv.DictReader(io.TextIOWrapper(raw, encoding="utf-8-sig"))
            fields = reader.fieldnames
            rows = [r for r in reader if r["Item Code"] == "399"]
        flag_name = next(n for n in archive.namelist() if n.endswith("_Flags.csv"))
        (OUT / (output.removesuffix(".csv") + "-标志.csv")).write_bytes(archive.read(flag_name))
    write_csv(output, rows, fields)
    return rows


def nonaggregate(row):
    # 中国合计351与大陆、香港、台湾地区不能同时加总；保留各分地域。
    return int(row["Area Code"]) < 5000 and row["Area Code"] != "351"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--qcl", type=Path, required=True)
    parser.add_argument("--scl", type=Path, required=True)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--trade-dir", type=Path, required=True)
    parser.add_argument("--research-date", default="2026-10-11")
    args = parser.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    qcl = extract_item(args.qcl, "FAOSTAT-QCL-茄子399-1961至2024.csv")
    scl = extract_item(args.scl, "FAOSTAT-SCL-茄子399-2010至2023.csv")

    production = [r for r in qcl if r["Year"] == "2024"
                  and r["Element Code"] == "5510" and r["Value"] and nonaggregate(r)]
    production.sort(key=lambda r: Decimal(r["Value"]), reverse=True)
    write_csv("世界茄子产量-2024-国家地区.csv", production)
    aggregates = [r for r in qcl if r["Year"] in ("2023", "2024")
                  and r["Element Code"] == "5510"
                  and r["Area Code"] in ("41", "96", "214", "351", "5000", "5300")]
    write_csv("地域合计与修订核对-QCL-2023至2024.csv", aggregates)

    supply = [r for r in scl if r["Year"] == "2023"
              and r["Element Code"] == "5141" and r["Value"] and nonaggregate(r)]
    supply.sort(key=lambda r: Decimal(r["Value"]), reverse=True)
    per_day = {r["Area Code"]: r for r in scl if r["Year"] == "2023"
               and r["Element Code"] == "665"}
    supply_rows = []
    for row in supply:
        new = dict(row)
        daily = per_day.get(row["Area Code"], {})
        value = daily.get("Value", "")
        new["Per capita supply g/day"] = value
        # 原表按日保留两位等精度，年折算只为方便阅读，不提升原表精度。
        new["Derived kg/capita/year (365 days)"] = str(Decimal(value) * Decimal("0.365")) if value else ""
        new["Per capita flag"] = daily.get("Flag", "")
        supply_rows.append(new)
    write_csv("茄子食物供应量-2023-有单列数据国家地区.csv", supply_rows)

    for direction in ("imports", "exports"):
        # 输入为已核读的WITS网页表格；金额原单位千美元，数量原单位公斤。
        raw_rows = json.loads((args.trade_dir / f"{direction}2024.json").read_text())
        header, *table = raw_rows
        rows = []
        for values in table:
            row = dict(zip(header, values))
            quantity = row["Quantity"].replace(",", "")
            money = row["Trade Value 1000USD"].replace(",", "")
            row["Derived quantity tonnes"] = str(Decimal(quantity) / 1000) if quantity and row["Quantity Unit"] == "Kg" else ""
            row["Derived value million USD"] = str(Decimal(money) / 1000) if money else ""
            row["Source URL"] = f"https://wits.worldbank.org/trade/comtrade/en/country/ALL/year/2024/tradeflow/{'Imports' if direction == 'imports' else 'Exports'}/partner/WLD/product/070930"
            rows.append(row)
        write_csv(f"WITS-HS070930-2024-{'进口' if direction == 'imports' else '出口'}.csv", rows)

    selected = []
    tree = ET.parse(args.manifest)
    for dataset in tree.getroot():
        values = {child.tag: child.text for child in dataset}
        if values.get("DatasetCode") in ("QCL", "SCL"):
            values["Downloaded ZIP SHA256"] = sha256(args.qcl if values["DatasetCode"] == "QCL" else args.scl)
            selected.append(values)
    metadata = {
        "本轮核查日期": args.research_date,
        "官方目录": "https://bulks-faostat.fao.org/production/datasets_E.xml",
        "原始项目": "399 / Eggplants (aubergines)",
        "数据集": selected,
        "原始压缩包随附": False,
        "说明": "项目中保留项目399的原始字段筛选表及压缩包校验值；大体积全库压缩包未重复归档。",
        "口径提醒": [
            "QCL最新版生产数据与SCL供需账户的生产输入可能处于不同修订批次，不能跨库闭合或计算同比。",
            "食物供应量不是实际摄入量；未单列和极小值不等于当地不消费茄子。",
            "国家地区表不含China合计351及5000以上区域汇总，不能再加区域合计。",
            "HS070930仅为鲜或冷藏茄子，欧盟合计不可与成员国相加。",
        ],
        "附表SHA256": {p.name: sha256(p) for p in sorted(OUT.glob("*.csv"))},
    }
    (OUT / "下载批次与数据口径.json").write_text(json.dumps(metadata, ensure_ascii=False, indent=2) + "\n")

    world = next(r for r in aggregates if r["Area Code"] == "5000" and r["Year"] == "2024")
    mainland = next(r for r in production if r["Area Code"] == "41")
    print(f"已筛选QCL {len(qcl)}行，SCL {len(scl)}行；2024国家地区生产记录{len(production)}条，2023食物供应记录{len(supply_rows)}条。")
    print(f"2024世界产量 {world['Value']}吨，中国大陆 {mainland['Value']}吨，占比 {Decimal(mainland['Value']) / Decimal(world['Value']) * 100:.2f}%。")


if __name__ == "__main__":
    main()
