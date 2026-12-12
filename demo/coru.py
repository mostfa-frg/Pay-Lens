"""Small frozen CORU QA test subset. No full customer documents are persisted."""

import hashlib
import io
import re
import subprocess
import zlib
from decimal import Decimal
from pathlib import Path

from PIL import Image

REV = "b032b74f26346da8c4c090d37079b51adbadcb6d"
URL = f"https://huggingface.co/datasets/abdoelsayed/CORU/resolve/{REV}/QA/test.zip"
SIZE = 26295358
DIGEST = "a9972902ff327762539948e511d1e83befd68c55d77f07bbf62060b60118f28e"
CACHE = Path(__file__).resolve().parents[1] / ".data" / "coru-v1"
# Each entry records the original QA image ID, ZIP payload location and manually
# approved regions in preview coordinates. Never reuse these masks on new photos.
CASES = [
    (
        "Abu Auf",
        "0002998f-3b42-4806-b669-6b89a5bfd512",
        881090,
        1491313,
        (451, 800),
        [(54, 30, 406, 247), (73, 335, 236, 350), (74, 371, 406, 608)],
        (357, 423, 401, 446),
        "160.00",
    ),
    (
        "LuLu",
        "003fc209-3288-4eb5-8c32-3286851b4afb",
        2468039,
        6061271,
        (510, 680),
        [(122, 30, 326, 95), (118, 124, 329, 447), (102, 520, 162, 549)],
        (263, 410, 305, 426),
        "182.15",
    ),
    (
        "LC Waikiki",
        "00be10a0-4e47-472b-8beb-eb519c923b3c",
        21070452,
        1017699,
        (510, 680),
        [(150, 72, 358, 162), (160, 322, 319, 353), (164, 356, 394, 507)],
        (357, 455, 390, 468),
        "149.00",
    ),
    (
        "مصاري",
        "0128a9df-b434-4238-92bb-13092ed6b7fa",
        24678009,
        1617349,
        (287, 510),
        [(56, 117, 225, 189), (58, 214, 135, 230), (55, 284, 237, 337)],
        (77, 313, 111, 330),
        "137.60",
    ),
]


def verify(raw):
    if len(raw) != SIZE or hashlib.sha256(raw).hexdigest() != DIGEST:
        raise ValueError(
            "Unexpected CORU archive. Refusing to apply the privacy masks."
        )


def download():
    import requests

    with requests.get(
        URL,
        headers={"Range": f"bytes=0-{SIZE - 1}", "Accept-Encoding": "identity"},
        stream=True,
        timeout=(10, 60),
    ) as response:
        response.raise_for_status()
        raw = response.raw.read(SIZE)
    verify(raw)
    return raw


def prepare(raw, folder=CACHE):
    verify(raw)
    folder.mkdir(parents=True, exist_ok=True)
    for name, key, start, length, preview, regions, box, total in CASES:
        photo = zlib.decompress(raw[start : start + length], -15)
        with Image.open(io.BytesIO(photo)) as original:
            im = original.convert("RGB")
        if key == CASES[-1][1]:
            im = im.transpose(Image.Transpose.ROTATE_270)

        def coords(rect):
            return tuple(
                round(x * im.size[i % 2] / preview[i % 2]) for i, x in enumerate(rect)
            )

        safe = Image.new("RGB", im.size, "white")
        for rect in regions:
            area = coords(rect)
            safe.paste(im.crop(area), area)
        tile = safe.crop(coords(box))
        tile.save(folder / (key + ".png"))
        safe.thumbnail((1500, 2000))
        safe.save(folder / (key + ".jpg"), quality=94)


def samples(folder=CACHE):
    if not all(
        (folder / (c[1] + ext)).is_file() for c in CASES for ext in (".jpg", ".png")
    ):
        prepare(download(), folder)
    return [
        (name, folder / (key + ".jpg"), Decimal(total))
        for name, key, *_, total in CASES
    ]


def read_digits(tile):
    # A narrow baseline measuring digit recognition given a known total box.
    raw = subprocess.run(
        [
            "tesseract",
            str(tile),
            "stdout",
            "--psm",
            "7",
            "-l",
            "eng",
            "-c",
            "tessedit_char_whitelist=0123456789.",
        ],
        capture_output=True,
        timeout=10,
        check=True,
    )
    value = raw.stdout.decode().strip()
    return Decimal(value) if re.fullmatch(r"[0-9]+\.[0-9]{1,2}", value) else None
