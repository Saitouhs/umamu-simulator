"""Optional developer regression against independent Unity single-control samples.

The application and its build never import this module or use the reference file.
"""
import argparse
import json
from pathlib import Path
import sys

import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from measure import sample
from portable.fit import base_rig
from portable.prefab import bundle
from portable.shape import deform


def validate(install, calibration):
    root = install/"abdata"
    catalog = dict(bundle(root/"list/customshape.unity3d").text_assets())["cf_custombody"]
    rig = base_rig(bundle(root/"chara/oo_base.unity3d"),catalog)
    names,_,_,rest,measured,values,steps = sample(calibration)
    # Four scene wrappers and any extra MOD joints are outside the install's body.
    selected = rig["kk_names"][4:]
    reference = [names.index(n) for n in selected]
    assert len(reference)==267 and steps==20 and len(values)==44
    raw = dict(zip(rig["kk_names"],rig["local"],strict=True))
    base = deform(raw,rig["tracks"],values)

    def difference(trs, target):
        rows = np.asarray([trs[n] for n in selected])
        other = target[reference]
        rows[np.sum(rows[:,3:7]*other[:,3:7],axis=1)<0,3:7] *= -1
        return float(np.max(np.abs(rows-other)))

    origin = difference(base,rest)
    assert origin<2.e-6, origin
    results = []
    for index in range(44):
        peak = 0.
        for j in range(steps+1):
            modified = list(values)
            modified[index] = j/steps
            pose = deform(base,rig["tracks"],modified,last_changed=index)
            peak = max(peak,difference(pose,measured[index,j]))
        assert peak<2.e-6, (index,peak)
        results.append(peak)
    return dict(controls=44,samples=44*(steps+1),bones=len(selected),baseline=origin,
                max_error=max(results),errors=results)


if __name__=="__main__":
    if not __debug__:
        raise SystemExit("Run validation with assertions enabled")
    cli = argparse.ArgumentParser()
    for arg in ("kk-root","calibration","output"):
        cli.add_argument("--"+arg,type=Path,required=True)
    opts = cli.parse_args()
    result = validate(opts.kk_root,opts.calibration)
    opts.output.write_text(json.dumps(result,indent=2),encoding="utf8")
    print(result["samples"],result["max_error"])
