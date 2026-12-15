#!/usr/bin/env python3
"""Render an editorial chart from one JSON object. Python 3.9+, stdlib only."""
import argparse
import json
import math
import re
import statistics
from decimal import Decimal, ROUND_HALF_UP
import unicodedata
from pathlib import Path
from xml.sax.saxutils import escape, quoteattr

ASSETS = Path(__file__).resolve().parent.parent / "assets"
THEME = json.loads((ASSETS / "theme.json").read_text(encoding="utf-8"))
C, S, K = THEME["color"], THEME["size"], THEME["stroke"]
W, M = THEME["page"]["width"], THEME["page"]["margin"]


def check(ok, message):
    if not ok:
        raise ValueError(message)


def number(v):
    check(type(v) in (int, float) and math.isfinite(v), f"需要有限数值，收到 {v!r}")
    return v


def decimal1(v):
    return format(Decimal(str(round(v, 9))).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP), "f")


def fmt(v):
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return str(v).replace("-", "−") if isinstance(v, (int, float)) else str(v)


def width(text, size):
    return size * sum(1 if unicodedata.east_asian_width(c) in "WF" or c in "MW%" else
                      .33 if c in " .,，、·" else .63 for c in fmt(text))


def lines(text, max_width, size):
    # Keep short numbers and Latin words together when possible.
    line = ""
    for token in re.findall(r"[A-Za-z0-9％%./+-]+|.", text):
        if width(line + token, size) > max_width - size and token not in "，。！？、）”":
            if line:
                yield line.rstrip()
            line = ""
        line += token if line else token.lstrip()
    if line:
        yield line


def heading_lines(text, size):
    """Honour editorial breaks and balance a two-line Chinese heading."""
    limit = W - 2*M
    for paragraph in text.splitlines():
        s = paragraph.strip()
        if not s:
            continue
        if width(s, size) <= limit:
            yield s
            continue
        candidates = []
        for i in range(1, len(s)):
            a, b = s[:i].rstrip(), s[i:].lstrip()
            if a[-1] in "（《“「" or b[0] in "、，。！？：）》”」%％":
                continue
            if s[i-1:i+1].isascii() and not (s[i-1].isspace() or s[i].isspace()):
                continue
            wa, wb = width(a, size), width(b, size)
            if max(wa, wb) <= limit:
                bonus = 3*size if a[-1] in "，。！？：" else 0
                candidates.append((abs(wa-wb)-bonus, a, b))
        if candidates:
            yield from min(candidates)[1:]
        else:
            yield from lines(s, limit, size)


def ordered(seq):
    check(isinstance(seq, list) and len(seq) >= 2, "至少给出两个递增刻度")
    check(all(number(b) > number(a) for a, b in zip(seq, seq[1:])), "刻度必须递增")
    return seq


def scale(domain, start, end, log=False):
    low, high = ordered(domain)[0], domain[-1]
    check(not log or low > 0, "对数轴只能画正数")
    fn = math.log if log else float

    def locate(v):
        check(low <= number(v) <= high, f"{v} 超出刻度范围 [{low}, {high}]，请扩展 ticks")
        return start + (end - start) * (fn(v) - fn(low)) / (fn(high) - fn(low))
    return locate


def xml(tag, body=None, **attrs):
    def attr(v):
        return quoteattr(str(round(v, 2) if isinstance(v, float) else v))
    att = " ".join(f"{k.replace('_', '-')}={attr(v)}" for k, v in attrs.items() if v is not None)
    return f"<{tag} {att}/>" if body is None else f"<{tag} {att}>{body}</{tag}>"


def font_families(d):
    """Keep portable fallbacks in the SVG even with a local family override."""
    families = THEME["fonts"].copy()
    aliases = d.get("fonts", {})
    check(isinstance(aliases, dict), "fonts 须为对象")
    for role, alias in aliases.items():
        check(role in families and isinstance(alias, str) and alias.strip()
              and re.fullmatch(r"[\w .()-]+", alias), "字体请用系统字体族名，如思源宋体 CN")
        families[role] = f"'{alias.strip()}'," + families[role]
    return families


class Figure:
    def __init__(self, d, mode, style):
        self.d, self.items = d, []
        self.fonts = font_families(d)
        self.poster = mode == "poster"
        self.modern = style == "modern"
        self.c = dict(C)
        if self.modern:
            self.c.update(THEME["modern"])
        self.focus_line = self.c.get("focusLine", K["focus"])
        self.top = 28 if self.poster else 16
        foot = THEME["page"]["footMargin"]
        self.notes = [t for label, field in [("注　", "note"), ("来源　", "source")]
                      if d.get(field) for t in lines(label + d[field], W-2*foot, S["note"])]
        self.height = THEME["page"]["posterHeight"]
        self.plot_end = self.height-64-len(self.notes)*S["note"]*1.47
        if mode != "figure":
            for key, size in [("title", S["headline"] if self.poster else S["caption"]),
                              ("subtitle", S["subtitle"])]:
                if not d.get(key) or key == "subtitle" and not self.poster:
                    continue
                for t in heading_lines(d[key], size):
                    self.text(W/2, self.top + size*.63, t, size, "title",
                              weight=900 if key == "title" else 600, serif=True)
                    self.top += size*1.27
                self.top += 8
            self.top += 20 if self.poster else 12
            # A poster is at most 3:4. Cap the pitch for small sets of observations.
            pitch = {"pair": 143, "interval": 118, "box": 122, "violin": 154,
                     "likert": 152, "bar": 118, "stacked": 130, "heatmap": 106}
            if self.poster and d["type"] in pitch:
                extra = {"heatmap": 162, "likert": 91, "stacked": 100}.get(d["type"], 142)
                self.compact(self.top+extra+len(d["rows"])*pitch[d["type"]])
            spans = {"area": 894, "line": 925, "events": 1010, "grouped": 870,
                     "waterfall": 893, "histogram": 940, "donut": 1000, "scatter": 1050,
                     "clock": 1170, "bubble": 1090, "qq": 1100, "ecdf": 1090, "flow": 1070}
            if d["type"] in spans:
                self.compact(self.top+spans[d["type"]])

    def end(self, normal):
        return self.plot_end if self.poster else normal

    def compact(self, height):
        """Avoid spreading sparse rows across a full page. Preserve a fixed export on request."""
        if self.poster and not self.d.get("fixedPoster", False):
            excess = max(0, int(self.plot_end-height))
            if excess > 55:
                self.height -= excess
                self.plot_end -= excess

    def rule(self, y):
        if self.modern:
            self.line(M, y, W-M, y, "grid", self.c["rule"])

    def path(self, coords, color, **attrs):
        self.items.append(xml("path", d=coords, fill=self.c.get(color, color), **attrs))

    def keymark(self, x, y, r):
        if self.modern:
            self.rect(x-r, y-r, 2*r, 2*r, "paper", stroke=self.c["ink"], stroke_width=3.5)
        else:
            self.dot(x, y, r, "paper", stroke=self.c["muted"], stroke_width=3.5)

    def text(self, x, y, s, size=None, color="ink", anchor="middle", weight=400,
             serif=False, limit=None, halo=None):
        size = size or S["label"]
        if limit and width(s, size) > limit:
            size = int(limit / width(s, 1))
            check(size >= 24, f"文字过长，请缩写或另行排版 {s!r}")
        length = width(s, size)
        left = x-{"middle": .5, "start": 0, "end": 1}[anchor]*length
        check(left >= -2 and left+length <= W+2, f"文字超出版心 {s!r}")
        self.items.append(xml("text", escape(fmt(s)), x=x, y=y+size*.346,
                              font_size=size, font_weight=weight,
                              text_anchor=anchor, font_family=self.fonts["title"] if serif else None,
                              fill=self.c.get(color, color),
                              stroke=self.c.get(halo, halo), stroke_width=6 if halo else None,
                              stroke_linejoin="round" if halo else None,
                              paint_order="stroke" if halo else None))

    def rect(self, x, y, w, h, color, **attrs):
        self.items.append(xml("rect", x=x, y=y, width=w, height=h,
                              fill=self.c.get(color, color), **attrs))

    def line(self, x1, y1, x2, y2, color="grid", size=None, dash=None):
        self.items.append(xml("line", x1=x1, y1=y1, x2=x2, y2=y2,
                              stroke=self.c.get(color, color), stroke_width=size or K["grid"],
                              stroke_dasharray=dash))

    def dot(self, x, y, r, color="focus", **attrs):
        self.items.append(xml("circle", cx=x, cy=y, r=r, fill=self.c.get(color, color), **attrs))

    def unit(self, limit=None):
        self.text(M, self.top+25, self.d["unit"], S["axis"], anchor="start",
                  weight=600, limit=limit or W-2*M)

    def series(self, pts, focus):
        # Keep real gaps in the series. Isolated observations still get a dot.
        color = "focus" if focus else "context"
        stroke = self.focus_line if focus else K["quiet"]
        for i, p in enumerate(pts):
            if p is None:
                continue
            if i and pts[i-1] is not None:
                self.line(*pts[i-1], *p, color, stroke)
            self.dot(*p, (stroke / 2
                          if (i and pts[i-1]) or (i+1 < len(pts) and pts[i+1]) else 6), color)
        if focus:
            self.dot(*next(p for p in reversed(pts) if p), K["endRadius"])

    def finish(self, bottom):
        check(not self.poster or bottom <= self.plot_end+.1, "海报内容太多，请分图或缩短标题、脚注")
        y = self.end(bottom)+58
        if self.notes and self.d["type"] != "rank":
            self.line(M, y-35, W-M, y-35, "grid", 1.8)
        for t in self.notes:
            self.text(M, y, t, S["note"], "footnote", "start")
            y += S["note"]*1.47
        height = self.height if self.poster else math.ceil(y+6)
        body = [f'<title>{escape(self.d["title"])}</title>',
                f'<desc>{escape(self.d.get("desc", self.d["unit"]))}</desc>',
                xml("rect", width=W, height=height, fill=self.c["paper"])] + self.items
        return xml("svg", "\n" + "\n".join(body) + "\n",
                   xmlns="http://www.w3.org/2000/svg", width=W, height=height,
                   viewBox=f"0 0 {W} {height}", role="img", lang="zh-CN",
                   font_family=self.fonts["body"], style="font-variant-numeric:tabular-nums") + "\n"


def labeled_ticks(f, x, ticks, top, bottom, base=None):
    last = -math.inf
    for v in ticks:
        a = x(v)
        w = width(v, S["axis"])/2
        check(a-w > last+8, "横轴刻度过密，请减少刻度")
        last = a+w
        strong = v == base
        f.line(a, top, a, bottom, "muted" if strong else "grid",
               K["baseline"] if strong else K["grid"], "9 7" if strong else None)
        f.text(a, bottom+39, v, S["axis"], weight=700 if strong else 400)


def rank(f, d):
    """Rank labels carry identity. The routes between them carry the change."""
    rows, labels = d["rows"], d["labels"]
    n = len(labels)
    check(2 <= n and all(len(r) == n+1 for r in rows), "名次列数与时期不符")
    for col in zip(*(row[1:] for row in rows)):
        obs = [a for a in col if a is not None]
        check(all(type(a) is int and 0 < a <= 50 for a in obs)
              and len(set(obs)) == len(obs), "每期需要不重叠的正整数名次，并列请另排")
    check(all(any(v is not None for v in r[1:]) for r in rows), "存在全空名次行")
    focus, compare = d.get("focus"), d.get("compare")
    if compare is not None:
        check(focus and compare != focus and any(r[0] == compare for r in rows),
              "compare 需要指定不同于 focus 的另一行")
    last = max(v for r in rows for v in r[1:] if v is not None)
    cfg = THEME["rank"]

    # Measure the route as part of the grid. At five periods the label occupies
    # about three quarters of its horizontal pitch and half its vertical pitch.
    left, right = M+100, W-M-26
    fraction = 1-cfg["minGapShare"]
    widest = max(width(r[0], 1) for r in rows)
    available = (right-left)/(n-1+fraction)
    box = min(max(cfg["width"]+(16 if n<=4 else 0), widest*S["label"]+24), fraction*available)
    size = min(S["label"]+(1 if n<=4 else 0), int((box-15)/widest))
    check(size >= 24, "名次列过密，请缩短名称或拆分时期")
    step = (right-left-box)/(n-1)
    x0 = left+box/2
    x = lambda i: x0 + i*step
    top = f.top+94
    h = cfg["height"] + (4 if n<=4 else 0)
    dy = cfg["pitch"] + (5 if n<=4 else 0)
    if f.poster:
        f.compact(top+(last-1)*dy+h/2+21)
        if last>1:
            dy = (f.plot_end-top-h/2-21)/(last-1)
    else:
        dy = h*1.73
    check(dy >= h+16, "名次行太多，请拆成多幅图")
    y = lambda v: top+(v-1)*dy

    f.text(79, f.top+26, d["unit"], 30, weight=600, limit=86)
    for i, label in enumerate(labels):
        f.text(x(i), f.top+26, label, 31, weight=500,
               limit=min(step-12, 2*(x0-138), 2*(W-M-x(n-1))))
    for v in range(1, last+1):
        f.text(79, y(v), v, 30)

    def role(name):
        return "focus" if name == focus else "compare" if name == compare else "base"

    # Draw complete routes first, then mask line ends with the pale nodes.
    for name, *values in sorted(rows, key=lambda row: (row[0] == focus, row[0] == compare)):
        key = role(name)
        weight = cfg["focusLine"] if key == "focus" else cfg["link"]
        for i, (a, b) in enumerate(zip(values, values[1:])):
            if a is not None and b is not None:
                f.line(x(i)+box/2, y(a), x(i+1)-box/2, y(b), cfg[key]["link"], weight)
    for name, *values in rows:
        key = role(name)
        node = cfg[key]
        stroke = cfg["focusStroke"] if key == "focus" else cfg["stroke"]
        for i, v in enumerate(values):
            if v is None:
                continue
            f.rect(x(i)-box/2, y(v)-h/2, box, h, node["fill"], rx=cfg["radius"],
                   stroke=f.c.get(node["stroke"], node["stroke"]), stroke_width=stroke)
            f.text(x(i), y(v), name, size, "ink" if key == "focus" else "#56595C", weight=400)
    return y(last)+h/2+18


def time_axes(f, labels, x, y, ticks, top, bottom, every, show_y=True):
    check(all(abs(y(b)-y(a))>S["axis"]*1.15 for a,b in zip(ticks,ticks[1:])),
          "纵轴刻度过密，请减少刻度")
    n = len(labels)
    ids = sorted({round(i*(n-1)/every) for i in range(every+1)})
    for k in ids:
        f.line(x(k), top, x(k), bottom)
        f.text(x(k), bottom+43, labels[k], S["axis"],
               limit=(x(n-1)-x(0))/min(every, n-1)-12)
    for v in ticks:
        f.line(x(0), y(v), x(len(labels)-1), y(v), "ink" if v == 0 else "grid",
               K["baseline"] if v == 0 else K["grid"])
        if show_y:
            f.text(x(0)-19, y(v), v, S["axis"], anchor="end")


def phase_label(f, label, x0, x1, top, bottom, series):
    """Find clear space at the band, checking whole segments, including steep crossings."""
    check(isinstance(label,str) and label.strip(), "请给出阶段名称")
    # Width belongs to the time interval. Pad the text, never expand the interval.
    cfg = THEME["phaseLabel"]
    cx = (x0+x1)/2
    usable = x1-x0-2*cfg["inset"]
    size = min(cfg["size"], int(usable/width(label,1)))
    vertical = size < cfg["minSize"] and len(label)<=4 and all(
        unicodedata.east_asian_width(c) in "WF" for c in label)
    if vertical:
        size = min(cfg["size"], int(usable))
    half = (size if vertical else width(label,size))/2
    l,r = cx-half-6,cx+half+6
    needed = (1+(len(label)-1)*1.23)*size if vertical else size
    blocked = []
    for line in series:
        prev = None
        for p in line:
            if p:
                if l<=p[0]<=r:
                    blocked.append((p[1]-12,p[1]+12))
                if prev and prev[0]<=r and p[0]>=l:
                    slope = (p[1]-prev[1])/(p[0]-prev[0])
                    ys = [prev[1]+slope*(v-prev[0]) for v in (max(l,prev[0]),min(r,p[0]))]
                    blocked.append((min(ys)-5,max(ys)+5))
            prev = p
    free, start = [], top
    for lo,hi in sorted(blocked)+[(bottom,bottom)]:
        if size>=cfg["minSize"] and lo-start >= needed+16:
            free.append((lo-start,start,lo))
        start = max(start,hi)
    if free:
        _,a,b = max(free,key=lambda gap:gap[0])
        cy = (a+b)/2
        if vertical:
            for i,c in enumerate(label):
                f.text(cx,cy+(i-(len(label)-1)/2)*size*1.23,c,size,"phaseInk")
        else:
            f.text(cx,cy,label,size,"phaseInk")
    else:
        # A dense series may leave no gap. Use the shared unit row instead.
        size = cfg["size"]
        half = width(label,size)/2
        check(M+width(f.d["unit"],S["axis"])+75+2*half < W-M, "请缩短单位或阶段名")
        f.rect(W-M-2*half-51,f.top+9,33,33,"phase",stroke=f.c["phaseInk"],stroke_width=1.5)
        f.text(W-M,f.top+25,label,size,"phaseInk","end")


def facets(f, d):
    rows, labels, ticks = d["rows"], d["labels"], d["ticks"]
    n = len(labels)
    check(n >= 2 and all(len(r) == n+1 for r in rows), "分面行长必须与横轴一致")
    f.unit()
    cols = 1 if len(rows) == 1 else 2
    start, gap = max(101, 52+max(width(v,S["axis"]) for v in ticks)), 106
    span = (W-68-start-(cols-1)*gap)/cols
    count = math.ceil(len(rows)/cols)
    ph = (f.plot_end-66-(f.top+127)-160*(count-1))/count if f.poster else 314
    check(ph > 160,"面板过多，请拆图")
    check(not d.get("bandLabel") or d.get("band"), "bandLabel 需要 band 区间")
    for i, row in enumerate(rows):
        left = start+(i % cols)*(span+gap)
        top = f.top+127 + (i//cols)*(ph+160)
        bottom = top + ph
        f.text(left+span/2, top-38, row[0], S["facet"], weight=600, limit=span)
        x, y = scale([0,n-1],left,left+span), scale(ticks,bottom,top)
        if d.get("band"):
            a,b = ordered(d["band"])
            check(type(a) is type(b) is int, "分面阶段起止为整数下标")
            f.rect(x(a), top, x(b)-x(a), bottom-top, "phase")
        time_axes(f, labels, x, y, ticks, top, bottom, 4, i % cols == 0)
        paths = []
        for j in sorted(range(len(rows)), key=lambda j: j == i):
            points = [(x(k),y(v)) if v is not None else None for k,v in enumerate(rows[j][1:])]
            check(any(points), "全空序列请标为缺测并另排")
            f.series(points, j == i)
            paths.append(points)
        if i==0 and d.get("bandLabel"):
            label = d["bandLabel"]
            phase_label(f,label,x(a),x(b),top,bottom,paths)
    return bottom+66


def events(f, d):
    labels, values, ticks = d["labels"], d["values"], d["ticks"]
    n = len(labels)
    check(n == len(values) and n > 1, "横轴和数值数量不匹配")
    f.unit()
    top, bottom = f.top+167, f.end(f.top+737)-66
    x = scale([0,n-1],max(105, 45+max(width(v,29) for v in ticks)),W-88)
    y = scale(ticks,bottom,top)
    events = d.get("events", [])
    boundaries = ordered([0] + [e[0] for e in events] + [n-1])
    for i in range(1,len(boundaries)-1,2):
        a,b = boundaries[i:i+2]
        f.rect(x(a), top, x(b)-x(a), bottom-top, "phase" if d.get("bandLabel") else "wash")
    time_axes(f, labels, x, y, ticks, top, bottom, 6)
    last = 0
    for k,name in events:
        check(type(k) is int, "事件下标必须为整数")
        w = width(name,S["label"])/2
        check(x(k)-w>last+10, "事件标签过密，请分行")
        last = x(k)+w
        f.text(x(k),top-66,name,weight=500)
        if f.modern:
            f.rect(x(k)-8, top-33, 16, 16, "ink")
        else:
            f.dot(x(k),top-25,6,"muted")
        f.line(x(k),top-17,x(k),bottom,"reference",2,"7 8")
    points = [(x(i),y(v)) if v is not None else None for i,v in enumerate(values)]
    check(any(points), "时间序列不能为空")
    f.series(points, True)
    if events and d.get("bandLabel"):
        a,b = boundaries[1:3]
        label = d["bandLabel"]
        phase_label(f,label,x(a),x(b),top,bottom,[points])
    for i, p in enumerate(points):
        if p and (i == 0 or points[i-1] is None or (i+1 < n and points[i+1] is None)):
            f.dot(*p,5)
    return bottom+66


def comparisons(f, d):
    kind, ticks, rows = d["type"], d["ticks"], d["rows"]
    pair, box = kind == "pair", kind == "box"
    x0 = max(204, M + max(width(r[0],S["label"]) for r in rows)+40)
    check(x0 < W*.4, "行名过长，请精简或另行排版")
    x1 = W - (74 if pair else 164)
    x = scale(ticks,x0,x1)
    dy = 117 if pair else 90
    top = f.top + 81
    bottom = f.end(top + len(rows)*dy+53)-53
    dy = (bottom-top)/len(rows)
    check(dy >= (110 if pair else 68), "行距不足，请分图")
    f.rule(f.top+59)
    f.unit(W-2*M-484 if pair else W-2*M-230)
    if pair:
        check(len(d["labels"]) == 2, "需要两组名称")
        for i,label in enumerate(d["labels"]):
            a = W-476+234*i
            if i:
                f.dot(a,f.top+25,13)
            else:
                f.keymark(a,f.top+25,11)
            f.text(a+25,f.top+25,label,S["axis"],"focus" if i else "ink",
                   "start",600,limit=175)
    else:
        f.text(W-M, f.top+25, d.get("column", "中位数" if box else "差值"),
               S["axis"], anchor="end", weight=600, limit=183)
    for i in range(len(rows)):
        cy = top+(i+.5)*dy
        f.line(x0, cy, x1, cy)
    base = None if pair or box else d.get("baseline", 0)
    labeled_ticks(f,x,ticks,top,bottom,base)
    if kind == "interval":
        check(base is not None and base in ticks, "请将无差异基准加入 ticks")
    for i,(name,*v) in enumerate(rows):
        cy = top+(i+.5)*dy
        active = name == d.get("focus")
        color = "focus" if active else "ink"
        f.text(x0-34,cy,name,color=color,anchor="end",weight=600 if active else 400)
        if pair:
            a,b = v
            xa,xb = x(a),x(b)
            f.line(xa,cy,xb,cy,"context",4)
            close = abs(xa-xb) < 26
            f.keymark(xa,cy,16 if close else 11)
            f.dot(xb,cy,9 if close else 13)
            # Labels above and below keep both series identifiable even at a tie.
            f.text(xa,cy+34,a,S["label"],"muted")
            f.text(xb,cy-33,b,S["label"],"focus",weight=600)
        elif box:
            lo,q1,mid,q3,hi,*outliers = v
            check(all(number(a)<=number(b) for a,b in zip(v[:4],v[1:5])),
                  "箱线图须线与四分位数必须非降序")
            f.line(x(lo),cy,x(hi),cy,color,3)
            for value in (lo,hi):
                f.line(x(value),cy-11,x(value),cy+11,color,3)
            hh = min(38,dy*.24)
            f.rect(x(q1),cy-hh,x(q3)-x(q1),2*hh,"tint" if active else "node",
                   stroke=f.c["focus" if active else "reference"],stroke_width=2)
            f.line(x(mid),cy-hh,x(mid),cy+hh,color,4)
            placed = []
            for v in sorted(outliers):
                check(number(v)<lo or v>hi,"离群点需在须线外")
                a = x(v)
                for offset in [0, -16, 16, -32, 32]:
                    if abs(offset)+7 > dy*.5 or (min(abs(a-x(lo)),abs(a-x(hi)))<9 and abs(offset)<19):
                        continue
                    if all(math.hypot(a-px,offset-py)>14 for px,py in placed):
                        f.dot(a,cy+offset,6,"paper",stroke=f.c[color],stroke_width=2.5)
                        placed.append((a,offset))
                        break
                else:
                    raise ValueError("离群点过密，请增加行距或另画点群")
            f.text(W-M,cy,decimal1(mid),31 if f.modern else 28,color,"end",700 if active else 500)
        else:
            mid,lo,hi = v
            check(number(lo)<=number(mid)<=number(hi),"区间需满足下限 ≤ 估计值 ≤ 上限")
            f.line(x(lo),cy,x(hi),cy,"focus" if active else "reference",5)
            for val in (lo,hi):
                f.line(x(val),cy-12,x(val),cy+12,"focus" if active else "reference",3)
            f.dot(x(mid),cy,13 if active else 9,color)
            val = ("+" if base == 0 and mid>0 else "") + fmt(mid)
            f.text(W-M,cy,val,31 if f.modern else 28,color,"end",700 if active else 500,limit=104)
    return bottom+53


def heatmap(f, d):
    from bisect import bisect_right
    rows, labels = d["rows"], d["labels"]
    cuts, palette = ordered(d["breaks"]), THEME["sequential"]
    check(len(cuts)+1==len(palette), "五级色阶需要四个分界")
    check(len(labels) and all(len(r)==1+len(labels) for r in rows), "热力图列数不一致")
    left = max(148,M+max(width(r[0],S["label"]) for r in rows)+20)
    step = (W-M-left)/len(labels)
    check(step >= 68, "单格过窄，请减少列数或拆面")
    f.unit(W-M-536)
    # Breaks are inclusive at the lower end of each bin.
    for i,color in enumerate(palette):
        a = W-M-500+i*100
        f.rect(a,f.top+5,97,25,color)
        if i:
            f.text(a-1,f.top+52,cuts[i-1],26,limit=95)
    top = f.top+152
    h = (f.end(top+len(rows)*min(96,step*.85))-top)/len(rows)
    check(h >= 52, "行距不足，请将热力图拆开")
    for j,l in enumerate(labels):
        f.text(left+(j+.5)*step,top-36,l,S["axis"],weight=500,limit=step-7)
    for i,(name,*values) in enumerate(rows):
        y = top+i*h
        f.text(left-22,y+h/2,name,anchor="end")
        for j,v in enumerate(values):
            x = left+j*step
            level = bisect_right(cuts,number(v)) if v is not None else -1
            f.rect(x+3,y+3,step-6,h-6,palette[level] if level>=0 else "grid")
            f.text(x+step/2,y+h/2,v if v is not None else "—",S["label"],
                   "white" if level>=3 else "ink",weight=500,limit=step-12)
    return top+len(rows)*h


def swarm(f, d):
    ticks, values = d["ticks"], d["values"]
    check(not d.get("log") or "对数" in d["unit"] or "log" in d["unit"].lower(),
          "对数轴请在单位旁标明对数")
    x = scale(ticks,M+25,W-M-25,d.get("log",False))
    check(isinstance(values,list) and values, "点群需要观测值")
    # Preserve exact x. Each new dot can only block a short span of y positions.
    gap = 33 if f.poster else 24
    placed, active = {}, []
    for i in sorted(range(len(values)), key=lambda j: number(values[j])):
        a = x(values[i])
        active = [(px,py) for px,py in active if a-px < gap]
        spans = []
        for px,py in active:
            dist = math.sqrt(gap**2-(px-a)**2)
            spans.append((py-dist,py+dist))
        candidates = [0] + [b for limits in spans for b in limits]
        b = min((v for v in candidates if all(not (l+1e-6<v<r-1e-6) for l,r in spans)),
                key=lambda v: (abs(v),v))
        active.append((a,b))
        placed[i]=(a,b)
    f.unit()
    top = f.top+97
    extent = max(172, max(abs(p[1]) for p in placed.values())+20)
    middle = top+extent+68
    f.compact(middle+extent+68+58)
    bottom = f.end(middle+extent+68+58)-58
    middle = (top+bottom)/2
    check(middle-top >= extent+67, "点群超出版心，请分图或改用分箱")
    for a,b in d.get("bands",[]):
        check(number(b)>number(a),"色带方向错误")
        f.rect(x(a), top, x(b)-x(a),bottom-top,"tint",opacity=.6)
    labeled_ticks(f,x,ticks,top,bottom)
    marks = d.get("marks",[])
    check(all(type(m[0]) is int and m[0] in placed for m in marks), "标注下标错误")
    check(len({i for i,_ in marks})==len(marks), "同一观测不能标两次")
    ends = [0,0]
    for i,name in sorted(marks, key=lambda m: placed[m[0]][0]):
        a,b = placed[i]
        side = int(b>0)
        label = f"{name}  {fmt(values[i])}"
        w = width(label,S["label"])/2
        center = min(max(a,M+w),W-M-w)
        if center-w <= ends[side]+7:
            side = 1-side
        cy = bottom-30 if side else top+30
        check(center-w > ends[side]+7, "点群标注过密，请减少标注")
        ends[side] = center+w
        f.line(a,middle+b,center,cy+(-23 if side else 23),"muted",1.8,"6 5")
        f.text(center,cy,label,S["label"],"focus",weight=600)
    for a,b in placed.values():
        f.dot(a,middle+b,gap*.34,"focus",opacity=.37 if f.modern else .31)
    for i,_ in marks:
        a,b = placed[i]
        f.dot(a,middle+b,gap*.36,stroke=f.c["ink"],stroke_width=1.8)
    return bottom+58


def likert(f,d):
    """Diverging bars aligned on the middle category. Each row contains counts."""
    rows, labels, colors = d["rows"], d["labels"], THEME["likert"]
    check(len(labels)==len(colors)==5, "量表需要五个有序选项")
    pct = []
    for name,*counts in rows:
        check(len(counts)==5 and all(number(v)>=0 for v in counts) and sum(counts)>0,
              "每行需要五个非负人数或权重，合计须大于 0")
        pct.append([100*v/sum(counts) for v in counts])
    lefts = [a+b+c/2 for a,b,c,_,_ in pct]
    margin = M + max(width(row[0],S["label"]) for row in rows)+26
    right = W-M-134
    check(right-margin>525, "行名过长，请缩写或排成两行")
    unit = (right-margin)/(100+max(lefts)-min(lefts))
    center = margin + max(lefts)*unit
    cy = f.top+30
    f.unit(145)
    f.text(W-M,cy-5,d.get("column","同意率"),S["axis"],"focus","end",700,limit=136)
    widths = [width(t,27)+39 for t in labels]
    gap = (W-2*M-340-sum(widths))/4
    check(gap>=10,"量表选项名过长，请缩写")
    x = M+163
    for label,col,w in zip(labels,colors,widths):
        f.rect(x,cy-18,26,26,col,stroke=f.c["context"] if col==colors[2] else "none")
        f.text(x+36,cy-5,label,27,anchor="start",weight=500)
        x += w+gap
    top = f.top+73
    bottom = f.end(top + len(rows)*(119 if f.modern else 98))
    dy = (bottom-top)/len(rows)
    check(dy>=70,"量表行距不足，请拆图")
    bh = min(108,dy*.54)
    f.rule(top)
    f.line(center,top,center,bottom,"reference",2)
    for i,(row,vs,left) in enumerate(zip(rows,pct,lefts)):
        y = top+(i+.5)*dy
        f.text(M,y,row[0],weight=500 if f.modern else 400,anchor="start")
        x = center-unit*left
        for j,(v,col) in enumerate(zip(vs,colors)):
            w = v*unit
            f.rect(x,y-bh/2,w,bh,col)
            label = fmt(round(v,1))
            if w>=width(label,S["label"])+10:
                f.text(x+w/2,y,label,S["label"],"white" if j in (0,4) else "ink",weight=500)
            x += w
        f.text(W-M,y,fmt(round(vs[3]+vs[4],1))+"%",36 if f.modern else 32,"focus","end",700,limit=126)
    return bottom


def violin(f, d):
    """Horizontal Gaussian kernel densities trimmed to the sample domain."""
    rows, ticks = d["rows"], d["ticks"]
    band = number(d["bandwidth"])
    check(band > 0, "带宽必须为正")
    x0 = max(204, M+max(width(r[0],S["label"]) for r in rows)+40)
    x1 = W - 164
    check(x0<W*.4, "行名过长，请精简")
    x = scale(ticks,x0,x1)
    f.unit(395)
    f.text(W-M,f.top+25,"中位数",S["axis"],anchor="end",weight=600)
    f.line(494,f.top+25,568,f.top+25,"ink",10)
    f.dot(531,f.top+25,10,"white",stroke=f.c["ink"],stroke_width=4)
    f.text(589,f.top+25,"中间 50% 与中位数",S["label"],anchor="start")
    f.rule(f.top+59)
    top = f.top+83
    bottom = f.end(top+len(rows)*116+53)-53
    dy = (bottom-top)/len(rows)
    check(dy >= 72, "组数太多，请分图")
    labeled_ticks(f,x,ticks,top,bottom)
    for i,(name,*raw) in enumerate(rows):
        a = sorted(number(v) for v in raw)
        check(len(a)>=2 and a[-1]>a[0],"小提琴图需要至少两个不同的观测值")
        q1,med,q3 = statistics.quantiles(a, method="inclusive")
        active = name == d.get("focus")
        cy = top+(i+.5)*dy
        f.line(x0,cy,x1,cy)
        ink = "focus" if active else "ink"
        f.text(x0-34,cy,name,S["label"],ink,"end",600 if active else 400)
        f.text(W-M,cy,decimal1(med),31 if f.modern else 28,ink,"end",700 if active else 500)
        # Use several samples per bandwidth even when one observation is far from the rest.
        steps = max(150, math.ceil(6*(a[-1]-a[0])/band))
        check(steps<5000, "跨度与带宽相差过大，请检查单位或另画点群")
        pts = [a[0]+(a[-1]-a[0])*j/steps for j in range(steps)] + [a[-1]]
        density = [sum(math.exp(-.5*((u-v)/band)**2) for v in a)/(len(a)*band*math.sqrt(math.tau))
                   for u in pts]
        zoom = .382*dy/max(density)
        upper = [(x(u),cy-z*zoom) for u,z in zip(pts,density)]
        lower = [(x(u),cy+z*zoom) for u,z in reversed(list(zip(pts,density)))]
        path = "M"+" L".join(f"{p:.2f} {q:.2f}" for p,q in upper+lower)+" Z"
        fill = "tint" if active else "node"
        edge = "focus" if active else "context"
        f.path(path,fill,stroke=f.c[edge],stroke_width=2.5 if active else 2,stroke_linejoin="round")
        f.line(x(q1),cy,x(q3),cy,ink,9)
        f.dot(x(med),cy,10,"white",stroke=f.c[ink],stroke_width=4)
    return bottom + 53


def cartesian(f, xticks, yticks):
    """Common frame for a distribution and a quantile plot."""
    f.rule(f.top+59)
    top = f.top+102
    bottom = f.end(f.top+855)-103
    left, right = max(110, M+max(width(v,S["axis"]) for v in yticks)+24), W-68
    x, y = scale(xticks,left,right), scale(yticks,bottom,top)
    labeled_ticks(f,x,xticks,top,bottom)
    for v in yticks:
        f.line(left,y(v),right,y(v),"ink" if v == 0 else "grid",3 if v == 0 else K["grid"])
        f.text(left-23,y(v),v,S["axis"],anchor="end")
    f.text((left+right)/2,bottom+82,f.d["xlabel"],S["axis"],weight=600,limit=right-left)
    return x, y, top, bottom


def qq(f,d):
    """Normal quantiles at rank midpoints; line through the sample quartiles."""
    values = sorted(number(v) for v in d["values"])
    n = len(values)
    check(n>=4,"正态 Q–Q 图至少需要四个观测")
    tail = d.get("tail",0)
    check(type(tail) is int and 0<=tail<=n, "tail 需为 0 至样本数的整数")
    q1,_,q3 = statistics.quantiles(values, method="inclusive")
    check(q3 > q1, "四分位距为零，无法用四分位数拟合参考线")
    normal = statistics.NormalDist()
    zs = [normal.inv_cdf((i+.5)/n) for i in range(n)]
    slope = (q3-q1)/(2*normal.inv_cdf(.75))
    intercept = (q1+q3)/2
    bound = max(2,math.ceil(zs[-1]))
    xt = list(range(-bound,bound+1))
    ticks = d["ticks"]
    f.unit(476)
    f.line(W-366,f.top+25,W-290,f.top+25,"reference",3.5,"10 8")
    f.text(W-M,f.top+25,"四分位参考线",S["axis"],anchor="end",weight=600)
    x,y,top,bottom = cartesian(f,xt,ticks)
    lo = max(-bound,(ticks[0]-intercept)/slope)
    hi = min(bound,(ticks[-1]-intercept)/slope)
    project = lambda z: y(min(ticks[-1],max(ticks[0],intercept+slope*z)))
    f.line(x(lo),project(lo),x(hi),project(hi),"reference",3.5,"10 8")
    for i,(z,val) in enumerate(zip(zs,values)):
        hi = i>=n-tail
        color = "focus" if hi or not tail else ("ink" if f.modern else "reference")
        f.dot(x(z),y(val),13 if hi else 7.2,color,stroke=f.c["paper"],stroke_width=1.6)
    if tail:
        xx,yy = x(zs[-1]),y(values[-1])
        f.line(xx-102,yy,xx-20,yy,"focus",2)
        f.text(xx-114,yy,fmt(values[-1]),40,"focus","end",800,limit=190)
    return bottom+103


def ecdf(f,d):
    from collections import Counter
    from bisect import bisect_right
    rows, ticks = d["rows"], d["ticks"]
    check(len(rows)==2 and "focus" in d, "累计分布示例需要两组和重点组名")
    groups = sorted(rows,key=lambda row: row[0]==d["focus"])
    f.unit(395)
    for i,(name,*_) in enumerate(groups):
        px = W-555+i*278
        if i:
            f.dot(px,f.top+25,11)
        else:
            f.keymark(px,f.top+25,10)
        f.text(px+26,f.top+25,name,S["axis"],"focus" if i else "ink","start",600,limit=211)
    x,y,top,bottom = cartesian(f,ticks,[0,20,40,60,80,100])
    t = number(d["threshold"])
    a = x(t)
    check(x(ticks[0])+85<a<x(ticks[-1])-85,"阈值距边界太近，请调整横轴范围")
    f.line(a,top,a,bottom,"ink",3.0 if f.modern else 2.3,"8 7")
    values_at_t = []
    for i,(name,*raw) in enumerate(groups):
        obs = sorted(number(v) for v in raw)
        check(obs, "需要非空观测")
        values_at_t.append(100*bisect_right(obs,t)/len(obs))
        path = f"M{x(ticks[0]):.2f} {y(0):.2f}"
        n = 0
        for v,k in sorted(Counter(obs).items()):
            n += k
            path += f" H{x(v):.2f} V{y(100*n/len(obs)):.2f}"
        path += f" H{x(ticks[-1]):.2f}"
        f.path(path,"none",stroke=f.c["focus" if i else "reference"],
               stroke_width=f.focus_line if i else 4.5)
    # Below/right and above/left are clear of both monotone curves.
    for j,i in enumerate(sorted(range(2),key=values_at_t.__getitem__)):
        val = values_at_t[i]
        b = y(val)
        ink = "focus" if i else "ink"
        s = fmt(round(val,2))+"%"
        direction = 1 if not j else -1
        cy = min(bottom-30,max(top+30,b+direction*48))
        tx = a+direction*54
        check(x(ticks[0])+15 <= tx+direction*width(s,34) <= x(ticks[-1])-15,
              "阈值标签空间不足，请扩展横轴范围")
        f.line(a,b,a+direction*40,cy,ink,2.5)
        f.text(tx,cy,s,34,ink,"start" if not j else "end",800)
    f.keymark(a,y(values_at_t[0]),16 if abs(y(values_at_t[0])-y(values_at_t[1]))<=25 else 12)
    f.dot(a,y(values_at_t[1]),12,stroke=f.c["paper"],stroke_width=2)
    return bottom+103


def units(f,d):
    """One mark per response, followed by comparators at a common denominator."""
    rows, labels = d["rows"], d["labels"]
    check(len(labels)==3 and len(rows)>=1, "单位图需要三个类别")
    for name,*ns in rows:
        check(len(ns)==3 and all(type(v) is int and v>=0 for v in ns) and sum(ns)==100,
              "百人点阵每行须为合计 100 的三项整数人数，不可把加权百分比当成人数")
    colors = [THEME["likert"][0],"reference","focus"]
    target = next(row for row in rows if row[0]==d["focus"])
    rest = [row for row in rows if row!=target]
    order = [j for j in (2,1,0) for _ in range(target[j+1])]

    def glyph(a,b,side,j):
        if j==1:
            f.dot(a,b,side*.32,"paper",stroke=f.c["reference"],stroke_width=side*.064)
        elif j==0 and f.modern:
            # Same filled area as an agreeing circle.
            w = side*.365*math.sqrt(math.pi)
            f.rect(a-w/2,b-w/2,w,w,colors[j])
        else:
            f.dot(a,b,side*.365,colors[j])

    top = f.top+88
    edge = 707
    f.text(M,f.top+30,target[0],32,weight=600,anchor="start",limit=683)
    f.text(W-M,f.top+30,d["unit"],S["axis"],anchor="end",weight=500,limit=400)
    f.rule(f.top+67)
    cell = edge/10
    for i,j in enumerate(order):
        glyph(M+(i%10+.5)*cell,top+(i//10+.5)*cell,cell,j)
    side = M+edge+59
    for i,j in enumerate((2,1,0)):
        ty = top+i*edge/3
        if i:
            f.line(side,ty,W-M,ty,"grid",2)
        glyph(side+19,ty+37,41,j)
        f.text(side+57,ty+37,labels[j],29,anchor="start",weight=650,limit=275)
        f.text(side,ty+153,str(target[j+1])+"%",92 if f.modern else 84,
               colors[j],"start",900 if f.modern else 650,limit=W-M-side)
    base = top+edge+36
    if not rest:
        return base
    f.line(M,base,W-M,base,"grid",2)
    f.text(M,base+49,d.get("section","其他题项"),31,anchor="start",weight=700,limit=348)
    for pos,j in enumerate((0,1,2)):
        xx = W-640+207*pos
        f.rect(xx,base+35,27,27,colors[j] if j!=1 else "context")
        f.text(xx+40,base+49,labels[j],27,anchor="start",limit=160)
    start = base+94
    gap = (f.end(start+len(rest)*93)-start)/len(rest)
    check(gap>=68, "比较项过多，请分图")
    bh = min(60, gap*.60)
    for i,(name,*counts) in enumerate(rest):
        cy = start+(i+.5)*gap
        f.text(M,cy,name,S["label"],anchor="start",weight=500,limit=300)
        a = M+325
        for j,count in enumerate(counts):
            w = (W-2*M-325)*count/100
            f.rect(a,cy-bh/2,w,bh,colors[j] if j!=1 else "context")
            if w>width(count,S["axis"])+10:
                f.text(a+w/2,cy,count,S["axis"],"ink" if j==1 else "white",weight=700)
            a += w
    return start+len(rest)*gap


# Spatial comparisons. Geometry is shared, marks and annotations come from JSON.
def panels(f, rows, pitch, minimum, unit_limit=None):
    f.unit(unit_limit)
    top = f.top + 55
    step = (f.end(top + pitch*len(rows)) - top) / len(rows)
    check(step >= minimum, "面板高度不足，请分图")
    for i, row in enumerate(rows):
        if i:
            f.line(M, top+i*step, W-M, top+i*step)
        cy = top + (i+.5)*step
        f.text(M+20, cy-26, row[0], 36, anchor="start", weight=600, limit=239)
        yield row, cy, step


def perimeter(points):
    """Convex hull in screen coordinates, excluding collinear interior points."""
    pts = sorted(set(points))
    if len(pts) < 3:
        return pts

    def chain(order):
        out = []
        for x, y in order:
            while len(out) >= 2:
                (a, b), (c, e) = out[-2:]
                if (c-a)*(y-b) > (e-b)*(x-a):
                    break
                out.pop()
            out.append((x, y))
        return out

    return chain(pts)[:-1] + chain(reversed(pts))[:-1]


def court(f, d):
    """The diagram is schematic. x and y are fractions of the full playing surface."""
    outline_on = d.get("outline", False)
    check(isinstance(outline_on, bool), "outline 需要布尔值")
    if outline_on:
        f.line(W-M-207, f.top+25, W-M-132, f.top+25, "focus", 2.6, "9 7")
        f.text(W-M, f.top+25, "队形外缘", 27, "muted", "end")
    for (_, sport, players), cy, step in panels(f, d["rows"], 304, 240, W-2*M-245 if outline_on else None):
        check(sport in ("futsal", "basket", "volley", "doubles") and players,
              "需指定场地类型和上场位置")
        f.text(M+20, cy+32, f"{len(players)} 人", 33, "focus", "start", 600)
        w = {"futsal": 800, "basket": 596, "volley": 718, "doubles": 758}[sport]
        h = min(285, step-40)
        cx, x, y = 725, 725-w/2, cy-h/2
        outline = dict(stroke=f.c["boundary"], stroke_width=2.3)
        f.rect(x, y, w, h, "field", **outline)

        def mark(a, b, c, e, dash=None):
            f.line(x+w*a, y+h*b, x+w*c, y+h*e, "boundary", 2.3, dash)

        if sport == "futsal":
            mark(.5, 0, .5, 1)
            f.dot(cx, cy, h*.19, "none", **outline)
            f.dot(cx, cy, 3.5, "boundary")
            for side in (-1, 1):
                end = cx+side*w/2
                r = .29*h
                inner = end-side*r
                f.path(f"M{end} {cy-r} Q{inner} {cy-r} {inner} {cy} T{end} {cy+r}",
                       "none", **outline)
                f.rect(end-(11 if side < 0 else 0), cy-.09*h, 11, .18*h, "none", **outline)
        elif sport == "basket":
            right = x+w
            # Half court, arc, lane, backboard, hoop and free throw circle.
            f.rect(right-.36*w, cy-.18*h, .36*w, .36*h, "none", **outline)
            f.dot(right-.36*w, cy, .135*h, "none", **outline)
            f.path(f"M{right} {y+h*.055} H{cx} A{w*.21} {h*.445} 0 0 0 {cx} {y+h*.945} H{right}",
                   "none", **outline)
            mark(.94, .39, .94, .61)
            f.dot(right-.06*w-10, cy, 10, "none", **outline)
        elif sport == "volley":
            for a in (1/3, 2/3):
                mark(a, 0, a, 1)
            mark(.5, -.035, .5, 1.035)
            for b in (0, 1):
                f.dot(cx, y+h*b, 5, "boundary")
        else:
            for a in (.065, .355, .645, .935):
                mark(a, 0, a, 1)
            for b in (.083, .917):
                mark(0, b, 1, b)
            mark(0, .5, .355, .5)
            mark(.645, .5, 1, .5)
            mark(.5, -.035, .5, 1.035)
        if outline_on:
            outside = perimeter((x+w*number(a), y+h*number(b)) for a, b, _, _ in players)
            if len(outside) >= 2:
                path = "M" + " L".join(f"{px:.2f} {py:.2f}" for px, py in outside)
                f.path(path+(" Z" if len(outside)>2 else ""), "none", stroke=f.c["focus"],
                       stroke_width=2.6, stroke_opacity=.62, stroke_dasharray="9 7")
        for a, b, label, align in players:
            check(0 <= number(a) <= 1 and 0 <= number(b) <= 1 and
                  align in ("left", "right", "above", "below"), "检查球员坐标和标签方向")
            px, py = x+w*a, y+h*b
            dx, dy = {"right": (18, 0), "left": (-18, 0), "above": (0, -30), "below": (0, 30)}[align]
            f.dot(px, py, 12, stroke=f.c["field"], stroke_width=2)
            f.text(px+dx, py+dy, label, 26, anchor="start" if dx>0 else "end" if dx<0 else "middle",
                   halo="field", limit=116)
    return cy+step/2


def seats(f, d):
    """Aisle at centre, pairs of facing seats around shared tables."""
    shape = None
    for (_, plan), cy, step in panels(f, d["rows"], 365, 280):
        nr = len(plan)
        check(nr and isinstance(plan[0], str), "座位图需要用 0、1 字符串逐排录入")
        nc = len(plan[0])
        check(2 <= nc <= 18 and nc%2 == nr%2 == 0 and (not shape or shape == (nr,nc)) and
              all(len(row)==nc and set(row) <= set("01") for row in plan), "各时段须使用同一偶数行列的座位图")
        shape = nr, nc
        n = sum(row.count("1") for row in plan)
        f.text(M+20, cy+31, f"{n} / {nc*nr} 席", 32, "focus", "start", 600)
        x, w, h = 332, 770, min(355, step-50)
        y = cy-h/2
        f.rect(x, y, w, h, "#EEF1F4", stroke=f.c["context"], stroke_width=2)
        f.line(x+w, y+h-78, x+w, y+h-14, "paper", 6)
        f.path(f"M{x+w} {y+h-78} a64 64 0 0 0 -64 64 h64", "none",
               stroke=f.c["context"], stroke_width=2)
        f.text(x+w+32, y+h-46, "门", 26, "muted")
        for i in range(3):
            f.rect(x-4, y+(i+.14)*h/3, 8, .72*h/3, "#89B9CA")
        f.text(x-32, cy, "窗", 26, "muted")
        pitch, dy = (w-204)/nc, (h-24)/(nr//2)
        check(dy>=57, "座位行过密，请分区展示")
        for r in range(nr//2):
            mid = y+12+(r+.5)*dy
            for k in range(2):
                start = x+40+k*(pitch*nc/2+80)
                f.rect(start, mid-dy*.15, pitch*nc/2, dy*.3, "#E0E7ED", rx=4,
                       stroke="#C3CFDA", stroke_width=1.6)
                for j in range(nc//2):
                    px = start+(j+.5)*pitch
                    for side in (0, 1):
                        py = mid+(side-.5)*dy*.6
                        occupied = plan[2*r+side][j+k*nc//2] == "1"
                        f.dot(px, py, min(11, dy*.133), "focus" if occupied else "paper",
                              stroke=f.c["focus"] if occupied else "#AAB5BF", stroke_width=2)
    return cy+step/2


def polar(cx, cy, r, t):
    return cx+r*math.sin(t), cy-r*math.cos(t)


def sector(f, cx, cy, inner, outer, a, b, color, **attrs):
    p = lambda r, t: "%.3f %.3f" % polar(cx, cy, r, t)
    flag = int(b-a > math.pi)
    f.path(f"M{p(outer,a)} A{outer} {outer} 0 {flag} 1 {p(outer,b)} "
           f"L{p(inner,b)} A{inner} {inner} 0 {flag} 0 {p(inner,a)} Z", color, **attrs)


def clock(f, d):
    """Contiguous activities on a 24-hour dial. One full turn is exactly 24 h."""
    rows = d["rows"]
    start = number(d.get("start", 0))
    check(0 <= start < 24 and len(rows) >= 2 and all(number(h)>=1.5 for _,h in rows)
          and math.isclose(sum(h for _,h in rows), 24, abs_tol=1e-8),
          "请按时间顺序提供合计 24 小时、每段至少 1.5 小时的活动")
    f.unit()
    bottom = f.end(f.top+1140)
    cx, cy = W/2, (bottom+f.top+55)/2
    r = min(471, (bottom-f.top-55)/2-78)
    check(r >= 375, "表盘空间不足")
    rad = math.tau/24
    for hour in range(24):
        a = hour*rad
        major = hour%3 == 0
        f.line(*polar(cx,cy,r+9,a), *polar(cx,cy,r+(30 if major else 19),a),
               "reference" if major else "context", 2.5)
        if major:
            f.text(*polar(cx,cy,r+56,a), f"{hour:02d}", 27, "muted")
    focus = d.get("focus", max(rows,key=lambda pair:pair[1])[0])
    for i, (name,h) in enumerate(rows):
        a, b = start*rad, (start+h)*rad
        active = name == focus
        fill, edge = ("tint","focus") if active else [
            ("#E1EDE9","#638F83"),("#E6E8EA","#99A2AA"),("#E2EAF1","#7C9EBC"),
            ("#EFE2E0","#C38E88")][i%4]
        sector(f,cx,cy,r*.43,r,a,b,fill,stroke=f.c["paper"],stroke_width=4)
        sector(f,cx,cy,r-9,r,a+.004,b-.004,edge)
        px, py = polar(cx,cy,r*.728,(a+b)/2)
        limit = min(.44*r, r*.63*(b-a)-12)
        f.text(px,py-18,name,30,"focus" if active else "ink",weight=600,limit=limit)
        f.text(px,py+21,f"{fmt(h)} 小时",26,"focus" if active else "muted",limit=limit)
        start += h
    f.text(cx,cy-22,focus,33,"ink",weight=500,limit=.71*r)
    hours = dict(rows)[focus]
    f.text(cx,cy+40,decimal1(100*hours/24)+"%",56,"focus",weight=700)
    return bottom


def flow(f, d):
    """Two snapshots of one cohort. Both endpoints use the same people-per-pixel scale."""
    labels, rows = d["labels"], d["rows"]
    check(len(labels)==2 and 2<=len(rows)<=6 and all(len(r)==len(rows)+1 for r in rows),
          "流向需要两期和方阵，行列按同一类别顺序")
    names = [r[0] for r in rows]
    matrix = [row[1:] for row in rows]
    check(all(type(n) is int and n>=0 for r in matrix for n in r), "人数必须为非负整数")
    outgoing = [sum(r) for r in matrix]
    incoming = [sum(v) for v in zip(*matrix)]
    total = sum(outgoing)
    top, bottom = f.top+126, f.end(f.top+930)-24
    gap = 52
    check(total > 0 and bottom-top > gap*len(rows), "流向图需要非空样本和足够的空间")
    unit = (bottom-top-gap*(len(rows)-1))/total
    check(min(incoming+outgoing)*unit >= 31, "分组过小，请合并稀疏组")
    f.unit()
    colors = ["#7297B8", "#65A092", "#C8887B", "#8F91B1", "#8DA3AD", "#988478"]
    palette = ["focus" if n==d.get("focus") else colors[i] for i,n in enumerate(names)]
    x0, x1 = 270, W-270
    def side(px, label, counts, sign):
        f.text(px+sign*12, top-42, label, 29, weight=600, limit=330)
        y, points = top, []
        for i, n in enumerate(counts):
            f.rect(px+min(0,sign*16), y, 16, n*unit, palette[i])
            f.text(px+sign*34, y+n*unit/2, f"{names[i]}  {n}", 29,
                   anchor="start" if sign>0 else "end", limit=190)
            points.append(y)
            y += n*unit+gap
        return points
    left = side(x0,labels[0],outgoing,-1)
    right = side(x1,labels[1],incoming,1)
    paths = []
    for i, row in enumerate(matrix):
        for j, n in enumerate(row):
            if not n:
                continue
            a, b, h = left[i], right[j], unit*n
            paths.append((names[i]==d.get("focus"), i,
                          f"M{x0} {a} C585 {a} 615 {b} {x1} {b} v{h} "
                          f"C615 {b+h} 585 {a+h} {x0} {a+h} Z"))
            left[i] += h
            right[j] += h
    for active, i, path in sorted(paths):
        f.path(path,palette[i],fill_opacity=.55 if active else .34,
               stroke=f.c["paper"],stroke_width=.9)
    return bottom+24


# Quantitative comparisons. Marks share baselines and a small number of reusable scales.
def key(f, labels, colors):
    widths = [46+width(label,S["axis"]) for label in labels]
    start = W-M-sum(widths)-32*(len(labels)-1)
    check(start > M+160, "图例过长，请简化名称")
    f.unit(start-M-24)
    for name, color, span in zip(labels, colors, widths):
        f.rect(start, f.top+13, 24, 24, color, rx=2)
        f.text(start+36, f.top+25, name, S["axis"], anchor="start")
        start += span+32


def bars(f, d):
    rows = d["rows"]
    stack = d["type"] == "stacked"
    left = max(177, M+max(width(r[0], S["label"]) for r in rows)+29)
    check(left<437, "请缩短行名")
    top = f.top+74
    if stack:
        labels = d["labels"]
        colors = ["focus", "#A1C3E3", "#CDD4DA", "#E7C7C2", "#81B3AC"]
        check(2 <= len(labels) <= len(colors), "百分比堆叠需要 2 至 5 个分组")
        key(f, labels, colors)
        right = W-M
    else:
        ticks = ordered(d["ticks"])
        check(ticks[0]==0, "条形图须从零起算")
        f.unit()
        right = W-M-max(width(r[1],30) for r in rows)-26
        x = scale(ticks,left,right)
    pad = 10 if stack else 58
    bottom = f.end(top+len(rows)*102+pad)-pad
    dy = (bottom-top)/len(rows)
    check(dy>64 and right-left>460, "条形图需要更多空间")
    if not stack:
        labeled_ticks(f,x,ticks,top,bottom)
    for i,(name,*vs) in enumerate(rows):
        cy = top+(i+.5)*dy
        h = min(dy*.57, 67)
        f.text(left-25,cy,name,anchor="end")
        if stack:
            check(len(vs)==len(labels) and all(number(v)>=0 for v in vs) and sum(vs)>0,
                  "人数或权重需非负且列数与图例一致")
            a = left
            for j,v in enumerate(vs):
                pct = v/sum(vs)
                span = (right-left)*pct
                f.rect(a,cy-h/2,span,h,colors[j])
                value = fmt(round(100*pct,1))+"%"
                if span>width(value,27)+8:
                    f.text(a+span/2,cy,value,27,"white" if j==0 else "ink")
                a += span
        else:
            check(len(vs)==1, "每行只需一个数")
            b = x(vs[0])
            active = name == d.get("focus")
            f.rect(left,cy-h/2,b-left,h,"tint" if active else "node")
            if b>left:
                f.line(b,cy-h/2,b,cy+h/2,"focus" if active else "reference",6 if active else 3)
            f.text(b+18,cy,vs[0],30,"focus" if active else "ink","start",600 if active else 400)
    return bottom+pad


def numeric_frame(f, ticks, top, bottom, right=W-65):
    left = max(102, M+16+max(width(v,S["axis"]) for v in ticks))
    y = scale(ticks,bottom,top)
    check(left+420<right and all(y(a)-y(b)>36 for a,b in zip(ticks,ticks[1:])),
          "轴标签过密，请减少刻度")
    for v in ticks:
        f.line(left,y(v),right,y(v),"muted" if v==0 else "grid",2.5 if v==0 else K["grid"])
        f.text(left-18,y(v),v,S["axis"],anchor="end")
    return left, y


def columns(f, d):
    waterfall = d["type"] == "waterfall"
    rows, ticks = d["rows"], ordered(d["ticks"])
    check(ticks[0]==0, "柱形图须从零开始")
    if waterfall:
        f.unit()
        rows = rows+[[d["totalLabel"],sum(number(v) for _,v in rows)]]
    else:
        palette = ["#AFBBC6", "focus", "teal"]
        check(2<=len(d["labels"])<=3, "分组柱形图需要两至三组")
        key(f,d["labels"],palette)
    top, bottom = f.top+115, f.end(f.top+834)-67
    left, y = numeric_frame(f,ticks,top,bottom)
    step = (W-65-left)/len(rows)
    check(step>=102, "列过密，请拆图")
    running = 0
    for i,(name,*vs) in enumerate(rows):
        a = left+step*(i+.5)
        f.text(a,bottom+42,name,S["axis"],limit=step-6)
        if waterfall:
            v, = vs
            total = i==0 or i==len(rows)-1
            start = 0 if total else running
            running = start+v
            w = step*.65
            if i<len(rows)-1:
                f.line(a+w/2,y(running),a+step-w/2,y(running),"reference",2,"6 4")
            ink = "focus" if total or v>=0 else "negative"
            fill = "tint" if total else "wash" if v>=0 else "blush"
            f.rect(a-w/2,min(y(start),y(running)),w,abs(y(start)-y(running)),fill,
                   stroke=f.c[ink],stroke_width=2.4)
            vlabel = ("+" if not total and v>0 else "")+fmt(v)
            f.text(a,min(y(start),y(running))-30,vlabel,30,ink,weight=600,limit=step-10)
        else:
            check(len(vs)==len(d["labels"]), "数据列数与组名不符")
            w = min(75,step*.79/len(vs))
            for j,v in enumerate(vs):
                px = a+(j-(len(vs)-1)/2)*w
                f.rect(px-w*.435,y(v),w*.87,bottom-y(v),palette[j],fill_opacity=.84)
                f.text(px,y(v)-30,v,27,limit=w-3)
    return bottom+67


def trend(f,d):
    """Evenly spaced observations. Area fill is only valid for a single nonnegative series."""
    area = d["type"]=="area"
    labels, rows, ticks = d["labels"], d["rows"], ordered(d["ticks"])
    n = len(labels)
    check(n>=2 and all(len(row)==n+1 and any(v is not None for v in row[1:]) for row in rows),
          "观测数量与横坐标不符或存在全空序列")
    check(not area or (len(rows)==1 and ticks[0]==0), "面积图需一条序列且从零开始")
    check(1<=len(rows)<=4,"系列较多时请画分面图")
    focus = d.get("focus",rows[0][0])
    ordered_rows = sorted(rows,key=lambda row:row[0]!=focus)
    palette = ["focus","teal","#967070","#717986"]
    if len(rows)>1:
        key(f,[row[0] for row in ordered_rows],palette)
    else:
        f.unit()
    top, bottom = f.top+106, f.end(f.top+825)-66
    left = max(108,M+20+max(width(v,S["axis"]) for v in ticks))
    x,y = scale([0,n-1],left,W-90),scale(ticks,bottom,top)
    time_axes(f,labels,x,y,ticks,top,bottom, min(n-1,6 if area else 7))
    for j in reversed(range(len(rows))):
        name,*values = ordered_rows[j]
        pts = [(x(i),y(v)) if v is not None else None for i,v in enumerate(values)]
        run = []
        for p in pts+[None]:
            if p is not None:
                run.append(p)
                continue
            if not run:
                continue
            line = "M"+" L".join("%.3f %.3f"%pt for pt in run)
            if area:
                f.path(line+f" V{bottom} H{run[0][0]} Z","tint",fill_opacity=.78)
            f.path(line,"none",stroke=f.c[palette[j]],stroke_width=5.5 if j==0 else 4,
                   stroke_linejoin="round",stroke_linecap="round",
                   stroke_dasharray=[None,"15 7","5 6","16 6 3 6"][j])
            for k,(a,b) in enumerate(run):
                if len(run)<18 or k in (0,len(run)-1):
                    f.dot(a,b,8 if j else 10,palette[j],stroke=f.c["paper"],stroke_width=2)
            run = []
        if area:
            i = max((i for i,v in enumerate(values) if v is not None),key=values.__getitem__)
            f.text(x(i),y(values[i])-36,values[i],33,"focus",weight=600,halo="paper")
    return bottom+66


def frequencies(values, edges):
    from bisect import bisect_right
    ordered(edges)
    step = edges[1]-edges[0]
    check(values and all(math.isclose(b-a,step) for a,b in zip(edges,edges[1:])),
          "频数直方图需非空观测和等宽分箱")
    counts = [0]*(len(edges)-1)
    for v in values:
        check(edges[0]<=number(v)<=edges[-1], "分箱范围必须覆盖全部观测")
        counts[min(bisect_right(edges,v)-1,len(counts)-1)] += 1
    return counts


def histogram(f,d):
    edges = d["edges"]
    counts = frequencies(d["values"],edges)
    check(d["ticks"][0]==0, "直方图频数从零起算")
    f.unit()
    x,y,top,bottom = cartesian(f,edges,d["ticks"])
    for i,n in enumerate(counts):
        a, b = x(edges[i]), x(edges[i+1])
        active = n==max(counts)
        if n:
            f.rect(a,y(n),b-a,bottom-y(n),"tint" if active else "node",
                   stroke=f.c["context"],stroke_width=1.8)
        f.text((a+b)/2,y(n)-27,n,28,"focus" if active else "ink",weight=600 if active else 400,
               limit=b-a-8)
    for i,n in enumerate(counts):
        if n==max(counts):
            f.rect(x(edges[i]),y(n),x(edges[i+1])-x(edges[i]),bottom-y(n),
                   "none",stroke=f.c["focus"],stroke_width=3.4)
    return bottom+103


def points(f,d):
    bubble = d["type"]=="bubble"
    xt, yt = ordered(d["xticks"]), ordered(d["ticks"])
    f.unit(550)
    if bubble:
        f.text(W-M,f.top+25,d["sizeLabel"],S["axis"],anchor="end",limit=512)
        data = d["rows"]
        check(all(number(v)>0 for _,a,b,v in data), "气泡面积需正值")
    else:
        data = [["",a,b,1] for a,b in d["values"]]
        check(data,"至少需要一个点")
        f.text(W-M,f.top+25,f"共 {len(data)} 个观测",S["axis"],anchor="end")
    x,y,top,bottom = cartesian(f,xt,yt)
    size = max(r[3] for r in data)
    if not bubble and d.get("fit"):
        xs,ys = [number(r[1]) for r in data],[number(r[2]) for r in data]
        meanx,meany = statistics.mean(xs),statistics.mean(ys)
        ss = sum((v-meanx)**2 for v in xs)
        check(ss>0,"横坐标无变异，无法拟合直线")
        slope = sum((a-meanx)*(b-meany) for a,b in zip(xs,ys))/ss
        lo,hi = min(xs),max(xs)
        if slope:
            bounds = sorted(meanx+(v-meany)/slope for v in (yt[0],yt[-1]))
            lo,hi = max(lo,bounds[0]),min(hi,bounds[1])
        predict = lambda a: y(min(yt[-1],max(yt[0],meany+slope*(a-meanx))))
        f.line(x(lo),predict(lo),x(hi),predict(hi),"reference",3,"10 7")
    marks = []
    for name,a,b,v in sorted(data,key=lambda row:-row[3]):
        px,py = x(a),y(b)
        active = not bubble or name==d.get("focus")
        r = 85*math.sqrt(v/size) if bubble else 10
        if bubble:
            check(x(xt[0])+r<=px<=x(xt[-1])-r and top+r<=py<=bottom-r,
                  "请扩展刻度以容纳完整气泡")
            marks.append((px,py,r,name,v))
        color = "focus" if active else "reference"
        f.dot(px,py,r,color,fill_opacity=(.25 if active else .14) if bubble else .67,
              stroke=f.c[color] if bubble else f.c["paper"],stroke_width=2.2)
    for px,py,r,name,v in marks:
        inside = width(name,27)+12<=r*1.85
        if inside and r>=41 and width(v,25)<r*1.6:
            f.text(px,py-16,name,27,weight=500)
            f.text(px,py+16,v,25,"focus" if name==d.get("focus") else "muted")
        else:
            f.text(px,py if inside else py-r-22,name,27,weight=500,halo=None if inside else "paper")
    return bottom+103


def donut(f,d):
    rows = d["rows"]
    check(2<=len(rows)<=6 and all(number(v)>0 for _,v in rows), "环图需 2 至 6 个正数")
    total = sum(v for _,v in rows)
    active = d.get("focus",max(rows,key=lambda r:r[1])[0])
    f.unit()
    bottom = f.end(f.top+961)
    cx,cy = W/2,(bottom+f.top+50)/2
    r = min(387, (bottom-f.top)/2-102)
    colors = ["#93BEB7","#A8BECE","#E4B4AF","#C9C4D6","#A4CDC3","#C9CDCF"]
    a, sides = 0, {-1:[],1:[]}
    for i,(name,v) in enumerate(rows):
        b = a + math.tau*v/total
        color = "focus" if name==active else colors[i]
        sector(f,cx,cy,r*.69,r,a,b,color,stroke=f.c["paper"],stroke_width=5)
        angle = (a+b)/2
        px, py = polar(cx,cy,r+7,angle)
        qx, qy = polar(cx,cy,r+36,angle)
        sides[1 if px>=cx else -1].append((qy,px,py,qx,name,v,color))
        a = b
    for side,marks in sides.items():
        last = cy-r-155
        for k,(qy,px,py,qx,name,v,color) in enumerate(sorted(marks)):
            ty = max(last+103,min(qy,cy+r+52-103*(len(marks)-1-k)))
            tx = cx+side*447
            f.path(f"M{px} {py} L{qx} {qy} L{tx} {ty}", "none",stroke=f.c.get(color,color),stroke_width=2.5)
            anchor = "start" if side>0 else "end"
            f.text(tx+side*10,ty-21,name,29,anchor=anchor,limit=125)
            f.text(tx+side*10,ty+21,decimal1(v/total*100)+"%",29,"focus" if name==active else "ink",
                   anchor,600,limit=127)
            last = ty
    f.text(cx,cy-38,d["totalLabel"],30,"muted",limit=368)
    f.text(cx,cy+38,fmt(total),72,"ink",weight=700,limit=390)
    return bottom


CHARTS = {"court": court, "seats": seats, "clock": clock, "flow": flow,
          "bar": bars, "grouped": columns, "stacked": bars, "waterfall": columns,
          "line": trend, "area": trend, "histogram": histogram, "scatter": points,
          "bubble": points, "donut": donut,
          "units":units, "violin":violin, "qq":qq, "ecdf":ecdf, "likert":likert, "rank":rank, "facets":facets, "events":events, "pair":comparisons,
          "interval":comparisons, "box":comparisons, "heatmap":heatmap, "swarm":swarm}


def render(d, mode="figure", style="modern"):
    check(mode in ("figure","caption","poster"), "版面参数无效")
    check(style in ("modern","editorial"), "风格参数无效")
    check(isinstance(d,dict), "需要单个图表 JSON 对象")
    check(all(isinstance(d.get(k),str) and d[k].strip() for k in ("title","unit","source")),
          "请写明 title、unit、source")
    check(d.get("type") in CHARTS, "当前脚本没有这个图型，请按迁移表实现")
    if "rows" in d:
        names = [r[0] for r in d["rows"]]
        check(names and all(isinstance(k, str) and k.strip() for k in names) and len(set(names))==len(names), "行名必须存在且不重复")
        check("focus" not in d or d["focus"] in names, "高亮对象不在数据行中")
    f = Figure(d, mode, style)
    return f.finish(CHARTS[d["type"]](f,d))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("input", nargs="?", type=Path)
    p.add_argument("output", nargs="?", type=Path)
    p.add_argument("--mode", choices=["figure","caption","poster"], default="figure")
    p.add_argument("--style", choices=["modern","editorial"], default="modern")
    p.add_argument("--example", help="按样张代号绘制一张图，另给一个输出 SVG 路径")
    p.add_argument("--examples", type=Path, help="将全部示例 SVG 写入指定目录")
    args = p.parse_args()
    try:
        if args.example and args.input and not (args.output or args.examples):
            data = json.loads((ASSETS/"examples.json").read_text(encoding="utf-8"))
            examples = {d.get("id",d["type"]):d for d in data}
            check(args.example in examples, "可选样张代号 " + "、".join(examples))
            check(args.input.suffix.lower()==".svg", "请给出输出 SVG 路径")
            jobs = [(examples[args.example], args.input)]
        elif args.examples and not (args.input or args.output or args.example):
            data = json.loads((ASSETS/"examples.json").read_text(encoding="utf-8"))
            jobs = [(d,args.examples/(d.get("id", d["type"])+".svg")) for d in data]
        elif args.input and args.output and not (args.examples or args.example):
            check(args.output.suffix.lower()==".svg","输出扩展名应为 .svg")
            jobs = [(json.loads(args.input.read_text(encoding="utf-8")),args.output)]
        else:
            p.error("指定 input.json output.svg，或使用 --example 代号 output.svg、--examples 输出目录")
        for d,target in jobs:
            svg = render(d, args.mode, args.style)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(svg, encoding="utf-8")
            print(target)
    except (ValueError, TypeError, KeyError, IndexError, OSError) as e:
        p.error(f"检查数据和版面参数 {e}")


if __name__ == "__main__":
    main()
