# Changelog

## v0.1.0 — 2026-11-29

第一个版本。

- `scan`：增量扫描目录，读 EXIF（拍摄时间、相机）、SHA-256、64 位 dHash；HEIC/RAW 用 `sips` 兜底
- `dupes`：完全相同（SHA-256）+ 看起来一样（dHash 汉明距离 ≤ 6，多索引哈希分桶）
- `thumbs`：512px JPEG 缩略图缓存，`sips` 优先、Pillow 兜底
- `serve`：本地只读 Web 相册，时间线网格、懒加载、点开大图、搜索、重复照片审阅；只绑 127.0.0.1
- `search` / `timeline` / `export` / `stats`
- 26 个测试，覆盖扫描、去重、缩略图、数据库与命令行
