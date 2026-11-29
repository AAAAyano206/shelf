"""感知哈希与重复分组：先按内容精确分组，再按 dHash 找「看起来一样」的。"""

from __future__ import annotations

from typing import Dict, Iterable, List, Sequence

BITS = 64
CHUNKS = 4
CHUNK_BITS = BITS // CHUNKS  # 16


def hamming(a: int, b: int) -> int:
    return bin(a ^ b).count("1")


def to_int(value: object) -> int:
    if isinstance(value, int):
        return value
    text = str(value or "").strip()
    if not text:
        return 0
    try:
        return int(text, 16)
    except ValueError:
        return 0


def dhash(image) -> str:
    """9x8 灰度差分哈希，返回 16 位十六进制。"""
    from PIL import Image

    small = image.convert("L").resize((9, 8), Image.LANCZOS)
    pixels = list(small.getdata())
    bits = 0
    for row in range(8):
        for column in range(8):
            left = pixels[row * 9 + column]
            right = pixels[row * 9 + column + 1]
            bits = (bits << 1) | (1 if left > right else 0)
    return "%016x" % bits


class _Union:
    def __init__(self) -> None:
        self.parent: Dict[int, int] = {}

    def find(self, item: int) -> int:
        self.parent.setdefault(item, item)
        while self.parent[item] != item:
            self.parent[item] = self.parent[self.parent[item]]
            item = self.parent[item]
        return item

    def union(self, a: int, b: int) -> None:
        root_a, root_b = self.find(a), self.find(b)
        if root_a != root_b:
            self.parent[root_b] = root_a

    def groups(self) -> List[List[int]]:
        buckets: Dict[int, List[int]] = {}
        for item in list(self.parent):
            buckets.setdefault(self.find(item), []).append(item)
        return [sorted(members) for members in buckets.values() if len(members) > 1]


def _candidates(entries: Sequence[Dict[str, object]]) -> Iterable[tuple]:
    """多索引哈希：把 64 位切成 4 段，只比较至少有一段相同的照片。"""
    buckets: Dict[tuple, List[int]] = {}
    for index, entry in enumerate(entries):
        value = to_int(entry.get("dhash"))
        if not value:
            continue
        for chunk in range(CHUNKS):
            key = (chunk, (value >> (chunk * CHUNK_BITS)) & ((1 << CHUNK_BITS) - 1))
            buckets.setdefault(key, []).append(index)
    seen = set()
    for members in buckets.values():
        for i in range(len(members)):
            for j in range(i + 1, len(members)):
                pair = (members[i], members[j])
                if pair in seen:
                    continue
                seen.add(pair)
                yield pair


def group_entries(
    entries: Sequence[Dict[str, object]], max_distance: int = 6
) -> List[Dict[str, object]]:
    """返回 [{"kind": "exact"|"similar", "ids": [...]}]，id 取自 entry["id"]。"""
    union = _Union()
    for entry in entries:
        union.find(int(entry["id"]))

    by_sha: Dict[str, List[int]] = {}
    for entry in entries:
        sha = str(entry.get("sha256") or "")
        if sha:
            by_sha.setdefault(sha, []).append(int(entry["id"]))
    for members in by_sha.values():
        for other in members[1:]:
            union.union(members[0], other)

    for first, second in _candidates(entries):
        left, right = entries[first], entries[second]
        value_a, value_b = to_int(left.get("dhash")), to_int(right.get("dhash"))
        if not value_a or not value_b:
            continue
        if hamming(value_a, value_b) <= max_distance:
            union.union(int(left["id"]), int(right["id"]))

    result: List[Dict[str, object]] = []
    for members in union.groups():
        wanted = set(members)
        shas = {
            str(entry.get("sha256") or "")
            for entry in entries
            if int(entry["id"]) in wanted and str(entry.get("sha256") or "")
        }
        exact = len(shas) == 1 and all(
            str(entry.get("sha256") or "") for entry in entries if int(entry["id"]) in wanted
        )
        result.append({"kind": "exact" if exact else "similar", "ids": members})
    result.sort(key=lambda group: (-len(group["ids"]), group["ids"][0]))
    return result
