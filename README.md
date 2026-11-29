<p align="center">
  <a href="https://github.com/AAAAyano206/shelf/actions/workflows/test.yml"><img src="https://github.com/AAAAyano206/shelf/actions/workflows/test.yml/badge.svg" alt="test"></a>
  <a href="https://github.com/AAAAyano206/shelf/releases"><img src="https://github.com/AAAAyano206/shelf/actions/workflows/release.yml/badge.svg" alt="release"></a>
</p>

<p align="center"><img src="docs/screenshot.png" alt="shelf 本地相册" width="880"></p>

# shelf 🖼 照片库管家

把散落在各个文件夹里的照片收成一座能逛的库：**时间线、去重、缩略图缓存、本地 Web 相册**。
只读你的原图，不移动、不删除、不上传。

```text
$ shelf scan ~/Pictures ~/Desktop
扫完啦：看到 12840 张，新增 12840，更新 0，坏图 3；库里共 12840 张 / 186.4 GB

$ shelf dupes
#1  完全相同 · 2 张 · 可省 4.2 MB
      4.2 MB  /Users/ayano/Pictures/2023/trip/IMG_0042.HEIC
      4.2 MB  /Users/ayano/Pictures/2023/trip/IMG_0042 copy.HEIC
#2  看起来一样 · 3 张 · 可省 9.8 MB
      5.1 MB  /Users/ayano/Pictures/2024/cat.jpg
      3.4 MB  /Users/ayano/Pictures/2024/cat (1).jpg
      1.3 MB  /Users/ayano/Desktop/cat-small.jpg
```

## 它做什么

| 能力 | 说明 |
| --- | --- |
| 📅 时间线 | 按 EXIF 拍摄时间分组，缺 EXIF 时退回文件修改时间 |
| 🔁 去重 | 先按 SHA-256 找完全相同，再用 64 位 dHash + 汉明距离找「看起来一样」 |
| 🖼 缩略图 | 512px JPEG 缓存，优先用 macOS `sips`（HEIC/RAW 也认），Pillow 兜底 |
| 🌐 本地 Web 相册 | 时间线网格、懒加载、点开看大图、搜索、重复照片审阅、人物 |
| 👤 人脸聚类 | 用 macOS Vision 检测人脸、按人聚类（可选、实验） |
| 🔍 搜索 | 文件名、年份、相机型号组合查询 |
| 📤 导出 | 整个库的元数据导出成 JSON，方便喂给别的脚本 |

## 安装

```bash
# 需要 macOS + Python 3.9+
pipx install git+https://github.com/AAAAyano206/shelf
```

或者从源码：

```bash
git clone git@github.com:AAAAyano206/shelf.git
cd shelf
uv venv .venv && uv pip install --python .venv/bin/python -e ".[dev]"
```

## 快速开始

```bash
shelf init                               # 建库（~/.shelf/library.db）
shelf scan ~/Pictures ~/Desktop          # 扫描（可重复跑，只处理变动的文件）
shelf stats                              # 看看库有多大
shelf dupes                              # 找重复
shelf thumbs                             # 生成缩略图缓存
shelf serve                              # 打开本地相册（默认 127.0.0.1:8765）
```

## 命令表

| 命令 | 作用 |
| --- | --- |
| `shelf init` | 建库、建缩略图目录 |
| `shelf scan [目录...]` | 扫描目录；不给目录时复用库里已有的根 |
| `shelf stats [--json]` | 照片数、占用空间、哈希/缩略图覆盖、每个根的数量 |
| `shelf dupes [--json]` | 重复/相似分组，附「最多可省多少空间」 |
| `shelf thumbs [--size 512] [--force]` | 生成/补齐缩略图 |
| `shelf search -q 猫 --year 2024 --camera iPhone` | 组合搜索 |
| `shelf timeline [-n 100]` | 终端时间线 |
| `shelf faces` | 检测人脸并按人聚类（需要 `[faces]`） |
| `shelf export -o photos.json` | 导出元数据 |
| `shelf serve [--port 8765] [--no-open]` | 本地 Web 相册 |

`scan` 是增量的：文件大小和修改时间都没变就跳过，变更过才重新算哈希。`.git`、`node_modules`、`.venv`、`Library`、隐藏目录默认不碰。

## 去重怎么判断

1. **完全相同**：SHA-256 一致，字节级一样。
2. **看起来一样**：把图缩成 9×8 灰度、比较相邻像素得到 64 位 dHash；汉明距离 ≤ 6 视为相似（缩放过、重新压缩过、亮度微调过都能抓到）。
3. 候选对用「多索引哈希」先分桶（4 段 16 位，至少一段相同才比较），几万张照片也不会退化成 O(n²)。

`dupes` 只**报告**，不会动文件；要清理请自己决定留哪张。

## 本地 Web 相册

`shelf serve` 起一个只读的小服务：

- 时间线网格（按月分组、滚动懒加载）
- 点缩略图看原图，`Esc` 关闭
- 右上角搜索文件名
- 「重复」标签页按组浏览重复照片

服务只绑 `127.0.0.1`，没有任何外网请求。缩略图走 `/thumb/<id>`，原图走 `/full/<id>`。

## 人脸聚类（可选，实验）

装了额外依赖后：

```bash
pipx install "shelf[faces] @ git+https://github.com/AAAAyano206/shelf"
shelf faces                     # 检测 + 聚类，--threshold 可调（默认 0.45）
shelf serve                     # Web 里多一个「人物」标签页
```

实现：`VNDetectFaceRectanglesRequest` 找人脸框 → 裁出人脸 → `VNGenerateImageFeaturePrintRequest` 取特征向量 → 余弦相似度贪心聚类。全程本地、不训练、不联网；标签是「人物 1/2/3…」。

> 实验功能说明：本机用真实人像（NASA 的 `astronaut` 测试图）验证过检测链路——同一张脸的原尺寸、缩到 300×300、裁剪后三份，`shelf faces` 都检测到并聚成 **1 个人**；同一批里的卡片图 0 张脸。真人相册的召回率和阈值手感仍建议自己跑一遍。单张检测失败会跳过，不影响主流程。

## 数据放在哪

| 路径 | 内容 |
| --- | --- |
| `~/.shelf/library.db` | SQLite 元数据库（路径、哈希、时间、相机、缩略图路径） |
| `~/.shelf/thumbs/` | 缩略图缓存（可随时删，重建即可） |

用 `SHELF_HOME` 可以把整座库挪到别处（比如外置硬盘）。**原图永远不被修改、移动或删除。**

## 隐私

- 全程本地：没有云、没有分析埋点、没有外链资源。
- Web 相册只读，且默认只绑本机回环地址。
- `export` 导出的 JSON 只含元数据，不含图片本身。

## 开发

```bash
uv venv .venv
uv pip install --python .venv/bin/python -e ".[dev]"
.venv/bin/python -m pytest -q
```

```text
shelf/
├── shelf/
│   ├── db.py       # SQLite 库结构、增删查、统计
│   ├── scan.py     # 遍历目录、EXIF、SHA-256、dHash
│   ├── phash.py    # 感知哈希、多索引哈希、重复分组
│   ├── thumbs.py   # sips / Pillow 缩略图缓存
│   ├── server.py   # 本地 Web 相册
│   └── cli.py      # 命令行
└── tests/
```

## 发版

1. 改 `pyproject.toml` 的版本号 + `CHANGELOG.md`
2. `git tag -a v0.2.0 && git push --tags`
3. Actions 会自动跑测试、构建 wheel/sdist、建 Release

## License

MIT © 2026 ayano
