#!/usr/bin/env python3
"""检查公开版的内部链接、配方索引、参考编号、图注、配图文件与许可清单。"""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parents[1]
BOOK = ROOT / "book"
FIGURE = re.compile(r"<!-- 配图开始：([^ ]+) -->(.*?)<!-- 配图结束：\1 -->", re.S)
LINK = re.compile(r"(!?)\[([^\]]+)\]\((<[^>]+>|(?:[^()\s]|\([^()]*\))*)\)")
CHAPTERS = sorted(BOOK.glob("*部*/*.md"), key=lambda p: int(p.name[:2]))
APPENDIX = BOOK / "99-附录.md"


def check():
    problems = []
    images = json.loads((BOOK / "插图清单.json").read_text())
    texts = {p: p.read_text() for p in BOOK.rglob("*.md")}
    if (ROOT / "README.md").is_file():
        texts[ROOT / "README.md"] = (ROOT / "README.md").read_text()
    if [int(p.name[:2]) for p in CHAPTERS] != list(range(1, 24)):
        problems.append("应有连续的 23 章")
    # 编号上限由本版编排确定，增删配方时应同时修改书稿、索引及此处。
    expected = {f"C{i:02}" for i in range(1, 115)} | {f"W{i:02}" for i in range(1, 41)}
    cards = Counter()
    figures = Counter()
    referenced = set()
    local = 0
    for p, text in texts.items():
        rel = p.relative_to(ROOT)
        for m in LINK.finditer(text):
            dest = m[3].strip("<>")
            if dest.startswith(("https://", "http://")):
                if m[1]:
                    problems.append(f"{rel} 不接受远程嵌图")
                continue
            local += 1
            stem, _, anchor = unquote(dest).partition("#")
            target = (p.parent / stem).resolve() if stem else p
            if not target.is_relative_to(ROOT) or not target.exists():
                problems.append(f"{rel} 无效链接 {dest}")
            elif anchor.startswith(("recipe-", "app-")) and f'id="{anchor}"' not in texts.get(target, ""):
                problems.append(f"{rel} 无效锚点 {dest}")
        if p in CHAPTERS:
            ids = re.findall(r'<a id="recipe-([cw]\d{2,3})">', text)
            names = re.findall(r"^### ([CW]\d{2,3}) ", text, re.M)
            if [code.upper() for code in ids] != names:
                problems.append(f"{rel} 菜名与定位点不一致")
            cards.update(names)
        # 首页可以复用章内图片，校验路径和来源，但不额外计算正文图位。
        if p == ROOT / "README.md":
            for m in LINK.finditer(text):
                if m[1] and not any(ROOT / m[3] == BOOK / item["文件"] for item in images.values()):
                    problems.append("首页插图未列入清单")
            continue
        blocks = FIGURE.findall(text)
        if text.count("![") != len(blocks) or text.count("<!-- 配图开始") != len(blocks) or text.count("<!-- 配图结束") != len(blocks):
            problems.append(f"{rel} 配图块数量与图片数量不符")
        for ident, block in blocks:
            figures[ident] += 1
            matches = [m for m in LINK.finditer(block) if m[1]]
            item = images.get(ident)
            if not item or len(matches) != 1:
                problems.append(f"{ident} 缺少清单记录或插图数量异常")
                continue
            file = (p.parent / unquote(matches[0][3].strip("<>"))).resolve()
            if file != BOOK / item["文件"] or file.parent != BOOK / "pic" or not file.is_file():
                problems.append(f"{ident} 图片路径不符")
                continue
            referenced.add(file)
            if sha256(file.read_bytes()).hexdigest() != item["SHA256"]:
                problems.append(f"{ident} 文件内容有变，请重新核实来源和许可")
            if item["许可"] == "MIT":
                if "AI" not in block or "AI" not in item["作者或类型"]:
                    problems.append(f"{ident} 缺少 AI 标注")
            elif not all(item[k] and item[k] in block for k in ("作者或类型", "作品", "作品页", "许可", "许可链接")):
                problems.append(f"{ident} 第三方图注与许可记录不一致")
    if cards != Counter(expected):
        problems.append("菜谱编号有遗漏或重复")
    if figures != Counter(images.keys()):
        problems.append("图位重复或清单与书稿不同步")
    actual = {p for p in (BOOK / "pic").rglob("*") if p.is_file() and p.name != ".DS_Store"}
    if actual != referenced:
        problems.append("book/pic 下存在未引用的图片或额外文件")
    refs = re.findall(r"^- \*\*(B\d{3})\*\*", texts[APPENDIX], re.M)
    if Counter(refs) != Counter(f"B{i:03}" for i in range(1, 483)):
        problems.append("参考文献 B001 至 B482 缺号或重复")
    if problems:
        raise SystemExit("\n".join(problems))
    print(f"通过：{len(CHAPTERS)} 章，{len(cards)} 道配方，{len(refs)} 条书目，"
          f"{len(figures)} 个图位，{len(actual)} 张图片，{local} 个本地链接。")


if __name__ == "__main__":
    check()
