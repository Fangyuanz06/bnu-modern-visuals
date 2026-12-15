#!/usr/bin/env python3
"""Render an editorial chart from one JSON object. Python 3.9+, stdlib only."""
import argparse
import json
import math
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
    import re
    line = ""
    for token in re.findall(r"[A-Za-z0-9％%./+-]+|.", text):
        if width(line + token, size) > max_width - size and token not in "，。！？、）”":
            if line:
                yield line.rstrip()
            line = ""
        line += token if line else token.lstrip()
    if line:
        yield line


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


class Figure:
    def __init__(self, d, mode, style):
        self.d, self.items = d, []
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
                for t in lines(d[key], W-2*M, size):
                    self.text(M if self.modern else W/2, self.top + size*.63, t, size,
                              anchor="start" if self.modern else "middle",
                              weight=900 if key == "title" else 500, serif=not self.modern)
                    self.top += size*1.27
                self.top += 8
            self.top += 24 if self.poster else 12

    def end(self, normal):
        return self.plot_end if self.poster else normal

    def rule(self, y):
        if self.modern:
            self.line(M, y, W-M, y, "ink", self.c["rule"])

    def path(self, coords, color, **attrs):
        self.items.append(xml("path", d=coords, fill=self.c.get(color, color), **attrs))

    def keymark(self, x, y, r):
        if self.modern:
            self.rect(x-r, y-r, 2*r, 2*r, "paper", stroke=self.c["ink"], stroke_width=3.5)
        else:
            self.dot(x, y, r, "paper", stroke=self.c["muted"], stroke_width=3.5)

    def text(self, x, y, s, size=None, color="ink", anchor="middle", weight=400,
             serif=False, limit=None):
        size = size or S["label"]
        if limit and width(s, size) > limit:
            size = int(limit / width(s, 1))
            check(size >= 24, f"文字过长，请缩写或另行排版 {s!r}")
        length = width(s, size)
        left = x-{"middle": .5, "start": 0, "end": 1}[anchor]*length
        check(left >= -2 and left+length <= W+2, f"文字超出版心 {s!r}")
        self.items.append(xml("text", escape(fmt(s)), x=x, y=y+size*.346,
                              font_size=size, font_weight=(500 if self.modern and weight == 400 else weight),
                              text_anchor=anchor, style="font-variant-numeric:tabular-nums",
                              font_family=THEME["fonts"]["title" if serif else "body"],
                              fill=self.c.get(color, color)))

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
        if self.notes:
            self.line(M, y-35, W-M, y-35, "ink" if self.modern else "grid", 2)
        for t in self.notes:
            self.text(M, y, t, S["note"], "muted", "start")
            y += S["note"]*1.47
        height = self.height if self.poster else math.ceil(y+6)
        body = [f'<title>{escape(self.d["title"])}</title>',
                f'<desc>{escape(self.d.get("desc", self.d["unit"]))}</desc>',
                xml("rect", width=W, height=height, fill=self.c["paper"])] + self.items
        return xml("svg", "\n" + "\n".join(body) + "\n",
                   xmlns="http://www.w3.org/2000/svg", width=W, height=height,
                   viewBox=f"0 0 {W} {height}", role="img", lang="zh-CN") + "\n"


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
    rows, labels = d["rows"], d["labels"]
    n = len(labels)
    check(2 <= n and all(len(r) == n+1 for r in rows), "名次列数与时期不符")
    for col in zip(*(row[1:] for row in rows)):
        obs = [a for a in col if a is not None]
        check(all(type(a) is int and 0 < a <= 50 for a in obs)
              and len(set(obs)) == len(obs), "每期需要不重叠的正整数名次，并列请另排")
    check(all(any(v is not None for v in r[1:]) for r in rows), "存在全空名次行")
    last = max(v for r in rows for v in r[1:] if v is not None)
    h, dy = 64, 109
    top = f.top+119
    f.rule(f.top+61)
    h = 86 if f.poster else h
    if last > 1 and f.poster:
        dy = (f.plot_end-top-h/2)/(last-1)
        check(dy>h+6,"名次行太多，请拆成多幅图")
    step = (W-M-120)/n
    box = min(194, step*.75)
    x = lambda i: 120 + (i+.5)*step
    y = lambda v: top+(v-1)*dy
    f.text(74, f.top+26, d["unit"], S["axis"], weight=600, limit=104)
    for i, t in enumerate(labels):
        f.text(x(i), f.top+26, t, S["facet"], weight=500, limit=step-6)
    for v in range(1, last+1):
        f.text(74, y(v), v)
    # Draw all links beneath all nodes. Put the foreground links last.
    for name, *values in sorted(rows, key=lambda r: r[0] == d.get("focus")):
        active = name == d.get("focus")
        for i, (a, b) in enumerate(zip(values, values[1:])):
            if a is not None and b is not None:
                f.line(x(i)+box/2, y(a), x(i+1)-box/2, y(b),
                       "focus" if active else "context", f.focus_line if active else K["quiet"])
    for name, *values in rows:
        on = name == d.get("focus")
        for i, v in enumerate(values):
            if v is None:
                continue
            if f.modern:
                f.rect(x(i)-box/2, y(v)-h/2, box, h, "focus" if on else "node")
            else:
                f.rect(x(i)-box/2, y(v)-h/2, box, h, "tint" if on else "node", rx=6,
                       stroke=f.c["focus" if on else "context"], stroke_width=3.5 if on else 2)
            fg = ("white" if f.modern else "focus") if on else "ink"
            f.text(x(i), y(v), name, color=fg, weight=700 if on else 400, limit=box-14)
    return y(last)+h/2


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
    f.rule(f.top+55)
    for i, row in enumerate(rows):
        left = start+(i % cols)*(span+gap)
        top = f.top+127 + (i//cols)*(ph+160)
        bottom = top + ph
        f.text(left if f.modern else left+span/2, top-38, row[0], S["facet"],
               weight=800, anchor="start" if f.modern else "middle", limit=span)
        x, y = scale([0,n-1],left,left+span), scale(ticks,bottom,top)
        if d.get("band"):
            a,b = ordered(d["band"])
            f.rect(x(a), top, x(b)-x(a), bottom-top, "wash")
        time_axes(f, labels, x, y, ticks, top, bottom, 4, i % cols == 0)
        for j in sorted(range(len(rows)), key=lambda j: j == i):
            points = [(x(k),y(v)) if v is not None else None for k,v in enumerate(rows[j][1:])]
            check(any(points), "全空序列请标为缺测并另排")
            f.series(points, j == i)
    return bottom+66


def events(f, d):
    labels, values, ticks = d["labels"], d["values"], d["ticks"]
    n = len(labels)
    check(n == len(values) and n > 1, "横轴和数值数量不匹配")
    f.unit()
    top, bottom = f.top+167, f.end(f.top+737)-66
    f.rule(f.top+57)
    x = scale([0,n-1],max(105, 45+max(width(v,29) for v in ticks)),W-88)
    y = scale(ticks,bottom,top)
    events = d.get("events", [])
    boundaries = ordered([0] + [e[0] for e in events] + [n-1])
    for i in range(1,len(boundaries)-1,2):
        a,b = boundaries[i:i+2]
        f.rect(x(a), top, x(b)-x(a), bottom-top, "wash")
    time_axes(f, labels, x, y, ticks, top, bottom, 6)
    last = 0
    for k,name in events:
        check(type(k) is int, "事件下标必须为整数")
        w = width(name,30)/2
        check(x(k)-w>last+10, "事件标签过密，请分行")
        last = x(k)+w
        f.text(x(k),top-66,name,30,weight=500)
        if f.modern:
            f.rect(x(k)-10, top-35, 20, 20, "ink")
        else:
            f.dot(x(k),top-25,6,"muted")
        f.line(x(k),top-17,x(k),bottom,"reference",2,"7 8")
    points = [(x(i),y(v)) if v is not None else None for i,v in enumerate(values)]
    check(any(points), "时间序列不能为空")
    f.series(points, True)
    for p in points:
        if p:
            f.dot(*p,6)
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
        f.text(x0-34,cy,name,color=color,anchor="end",weight=700 if active else 500)
        if pair:
            a,b = v
            xa,xb = x(a),x(b)
            f.line(xa,cy,xb,cy,"context",6)
            close = abs(xa-xb) < 26
            f.keymark(xa,cy,16 if close else 11)
            f.dot(xb,cy,9 if close else 13)
            # Labels above and below keep both series identifiable even at a tie.
            f.text(xa,cy+34,a,27,"muted")
            f.text(xb,cy-33,b,29,"focus",weight=700)
        elif box:
            lo,q1,mid,q3,hi,*outliers = v
            check(all(number(a)<=number(b) for a,b in zip(v[:4],v[1:5])),
                  "箱线图须线与四分位数必须非降序")
            f.line(x(lo),cy,x(hi),cy,color,3)
            for value in (lo,hi):
                f.line(x(value),cy-11,x(value),cy+11,color,3)
            hh = min(38,dy*.24)
            f.rect(x(q1),cy-hh,x(q3)-x(q1),2*hh,
                   ("focus" if f.modern else "tint") if active else "node",
                   stroke=f.c["focus" if active else "reference"],stroke_width=2.5)
            f.line(x(mid),cy-hh,x(mid),cy+hh,"white" if active and f.modern else color,5)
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
            f.text(W-M,cy,decimal1(mid),35 if f.modern else 31,color,"end",800 if active else 500)
        else:
            mid,lo,hi = v
            check(number(lo)<=number(mid)<=number(hi),"区间需满足下限 ≤ 估计值 ≤ 上限")
            f.line(x(lo),cy,x(hi),cy,"focus" if active else "reference",5)
            for val in (lo,hi):
                f.line(x(val),cy-12,x(val),cy+12,"focus" if active else "reference",3)
            f.dot(x(mid),cy,17 if active else 11,color)
            val = ("+" if base == 0 and mid>0 else "") + fmt(mid)
            f.text(W-M,cy,val,35 if f.modern else 31,color,"end",800 if active else 500,limit=104)
    return bottom+53


def heatmap(f, d):
    from bisect import bisect_right
    rows, labels = d["rows"], d["labels"]
    cuts, palette = ordered(d["breaks"]), THEME["sequential"]
    check(len(cuts)+1==len(palette), "五级色阶需要四个分界")
    check(len(labels) and all(len(r)==1+len(labels) for r in rows), "热力图列数不一致")
    left = max(148,M+max(width(r[0],31) for r in rows)+20)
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
    f.rule(f.top+84)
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
    bottom = f.end(middle+extent+68+58)-58
    middle = (top+bottom)/2
    check(middle-top >= extent+67, "点群超出版心，请分图或改用分箱")
    f.rule(f.top+58)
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
        w = width(label,29)/2
        center = min(max(a,M+w),W-M-w)
        if center-w <= ends[side]+7:
            side = 1-side
        cy = bottom-30 if side else top+30
        check(center-w > ends[side]+7, "点群标注过密，请减少标注")
        ends[side] = center+w
        f.line(a,middle+b,center,cy+(-23 if side else 23),"muted",1.8,"6 5")
        f.text(center,cy,label,29,"focus",weight=700)
    for a,b in placed.values():
        f.dot(a,middle+b,gap*.40,"focus",opacity=.43 if f.modern else .34)
    for i,_ in marks:
        a,b = placed[i]
        f.dot(a,middle+b,gap*.44,stroke=f.c["ink"],stroke_width=2.5)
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
    bh = min(162,dy*.66)
    f.line(M,top,W-M,top,"ink" if f.modern else "grid",4 if f.modern else 2)
    f.line(center,top,center,bottom,"ink" if f.modern else "reference",2.5)
    for i,(row,vs,left) in enumerate(zip(rows,pct,lefts)):
        y = top+(i+.5)*dy
        f.text(M,y,row[0],weight=700 if f.modern else 500,anchor="start")
        x = center-unit*left
        for j,(v,col) in enumerate(zip(vs,colors)):
            w = v*unit
            f.rect(x,y-bh/2,w,bh,col)
            label = fmt(round(v,1))
            if w>=width(label,27)+10:
                f.text(x+w/2,y,label,27,"white" if j in (0,4) else "ink",weight=600)
            x += w
        f.text(W-M,y,fmt(round(vs[3]+vs[4],1))+"%",46 if f.modern else 34,"focus","end",800,limit=126)
    return bottom


def violin(f, d):
    """Horizontal Gaussian kernel densities trimmed to the sample domain."""
    rows, ticks = d["rows"], d["ticks"]
    band = number(d["bandwidth"])
    check(band > 0, "带宽必须为正")
    x0 = max(204, M+max(width(r[0],31) for r in rows)+40)
    x1 = W - 164
    check(x0<W*.4, "行名过长，请精简")
    x = scale(ticks,x0,x1)
    f.unit(395)
    f.text(W-M,f.top+25,"中位数",29,anchor="end",weight=600)
    f.line(494,f.top+25,568,f.top+25,"ink",10)
    f.dot(531,f.top+25,10,"white",stroke=f.c["ink"],stroke_width=4)
    f.text(589,f.top+25,"中间 50% 与中位数",28,anchor="start")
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
        f.text(x0-34,cy,name,31,ink,"end",750 if active else 500)
        f.text(W-M,cy,decimal1(med),38 if f.modern else 31,ink,"end",800 if active else 500)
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
        if f.modern:
            fill = "focus" if active else "context"
            edge = "focus" if active else "context"
        else:
            fill = "tint" if active else "node"
            edge = "focus" if active else "reference"
        f.path(path,fill,stroke=f.c[edge],stroke_width=2.2,stroke_linejoin="round")
        bar = ("white" if f.modern else "focus") if active else "ink"
        f.line(x(q1),cy,x(q3),cy,bar,10)
        spot = "focus" if active and f.modern else "white"
        f.dot(x(med),cy,10,spot,stroke=f.c[bar],stroke_width=4)
    return bottom + 53


def cartesian(f, xticks, yticks):
    """Common frame for a distribution and a quantile plot."""
    f.rule(f.top+59)
    top = f.top+102
    bottom = f.end(f.top+855)-103
    left, right = max(110, M+max(width(v,29) for v in yticks)+24), W-68
    x, y = scale(xticks,left,right), scale(yticks,bottom,top)
    labeled_ticks(f,x,xticks,top,bottom)
    for v in yticks:
        f.line(left,y(v),right,y(v),"ink" if v == 0 else "grid",3 if v == 0 else K["grid"])
        f.text(left-23,y(v),v,29,anchor="end")
    f.text((left+right)/2,bottom+82,f.d["xlabel"],29,weight=600,limit=right-left)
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
    f.text(W-M,f.top+25,"四分位参考线",29,anchor="end",weight=600)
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
        f.text(px+26,f.top+25,name,29,"focus" if i else "ink","start",600,limit=211)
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
        check(x(ticks[0])+15 <= tx+direction*width(s,39) <= x(ticks[-1])-15,
              "阈值标签空间不足，请扩展横轴范围")
        f.line(a,b,a+direction*40,cy,ink,2.5)
        f.text(tx,cy,s,39,ink,"start" if not j else "end",800)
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
            f.dot(a,b,side*.38,"paper",stroke=f.c["reference"],stroke_width=side*.064)
        elif j==0 and f.modern:
            # Same filled area as an agreeing circle.
            w = side*.421*math.sqrt(math.pi)
            f.rect(a-w/2,b-w/2,w,w,colors[j])
        else:
            f.dot(a,b,side*.421,colors[j])

    top = f.top+88
    edge = 707
    f.text(M,f.top+30,target[0],39,weight=850,anchor="start",limit=683)
    f.text(W-M,f.top+30,d["unit"],29,anchor="end",weight=500,limit=400)
    f.rule(f.top+67)
    cell = edge/10
    for i,j in enumerate(order):
        glyph(M+(i%10+.5)*cell,top+(i//10+.5)*cell,cell,j)
    side = M+edge+59
    for i,j in enumerate((2,1,0)):
        ty = top+i*edge/3
        if i:
            f.line(side,ty,W-M,ty,"ink" if f.modern else "grid",2)
        glyph(side+19,ty+37,41,j)
        f.text(side+57,ty+37,labels[j],35,anchor="start",weight=650,limit=275)
        f.text(side,ty+153,str(target[j+1])+"%",112 if f.modern else 100,
               colors[j],"start",900 if f.modern else 650,limit=W-M-side)
    base = top+edge+36
    if not rest:
        return base
    f.line(M,base,W-M,base,"ink",4 if f.modern else 2)
    f.text(M,base+49,d.get("section","其他题项"),31,anchor="start",weight=700,limit=348)
    for pos,j in enumerate((0,1,2)):
        xx = W-640+207*pos
        f.rect(xx,base+35,27,27,colors[j] if j!=1 else "context")
        f.text(xx+40,base+49,labels[j],27,anchor="start",limit=160)
    start = base+94
    gap = (f.end(start+len(rest)*93)-start)/len(rest)
    check(gap>=68, "比较项过多，请分图")
    bh = min(100, gap*.72)
    for i,(name,*counts) in enumerate(rest):
        cy = start+(i+.5)*gap
        f.text(M,cy,name,31,anchor="start",weight=600,limit=300)
        a = M+325
        for j,count in enumerate(counts):
            w = (W-2*M-325)*count/100
            f.rect(a,cy-bh/2,w,bh,colors[j] if j!=1 else "context")
            if w>width(count,29)+10:
                f.text(a+w/2,cy,count,29,"ink" if j==1 else "white",weight=700)
            a += w
    return start+len(rest)*gap


CHARTS = {"units":units, "violin":violin, "qq":qq, "ecdf":ecdf, "likert":likert, "rank":rank, "facets":facets, "events":events, "pair":comparisons,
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
        check(names and len(set(names))==len(names), "行名必须存在且不重复")
        check("focus" not in d or d["focus"] in names, "高亮对象不在数据行中")
    f = Figure(d, mode, style)
    return f.finish(CHARTS[d["type"]](f,d))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("input", nargs="?", type=Path)
    p.add_argument("output", nargs="?", type=Path)
    p.add_argument("--mode", choices=["figure","caption","poster"], default="figure")
    p.add_argument("--style", choices=["modern","editorial"], default="modern")
    p.add_argument("--examples", type=Path, help="将全部示例 SVG 写入指定目录")
    args = p.parse_args()
    try:
        if args.examples and not (args.input or args.output):
            data = json.loads((ASSETS/"examples.json").read_text(encoding="utf-8"))
            jobs = [(d,args.examples/(d["type"]+".svg")) for d in data]
        elif args.input and args.output and not args.examples:
            check(args.output.suffix.lower()==".svg","输出扩展名应为 .svg")
            jobs = [(json.loads(args.input.read_text(encoding="utf-8")),args.output)]
        else:
            p.error("指定 input.json output.svg，或使用 --examples 输出目录")
        for d,target in jobs:
            svg = render(d, args.mode, args.style)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(svg, encoding="utf-8")
            print(target)
    except (ValueError, TypeError, KeyError, IndexError, OSError) as e:
        p.error(f"检查数据和版面参数 {e}")


if __name__ == "__main__":
    main()
