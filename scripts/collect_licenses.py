"""Copy the licence files of every bundled package into one folder."""
import shutil
import sys
from importlib.metadata import distribution
from pathlib import Path

target = Path(sys.argv[1])
target.mkdir(parents=True, exist_ok=True)
for name in ("rapidocr-onnxruntime", "onnxruntime", "opencv-python", "numpy", "pillow", "mss", "shapely", "pyclipper",
             "PyYAML", "six", "protobuf", "flatbuffers", "packaging", "tqdm",
             "pywebview", "pythonnet", "clr_loader", "bottle", "proxy_tools", "typing_extensions", "cffi", "pycparser"):
    dist = distribution(name)
    files = [f for f in dist.files or [] if any(w in f.name.upper() for w in ("LICEN", "NOTICE", "COPYING"))]
    for i, file in enumerate(files):
        shutil.copy(dist.locate_file(file), target / f"{name}{'' if i == 0 else f'-{i}'}-{file.name}")
    if not files:
        text = dist.metadata.get("License-Expression") or dist.metadata.get("License") or "see project page"
        (target / f"{name}.txt").write_text(f"{name} {dist.version}\nLicence: {text}\n", encoding="utf-8")
for file in (Path(__file__).resolve().parents[1] / "licenses_extra").iterdir():
    shutil.copy(file, target)
python = Path(sys.base_prefix) / "LICENSE.txt"
if python.exists():
    shutil.copy(python, target / "python-LICENSE.txt")
