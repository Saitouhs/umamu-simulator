"""Supported MOD release identities. All geometry, bone poses and maps come from disk."""
from .schema import GENERIC, GRAFT, SCHOOL

PAIR_03 = "saitou.umapair.collection.1003.28bd5b95513e.native0_48_0"
PAIR_19 = "saitou.umapair.collection.1019.c82161760353.native0_50_0"

RELEASES = {
    PAIR_03: ("1003 头发、脸和双眼", "0.48.0", 9211262,
              "5651df9717ad947f73f624269fddd53c0f721302d2c233068441c8f8079c6b26"),
    PAIR_19: ("1019 头发、脸、双眼和身体", "0.50.0", 24706326,
              "91ad9157b5fa05d08422363bfa9e9aa78240e9bdac5dde54d47bf1aa53069cc3"),
    GRAFT: ("1003 身体和颈部", "1.0.0", 4477233,
            "bb76ef1dc644106cfe80588ed8fded2b6d4268f6a4d8cb9bea3cfecc872f900b"),
    SCHOOL: ("特雷森校服（校内）", "1.0", 1957118,
             "0ef06617f437586a9b058571314a8fe40e652cb6c67f52e4ae1a604ca3642537"),
}


def identities():
    def parts(actor, ids):
        return dict(actor=actor,rows={k:dict(listId=i) for k,i in zip(("face","hair","left","right"),ids)})
    return dict(
        profiles={PAIR_03:parts("1003_09_h00",(1301853986,1466082645,1388061477,1202635151)),
                  PAIR_19:parts("1019_09_h00",(1200536330,1301099343,1414881828,1369594412))},
        bodies={GENERIC:dict(owner="head"),GRAFT+".body":dict(owner=GRAFT)},
        releases={k:dict(label=name,version=v,bytes=n,sha256=h) for k,(name,v,n,h) in RELEASES.items()},
        school=dict(id=77302102))
