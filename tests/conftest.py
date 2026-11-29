import os
import random
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PIL import Image, ImageDraw, ImageEnhance  # noqa: E402


def draw_image(path, seed, size=(96, 72), tint=None):
    rng = random.Random(seed)
    image = Image.new("RGB", size, (18, 20, 26))
    draw = ImageDraw.Draw(image)
    for _ in range(14):
        x0 = rng.randint(0, size[0] - 20)
        y0 = rng.randint(0, size[1] - 20)
        x1 = rng.randint(x0 + 8, size[0])
        y1 = rng.randint(y0 + 8, size[1])
        color = (rng.randint(30, 255), rng.randint(30, 255), rng.randint(30, 255))
        draw.rectangle([x0, y0, x1, y1], fill=color)
    if tint:
        image = ImageEnhance.Brightness(image).enhance(tint)
    image.save(path)
    return path


@pytest.fixture
def photo_tree(tmp_path):
    root = tmp_path / "pics"
    (root / "trip").mkdir(parents=True)
    (root / ".hidden").mkdir()
    draw_image(root / "a.jpg", 1)
    draw_image(root / "trip" / "b.jpg", 2)
    draw_image(root / "trip" / "c.png", 3)
    draw_image(root / ".hidden" / "ignored.jpg", 4)
    (root / ".hidden" / "secret.jpg").write_text("not a real image")
    return root


@pytest.fixture
def duplicate_tree(tmp_path):
    root = tmp_path / "dups"
    root.mkdir()
    first = draw_image(root / "one.jpg", 7)
    Image.open(first).save(root / "one-copy.jpg")
    draw_image(root / "one-near.jpg", 7, tint=1.02)
    draw_image(root / "other.jpg", 99)
    return root
