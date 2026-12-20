#!/usr/bin/env python3
"""将正式 Markdown 书稿编为带目录、书签和索引链接的人工审读 PDF。"""
from __future__ import annotations

import collections
import hashlib
import html
import json
import re
import urllib.parse
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TMP = ROOT / 'tmp/pdfs'
from markdown_it import MarkdownIt
from PIL import Image as PILImage, ImageOps
from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT, TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab import rl_config
import reportlab.lib.textsplit as textsplit
import reportlab.platypus.paragraph as paragraph_module
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    BaseDocTemplate, PageTemplate, Frame, Paragraph, Spacer, PageBreak,
    KeepTogether, Image, Flowable, LongTable, TableStyle,
)
from reportlab.platypus.tableofcontents import TableOfContents

OUT = ROOT / 'output/pdf'
FINAL = OUT / '茄子的一千种做法-公开版.pdf'
MD = MarkdownIt('commonmark', {'html': True}).enable('table')
CHAPTERS = sorted((ROOT / 'book').glob('*部*/*.md'), key=lambda p: int(p.name[:2]))
FILES = [ROOT / 'book/00-序言与阅读说明.md'] + CHAPTERS + [ROOT / 'book/99-附录.md']
PURPLE = colors.HexColor('#583563')
GREEN = colors.HexColor('#40664D')
INK = colors.HexColor('#252525')
GRAY = colors.HexColor('#626262')
LIGHT = colors.HexColor('#F4F1F5')
PAGE_W, PAGE_H = A4
LEFT, RIGHT, TOP, BOTTOM = 23*mm, 22*mm, 23*mm, 21*mm
WIDTH, HEIGHT = PAGE_W - LEFT - RIGHT, PAGE_H - TOP - BOTTOM
# 关闭图片的 ASCII85 二次封装，并补齐中文标点禁则。
rl_config.useA85 = 0
textsplit.ALL_CANNOT_START += '，；：？！）》”’…％'
paragraph_module.ALL_CANNOT_START = textsplit.ALL_CANNOT_START

for name, path in [
    ('正文', '/System/Library/Fonts/STHeiti Light.ttc'),
    ('粗体', '/System/Library/Fonts/STHeiti Medium.ttc'),
    ('补字', '/Library/Fonts/Arial Unicode.ttf'),
]:
    pdfmetrics.registerFont(TTFont(name, path))
pdfmetrics.registerFontFamily('正文', normal='正文', bold='粗体', italic='正文', boldItalic='粗体')


def style(name, **kw):
    base = dict(fontName='正文', fontSize=10.5, leading=17.5, textColor=INK,
                spaceAfter=7, wordWrap='CJK', splitLongWords=1,
                allowWidows=0, allowOrphans=0, alignment=TA_LEFT)
    base.update(kw)
    return ParagraphStyle(name, **base)


ST = {
    'body': style('正文'),
    'quote': style('编者说明', fontSize=9, leading=14, textColor=GRAY,
                   leftIndent=10, rightIndent=8, borderColor=PURPLE, borderWidth=.5,
                   borderPadding=7, backColor=LIGHT, spaceBefore=3, spaceAfter=13),
    'h1': style('章标题', fontName='粗体', fontSize=22, leading=31,
                textColor=PURPLE, spaceBefore=7, spaceAfter=20, keepWithNext=1),
    'h2': style('节标题', fontName='粗体', fontSize=14, leading=22,
                textColor=PURPLE, spaceBefore=15, spaceAfter=9, keepWithNext=1),
    'h3': style('小节标题', fontName='粗体', fontSize=11.5, leading=19,
                spaceBefore=11, spaceAfter=7, keepWithNext=1),
    'h4': style('小标题', fontName='粗体', fontSize=10.5, leading=17,
                spaceBefore=8, spaceAfter=5, keepWithNext=1),
    'caption': style('图注', fontSize=9, leading=14, textColor=GRAY,
                     spaceBefore=5, spaceAfter=4),
    'source': style('图源', fontSize=8, leading=12, textColor=GRAY, spaceAfter=5),
    'table': style('表格', fontSize=8.5, leading=13.5, spaceAfter=0),
    'thead': style('表头', fontName='粗体', fontSize=8.5, leading=13.5, spaceAfter=0),
    'part': style('部名', fontSize=10, leading=16, textColor=GREEN,
                  spaceBefore=12, spaceAfter=4, keepWithNext=1),
    'toc0': style('目录一级', fontName='粗体', fontSize=12, leading=21,
                  textColor=PURPLE, spaceBefore=12, spaceAfter=4, keepWithNext=1),
    'toc1': style('目录二级', fontSize=10.5, leading=21,
                  leftIndent=15, firstLineIndent=0, spaceAfter=2),
    'toc2': style('目录三级', fontSize=9, leading=18,
                  leftIndent=25, firstLineIndent=0, textColor=GRAY, spaceAfter=1),
}


def safe(text, bold=False):
    """按字库覆盖范围补字，避免外语名称或少见汉字变成方框。"""
    face = pdfmetrics.getFont('粗体' if bold else '正文').face
    other = pdfmetrics.getFont('补字').face
    result, run, use_other = [], '', None
    for char in text:
        fallback = ord(char) not in face.charToGlyph and not char.isspace()
        if fallback and ord(char) not in other.charToGlyph:
            raise ValueError(f'字库缺字：{char} U+{ord(char):04X}')
        if use_other is not None and use_other != fallback:
            result.append(('<font name="补字">' + html.escape(run) + '</font>') if use_other else html.escape(run))
            run = ''
        run += char
        use_other = fallback
    if run:
        result.append(('<font name="补字">' + html.escape(run) + '</font>') if use_other else html.escape(run))
    return ''.join(result)


def slug(text):
    text = re.sub(r'<[^>]*>', '', text)
    return re.sub(r'\s+', '-', re.sub(r'[^\w\s-]', '', text).strip().lower())


def filekey(path):
    if path == FILES[0]:
        return 'preface'
    if path == FILES[-1]:
        return 'appendix'
    return f'ch{int(path.name[:2]):02}'


# 合并前先扫描全部定位点；同名小节以章节前缀隔离。
TOKENS = {p: MD.parse(p.read_text()) for p in FILES}
TARGETS = {}
HEADING_KEYS = {}
SOURCE_IDS = {}
for path, tokens in TOKENS.items():
    TARGETS[(path, '')] = filekey(path)
    seen = collections.Counter()
    refs = set(re.findall(r'^\s*(?:- |\d+\. )\*\*([A-Z]\d{2,3})\*\*', path.read_text(), re.M))
    SOURCE_IDS[path] = refs
    for anchor in re.findall(r'<a id="([^"]+)"', path.read_text()):
        TARGETS[(path, anchor)] = anchor
    for i, token in enumerate(tokens):
        if token.type == 'heading_open':
            title = tokens[i+1].content
            s = slug(title)
            count = seen[s]
            seen[s] += 1
            fragment = s + (f'-{count}' if count else '')
            key = filekey(path) if token.tag == 'h1' else f'{filekey(path)}-section-{i}'
            TARGETS[(path, fragment)] = key
            HEADING_KEYS[(path, i)] = key
        elif token.type == 'html_block':
            for anchor in re.findall(r'<a id="([^"]+)"', token.content):
                TARGETS[(path, anchor)] = anchor
            match = re.search(r'配图开始：([^ ]+)', token.content)
            if match:
                TARGETS[(path, match[1])] = match[1]
    for ref in refs:
        TARGETS[(path, f'ref-{ref}')] = f'{filekey(path)}-ref-{ref}'

# 直接读取公开书稿中的定位点，生成 PDF 时无需私有编辑资料。
RECIPES = [{'编号': code.upper(), '定位锚点': 'recipe-' + code}
           for chapter in CHAPTERS
           for code in re.findall(r'<a id="recipe-([cw]\d{2,3})">', chapter.read_text())]
BIBLIOGRAPHY = re.findall(r'^- \*\*(B\d{3})\*\*', FILES[-1].read_text(), re.M)
IMAGES = json.loads((ROOT / 'book/插图清单.json').read_text())
RECIPE_BY_KEY = {x['定位锚点']: x for x in RECIPES}
REGISTRY = {'pages': {}, 'figures': {}, 'paragraphs': [], 'local_links': [], 'internal_links': [],
            'images': [], 'chapters': {}, 'headings': {}}


def href(value, path):
    if value.startswith(('http://', 'https://', 'mailto:')):
        return value
    value = urllib.parse.unquote(value)
    stem, _, anchor = value.partition('#')
    target = (path.parent / stem).resolve() if stem else path
    key = TARGETS.get((target, anchor))
    if key:
        REGISTRY['internal_links'].append(key)
        return '#' + key
    if target == ROOT / 'book/00-全书目录与章节进度.md' and not anchor:
        return '#contents'
    if target in FILES:
        raise ValueError(f'合并范围内的链接未解析：{path.name} -> {value}')
    raise ValueError(f'链接超出本册范围：{value}')


def cited_text(text, path, enable=True, bold=False):
    if not enable or not SOURCE_IDS[path]:
        return safe(text, bold)
    def conv(raw):
        bits = re.split(r'([A-Z]\d{2,3})', raw)
        out = []
        for bit in bits:
            if bit in SOURCE_IDS[path]:
                key = f'{filekey(path)}-ref-{bit}'
                REGISTRY['internal_links'].append(key)
                out.append(f'<link href="#{key}" color="#583563">{safe(bit, bold)}</link>')
            else:
                out.append(safe(bit, bold))
        return ''.join(out)
    return ''.join(conv(m) if k % 2 else safe(m, bold)
                   for k, m in enumerate(re.split(r'(\[[A-Z]\d{2,3}(?:[、，, /—–-]+[A-Z]?\d{2,3})*\])', text)))


def inline(children, path, *, bold=False, citations=True):
    out, strong, linkdepth = [], bold, 0
    for token in children or []:
        if token.type == 'text':
            out.append(cited_text(token.content, path, citations and not linkdepth, strong))
        elif token.type == 'strong_open':
            out.append('<b>'); strong = True
        elif token.type == 'strong_close':
            out.append('</b>'); strong = bold
        elif token.type == 'em_open':
            out.append('<i>')
        elif token.type == 'em_close':
            out.append('</i>')
        elif token.type == 'link_open':
            dest = href(token.attrGet('href'), path)
            out.append(f'<link href="{html.escape(dest, quote=True)}" color="#583563">')
            linkdepth += 1
        elif token.type == 'link_close':
            out.append('</link>'); linkdepth -= 1
        elif token.type == 'softbreak':
            out.append(' ')
        elif token.type == 'hardbreak':
            out.append('<br/>')
        elif token.type == 'code_inline':
            out.append(safe(token.content, strong))
        elif token.type == 'html_inline':
            if re.fullmatch(r'<br\s*/?>', token.content, re.I):
                out.append('<br/>')
            else:
                # 已有 HTML 行内只承担少量排版；不把标签打印成正文。
                out.append(safe(re.sub(r'<[^>]+>', '', token.content), strong))
        elif token.type == 'image':
            raise ValueError('图片必须在配图块中处理')
        else:
            raise ValueError(f'未支持的行内元素：{token.type}')
    return ''.join(out)


class PageNumber(Flowable):
    """附录菜名表的页码由实际排版位置填写，并可点击。"""
    def __init__(self, key):
        super().__init__(); self.key = key; self.width = 26; self.height = 13.5

    def draw(self):
        n = REGISTRY['pages'].get(self.key)
        if n is None:
            raise ValueError(f'附录引用的菜谱尚未定位：{self.key}')
        self.canv.setFont('正文', 8.5)
        self.canv.setFillColor(PURPLE)
        self.canv.drawRightString(self.width, 5, str(n))
        self.canv.linkRect('', self.key, (0, 0, self.width, self.height), relative=1, thickness=0)


class FigureImage(Image):
    def __init__(self, filename, width, height, key):
        super().__init__(filename, width=width, height=height, lazy=2)
        self.key = key
        self.hAlign = 'CENTER'

    def draw(self):
        REGISTRY['figures'][self.key] = self.canv.getPageNumber()
        REGISTRY['pages'][self.key] = self.canv.getPageNumber()
        self.canv.bookmarkHorizontalAbsolute(self.key, self.canv.absolutePosition(0, self.drawHeight)[1])
        super().draw()


class BookParagraph(Paragraph):
    """长段落跨页时，把引用定位点保留在第一段上。"""
    def split(self, availWidth, availHeight):
        pieces = super().split(availWidth, availHeight)
        if pieces and pieces[0] is not self:
            for attr in ('book_keys', 'chapter_title', 'toc_title', 'toc_level',
                         'outline_level', 'outline_title'):
                if hasattr(self, attr):
                    setattr(pieces[0], attr, getattr(self, attr))
        return pieces


def para(markup, which='body', *, keys=None, plain=None, **attrs):
    p = BookParagraph(markup, ST[which])
    p.book_keys = keys or []
    for k, v in attrs.items():
        setattr(p, k, v)
    if plain:
        REGISTRY['paragraphs'].append(plain)
    return p


def figure(tokens, path, key):
    imgs = [ch for t in tokens for ch in (t.children or []) if ch.type == 'image']
    if len(imgs) != 1:
        raise ValueError(f'配图块应含一张图片：{key}')
    src = (path.parent / urllib.parse.unquote(imgs[0].attrGet('src'))).resolve()
    digest = hashlib.sha256(src.read_bytes()).hexdigest()
    item = IMAGES[key]
    if src != ROOT / 'book' / item['文件'] or digest != item['SHA256']:
        raise ValueError(f'图片不在核对清单内或已被替换：{key}')
    im = ImageOps.exif_transpose(PILImage.open(src))
    ow, oh = im.size
    # 只为 PDF 导出压缩副本；候选图原件与说明完全保留。
    im.thumbnail((1200, 1200), PILImage.Resampling.LANCZOS)
    dest = TMP / 'images' / f'{digest[:24]}-1200-q82.jpg'
    # 每次重新导出，避免复用旧版缓存中的未核对图像。
    with im:
        if im.mode in ('RGBA', 'LA') or 'transparency' in im.info:
            rgba = im.convert('RGBA')
            canvas = PILImage.new('RGB', im.size, 'white')
            canvas.paste(rgba, mask=rgba.getchannel('A')); im = canvas
        im.convert('RGB').save(dest, quality=82, optimize=True, subsampling=2)
    cap_tokens = []
    for t in tokens:
        if t.type == 'inline' and not any(x.type == 'image' for x in (t.children or [])):
            cap_tokens.append(t)
    maxheight = (95 if path in CHAPTERS[:3] else 110) * mm
    scale = min(WIDTH / ow, maxheight / oh)
    flow = [FigureImage(str(dest), ow*scale, oh*scale, key)]
    for n, t in enumerate(cap_tokens):
        flow.append(para(inline(t.children, path), 'caption' if n == 0 else 'source', plain=t.content))
    flow.append(Spacer(1, 7))
    REGISTRY['images'].append({'图号': key, '原件': str(src.relative_to(ROOT)),
                              'SHA256': digest, '原始尺寸': [ow, oh]})
    return KeepTogether(flow)


def table(tokens, path):
    rows, row = [], None
    header = True
    raw_rows = []
    raws = None
    for t in tokens:
        if t.type == 'tbody_open': header = False
        if t.type == 'tr_open': row, raws = [], []
        elif t.type == 'inline':
            row.append(para(inline(t.children, path, bold=header), 'thead' if header else 'table', plain=t.content))
            raws.append(t)
        elif t.type == 'tr_close':
            rows.append(row); raw_rows.append(raws)
    cols = len(rows[0])
    index_table = path == FILES[-1] and raw_rows[0][0].content == '编号与菜名'
    if index_table:
        rows[0].append(para('页码', 'thead'))
        for row, raws in zip(rows[1:], raw_rows[1:]):
            match = re.search(r'recipe-[cw]\d{2,3}', raws[0].content)
            if not match:
                raise ValueError(f'菜名索引无定位点：{raws[0].content}')
            row.append(PageNumber(match[0]))
        weights = [82, 10, 8]
    elif cols == 2:
        weights = [30, 70]
    elif cols == 3:
        weights = [23, 38, 39]
    elif cols == 4:
        weights = [20, 22, 29, 29]
    else:
        weights = [100 / cols] * cols
    widths = [WIDTH * x / sum(weights) for x in weights]
    tb = LongTable(rows, colWidths=widths, repeatRows=1, hAlign='LEFT',
                   splitByRow=1, splitInRow=0, spaceBefore=6, spaceAfter=12)
    tb.setStyle(TableStyle([
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#EAE4ED')),
        ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, colors.HexColor('#FAF9FA')]),
        ('LINEBELOW', (0, 0), (-1, 0), .7, PURPLE),
        ('LINEBELOW', (0, 1), (-1, -1), .25, colors.HexColor('#D8D4DA')),
        ('LEFTPADDING', (0, 0), (-1, -1), 6),
        ('RIGHTPADDING', (0, 0), (-1, -1), 6),
        ('TOPPADDING', (0, 0), (-1, -1), 6),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 6),
    ]))
    return tb


def chapter_story(path):
    tokens = TOKENS[path]
    flows, pending = [], []
    list_stack = []
    quote_depth = 0
    i = 0
    while i < len(tokens):
        t = tokens[i]
        if t.type == 'html_block':
            match = re.search(r'配图开始：([^ ]+)', t.content)
            if match:
                j = i + 1
                while j < len(tokens) and f'配图结束：{match[1]}' not in tokens[j].content:
                    j += 1
                if j == len(tokens): raise ValueError('配图块未结束')
                flows.append(figure(tokens[i+1:j], path, match[1]))
                i = j + 1; continue
            pending += re.findall(r'<a id="([^"]+)"', t.content)
        elif t.type == 'heading_open':
            level = int(t.tag[1]); title = tokens[i+1].content
            keys = [HEADING_KEYS[(path, i)]] + pending; pending = []
            if level == 1:
                if path in CHAPTERS and CHAPTERS.index(path) > 0 and CHAPTERS[CHAPTERS.index(path)-1].parent == path.parent:
                    flows.append(para(safe(path.parent.name), 'part'))
                attrs = dict(chapter_title=title, toc_title=title,
                             toc_level=1 if path in CHAPTERS else 0,
                             outline_level=1 if path in CHAPTERS else 0)
            elif level == 2:
                attrs = dict(outline_level=1 if path == FILES[-1] or path == FILES[0] else 2,
                             outline_title=title)
                if path == FILES[-1]: attrs.update(toc_title=title, toc_level=1)
            else:
                attrs = {}
                if any(k in RECIPE_BY_KEY for k in keys):
                    attrs = dict(outline_level=3, outline_title=title)
            flows.append(para(inline(tokens[i+1].children, path, bold=True), f'h{min(level,4)}',
                              keys=keys, plain=title, **attrs))
            i += 2
        elif t.type in ('ordered_list_open', 'bullet_list_open'):
            list_stack.append({'ordered': t.type == 'ordered_list_open',
                               'number': int(t.attrGet('start') or 1), 'fresh': False})
        elif t.type in ('ordered_list_close', 'bullet_list_close'):
            list_stack.pop()
        elif t.type == 'list_item_open':
            list_stack[-1]['fresh'] = True
        elif t.type == 'blockquote_open': quote_depth += 1
        elif t.type == 'blockquote_close': quote_depth -= 1
        elif t.type == 'paragraph_open':
            body = tokens[i+1]
            anchors = re.findall(r'<a id="([^"]+)"', body.content)
            if anchors and not re.sub(r'<[^>]+>', '', body.content).strip():
                pending += anchors
                i += 3
                continue
            keys = pending; pending = []
            m = re.match(r'^\*\*([A-Z]\d{2,3})\*\*', body.content)
            if m and m[1] in SOURCE_IDS[path]: keys.append(f'{filekey(path)}-ref-{m[1]}')
            markup = inline(body.children, path)
            if list_stack:
                item = list_stack[-1]
                prefix = ''
                if item['fresh']:
                    prefix = str(item['number']) + '. ' if item['ordered'] else '• '
                    item['number'] += 1; item['fresh'] = False
                markup = safe(prefix) + markup
            flows.append(para(markup, 'quote' if quote_depth else 'body', keys=keys, plain=body.content))
            i += 2
        elif t.type == 'table_open':
            j = i + 1
            while tokens[j].type != 'table_close': j += 1
            flows.append(table(tokens[i:j+1], path)); i = j
        elif t.type not in ('heading_close', 'paragraph_close', 'list_item_close'):
            raise ValueError(f'未支持的块元素：{t.type}，{path.name}')
        i += 1
    if pending: raise ValueError(f'悬空定位点：{pending}')
    return flows


class BookDoc(BaseDocTemplate):
    def __init__(self, filename):
        super().__init__(filename, pagesize=A4, leftMargin=LEFT, rightMargin=RIGHT,
                         topMargin=TOP, bottomMargin=BOTTOM, title='茄子的一千种做法 · 公开版',
                         author='bit2008xing', subject='公开版配方草案',
                         pageCompression=1, allowSplitting=1)
        frame = Frame(LEFT, BOTTOM, WIDTH, HEIGHT, leftPadding=0, rightPadding=0,
                      topPadding=0, bottomPadding=0, id='正文框')
        self.addPageTemplates(PageTemplate(id='通读版', frames=frame, onPage=self.decorate))
        self.current_chapter = '通读版说明'
        self.pass_number = 0

    def beforeDocument(self):
        self.pass_number += 1
        REGISTRY['pages'].clear(); REGISTRY['figures'].clear(); REGISTRY['chapters'].clear()
        print(f'排版第 {self.pass_number} 轮', flush=True)
        self.canv.setPageSize(A4)
        self.canv.showOutline()

    def decorate(self, canvas, doc):
        if doc.page == 1: return
        canvas.saveState()
        canvas.setStrokeColor(colors.HexColor('#DAD3DD'))
        canvas.setLineWidth(.4)
        canvas.line(LEFT, PAGE_H - 16*mm, PAGE_W - RIGHT, PAGE_H - 16*mm)
        canvas.setFillColor(GRAY); canvas.setFont('正文', 8)
        canvas.drawString(LEFT, PAGE_H - 13*mm, '茄子的一千种做法  /  公开版')
        nav = '目录  /  菜名索引'
        navw = pdfmetrics.stringWidth(nav, '正文', 8)
        nx = PAGE_W - RIGHT - navw
        canvas.drawString(nx, PAGE_H - 13*mm, nav)
        canvas.linkRect('', 'contents', (nx, PAGE_H-14*mm, nx+22, PAGE_H-10*mm), thickness=0)
        canvas.linkRect('', 'app-names', (nx+31, PAGE_H-14*mm, PAGE_W-RIGHT, PAGE_H-10*mm), thickness=0)
        canvas.drawString(LEFT, 13*mm, 'bit2008xing  /  公开版')
        canvas.drawRightString(PAGE_W - RIGHT, 13*mm, str(doc.page))
        canvas.restoreState()

    def afterFlowable(self, flow):
        if not isinstance(flow, Paragraph): return
        for key in getattr(flow, 'book_keys', []):
            self.canv.bookmarkHorizontalAbsolute(key, self.frame._y + flow.height)
            REGISTRY['pages'][key] = self.page
        if hasattr(flow, 'chapter_title'):
            self.current_chapter = flow.chapter_title
            REGISTRY['chapters'][self.current_chapter] = self.page
            print(f'  第 {self.page} 页：{self.current_chapter}', flush=True)
        if hasattr(flow, 'outline_level'):
            key = flow.book_keys[0]
            title = getattr(flow, 'outline_title', getattr(flow, 'toc_title', ''))
            self.canv.addOutlineEntry(title, key, flow.outline_level, closed=flow.outline_level >= 2)
            REGISTRY['headings'][key] = {'标题': title, '页码': self.page}
        if hasattr(flow, 'toc_level'):
            self.notify('TOCEntry', (flow.toc_level, safe(flow.toc_title, flow.toc_level == 0),
                                     self.page, flow.book_keys[0]))


class Cover(Flowable):
    def __init__(self):
        super().__init__(); self.width = WIDTH; self.height = HEIGHT - 1

    def draw(self):
        c = self.canv
        c.setFillColor(PURPLE); c.rect(0, HEIGHT-20, 52, 4, fill=1, stroke=0)
        c.setFont('正文', 11); c.setFillColor(GREEN)
        c.drawString(0, HEIGHT-58, '从植物、历史与市场，写到世界餐桌与中国厨房')
        c.setFont('粗体', 28); c.setFillColor(PURPLE)
        c.drawString(0, HEIGHT-150, '茄子的一千种做法')
        c.setFont('正文', 17); c.drawString(1, HEIGHT-190, '公开版')
        c.setStrokeColor(colors.HexColor('#D5CDD9')); c.line(0, HEIGHT-220, WIDTH, HEIGHT-220)
        c.setFont('正文', 11); c.setFillColor(INK)
        for i, text in enumerate([f'五部 · 二十三章 · {len(RECIPES)}道定量配方草案',
                                  f'{len(IMAGES)} 个图位 · {len(BIBLIOGRAPHY)} 条参考文献',
                                  '目录、章节书签与菜谱索引可点击跳转']):
            c.drawString(1, HEIGHT-258-i*24, text)
        c.setFont('正文', 10); c.setFillColor(GRAY)
        c.drawString(1, 70, '配方为待试做的草案，AI 插图仅作示意。')
        c.drawString(1, 45, '原创部分采用 MIT 许可，第三方图片遵循各自图注中的许可。')
        c.drawString(1, 21, 'github.com/bit2008xing/eggplant-book')


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    (TMP / 'images').mkdir(parents=True, exist_ok=True)
    story = [Cover(), PageBreak()]
    story.append(para('阅读与使用说明', 'h1', keys=['review-note'],
                      outline_level=0, outline_title='通读版说明'))
    notes = [
        f'本册依正式目录合并序言与阅读说明、五部二十三章和附录，收录公开版插图、图注和文献。书名中的“一千种”沿用创作题名；现有{len(RECIPES)}道编号配方不代表一千道独立菜谱。',
        '目录显示本册实际页码；正文页脚的数字与PDF阅读器页序一致。各章另页起排。阅读器的书签面板可展开部、章、节与菜谱；页眉可随时返回目录或菜名索引。',
        '附录菜名表增列实际页码。菜名、技法、设备及主要配料索引中的菜谱链接均可跳到对应配方；本章[S01]等引注在有对应条目时可跳到章末出处。参考文献的网络来源保留为外部链接。',
        '本版收录 AI 示意图和图注列明出处及许可的第三方图片。沿用原稿图号，部分编号跳过。正文与插图可离线阅读。图片经等比缩放和压缩。仿古书影或植物学示意图不能代替原典和实物证据。',
        '作者保留文献引用和原作者署名。第三方作品不适用本书 MIT 许可。重用插图时请查阅图注，保留来源链接、作者名称及对应的许可信息。',
        '菜谱尚待厨房试做与校订。欢迎在项目中注明章名、图号或菜谱编号，提出勘误或记录试做结果。',
    ]
    story.extend(para(safe(x)) for x in notes)
    story.append(PageBreak())
    story.append(para('目录', 'h1', keys=['contents'], outline_level=0, outline_title='目录'))
    toc = TableOfContents()
    toc.levelStyles = [ST['toc0'], ST['toc1'], ST['toc2']]
    toc.dotsMinLevel = 1
    story.append(toc)
    previous_part = None
    for path in FILES:
        story.append(PageBreak())
        if path in CHAPTERS and path.parent.name != previous_part:
            previous_part = path.parent.name
            key = f'part-{int(path.name[:2]):02}'
            story.append(para(safe(previous_part), 'part', keys=[key],
                              outline_level=0, outline_title=previous_part,
                              toc_level=0, toc_title=previous_part))
        story.extend(chapter_story(path))
    # 让单独下载的 PDF 也带有完整的原创部分授权说明。
    story.extend([PageBreak(), para('原创部分许可', 'h1', keys=['license'],
                                   outline_level=0, outline_title='原创部分许可')])
    story.append(para('许可范围为本书的原创部分。第三方插图各自的署名、来源及许可链接见图注，引用资料由原权利人保留相应权利。', 'body'))
    for block in (ROOT / 'LICENSE').read_text().strip().split('\n\n'):
        story.append(para(safe(block.replace('\n', ' ')), 'body'))
    doc = BookDoc(str(FINAL))
    doc.multiBuild(story, maxPasses=5)
    if set(IMAGES) != set(REGISTRY['figures']):
        raise ValueError('图位与插图清单不一致')
    allkeys = set(REGISTRY['pages'])
    missing = sorted(set(REGISTRY['internal_links']) - allkeys)
    if missing: raise ValueError(f'内部跳转目标缺失：{missing}')
    manifest = {
        'PDF': str(FINAL.relative_to(ROOT)), '物理页数': doc.page,
        '合并文件数': len(FILES), '菜谱数': len(RECIPES),
        '图位数': len(REGISTRY['figures']), '参考文献总目数': len(BIBLIOGRAPHY),
        '排版轮数': doc.pass_number, '章节页码': REGISTRY['chapters'],
        '菜谱页码': {x['编号']: REGISTRY['pages'][x['定位锚点']] for x in RECIPES},
        '配图页码': REGISTRY['figures'], '全部定位点': REGISTRY['pages'],
        '来源书稿SHA256': {str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest() for p in FILES},
        '配图原件': REGISTRY['images'], '图片导出设置': '最长边1200像素、JPEG质量82、等比缩放；原件不变',
    }
    (OUT / '公开版-编排与定位清单.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2))
    (TMP / '正文段落核对.json').write_text(json.dumps(REGISTRY['paragraphs'], ensure_ascii=False))
    print(json.dumps({'PDF': str(FINAL.relative_to(ROOT)), '页数': doc.page, '图位': len(REGISTRY['figures']),
                      '大小MB': round(FINAL.stat().st_size/1024**2, 1)}, ensure_ascii=False))


if __name__ == '__main__':
    main()
