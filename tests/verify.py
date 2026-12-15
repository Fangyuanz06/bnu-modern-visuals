"""Reproduce all 78 SVGs with the packaged skill. Python 3.9+."""
import hashlib
import json
import subprocess
import sys
import tempfile
from pathlib import Path
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
SKILL = "bnu-modern-visuals"


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def verify(work):
    with ZipFile(ROOT / (SKILL + ".zip")) as archive:
        expected = {str(p.relative_to(ROOT).as_posix()) for p in (ROOT / SKILL).rglob("*")
                    if p.is_file() and p.suffix in {".md", ".py", ".json", ".yaml"}}
        expected.add(SKILL + "/LICENSE")
        require(set(archive.namelist()) == expected, "Unexpected files in the skill package")
        for name in expected:
            file = ROOT / ("LICENSE" if name == SKILL + "/LICENSE" else name)
            require(archive.read(name) == file.read_bytes(), "Package mismatch: " + name)
        archive.extractall(work)

    baseline = json.loads((ROOT / "tests/svg-sha256.json").read_text(encoding="utf-8"))
    guide = (ROOT / "图表设计手册.html").read_text(encoding="utf-8")
    line = next(s for s in guide.splitlines() if s.startswith("const figures="))
    figures = json.loads(line[len("const figures="):-1])
    folders = {"figure": "可编辑样张", "poster": "大标题样张"}
    seen = set()
    checked_guide = checked_files = 0
    for style in ("modern", "editorial"):
        for mode in ("figure", "caption", "poster"):
            output = work / style / mode
            subprocess.run([sys.executable, "-B", str(work / SKILL / "scripts/render.py"),
                            "--style", style, "--mode", mode, "--examples", str(output)],
                           check=True, stdout=subprocess.DEVNULL)
            for svg in output.glob("*.svg"):
                key = svg.relative_to(work).as_posix()
                data = svg.read_text(encoding="utf-8").encode("utf-8")
                require(hashlib.sha256(data).hexdigest() == baseline.get(key), "SVG changed: " + key)
                seen.add(key)
                if mode in folders:
                    require(figures[style][mode][svg.stem] == data.decode("utf-8"), "Guide: " + key)
                    checked_guide += 1
                    if style == "modern":
                        example = ROOT / folders[mode] / svg.name
                        require(example.read_text(encoding="utf-8") == data.decode("utf-8"), "Example: " + key)
                        checked_files += 1
    require(seen == set(baseline) and (len(seen), checked_guide, checked_files) == (78, 52, 26),
            "Missing layouts")
    print("OK: 78 SVG hashes, 52 guide exports, 26 saved charts and all package files match.")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as folder:
        verify(Path(folder))
