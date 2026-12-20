# ops/fonts — 镜像内置字体

视觉回归 baseline 与渲染环境绑定字体；为避免构建期从外网下载（网络单点），
STIX Two Math 直接入库，Docker 构建时 COPY 进系统字体目录并 `fc-cache -f`。

| 文件 | 来源 | 版本 / 校验 |
|---|---|---|
| `STIXTwoMath-Regular.ttf` | Google Fonts 仓库 `ofl/stixtwomath` 的发行文件（含 hinting 表，非 gstatic 的 web 优化子集），上游 [stipub/stixfonts](https://github.com/stipub/stixfonts) @ `c4afdf3` | name table：`Version 2.12 b168a`（fc-scan fontversion 138936 = 2.12）；SHA-256 `e8ececec9092ad9259355beba48de49e0729d4ffd0cd13ec9b08de38ba5d82bd` |
| `OFL.txt` | 同上游仓库 | SIL Open Font License 1.1（允许随软件再分发） |

设计令牌 `font.math` = `'STIX Two Math', 'Times New Roman', 'Songti SC', serif`：

- `STIX Two Math` 由本文件提供（此前 Debian `fonts-stix` 只有 STIX 1.x 的
  STIXGeneral，fc-match 会错误回落，公式字体与 macOS 不一致）。
- `Times New Roman` / `Songti SC` 是 macOS 字体名；Linux 容器内由 fontconfig
  替代：`Times New Roman` → Liberation Serif；带中文语境（`fc-match
  'Songti SC:lang=zh-cn'`）时 `Songti SC` → Noto Sans CJK SC（镜像内
  `fonts-noto-cjk`、`fonts-liberation`；无 lang 限定的裸查询会落到 Inter，
  对 Chrome 的按字形回退没有意义）。这是视觉 baseline 在 Linux 与 macOS 上
  存在细微差异的根源；baseline 一律以 Docker（Linux）环境生成、按 CPU 架构
  分目录（`golden/baselines/linux-amd64` / `linux-arm64`）。设计令牌语义
  保持不变，不在令牌里改写 Linux 字体名。
