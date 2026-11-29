"""人脸检测与聚类（可选，用 macOS Vision）。

没有装 Vision 时所有函数都会给出清楚的提示，主流程（扫描/浏览）不受影响。
"""

from __future__ import annotations

import math
import struct
from typing import Dict, List, Optional, Sequence, Tuple


class FaceError(RuntimeError):
    """Vision 不可用或检测失败。"""


def available() -> bool:
    try:
        import Vision  # noqa: F401
        import Quartz  # noqa: F401
    except Exception:
        return False
    return True


def require() -> None:
    if not available():
        raise FaceError(
            "人脸功能需要 macOS + Vision：pip install 'shelf[faces]'"
        )


def _cgimage(path: str):
    import Quartz

    data = path.encode("utf-8")
    url = Quartz.CFURLCreateFromFileSystemRepresentation(None, data, len(data), False)
    if url is None:
        return None
    source = Quartz.CGImageSourceCreateWithURL(url, None)
    if source is None:
        return None
    return Quartz.CGImageSourceCreateImageAtIndex(source, 0, None)


def _feature_vector(cgimage) -> bytes:
    import Vision

    request = Vision.VNGenerateImageFeaturePrintRequest.alloc().init()
    handler = Vision.VNImageRequestHandler.alloc().initWithCGImage_options_(cgimage, None)
    handler.performRequests_error_([request], None)
    results = request.results() or []
    if not results:
        return b""
    return bytes(results[0].data())


def detect(path: str, max_faces: int = 8) -> List[Dict[str, object]]:
    """检测一张图里的人脸，返回归一化坐标 + 特征向量。"""
    import Quartz
    import Vision

    require()
    cgimage = _cgimage(path)
    if cgimage is None:
        return []
    width = Quartz.CGImageGetWidth(cgimage)
    height = Quartz.CGImageGetHeight(cgimage)
    request = Vision.VNDetectFaceRectanglesRequest.alloc().init()
    handler = Vision.VNImageRequestHandler.alloc().initWithCGImage_options_(cgimage, None)
    ok, error = handler.performRequests_error_([request], None)
    if not ok:
        raise FaceError("Vision 检测失败：%s" % error)

    faces: List[Dict[str, object]] = []
    for observation in (request.results() or [])[:max_faces]:
        box = observation.boundingBox()
        try:
            crop = Quartz.CGImageCreateWithImageInRect(
                cgimage,
                Quartz.CGRectMake(
                    float(box.origin.x) * width,
                    float(box.origin.y) * height,
                    float(box.size.width) * width,
                    float(box.size.height) * height,
                ),
            )
            vector = _feature_vector(crop) if crop is not None else b""
        except Exception:
            vector = b""
        faces.append(
            {
                "x": round(float(box.origin.x), 4),
                "y": round(float(box.origin.y), 4),
                "w": round(float(box.size.width), 4),
                "h": round(float(box.size.height), 4),
                "vector": vector,
            }
        )
    return faces


def vector_to_floats(vector: bytes) -> Tuple[float, ...]:
    count = len(vector) // 4
    if count <= 0:
        return ()
    return struct.unpack("<%df" % count, vector[: count * 4])


def cosine(a: Sequence[float], b: Sequence[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0 or nb == 0:
        return 0.0
    return dot / (na * nb)


def cluster(vectors: Sequence[bytes], threshold: float = 0.45) -> List[int]:
    """把特征向量聚成若干人：贪心 + 质心比较，返回每个人的簇号。"""
    labels: List[int] = []
    centroids: List[List[float]] = []
    counts: List[int] = []
    for vector in vectors:
        current = list(vector_to_floats(vector))
        best, best_score = -1, threshold
        for index, centroid in enumerate(centroids):
            score = cosine(current, centroid)
            if score >= best_score:
                best, best_score = index, score
        if best < 0:
            centroids.append(current)
            counts.append(1)
            labels.append(len(centroids) - 1)
        else:
            counts[best] += 1
            weight = 1.0 / counts[best]
            centroids[best] = [
                c + (x - c) * weight for c, x in zip(centroids[best], current)
            ]
            labels.append(best)
    return labels


def group(vectors: Sequence[bytes], threshold: float = 0.45) -> List[List[int]]:
    """返回每个簇里向量的下标列表，按人数从多到少排序。"""
    labels = cluster(vectors, threshold)
    groups: Dict[int, List[int]] = {}
    for index, label in enumerate(labels):
        groups.setdefault(label, []).append(index)
    return sorted(groups.values(), key=len, reverse=True)
