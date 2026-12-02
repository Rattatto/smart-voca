#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# 2026-12-02 - Smart Voca - Betty 생성 이미지(2048px PNG)의 흰 배경을 지우고 웹용 WebP 로 줄인다 (1회성)
# 파일 위치: ai-agent/scripts/261202-resize_betty.py
# 사용: python 261202-resize_betty.py <입력 폴더 gen/> <출력 폴더 server/static/character/>
# 필요: Pillow (프로젝트 requirements 에는 넣지 않는다. 변환할 때만 쓴다)
#
# 1) 흰 배경 제거: 생성 이미지는 RGBA 형식이지만 배경이 불투명 흰색(알파 255)이다.
#    가장자리에서 이어진 흰 영역만 지우므로, 외곽선 안쪽의 흰 칼라·소매·종이는 남는다.
# 2) 네 장을 같은 영역으로 자른다: 장마다 여백을 따로 자르면 표정을 바꿀 때 캐릭터 크기·위치가 튄다.

import sys
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFilter

MOODS = ("default", "happy", "cheer", "done")
TARGET_HEIGHT = 480   # 화면에서는 약 160~240px 로 쓰므로 고해상도 화면(2배)까지 선명하게
MARGIN = 16           # 원본 기준 여백(px)
WEBP_QUALITY = 85
WHITE_LEVEL = 236     # R·G·B 중 가장 어두운 값이 이 이상이면 흰 배경 후보
FLOOD_MARK = 128      # 가장자리에서 이어진 배경 후보에 칠하는 표시 값
SEED_STEP = 8         # 가장자리에서 채우기를 시작할 점 간격(px)


def remove_white_background(image: Image.Image) -> Image.Image:
    """가장자리와 이어진 흰 영역을 투명하게. 경계의 흰 테두리는 1px 깎고 살짝 흐려 부드럽게 한다."""
    red, green, blue, _ = image.split()
    darkest = ImageChops.darker(ImageChops.darker(red, green), blue)
    mask = darkest.point(lambda value: 255 if value >= WHITE_LEVEL else 0)
    width, height = mask.size
    edge_points = [(x, y) for x in range(0, width, SEED_STEP) for y in (0, height - 1)]
    edge_points += [(x, y) for y in range(0, height, SEED_STEP) for x in (0, width - 1)]
    for point in edge_points:
        if mask.getpixel(point) == 255:   # 이미 칠한 곳(FLOOD_MARK)이나 그림(0)은 건너뛴다
            ImageDraw.floodfill(mask, point, FLOOD_MARK)
    alpha = mask.point(lambda value: 0 if value == FLOOD_MARK else 255)
    alpha = alpha.filter(ImageFilter.MinFilter(3)).filter(ImageFilter.GaussianBlur(1))
    result = image.copy()
    result.putalpha(alpha)
    return result


def union_box(images: list[Image.Image]) -> tuple[int, int, int, int]:
    """모든 이미지의 보이는 영역을 합친 테두리 (left, top, right, bottom)."""
    boxes = [image.getchannel("A").getbbox() for image in images]
    left = min(box[0] for box in boxes) - MARGIN
    top = min(box[1] for box in boxes) - MARGIN
    right = max(box[2] for box in boxes) + MARGIN
    bottom = max(box[3] for box in boxes) + MARGIN
    width, height = images[0].size
    return max(left, 0), max(top, 0), min(right, width), min(bottom, height)


def main(source_dir: Path, output_dir: Path) -> None:
    images = [remove_white_background(Image.open(source_dir / f"betty_{mood}.png").convert("RGBA"))
              for mood in MOODS]
    box = union_box(images)
    crop_width, crop_height = box[2] - box[0], box[3] - box[1]
    size = (round(crop_width * TARGET_HEIGHT / crop_height), TARGET_HEIGHT)
    output_dir.mkdir(parents=True, exist_ok=True)
    for mood, image in zip(MOODS, images):
        resized = image.crop(box).resize(size, Image.Resampling.LANCZOS)
        target = output_dir / f"betty_{mood}.webp"
        resized.save(target, "WEBP", quality=WEBP_QUALITY, method=6)
        print(f"{target.name}: {size[0]}x{size[1]}, {target.stat().st_size // 1024} KB")
    print(f"자른 영역 {box} (원본 2048px 기준)")


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
