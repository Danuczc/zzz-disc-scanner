"""Real cards with their text redrawn in another language, read from start to end.

The game's own fonts and line breaks may differ, so this proves the reading, not the layout.
"""
from pathlib import Path

import cv2
import numpy as np
import pytest
from PIL import Image, ImageDraw, ImageFont

from zzz_inventory_scanner import catalog, languages
from zzz_inventory_scanner.ocr import MAIN_Y, SUB_STEP, SUB_Y, Reader
from zzz_inventory_scanner.scanner import read_detail

FIXTURES = Path(__file__).parent / "fixtures"
FONTS = {"zh-cn": "msyhbd.ttc", "zh-tw": "msjhbd.ttc", "ja": "YuGothB.ttc", "ko": "malgunbd.ttf", "th": "tahomabd.ttf"}
CARDS = {
    "monument_4_long_label": ("Monument of the Star", 4, "crit_", [("anomProf", 2), ("def_", 2), ("def", 1), ("crit_dmg_", 3)]),
    "astral_6_one_line": ("Astral Voice", 6, "anomMas_", [("hp_", 3), ("crit_", 2), ("anomProf", 2), ("def", 2)]),
    "freedom_2_wrapped_slot": ("Freedom Blues", 2, "atk", [("anomProf", 3), ("hp_", 1), ("pen", 2), ("atk_", 3)]),
}


def translated(code, card):
    """The card with its set name and stat labels replaced."""
    name, slot, main, subs = CARDS[card]
    texts = catalog.LANGUAGES[code]
    image = Image.fromarray(cv2.cvtColor(cv2.imread(str(FIXTURES / f"card_{card}.png")), cv2.COLOR_BGR2RGB))
    draw = ImageDraw.Draw(image)
    path = Path("C:/Windows/Fonts") / FONTS.get(code, "segoeuib.ttf")
    if not path.exists():
        pytest.skip(f"{path.name} is not installed")

    def write(x, y, text, width, size=21, colour=(245, 245, 245)):
        while (font := ImageFont.truetype(str(path), size)).getlength(text) > width:
            size -= 1
        draw.text((x, y), text, font=font, fill=colour, anchor="lm")
        return x + font.getlength(text)

    draw.rectangle((14, 56, 262, 120), fill=(30, 30, 30))
    title, font = f"{texts['sets'][name]} [{slot}]", ImageFont.truetype(str(path), 23)
    if font.getlength(title) <= 235:
        write(24, 75, title, 235, 23)
    else:
        words = title.split(" ")
        first = max((" ".join(words[:i]) for i in range(1, len(words)) if font.getlength(" ".join(words[:i])) <= 235), key=len)
        write(24, 75, first, 235, 23)
        write(24, 102, title[len(first):].strip(), 235, 23)
    for i, (key, rolls) in enumerate([(main, 1), *subs]):
        y = MAIN_Y if i == 0 else SUB_Y + SUB_STEP * (i - 1)
        draw.rectangle((30, y - 14, 334, y + 14), fill=(24, 24, 24))
        end = write(38, y, texts["labels"][catalog.STATS[key]["label"]], 235)
        if rolls > 1:
            write(end + 6, y, f"+{rolls - 1}", 60, 21, (255, 165, 40))
    return cv2.cvtColor(np.array(image), cv2.COLOR_RGB2BGR)


_readers = {}


@pytest.fixture
def language(request):
    code = request.param
    if not languages.ready(code):
        pytest.skip("its text model is not downloaded")
    model = languages.model_path(code)
    if model not in _readers:
        _readers[model] = Reader(model=model)
    catalog.use_language(code)
    yield code, _readers[model]
    catalog.use_language("en")


@pytest.mark.parametrize("card", CARDS)
@pytest.mark.parametrize("language", catalog.LANGUAGES, indirect=True)
def test_reads_translated_cards(language, card):
    code, reader = language
    record = read_detail(reader, translated(code, card))
    name, slot, main, subs = CARDS[card]
    assert record.accepted, record.problems
    disc = record.disc
    assert (disc.set_name, disc.slot, disc.main_key, [(s.key, s.rolls) for s in disc.substats]) == (name, slot, main, subs)
