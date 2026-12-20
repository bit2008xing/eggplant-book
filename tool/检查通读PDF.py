#!/usr/bin/env python3
"""核对通读 PDF 的正文、图位、目录书签和跳转目标。"""
from pathlib import Path
import collections
import hashlib
import json
import re
import sys
import unicodedata

ROOT = Path(__file__).resolve().parents[1]
from markdown_it import MarkdownIt
from pypdf import PdfReader
from pypdf.generic import ContentStream
import pdfplumber

OUT = ROOT / 'output/pdf'
MANIFEST = json.loads((OUT / '公开版-编排与定位清单.json').read_text())
PDF = ROOT / MANIFEST['PDF']
reader = PdfReader(PDF)
problems = []
pages = {p.indirect_reference.idnum: n for n, p in enumerate(reader.pages, 1)}
links = collections.Counter()
draws = collections.Counter()
texts = []


def issue(kind, **details):
    problems.append({'类型': kind, **details})


def normal(text):
    return re.sub(r'\s+', '', unicodedata.normalize('NFC', text))


def destination(dest, page):
    if not isinstance(dest, list) or not dest or getattr(dest[0], 'idnum', None) not in pages:
        issue('内部链接目标异常', 页码=page, 目标=str(dest)[:100])
        return
    if len(dest) >= 4 and dest[3] is not None and not -1 <= float(dest[3]) <= 843:
        issue('内部链接纵坐标越界', 页码=page, 目标=str(dest)[:100])


for n, page in enumerate(reader.pages, 1):
    value = page.extract_text()
    lines = value.splitlines()
    if n > 1:
        # 页眉、页脚先于正文写入，且只有此处的页码可以删除。
        expected = ['茄子的一千种做法  /  公开版', '目录  /  菜名索引',
                    'bit2008xing  /  公开版', str(n)]
        if lines[:4] != expected:
            issue('页眉页脚或页码异常', 页码=n, 实际=lines[:4])
        else:
            lines = lines[4:]
    texts.append('\n'.join(lines))
    resources = page.get('/Resources', {})
    xobjects = resources.get('/XObject', {})
    for args, op in ContentStream(page.get_contents(), reader).operations:
        if op == b'Do' and xobjects[args[0]].get_object().get('/Subtype') == '/Image':
            draws[n] += 1
    for annotref in page.get('/Annots', []):
        annot = annotref.get_object()
        if annot.get('/Subtype') != '/Link': continue
        rect = list(map(float, annot['/Rect']))
        if min(rect) < -1 or max(rect[::2]) > 596.5 or max(rect[1::2]) > 843:
            issue('链接热区越出页面', 页码=n, 热区=rect)
        if '/Dest' in annot:
            links['内部'] += 1; destination(annot['/Dest'], n)
        elif '/A' in annot:
            action = annot['/A']
            if action.get('/S') == '/URI':
                uri = str(action.get('/URI', ''))
                if not uri.startswith(('https://', 'http://')): issue('非公开链接', 页码=n)
                links['网络'] += 1
                if re.search(r'\s', uri): issue('URI含未编码空白', 页码=n, URI=uri)
            elif action.get('/S') == '/GoTo':
                links['内部'] += 1; destination(action.get('/D'), n)
            else:
                issue('未知链接动作', 页码=n, 动作=str(action)[:100])

actual = normal('\n'.join(texts))
md = MarkdownIt('commonmark', {'html': True}).enable('table')
paragraph_count = 0
for rel, digest in MANIFEST['来源书稿SHA256'].items():
    path = ROOT / rel
    if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
        issue('书稿在导出后发生变化', 文件=rel)
    for t in md.parse(path.read_text()):
        if t.type != 'inline' or any(c.type == 'image' for c in (t.children or [])):
            continue
        wanted = ''.join(c.content if c.type in ('text', 'code_inline') else
                         (' ' if c.type in ('softbreak', 'hardbreak') else '')
                         for c in (t.children or []))
        wanted = normal(wanted)
        if not wanted: continue
        paragraph_count += 1
        if wanted not in actual:
            issue('正文未完整匹配', 文件=rel, 正文=wanted[:200])

expected_draws = collections.Counter(MANIFEST['配图页码'].values())
if expected_draws != draws:
    issue('图位出现次数或页码不符', 预期=dict(expected_draws), 实际=dict(draws))
if sum(draws.values()) != MANIFEST['图位数']: issue('插图总数不符', 实际=sum(draws.values()))
if len(reader.pages) != MANIFEST['物理页数']: issue('页数不符')

outline = []
def walk(items):
    for item in items:
        if isinstance(item, list): walk(item)
        else:
            outline.append({'标题': item.title, '页码': reader.get_destination_page_number(item)+1})
walk(reader.outline)
recipe_outlines = [x for x in outline if re.match(r'^[CW]\d{2,3} ', x['标题'])]
if len(recipe_outlines) != MANIFEST['菜谱数']:
    issue('菜谱书签总数不符', 预期=MANIFEST['菜谱数'], 实际=len(recipe_outlines))
for title, n in MANIFEST['章节页码'].items():
    if not any(x['标题'] == title and x['页码'] == n for x in outline):
        issue('章节书签页码不符', 章节=title, 页码=n)
    if title not in texts[n-1]: issue('章首定位未见标题', 章节=title, 页码=n)

for figure in MANIFEST['配图原件']:
    path = ROOT / figure['原件']
    if hashlib.sha256(path.read_bytes()).hexdigest() != figure['SHA256']:
        issue('配图原件发生变化', 图号=figure['图号'])

# 总目编号必须全部保留；不把章内 S 编号计入总目数量。
reference_count = MANIFEST['参考文献总目数']
missing_refs = [f'B{x:03}' for x in range(1,reference_count+1) if f'B{x:03}' not in actual]
if missing_refs: issue('参考文献总目编号缺失', 编号=missing_refs)

# 逐项比对菜名索引新增的印刷页码与其真实点击目标。
index_page_numbers = 0
with pdfplumber.open(PDF) as visual:
    start = MANIFEST['全部定位点']['app-names']
    end = MANIFEST['全部定位点']['app-techniques']
    for n in range(start, end+1):
        page = reader.pages[n-1]
        for annotref in page.get('/Annots', []):
            annot = annotref.get_object()
            rect = list(map(float, annot.get('/Rect', [0,0,0,0])))
            if '/Dest' not in annot or not (495 < rect[0] < 505 and abs(rect[2]-rect[0]-26) < .1 and rect[1] < 790):
                continue
            expected = pages[annot['/Dest'][0].idnum]
            vp = visual.pages[n-1]
            box = (rect[0]-1, vp.height-rect[3]-1, rect[2]+1, vp.height-rect[1]+1)
            printed = re.sub(r'\s+', '', vp.crop(box).extract_text() or '')
            if printed != str(expected):
                issue('索引印刷页码与链接目标不符', 页码=n, 印刷值=printed, 链接目标页=expected)
            index_page_numbers += 1
if index_page_numbers != MANIFEST['菜谱数']:
    issue('菜名索引新增页码总数不符', 实际=index_page_numbers)

result = {'PDF': str(PDF.relative_to(ROOT)), '页数': len(reader.pages),
          '来源书稿文件': len(MANIFEST['来源书稿SHA256']), '可见文字段落完整匹配': paragraph_count,
          '插图实际绘制次数': sum(draws.values()), '菜谱书签': len(recipe_outlines),
          '全部书签': len(outline), '链接热区': dict(links), '参考文献总目': reference_count,
          '菜名索引印刷页码与点击目标逐项核对': index_page_numbers,
          '问题数': len(problems), '问题': problems,
          'PDF_SHA256': hashlib.sha256(PDF.read_bytes()).hexdigest(),
          '说明': '此结果只核对文本、对象、页码和链接结构；视觉抽查另记，不表示厨房验证或版权确认。'}
(OUT / '公开版-导出核对结果.json').write_text(json.dumps(result, ensure_ascii=False, indent=2))
(ROOT / 'tmp/pdfs').mkdir(parents=True, exist_ok=True)
(ROOT / 'tmp/pdfs/最终页面文本.txt').write_text('\n\f\n'.join(texts))
print(json.dumps({k: v for k, v in result.items() if k != '问题'}, ensure_ascii=False, indent=2))
if problems:
    print(json.dumps(problems[:12], ensure_ascii=False, indent=2))
    sys.exit(1)
