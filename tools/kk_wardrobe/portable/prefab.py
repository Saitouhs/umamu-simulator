"""Read-only access to the parts of Koikatu prefabs used for fitting."""
import struct

from .assets import Archive, Mesh
from .card import require


def bundle(path):
    require(path.is_file() and 0 < path.stat().st_size <= 768 << 20, "缺少 KK 资源或大小异常：" + path.name)
    return Archive(path.read_bytes(), local=True)


def pointer(f):
    group, path = f.read("<iq")
    require(not group, "不支持外部预制体引用")
    return path


def pointers(f):
    pairs = struct.iter_unpack("<iq", f.array(12, 10000))
    return [path if not group else 0 for group,path in pairs]


class Prefab:
    def __init__(self, archive):
        self.book = archive
        self.objects = {}
        self.nodes = {}

    def obj(self, game):
        if game not in self.objects:
            row = self.book.entry(game, 1)
            parts = pointers(row)
            row.u()
            self.objects[game] = (row.string(), parts)
        return self.objects[game]

    def node(self, transform):
        if transform not in self.nodes:
            row = self.book.entry(transform,4)
            game = pointer(row)
            rot = row.read("<4f")
            pos = row.read("<3f")
            scale = row.read("<3f")
            children = pointers(row)
            parent = pointer(row)
            self.nodes[transform] = (self.obj(game)[0], parent, list(pos+rot+scale), children)
        return self.nodes[transform]

    def root(self, name):
        matches = []
        for game in self.book.groups.get(1, ()):
            label, parts = self.obj(game)
            if label == name and parts and not self.node(parts[0])[1]:
                matches.append(parts[0])
        require(len(matches)==1, "找不到唯一的 KK 高精度预制体 " + name)
        return matches[0]

    def branch(self, root):
        nodes = {}
        todo = [root]
        while todo:
            t = todo.pop()
            require(t not in nodes and len(nodes)<5000, "KK 预制体层次异常")
            node = self.node(t)
            nodes[t] = node
            todo.extend(reversed(node[3]))
        return nodes

    def skins(self):
        for id_ in self.book.groups.get(137, ()):
            row = self.book.entry(id_,137)
            game = pointer(row)
            row.take(44)
            materials = pointers(row)
            row.take(56)
            mesh = pointer(row)
            bones = pointers(row)
            if mesh:
                yield game, mesh, bones, materials

    def renderer(self, name, count=None, root=None):
        members = self.branch(self.root(root)) if root else None
        matches = []
        for game, mesh_id, bones, materials in self.skins():
            if self.obj(game)[0]!=name:
                continue
            if members is not None and self.obj(game)[1][0] not in members:
                continue
            mesh = Mesh(self.book.entry(mesh_id,43).buf)
            if count is None or mesh.count == count:
                matches.append((mesh,bones,materials))
        require(len(matches)==1, "未找到对应版本的唯一高精度部件 " + name)
        mesh,bones,materials = matches[0]
        # Some KK renderers also enumerate unused helper chains after the
        # bind poses. Never discard an index referenced by a vertex.
        require(0 < len(mesh.bind) <= len(bones), "骨骼绑定条目数不匹配 " + name)
        require(all(max(joints)<len(mesh.bind) for _,_,_,joints,_ in mesh.points()),
                "顶点引用不存在的骨骼 " + name)
        return mesh, bones[:len(mesh.bind)], materials


    def renderers(self, root, *, hide_unassigned=False):
        """Enumerate components inside only the requested high-poly asset."""
        for node,(label,_,_,_) in self.branch(root).items():
            game = pointer(self.book.entry(node,4))
            components = self.obj(game)[1]
            mesh = None
            for c in components:
                kind = self.book.records.get(c,(0,))[0]
                if kind==33:
                    row = self.book.entry(c,33)
                    pointer(row)
                    mesh = pointer(row)
            for c in components:
                kind = self.book.records.get(c,(0,))[0]
                if kind not in (23,137):
                    continue
                row = self.book.entry(c,kind)
                pointer(row)
                row.take(44)
                pairs = list(struct.iter_unpack("<iq", row.array(12,10000)))
                # An explicit null material is used for invisible layers. Keep
                # external references distinct from such deliberate spacers.
                if hide_unassigned and not any(group or path for group,path in pairs):
                    continue
                materials = [path if not group else 0 for group,path in pairs]
                bones = []
                if kind==137:
                    row.take(56)
                    mesh = pointer(row)
                    bones = pointers(row)
                if mesh and materials:
                    yield label,node,mesh,bones,materials

    def material(self, key):
        if not key or key not in self.book.records:
            return dict(name="",textures={},colors={},values={})
        row = self.book.entry(key,21)
        name = row.string()
        row.take(12)
        row.string()
        row.take(12)
        def fields():
            n = row.u()
            require(n<=4096, "材质字段过多")
            return range(n)
        for _ in fields():
            row.string()
            row.string()
        for _ in fields():
            row.string()
        textures = {}
        for _ in fields():
            slot = row.string()
            ext,tid = row.read("<iq")
            transform = row.read("<4f")
            if not ext and tid in self.book.records and self.book.records[tid][0]==28:
                textures[slot]=(self.book.entry(tid,28).string(),tid,transform)
        values = {row.string():row.read("<f")[0] for _ in fields()}
        colors = {row.string():row.read("<4f") for _ in fields()}
        return dict(name=name,textures=textures,values=values,colors=colors)
