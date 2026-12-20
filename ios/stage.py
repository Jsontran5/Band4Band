"""Stage only tracked backend code and the Vite build from a clean checkout."""
from pathlib import Path
import shutil
import subprocess

ios = Path(__file__).resolve().parent
root = ios.parent
stage = ios / "stage"
stage.mkdir()  # Refuse to mix files from previous builds.
files = subprocess.check_output(
    ["git", "ls-files", "--", "finance/*.py", "finance/schema.sql"],
    cwd=root, text=True,
).splitlines()
(stage / "finance").mkdir()
for name in files:
    shutil.copyfile(root / name, stage / name)
(stage / "finance/__init__.py").touch()
(stage / "dist/assets").mkdir(parents=True)
shutil.copyfile(root / "dist/index.html", stage / "dist/index.html")
for asset in (root / "dist/assets").iterdir():
    if asset.suffix in {".js", ".css", ".woff2"}:
        shutil.copyfile(asset, stage / "dist/assets" / asset.name)
