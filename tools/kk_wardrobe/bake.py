"""Build the local KK capture player with our Unity 6000.3.10f1 probe profile.
Reads only the user's v002 project and the explicitly named local 1003 card.
No character or derived mesh is stored under version control.
"""
from pathlib import Path
import argparse, hashlib, json, shutil, struct, subprocess, os, sys

HERE = Path(__file__).resolve().parent
JOB = Path(os.environ.get("KK_WARDROBE_DATA") or HERE.parents[2]/"LocalData").resolve()
KIT = Path(os.environ.get("KK_WARDROBE_KIT") or JOB.parent.parent).resolve()
if JOB.is_relative_to(HERE.parents[1]):
    raise ValueError("请将转换缓存保存在 Git 工程之外")
ROOT = JOB / 'KK1003'
KK = KIT / 'tracen_kk_body_wardrobe_0744_v002'
PROJECT = KK / 'UnityProject'
PROFILE = KK.parent / 'tracen_kk_body_wardrobe_0744_v001' / 'UnityProject'
CSC = Path(os.environ.get('KK_UNITY_DATA') or 'C:/Program Files/Unity/Hub/Editor/6000.3.10f1/Editor/Data')
CARD_ID = 'f7910edf73603b151c686ca04043ba46704bf615aab7f94e7922049424318da2'
STANDARD = 'b31ff65d90c23108c6633528b340abc557cb1bb6ffd783ccada70226c9d1b32d'


def sha(p):
    with p.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def sliders(p):
    data = p.read_bytes()
    key = b'shapeValueBody\xdc\x00\x2c'
    assert data.count(key) == 1
    off = data.index(key) + len(key)
    assert all(data[off+i*5] == 0xca for i in range(44))
    return [struct.unpack_from('>f', data, off+1+i*5)[0] for i in range(44)]


def inputs(card, *, card_probe=False):
    standard = KK / 'Input/ill_Default_Female.png'
    assert sha(standard) == STANDARD and sha(card) == CARD_ID
    a, b = sliders(card), sliders(standard)
    assert all(0 <= f <= 1 for f in a)
    if not card_probe:
        assert a == b
    info = dict(variant='1003_09_h00', source=sha(card), default_card=sha(standard),
                sliders=a, identical_control_values=sum(x==y for x,y in zip(a,b)), coordinate=0, top=2, bottom=4)
    ROOT.mkdir(exist_ok=True)
    assert ROOT.resolve().parent == JOB.resolve() and not ROOT.is_junction()
    (ROOT/'Input').mkdir(exist_ok=True)
    dest = ROOT/'Input'/standard.name
    if not dest.exists():
        shutil.copy2(standard, dest)
    assert sha(dest) == STANDARD
    (ROOT/'Input/body.json').write_text(json.dumps(info, indent=2), encoding='utf8')
    (ROOT/'LocalHeads').mkdir(exist_ok=True)
    index = KK/'LocalHeads/looks05.json'
    if not (ROOT/'LocalHeads/looks05.json').exists():
        shutil.copy2(index, ROOT/'LocalHeads/looks05.json')
    assert sha(index)==sha(ROOT/'LocalHeads/looks05.json')
    print('Verified 1003 card and 44 KK body sliders. Native coordinate 0.', flush=True)
    player = ROOT/'ProbePlayer'
    for base in ['ProbePlayer', 'LocalCache']:
        src, dst = KK/base, ROOT/base
        assert not src.is_junction() and not src.is_symlink()
        for p in src.rglob('*'):
            assert not p.is_junction() and not p.is_symlink()
            if not p.is_file():
                continue
            out = dst/p.relative_to(src)
            assert out.resolve().is_relative_to(ROOT.resolve())
            if not out.exists():
                out.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(p, out)
            elif p.name != 'Assembly-CSharp.dll':
                assert out.stat().st_size == p.stat().st_size
    print('Private Unity probe ready', player, flush=True)


def stage_school():
    # Copy only the verified clothing block. The real card and MOD remain read-only.
    source = KK/'Input/School01'
    meta = json.loads((source/'source.json').read_text('utf-8-sig'))
    assert meta['cardSHA256'] == CARD_ID and sha(Path(meta['source'])) == CARD_ID
    assert sha(Path(meta['mod']['file'])) == meta['mod']['archiveSHA256']
    data = (source/'clothes.msgpack').read_bytes()
    start = meta['clothingOffset']
    assert Path(meta['source']).read_bytes()[start:start+len(data)] == data
    assert hashlib.sha256(data).hexdigest() == meta['clothingSHA256']
    folder = ROOT/'Input/School01'
    folder.mkdir(exist_ok=True)
    target = folder/'clothes.msgpack'
    if not target.exists():
        target.write_bytes(data)
    assert target.read_bytes() == data


def build(*, slot_probe=False, card_probe=False):
    if card_probe and not slot_probe:
        raise ValueError("The card adapter uses the slot exporter")
    out = ROOT/'Compiler'
    out.mkdir(exist_ok=True)
    src = PROJECT/'Assets/Scripts/BodyPort/PortBootstrap.cs'
    text = src.read_text('utf-8-sig')
    before = 'SchoolCoordinate744.Install();'
    assert text.count(before) == 1 and text.count('gameObject.AddComponent<CampusGame>();') == 1
    entry = 'RunCard' if card_probe else 'RunSlots' if slot_probe else 'Run'
    text = text.replace(before, 'StudentCapture1003.'+entry+'();')
    text = text.replace('gameObject.AddComponent<CampusGame>();', 'Application.Quit(0);')
    if card_probe:
        # The isolated assembler loads the verified body block directly.
        # The default host card only provides the required KK controller.
        text = text.replace('sourceId=StandardHash;', 'sourceId=SchoolCoordinate744.Source;')
    else:
        text = text.replace('staged.LoadOnStart=false;', '''staged.LoadOnStart=false;
                staged.BodySliders=StudentCapture1003.ReadSliders(path);''')
    patched = out / src.name
    patched.write_text(text, encoding='utf8')
    args = []
    inputs = []
    dll = out/'Assembly-CSharp.dll'
    for line in (KK/'Tools/probe/compile.rsp').read_text('utf-8-sig').splitlines():
        if line.startswith('-out:'):
            line = '-out:"'+dll.as_posix()+'"'
        if line.startswith('-refout:'):
            continue
        if line.startswith('"') and line.endswith('.cs"'):
            p = Path(line.strip('"'))
            assert p.is_file() and p.resolve().is_relative_to(PROJECT.resolve()), p
            inputs.append(p)
            if p.name == src.name:
                line = '"'+patched.as_posix()+'"'
            elif slot_probe and p.name in ('ChaListControl.cs', 'SchoolCoordinate744.cs', 'ChaControl.cs'):
                # These small adapter points exist only in the private export player.
                edited = p.read_text('utf-8-sig')
                if p.name == 'ChaListControl.cs':
                    anchor = 'internal void InstallSchool744('
                    inserted = '''internal void InstallSlotItem(ListInfoBase row)
    {
        var table = dictListInfo[(ChaListDefine.CategoryNo)row.Category];
        if (table.ContainsKey(row.Id)) throw new System.IO.InvalidDataException("Conflicting clothing ID");
        table.Add(row.Id, row);
    }
    '''
                elif p.name == 'ChaControl.cs':
                    anchor = 'aaWeightsBody.AssignedWeightsAndSetBounds(newObj, "cf_j_root", bounds, trfRootBone);'
                    # Original multipart tops can contain extra emblem bones, too.
                    inserted = 'Tracen.Gameplay.World.SlotBones.Assign(newObj, aaWeightsBody, bounds, trfRootBone);'
                else:
                    anchor = 'internal static bool Has(string ab)'
                    inserted = '''internal static void InstallSlotBundle(string name, byte[] bytes)
        {
            if (data.TryGetValue(name, out var old)) {
                if (!old.SequenceEqual(bytes)) throw new InvalidDataException("Conflicting bundle " + name);
                return;
            }
            data.Add(name, bytes);
        }
        '''
                assert edited.count(anchor) == 1
                target = out / p.name
                replacement = inserted if p.name == 'ChaControl.cs' else inserted + anchor
                target.write_text(edited.replace(anchor, replacement), encoding='utf8')
                line = '"'+target.as_posix()+'"'
            if card_probe:
                from card1003.adapter import adapt_source
                line = adapt_source(p.name, line, out)
        args.append(line)
    assert src in inputs and sum(a.startswith('-out:') for a in args)==1
    args.append('"'+(HERE/'Capture.cs').as_posix()+'"')
    if slot_probe:
        args.append('"'+(HERE/'converter/SlotCapture.cs').as_posix()+'"')
        args.append('-define:KK_SLOTS')
    if card_probe:
        args.append('"'+(HERE/'card1003/CardCapture.cs').as_posix()+'"')
    response = out/'compile.rsp'
    response.write_text('\n'.join(args)+'\n',encoding='utf8')
    cmd = [CSC/'NetCoreRuntime/dotnet.exe',CSC/'DotNetSdkRoslyn/csc.dll','@'+str(response)]
    proc = subprocess.run(cmd, cwd=PROFILE, capture_output=True)
    log = (proc.stdout+proc.stderr).decode('utf8','replace')
    (out/'build.log').write_text(log,encoding='utf8')
    print('\n'.join(t for t in log.splitlines() if 'warning' not in t or 'Capture.cs' in t)[:4500])
    if proc.returncode:
        sys.exit(proc.returncode)
    dest = ROOT/'ProbePlayer/CampusTrainer146_Data/Managed/Assembly-CSharp.dll'
    assert dest.resolve().is_relative_to(ROOT.resolve()) and not dest.samefile(KK/'ProbePlayer'/dest.relative_to(ROOT/'ProbePlayer'))
    temp = dest.with_suffix('.tmp')
    shutil.copy2(dll, temp)
    os.replace(temp, dest)
    assert sha(dll)==sha(dest)
    print('Capture DLL',sha(dll),len(inputs),'sources, original player untouched.')


if __name__ == '__main__':
    cli=argparse.ArgumentParser()
    cli.add_argument('--card',type=Path)
    cli.add_argument('--stage-only',action='store_true')
    cli.add_argument('--wardrobe',action='store_true')
    a=cli.parse_args()
    if a.card:
        inputs(a.card)
    if a.wardrobe:
        stage_school()
    if not a.stage_only:
        build()
