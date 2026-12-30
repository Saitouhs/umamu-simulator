"""Build a small source project in a new directory, with no game art or local data."""
from __future__ import annotations

import argparse
import shutil
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
GAME_FILES = (
    "game/runner/runner-control.gd",
    "game/runner/pose/runner-clip.gd",
    "game/runner/pose/runner-pose.gd",
    "game/runner/pose/runner-tail.gd",
    "game/runner/pose/runner-skirt.gd",
    "game/runner/pose/ground-playback.gd",
    "game/runner/pose/stride-blend.gd",
    "game/ui/meet-theme.gd",
    "game/tests/wardrobe/check-wardrobe.gd",
)
WARDROBE = (
    "room.tscn", "room.gd", "widgets.gd", "actor.gd", "paint.gd",
    "ink.gdshader", "surface.gdshader", "slots/detail_view.gd", "slots/fitting.gd",
    "slots/hem.gd", "slots/library.gd", "slots/panel.gd",
)
CONVERTER = (
    "bake.py", "Capture.cs", "convert.py", "desktop.py", "package.py", "read_card.py",
    "converter/SlotCapture.cs", "converter/listing.py", "converter/assemble.py",
    "card1003/reader.py", "card1003/pack.py", "card1003/cache.py",
    "card1003/adapter.py", "card1003/CardCapture.cs", "card1003/capture.py",
    "start.cmd",
)

PROJECT = """config_version=5

[application]

config/name="Tracen Academy"
run/main_scene="res://game/wardrobe/room.tscn"
config/features=PackedStringArray("4.7", "Forward Plus")

[display]

window/size/viewport_height=720
window/stretch/mode="canvas_items"
"""


def export(dest: Path) -> None:
    dest = dest.resolve()
    if dest.exists() or dest.is_relative_to(ROOT):
        raise ValueError("Choose a new directory outside the source project")
    dest.parent.mkdir(parents=True, exist_ok=True)
    files = [*GAME_FILES, *("game/wardrobe/" + name for name in WARDROBE),
             *("tools/kk_wardrobe/" + name for name in CONVERTER)]
    with tempfile.TemporaryDirectory(dir=dest.parent, prefix="wardrobe-") as temp:
        project = Path(temp) / "Studio"
        for relative in files:
            src = ROOT / relative
            if not src.is_file() or src.resolve() != src:
                raise ValueError(f"Missing or linked source: {relative}")
            target = project / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, target)
        (project / "project.godot").write_text(PROJECT, encoding="utf-8", newline="\n")
        (project / ".gitignore").write_text(".godot/\n__pycache__/\n*.pyc\n", encoding="utf-8")
        project.rename(dest)
    print(f"Studio ready: {dest} ({len(files)} source files)")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    export(parser.parse_args().directory)
