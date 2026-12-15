# bnu-modern-visuals

用于中文统计图的 Codex 技能和独立 SVG 绘图工具。以师大蓝 `#004EA2` 为主色，配中性浅灰 `#F4F4F4`。默认无标题，适合嵌入报告。也可输出带大标题的 3∶4 海报。

[下载技能包](https://github.com/Fangyuanz06/bnu-modern-visuals/raw/main/bnu-modern-visuals.zip) · [下载离线手册](https://github.com/Fangyuanz06/bnu-modern-visuals/raw/main/图表设计手册.html) · [CC0 1.0](LICENSE)

![用时分布小提琴图、五级同意度与正态 Q–Q 图](图表预览.png)

## 看样张

下载[图表设计手册](https://github.com/Fangyuanz06/bnu-modern-visuals/raw/main/图表设计手册.html)，在浏览器中打开本地 HTML 文件，即可离线切换 13 种图表、包豪斯构成与轻量排版、无标题与大标题。支持灰度预览，以及 SVG、PNG 和 JSON 导出。所有样张均使用模拟数据。

| 比较任务 | 可编辑示例 |
|---|---|
| 比较态度的方向与强度 | [百人点阵](可编辑样张/units.svg) · [五级同意度](可编辑样张/likert.svg) |
| 看分布与尾部 | [小提琴图](可编辑样张/violin.svg) · [正态 Q–Q 图](可编辑样张/qq.svg) · [经验分布](可编辑样张/ecdf.svg) · [箱线图](可编辑样张/box.svg) · [蜂群图](可编辑样张/swarm.svg) |
| 比较两组差异 | [哑铃图](可编辑样张/pair.svg) · [差值区间](可编辑样张/interval.svg) |
| 追踪时间与排名 | [分面折线](可编辑样张/facets.svg) · [排名变化](可编辑样张/rank.svg) · [事件折线](可编辑样张/events.svg) · [热力图](可编辑样张/heatmap.svg) |

[全部大标题样张](大标题样张/) · [设计规范](bnu-modern-visuals/references/design.md) · [新图型的选图与迁移](bnu-modern-visuals/references/transfer.md)

## 在 Codex 中使用

下载 [bnu-modern-visuals.zip](https://github.com/Fangyuanz06/bnu-modern-visuals/raw/main/bnu-modern-visuals.zip) 并解压，将包含 `SKILL.md` 的 `bnu-modern-visuals` 文件夹放入 `~/.codex/skills/`。若已设置 `CODEX_HOME`，放入其 `skills/` 目录。打开新会话后可这样调用。

> 请用 $bnu-modern-visuals 画一张五级同意度图，左侧用砖红表示不同意，右侧用师大蓝表示同意。保留各题有效人数并标明数据来源。

## 直接生成 SVG

绘图脚本只需要 Python 3.9 或更高版本的标准库。在仓库根目录运行以下命令。

```sh
python3 bnu-modern-visuals/scripts/render.py --examples generated/report
python3 bnu-modern-visuals/scripts/render.py --mode poster --style editorial --examples generated/poster
```

将手册导出的单张图表 JSON 保存为 `one.json`，替换数据、图注和来源后运行 `python3 bnu-modern-visuals/scripts/render.py one.json generated/one.svg`。中文字体由打开 SVG 的设备提供，建议安装思源黑体与思源宋体。

[输入格式与统计口径](bnu-modern-visuals/references/render.md) · [配色参数](bnu-modern-visuals/assets/theme.json) · [模拟数据](bnu-modern-visuals/assets/examples.json)

## 验证绘图结果

运行 `python3 tests/verify.py`。脚本在临时目录中从发布包重新绘制 13 种图表，逐一核对两种风格、三种标题模式下共 78 份 SVG 的 SHA-256，并复核仓库内的 26 份样张与手册中可导出的 52 份 SVG。相同的 SVG 在不同电脑上可能因字体和渲染器而显示略有差异。

## 公共领域贡献

本项目的原创代码、技能说明、设计规范、手册、模拟数据和图表样张均按 [CC0 1.0 通用](https://creativecommons.org/publicdomain/zero/1.0/deed.zh-hans) 贡献至公共领域，可复制、修改、分发和商用，无需署名。完整条款见 [LICENSE](LICENSE)。

本项目由个人维护。CC0 不包含第三方商标、字体及外部链接内容，也不代表任何机构背书。
