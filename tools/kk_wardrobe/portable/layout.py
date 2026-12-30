"""Translate KK joint names to the host's pose controller and add hand mounts."""
import re

PANELS = ("F","FR","R","BR","B","BL","L","FL")


def gltf_layout(record):
    joints = record["joints"]
    names = [j["name"] for j in joints]
    parent = [j["parent"] for j in joints]
    assert len(names)==len(set(names))
    assert names[record["mount"]]=="cf_s_head"
    # KK has two branches off cf_j_hips. The campus solver expects the pelvis
    # below the waist, with the leg roots independent of all spine channels.
    # Reparent in model space. Keep each deformer's original rest point.
    hip = names.index("cf_j_waist02")
    waist = names.index("cf_j_waist01")
    center = names.index("cf_j_hips")
    assert parent[hip] == waist and parent[waist] == center
    parent[hip], parent[waist], parent[center] = parent[center], hip, waist
    parent[names.index("cf_d_sk_top")] = hip
    # School01 supplies its own ten authored panel chains. Keep the unused KK
    # controls under their original names so they never shadow an active chain.
    custom_skirt = "sp_skirt" in names
    if custom_skirt:
        parent[names.index("sp_skirt")] = hip
    aliases = {"cf_j_waist02": "Hip", "cf_j_waist01": "Waist",
               "cf_j_spine01": "Spine", "cf_j_spine03": "Chest",
               "cf_j_neck": "Neck", "cf_j_head": "Head",
               names[0]: "KKRoot", names[1]: "KKCoordinates"}
    limbs = {"shoulder": "Shoulder", "arm00": "Arm", "forearm01": "Elbow", "hand": "Wrist",
             "thigh00": "Thigh", "leg01": "Knee", "leg03": "Ankle", "toes": "Toe"}
    for side in ("L", "R"):
        for src, dest in limbs.items():
            aliases[f"cf_j_{src}_{side}"] = dest+"_"+side
        for finger in ("thumb", "index", "middle", "ring", "little"):
            dest = "Pinky" if finger == "little" else finger.title()
            for i in range(1, 4):
                aliases[f"cf_j_{finger}{i:02d}_{side}"] = f"{dest}_{i:02d}_{side}"
        wrist = names.index("cf_j_hand_"+side)
        parent.append(wrist)
        names.append("Hand_Attach_"+side)
    for name in names:
        match = re.fullmatch(r"cf_j_sk_(\d\d)_(\d\d)", name)
        if match and not custom_skirt:
            panel, depth = match.groups()
            aliases[name] = f"Sp_Hi_MSkirt0_{PANELS[int(panel)]}_{depth}"
    assert aliases.keys() <= set(names)
    names = [aliases.get(n, n) for n in names]
    assert len(set(names)) == len(names) and parent.count(-1) == 1
    return names, parent, aliases
