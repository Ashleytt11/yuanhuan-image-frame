# 元环智能配图边框

为公众号插图、实验图表和 GIF 加上浅紫灰边框及左上角元环智能组合 Logo，按正文顺序编号，并生成上传 ZIP。

![SuperMimic 小 Logo 版配图](examples/supermimic-frame.png)

默认采用 SuperMimic 小 Logo 版。尺寸比例、色值、Logo 资产和 GIF 交付规则见 [SKILL.md](SKILL.md)。

将技能目录安装到 Codex 后，可用 `$yuanhuan-image-frame` 调用。也可在仓库目录直接运行批处理脚本，需 Python 3 和 Pillow。

```bash
python3 scripts/frame_images.py --output-dir "公众号上传图片" "图1.png" "表1.png" "图2.gif"
```
