"""Stage only tracked backend code and the Vite build from a clean checkout."""
from pathlib import Path
import shutil
import subprocess

ios = Path(__file__).resolve().parent
root = ios.parent
stage = ios / "stage"
stage.mkdir()
files = subprocess.check_output(
    ["git", "ls-files", "--", "finance/*.py", "finance/schema.sql"],
    cwd=root, text=True,
).splitlines()
(stage / "finance").mkdir()
for name in files:
    shutil.copyfile(root / name, stage / name)
(stage / "finance/__init__.py").touch()
(stage / "dist/assets").mkdir(parents=True)
html = (root / "dist/index.html").read_text(encoding="utf-8")
(stage / "dist/index.html").write_text(
    html.replace("<head>", '<head><meta name="band4band-ios" content="demo">'),
    encoding="utf-8",
)
for asset in (root / "dist/assets").iterdir():
    if asset.suffix in {".js", ".css", ".woff2"}:
        shutil.copyfile(asset, stage / "dist/assets" / asset.name)
