#!/usr/bin/env python3
"""Frame ordered MetaCircle article images and package the upload files."""

import argparse
import re
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile

from PIL import GifImagePlugin, Image, ImageChops, ImageDraw, ImageOps, ImageSequence


DEFAULT_LOGO = Path(__file__).resolve().parent.parent / 'assets/metacircle-logo-zh-20261119.png'
HEADER_COLOR = '#EFEDF5'
OUTER_COLOR = '#F5F4FA'
LINE_COLOR = '#DDD5ED'
PANEL_COLOR = '#FFFFFF'
STATIC_FORMATS = {'PNG', 'JPEG', 'WEBP'}


def on_color(image, color):
    rgba = image.convert('RGBA')
    result = Image.new('RGB', rgba.size, color)
    result.paste(rgba, mask=rgba.getchannel('A'))
    return result


def make_frame(size, logo, animated):
    width, height = size
    side = round(width * 0.028 / 0.944)
    canvas_width = width + 2 * side
    outer = round(canvas_width * 38 / 2290)
    header = round(canvas_width * 0.075)
    top = header + side - outer
    canvas_height = top + height + side
    line = max(1, round(canvas_width * 2 / 2290))

    canvas = Image.new('RGB', (canvas_width, canvas_height), OUTER_COLOR)
    draw = ImageDraw.Draw(canvas)
    if header:
        draw.rectangle((0, 0, canvas_width - 1, header - 1), fill=HEADER_COLOR)
    draw.rectangle((outer, header, canvas_width - 1 - outer, canvas_height - 1 - outer),
                   fill=PANEL_COLOR, outline=LINE_COLOR, width=line)
    if header:
        logo_width = max(1, round(canvas_width * 0.175))
        logo_width = min(logo_width, max(1, header * logo.width // logo.height))
        logo_height = max(1, round(logo.height * logo_width / logo.width))
        logo_image = logo.resize((logo_width, logo_height), Image.Resampling.LANCZOS)
        patch = on_color(logo_image, HEADER_COLOR)
        if animated:
            patch = patch.quantize(colors=56).convert('RGB')
        canvas.paste(patch, (round(canvas_width * 58 / 2290), (header - patch.height) // 2))
    return canvas, (side, top)


def gif_canvas(frame, background, position, palette_budget, allow_quantize):
    raw = on_color(frame, PANEL_COLOR)
    canvas = background.copy()
    canvas.paste(raw, position)
    if canvas.getcolors(256) is not None:
        return canvas, False
    if not allow_quantize:
        raise ValueError('原动画与边框合计超过 GIF 的 256 色容量；可用 --gif-quantize 仅对动画区域重新量化')
    canvas.paste(raw.quantize(colors=palette_budget).convert('RGB'), position)
    return canvas, True


def gif_patch(canvas, previous):
    # Emit a separate frame even when consecutive frames look identical,
    # so encoders cannot silently merge their playback delays.
    difference = ImageChops.difference(previous, canvas) if previous is not None else None
    box = (difference.getbbox() or (0, 0, 1, 1)) if difference is not None else (0, 0, *canvas.size)
    rgb = canvas.crop(box)
    colors = sorted(color for _, color in rgb.getcolors(256))
    indices = {color: i for i, color in enumerate(colors)}
    patch = Image.frombytes('P', rgb.size, bytes(indices[color] for color in rgb.getdata()))

    options = {}
    if difference is not None and len(colors) < 256:
        red, green, blue = difference.crop(box).split()
        unchanged = ImageChops.lighter(ImageChops.lighter(red, green), blue).point(
            [255] + [0] * 255
        )
        patch.paste(len(colors), mask=unchanged)
        options['transparency'] = len(colors)
        colors.append((0, 0, 0))
    patch.putpalette([channel for color in colors for channel in color])
    return patch, box[:2], options


def save_gif(source, background, position, target, allow_quantize):
    loop = source.info.get('loop')
    palette_budget = 256 - len(background.getcolors(256))
    previous = None
    quantized_count = 0
    with target.open('wb') as stream:
        for frame in ImageSequence.Iterator(source):
            canvas, quantized = gif_canvas(frame, background, position, palette_budget, allow_quantize)
            quantized_count += int(quantized)
            patch, offset, options = gif_patch(canvas, previous)
            if previous is None:
                patch.info['version'] = b'89a'
                header, _ = GifImagePlugin.getheader(patch, info={'loop': loop})
                stream.writelines(header)
            else:
                options['include_color_table'] = True
            stream.writelines(GifImagePlugin.getdata(
                patch, offset=offset, duration=frame.info.get('duration', 0), disposal=1, **options
            ))
            previous = canvas
        stream.write(b';')

    with Image.open(target) as actual:
        if actual.n_frames != source.n_frames or actual.info.get('loop') != loop:
            raise ValueError('GIF 帧数或循环校验失败')
        for original, decoded in zip(ImageSequence.Iterator(source), ImageSequence.Iterator(actual)):
            expected, _ = gif_canvas(original, background, position, palette_budget, allow_quantize)
            if (original.info.get('duration', 0) != decoded.info.get('duration', 0)
                    or ImageChops.difference(expected, decoded.convert('RGB')).getbbox()):
                raise ValueError(f'GIF 第 {decoded.tell() + 1} 帧的画面或时长校验失败')
    return quantized_count


def render(source_path, folder, stem, logo, allow_quantize):
    with Image.open(source_path) as source:
        if source.format == 'GIF':
            background, position = make_frame(source.size, logo, animated=True)
            target = folder / f'{stem}.gif'
            quantized = save_gif(source, background, position, target, allow_quantize)
            if quantized:
                print(f'{source_path.name} 有 {quantized} 帧的动画区域重新量化。', file=sys.stderr)
        else:
            if source.format not in STATIC_FORMATS or getattr(source, 'is_animated', False):
                raise ValueError(f'图片格式不受支持：{source_path.name}。请使用 PNG、JPEG、静态 WebP 或 GIF')
            raw = on_color(ImageOps.exif_transpose(source), PANEL_COLOR)
            background, position = make_frame(raw.size, logo, animated=False)
            background.paste(raw, position)
            target = folder / f'{stem}.png'
            background.save(target, optimize=True)
            crop = (*position, position[0] + raw.width, position[1] + raw.height)
            with Image.open(target) as result:
                if ImageChops.difference(raw, result.crop(crop)).getbbox():
                    raise ValueError(f'原图像素校验失败：{source_path.name}')
    return target


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output-dir', required=True, type=Path, help='要创建的编号上传图片文件夹')
    parser.add_argument('--logo', default=DEFAULT_LOGO, type=Path, help='指定替代的宽版透明组合 Logo')
    parser.add_argument('--gif-quantize', action='store_true', help='超出 GIF 调色板容量时，只重新量化动画区域')
    parser.add_argument('images', type=Path, nargs='+', help='按正文顺序给出的原图路径')
    args = parser.parse_args()
    output = args.output_dir.resolve()
    archive = output.with_name(output.name + '.zip')
    if output.exists() or archive.exists():
        parser.error('请指定新的输出文件夹，已有图片和 ZIP 会保留')

    with Image.open(args.logo) as asset:
        logo = asset.convert('RGBA')
    output.parent.mkdir(parents=True, exist_ok=True)
    digits = max(2, len(str(len(args.images))))
    with TemporaryDirectory(prefix='.yuanhuan-frame-', dir=output.parent) as temporary:
        staging = Path(temporary)
        folder = staging / output.name
        folder.mkdir()
        targets = []
        for i, source in enumerate(args.images, 1):
            label = re.sub(r'^\d{2,}[-_]', '', source.stem) or '文章配图'
            try:
                targets.append(render(source, folder, f'{i:0{digits}d}-{label}', logo, args.gif_quantize))
            except (OSError, ValueError) as error:
                parser.error(f'{source}: {error}')
        package = staging / archive.name
        with ZipFile(package, 'w', compression=ZIP_DEFLATED) as bundle:
            for target in targets:
                bundle.write(target, target.relative_to(staging).as_posix())
        with ZipFile(package) as bundle:
            if bundle.testzip() is not None:
                raise ValueError('上传图片 ZIP 校验失败')
        folder.rename(output)
        try:
            package.rename(archive)
        except OSError:
            output.rename(folder)
            raise

    for target in targets:
        print(output / target.name)
    print(f'ZIP：{archive}')


if __name__ == '__main__':
    main()
