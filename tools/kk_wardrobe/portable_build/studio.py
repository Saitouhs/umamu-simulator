"""Assemble only the preview scene and its script dependencies."""
from pathlib import Path
import sys
import shutil

TOOLS = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(TOOLS))
from export_studio import GAME_FILES,WARDROBE,ROOT,PROJECT


def make_studio(out, tests=False):
    out = Path(out).resolve()
    if out.is_relative_to(ROOT):
        raise ValueError("Keep the viewer outside the source checkout")
    for relative in [*GAME_FILES,*("game/wardrobe/"+name for name in WARDROBE)]:
        if relative.startswith("game/tests/") and not tests:
            continue
        src = ROOT/relative
        assert src.is_file() and src.resolve()==src
        path = out/relative
        path.parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(src,path)
    conf = PROJECT.replace("Tracen Academy","KK Wardrobe Portable").replace(
        "window/size/viewport_height=720","window/size/viewport_width=1280\nwindow/size/viewport_height=720")
    (out/"project.godot").write_text(conf,encoding="utf8",newline="\n")


if __name__=="__main__":
    make_studio(sys.argv[1],"--tests" in sys.argv)
