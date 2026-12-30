"""Minimal compile-time adapters for the private card player, never the KK game."""
from pathlib import Path
import re

ROOT = "M1Prototype.KoikatsuNative.KoikatsuNativeResources.DesktopDefaultRoot"
WORLD = "Tracen.Gameplay.World.StudentCapture1003"
PATCHES = {
    "KoikatsuNativeResources.cs": [
        (r'public const string DesktopDefaultRoot = @"[^"]+";',
         'public static string DesktopDefaultRoot => System.Environment.GetEnvironmentVariable("KK_ABDATA") '
         '?? throw new InvalidDataException("Missing KK directory");')],
    "KoikatsuNativeAssembler.cs": [
        (r'// A local optional card supplies[^\n]+\n\s*// No external card identity[^\n]+',
         '// The body-only MessagePack block has been verified against this card.\n'
         '                file.custom.body = '+WORLD+'.CardBody();')],
    "LocalKkLibrary.cs": [
        # The V028 motion table validates the original metadata. Only register
        # the actual 1003 zipmod. Never require a separate 1019 or 1047 archive.
        (r'Register\(Data\);',
         'Data.movement.path=Path.Combine('+ROOT+',"action/animator/00.unity3d");'),
        (r'foreach\(var m in rule\.masks\)Wearable\(m\.bundle,null\);',
         'foreach(var m in rule.masks) { m.bundle.path=Path.Combine('+ROOT+',m.ab); Wearable(m.bundle,null); }')],
    "ChaControl.cs": [
        (r'string assetBundleName7 = "chara/oo_base\.unity3d";',
         'string assetBundleName7 = '+WORLD+'.CardBodyBundle();')],
    "NativeWardrobe744.cs": [
        (r'Body\.sharedMesh\.vertexCount==8302', 'Body.sharedMesh.vertexCount==9161'),
        (r'Body\.sharedMesh\.vertexCount!=8302','Body.sharedMesh.vertexCount!=9161')],
    "ActorPreview.cs": [
        # The previous campus rescales actors to a cast height. A card export
        # must preserve KK's evaluated proportions and height in model space.
        (r'Stature05\.Apply\(actor,externalHead,uniform\.Shoes\);','actor.SampleDesk(0,0,0);')],
    "SchoolCoordinate744.cs": [
        (r'if\(data\.Count!=0\)return;', 'if(data.ContainsKey(Model))return;'),
        (r'var game=Path\.GetFullPath\([^\n]+\n\s*var path=Path\.Combine\(game,[^\n]+',
         'var path=Path.Combine(Path.GetDirectoryName(input),"source.zipmod");')],
    "Looks05.cs": [
        (r'Path\.Combine\(Folder,"looks05.json"\)', 'Path.Combine(Folder,"card1003.json")')],
}


def adapt_source(name, line, out):
    if name not in PATCHES:
        return line
    source = Path(line.strip('"')).read_text("utf-8-sig")
    for match, replacement in PATCHES[name]:
        source, count = re.subn(match, lambda _:replacement, source)
        if count != 1:
            raise RuntimeError("独立导出器版本有变化，不能安全应用 " + name)
    file = out / name
    file.write_text(source, encoding="utf8")
    return '"'+file.as_posix()+'"'
