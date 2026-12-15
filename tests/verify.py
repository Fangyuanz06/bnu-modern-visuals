"""Reproduce the packaged SVGs and check representative measurements. Python 3.9+."""
import hashlib
import importlib.util
import json
import math
import statistics
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
SKILL = "modern-visuals"
STYLES = ("modern", "editorial")
MODES = ("figure", "caption", "poster")


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def unpack(work):
    with ZipFile(ROOT / (SKILL + ".zip")) as archive:
        expected = {p.relative_to(ROOT).as_posix() for p in (ROOT / SKILL).rglob("*")
                    if p.is_file() and p.suffix in {".md", ".py", ".json", ".yaml"}}
        expected.add(SKILL + "/LICENSE")
        require(set(archive.namelist()) == expected and len(archive.namelist()) == len(expected),
                "Unexpected files in the skill package")
        for name in expected:
            file = ROOT / ("LICENSE" if name == SKILL + "/LICENSE" else name)
            require(archive.read(name) == file.read_bytes(), "Package mismatch: " + name)
        archive.extractall(work)


def svg(data):
    root = ET.fromstring(data)
    for el in root.iter():
        el.tag = el.tag.split("}")[-1]
    return root


def check_layout(r, root, example, mode):
    kind = example["type"]
    heads = [t for t in root.findall("text") if t.get("font-family")]
    require(bool(heads) == (mode != "figure"), "Unexpected heading")
    require(all(t.get("text-anchor") == "middle" and float(t.get("x")) == 600 and
                "Source Han Serif" in t.get("font-family") for t in heads), "Title alignment")
    require("Source Han Sans" in root.get("font-family"), "Body font")
    if mode == "poster":
        require(heads[0].get("font-size") == "84" and heads[0].get("font-weight") == "900",
                "Headline changed")
    if kind == "rank":
        nodes = [e for e in root.findall("rect") if e.get("rx")]
        require(len(nodes) == sum(v is not None for row in example["rows"] for v in row[1:]),
                "Wrong number of rank nodes")
        require(all(e.get("stroke") and e.get("fill") != r.C["focus"] and
                    float(e.get("height")) <= 65 for e in nodes), "Heavy rank labels")
    labels = [e for e in root.findall("text") if e.get("fill") == r.C["phaseInk"]]
    if kind == "facets":
        strips = [e for e in root.findall("rect") if e.get("fill") == r.C["phase"]]
        require(len(strips) == 4 and len(labels) == 1, "Label a shared interval only once")
        t, strip = labels[0], strips[0]
        require(t.text == example["bandLabel"] and t.get("font-weight") == "400" and
                not t.get("stroke"), "Use a regular label with no outline")
        cx, x, w = float(t.get("x")), float(strip.get("x")), float(strip.get("width"))
        inset = min(cx-x, x+w-cx) - r.width(t.text, float(t.get("font-size")))/2
        require(inset >= r.THEME["phaseLabel"]["inset"]-.02, "Label exceeds the interval")
    else:
        require(not labels, "Unrequested interval label")


def check_data(r, samples):
    def render(key, **changes):
        return svg(r.render({**samples[key], **changes}, "poster"))

    def rejects(key, **changes):
        try:
            render(key, **changes)
        except ValueError:
            return
        raise RuntimeError("Accepted invalid " + key)

    require(r.frequencies([0, 4, 5, 9, 10], [0, 5, 10]) == [2, 3], "Bin boundaries")
    require(r.frequencies(samples["histogram"]["values"], samples["histogram"]["edges"]) ==
            [5, 20, 28, 13, 7, 4, 2, 1], "Histogram counts")
    require(not [t for t in render("facets", bandLabel=None).findall("text")
                 if t.get("fill") == r.C["phaseInk"]], "A band can stay unlabeled")
    narrow = render("facets", band=[9, 10], bandLabel="晚自习")
    small = [t.text for t in narrow.findall("text") if t.get("fill") == r.C["phaseInk"]]
    require("".join(small) == "晚自习", "Preserve the name on a narrow band")
    aliases = render("books", fonts={"title": "思源宋体 CN", "body": "本机字体"})
    require(aliases.get("font-family").startswith("'本机字体'") and
            aliases.find("text").get("font-family").startswith("'思源宋体 CN'"), "Font aliases")
    require(int(render("rank").get("height")) < int(render("books").get("height")) == 1600,
            "The short list should use less vertical space")
    require(render("rank", fixedPoster=True).get("height") == "1600", "Fixed height")
    incomplete = [list(row) for row in samples["rank"]["rows"]]
    incomplete[4][2] = None
    blue = r.C["focus"]
    require(sum(el.get("stroke") == blue for el in render("rank", rows=incomplete).findall("line")) == 1,
            "Connect only adjacent observed ranks")
    for key in ("seats", "court"):
        dots = [el for el in render(key).findall("circle") if el.get("fill") == blue]
        require(len(dots) == (12+28+46 if key == "seats" else 2+3+5+6), "Spatial count")
    require(r.perimeter([(0,0), (1,1), (2,2)]) == [(0,0), (2,2)], "Collinear team")
    require(len(r.perimeter([(0,0), (1,1), (2,0), (0,2), (2,2)])) == 4, "Interior player")
    for enabled, expected in [(True, 4), (False, 0)]:
        court = render("court", outline=enabled)
        outlines = [p for p in court.findall("path") if p.get("stroke-dasharray")]
        require(len(outlines) == expected, "Optional formation outlines")
    require(any(t.text == "33.3%" for t in render("clock").findall("text")), "Clock share")
    require(any(t.text == "164" for t in render("waterfall").findall("text")), "Final balance")
    for (_, *obs), summary in zip(samples["violin"]["rows"], samples["box"]["rows"]):
        quartiles = statistics.quantiles(obs, method="inclusive")
        require(all(math.isclose(a, b) for a, b in zip(quartiles, summary[2:5])), "Quartiles")
    require(samples["violin"]["rows"][0][1:] == samples["qq"]["values"], "Q-Q sample")
    for (key, a, b, c, d, e), row in zip(samples["likert"]["rows"], samples["units"]["rows"]):
        require(row == [key, a+b, c, d+e], "Diverging scale counts")
    for key, bad in [
        ("clock", dict(rows=[["甲", 7], ["乙", 18]], focus="甲")),
        ("seats", dict(rows=[["早", ["01", "21"]]])),
        ("flow", dict(rows=[["甲", 5, -1], ["乙", 5, 6]], focus="甲")),
        ("histogram", dict(edges=[0, 1, 3])),
        ("histogram", dict(values=[-1, 10])),
        ("bubble", dict(rows=[["湖畔", 7, 40, -5]])),
        ("bar", dict(ticks=[1, 200])),
        ("stacked", dict(rows=[["甲", 0, 0, 0]])),
        ("scatter", dict(values=[[1, 2], [1, 4]], fit=True)),
        ("area", dict(ticks=[1, 80])),
        ("violin", dict(bandwidth=0)),
        ("facets", dict(band=[2, 20])),
    ]:
        rejects(key, **bad)


def verify(work):
    unpack(work)
    script = work / SKILL / "scripts/render.py"
    spec = importlib.util.spec_from_file_location("render", script)
    r = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(r)
    cases = json.loads((work / SKILL / "assets/examples.json").read_text(encoding="utf-8"))
    samples = {d.get("id", d["type"]): d for d in cases}
    require(len(samples) == len(cases) and {d["type"] for d in cases} == set(r.CHARTS), "Coverage")
    check_data(r, samples)
    baseline = json.loads((ROOT / "tests/svg-sha256.json").read_text(encoding="utf-8"))
    guide = (ROOT / "图表设计手册.html").read_text(encoding="utf-8")
    def embedded(name):
        prefix = "const " + name + "="
        return json.loads(next(s for s in guide.splitlines() if s.startswith(prefix))[len(prefix):-1])
    figures = embedded("figures")
    require(embedded("examples") == samples and embedded("theme") == r.THEME and
            embedded("lesson").keys() == samples.keys(), "Stale handbook inputs")
    folders = {"figure": "可编辑样张", "poster": "大标题样张"}
    seen = set()
    checked_files = 0
    for style in STYLES:
        for mode in MODES:
            output = work / style / mode
            subprocess.run([sys.executable, "-B", str(script), "--style", style, "--mode", mode,
                            "--examples", str(output)], check=True, stdout=subprocess.DEVNULL)
            require(set(f.stem for f in output.glob("*.svg")) == samples.keys(), "Missing layouts")
            for file in output.glob("*.svg"):
                key = file.relative_to(work).as_posix()
                data = file.read_text(encoding="utf-8")
                require(hashlib.sha256(data.encode("utf-8")).hexdigest() == baseline.get(key),
                        "SVG changed: " + key)
                seen.add(key)
                require(figures[style][mode][file.stem] == data, "Guide: " + key)
                check_layout(r, svg(data), samples[file.stem], mode)
                if style == "modern" and mode in folders:
                    saved = ROOT / folders[mode] / file.name
                    require(saved.read_text(encoding="utf-8") == data, "Example: " + key)
                    checked_files += 1
    require(seen == set(baseline), "Unexpected hashes")
    print(f"OK: {len(r.CHARTS)} types, {len(cases)} examples, {len(seen)} SVGs and guide exports, "
          f"{checked_files} saved files, package, layout and data checks.")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as folder:
        verify(Path(folder))
