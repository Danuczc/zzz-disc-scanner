# Third-party notices

No code, models or images from samsaq/ZZZ-Scanner are used. That repository declares no licence; it was read only to
learn the field names of its JSON output.

| Component | Use | Licence |
|---|---|---|
| RapidOCR (rapidocr-onnxruntime) and its PP-OCRv4 models from PaddleOCR | text recognition | Apache-2.0 |
| PP-OCRv5 text models from PaddleOCR, in RapidOCR's ONNX format; downloaded on request, not bundled | other languages | Apache-2.0 |
| ONNX Runtime | runs the models | MIT |
| OpenCV, NumPy, Pillow, mss | images and screen capture | Apache-2.0, BSD-3-Clause, MIT-CMU, MIT |
| ViGEmClient.dll (Nefarius), taken from the MIT-licensed vgamepad 0.2.0 package | talks to the virtual controller driver | MIT |
| pywebview, with Microsoft's WebView2 loader and .NET libraries | the app window | BSD-3-Clause; Microsoft WebView2 SDK licence |
| pythonnet, clr_loader, bottle, proxy_tools, cffi, pycparser, typing_extensions | used by pywebview | MIT, MIT, MIT, BSD, MIT, BSD, PSF |
| Figtree | the app's typeface | OFL-1.1 |
| Python, PyInstaller bootloader | packaged runtime | PSF, GPL with bootloader exception |

Full texts are in the `licenses` folder of the packaged app. The ViGEmBus driver (BSD-3-Clause) is not bundled.

Set names, optimizer keys and roll sizes are facts checked against frzyc/genshin-optimizer (MIT) and
Ch3rryTea/Ch3rryScannerZZZ (Apache-2.0); the commits are listed in `data/sets.json`.
Translated set, stat and agent names come from the game by way of EnkaNetwork/API-docs. The accuracy check uses the public
Enka.Network API. This project is not affiliated with Enka.Network or FAE.

Zenless Zone Zero is a trademark of HoYoverse. This project is not affiliated with it. The images in `tests/fixtures`,
the disc pictures in `scripts/demo_discs` and the discs seen in `docs` come from the game and belong to HoYoverse; the MIT
licence of this project does not cover them. They are not part of the packaged app, which cuts the disc pictures it shows
from the screenshots it takes on your own PC.
