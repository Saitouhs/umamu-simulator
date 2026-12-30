"""Run an extracted Windows build on any number of local KK cards.

The supplied KK installation is read-only. Separate this acceptance test's
output and profile from the user's regular cache. See docs/kk-wardrobe.md.
"""
import argparse
import json
from pathlib import Path
import shutil
import subprocess

from clean_checks import AUDIT, clean_environment, extract, read, sha


def inspect(row, card):
    path = Path(row["path"])
    receipt = read(path/"receipt.json")
    desc = receipt["info"]
    assets = receipt["assets"]
    assert row["card"] == sha(card) == desc["card_sha256"]
    assert row["library"]["sha256"] == receipt["library_sha256"]
    assert desc["shape"]["controls"] == len(desc["sliders"]) == 44
    assert desc["sex"] in (0, 1)
    assert assets["bones"] > 0 and assets["body"]["vertices"] > 0
    assert row["mods"] == len(desc["mods"])
    assert row["actor"] == desc["actor"]
    assert row["revision"] == assets["revision"]
    directory = path/"slots"/row["revision"]
    catalog = read(directory/"catalog.json")
    assert sha(directory/"catalog.json")[:16] == row["revision"]
    assert sha(path/read(path/"head.json")["asset"]) == row["head"]
    assert len(catalog["slots"]) == 9
    assert len(catalog["presets"]) == len(desc["coordinates"]) + 1 == row["presets"]
    assert len(catalog["items"]) == row["items"]
    assert len(catalog["accessories"]) == row["accessories"]
    uniform = catalog["presets"][0]
    if uniform["extras"]:
        origin = uniform["hair_coordinate"]
        assert 0 <= origin < len(desc["coordinates"])
        source = catalog["presets"][origin+1]
        assert source["coordinate"] == origin
        assert len(set(uniform["extras"])) == len(uniform["extras"])
        assert set(uniform["extras"]) <= set(source["extras"])
        assert not uniform["hide_hair"] or source["hide_hair"]
    for preset, coordinate in zip(catalog["presets"][1:], desc["coordinates"], strict=True):
        assert preset["ids"] == coordinate["ids"] and preset["block"] == coordinate["sha256"]
        assert len(preset["items"]) == 9 and all(k in catalog["items"] for k in preset["items"])
        assert all(k in catalog["accessories"] for k in preset["extras"])
    for name, digest in receipt["files"].items():
        item = (path/name).resolve()
        assert item.is_relative_to(path) and sha(item) == digest
    for mesh in [catalog["body"], *catalog["items"].values(), *catalog["accessories"].values()]:
        assert sha(directory/mesh["file"]) == mesh["sha256"]


def run(args):
    root = args.work.resolve()
    kk = args.kk_root.resolve()
    assert not root.is_relative_to(kk) and not root.exists()
    assert (kk/"abdata").is_dir()
    app = extract(args.zip.resolve(), root/"重新解压 portable")
    env = clean_environment(root)
    exe = app/"Runtime/python.exe"
    records = []

    def launch(png, audit, expect_missing):
        token = "%016x" % (1+len(records))
        cmd = [exe, "-I", "-B", "-X", "utf8"]
        cmd += (["-c", AUDIT, root, kk/"abdata", kk/"mods"] if audit else ["-m", "portable"])
        cmd += ["--kk-root", kk, "--card", png, "--audit", "--ticket", token]
        proc = subprocess.run(cmd, env=env, cwd=root, capture_output=True, timeout=args.timeout)
        status = app/"Data/Status"/(token+".json")
        assert status.is_file(), proc.stderr.decode("utf8","replace")[-1800:]
        row = read(status)
        assert row["ticket"] == token
        if expect_missing:
            assert proc.returncode == 2 and row["state"] == "error", row
            assert row["code"] == "missing_mods" and row["missing"]
            assert all(x["guid"] and x["status"] in ("missing","version","incompatible")
                       for x in row["missing"])
            assert "path" not in row
        else:
            assert proc.returncode == 0 and row["state"] == "ready", row
            runtime = row.pop("runtime")
            assert not runtime["outside"] and all(runtime["flags"].values())
            assert all(Path(p).is_relative_to(app/"Runtime") for p in runtime["paths"])
            assert Path(runtime["executable"]) == exe
            assert Path(row["path"]).parent == app/"Data/Packages"
            inspect(row, png)
        records.append(row)
        print(png.stem, row["state"], row.get("cache",""), row.get("mods",""),
              row.get("seconds",""), flush=True)
        return row

    for i, original in enumerate(args.cards + args.expect_missing):
        digest = sha(original)
        card = root/f"卡片 {i+1}.png"
        shutil.copyfile(original, card)
        missing = i >= len(args.cards)
        first = launch(card, True, missing)
        if not missing:
            if i == 0:
                assert first["cache"] == first["library"]["cache"] == "built"
            warm = launch(card, False, False)
            assert warm["cache"] == warm["library"]["cache"] == "hit"
            assert warm["id"] == first["id"] and warm["head"] == first["head"]
        assert sha(original) == sha(card) == digest
    result = dict(archive=sha(args.zip), isolated=True, inputs_unchanged=True, checks=records)
    (root/"checks.json").write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf8")


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Run with assertions enabled")
    cli = argparse.ArgumentParser()
    cli.add_argument("--zip", type=Path, required=True)
    cli.add_argument("--work", type=Path, required=True, help="A new, empty output location")
    cli.add_argument("--kk-root", type=Path, required=True)
    cli.add_argument("--cards", type=Path, nargs="+", required=True)
    cli.add_argument("--expect-missing", type=Path, nargs="*", default=[])
    cli.add_argument("--timeout", type=int, default=900, help="Seconds per conversion (default 900)")
    args = cli.parse_args()
    if args.timeout <= 0:
        cli.error("--timeout must be positive")
    run(args)
