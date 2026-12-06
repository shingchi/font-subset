# Font Subset

自动跟踪上游中文字体 Release，并按 Google Noto Serif SC 的 Unicode 切片配置生成 WOFF2 Web 字体，发布至 npm：`@shingchil/webfont`。

## 功能

- 跟踪四款字体的上游 Release：霞鹜文楷 GB、思源宋体、朱雀仿宋、寒蝉正楷体。
- 思源宋体保留 Regular（400）和 Bold（700）。
- 朱雀仿宋跟踪 GitHub 预发布版本。
- 使用 `config/unicode_ranges.json` 中现有切片范围，不在处理过程中改写配置。
- 生成 WOFF2、普通 CSS 和压缩 CSS。
- 通过稳定哈希生成子集文件名，兼容既有文件命名规则。
- 字体级并行处理；单个字体的全部变体成功后才替换其正式目录。
- 全部更新成功后才提交 `versions.json`，失败不会提前推进版本。
- GitHub Actions 在同一工作流内完成检查、处理和发布，不再跨工作流传递 Artifact。

## 项目结构

```text
font-subset/
├── .github/
│   └── workflows/
│       └── update-fonts.yml
├── config/
│   ├── fonts.json
│   └── unicode_ranges.json
├── data/
│   └── versions.json
├── scripts/
│   ├── check_updates.py
│   ├── font_processor.py
│   ├── process_fonts.py
│   ├── release_manager.py
│   ├── generate_font_list.py
│   └── utils.py
├── tests/
│   └── test_utils.py
├── examples/
├── package.json
└── requirements.txt
```

## 环境要求

- Python 3.11+
- Node.js 24（仅发布流程需要）
- Python 依赖见 `requirements.txt`

安装依赖：

```bash
python -m pip install -r requirements.txt
```

## 本地使用

### 1. 检查上游更新

```bash
GITHUB_TOKEN=your_token python scripts/check_updates.py
```

Windows PowerShell：

```powershell
$env:GITHUB_TOKEN = "your_token"
python scripts/check_updates.py
```

检查结果写入 `data/updates.json`。没有更新时该文件会写入空数组。

### 2. 处理字体

```bash
python scripts/process_fonts.py --threads 2
```

脚本只处理 `data/updates.json` 中列出的字体。构建成功后更新 `data/versions.json` 和 `fonts/versions.json`。

### 3. 测试

```bash
python -m unittest discover -s tests -v
```

## 输出结构

```text
fonts/
├── LxgwWenkaiGB/
│   ├── LxgwWenkaiGB-Regular.css
│   ├── LxgwWenkaiGB-Regular.min.css
│   └── *.woff2
├── SourceHanSerif/
│   ├── SourceHanSerif-Regular.css
│   ├── SourceHanSerif-Regular.min.css
│   ├── SourceHanSerif-Bold.css
│   ├── SourceHanSerif-Bold.min.css
│   └── *.woff2
├── ZhuqueFangsong/
├── Chillkai/
├── package.json
└── versions.json
```

## CDN 引用

沿用现有 jsDelivr npm CDN 地址：

```html
<link
  rel="stylesheet"
  href="https://cdn.jsdelivr.net/npm/@shingchil/webfont@latest/LxgwWenkaiGB/LxgwWenkaiGB-Regular.css"
>
```

也可以使用压缩版：

```html
<link
  rel="stylesheet"
  href="https://cdn.jsdelivr.net/npm/@shingchil/webfont@latest/LxgwWenkaiGB/LxgwWenkaiGB-Regular.min.css"
>
```

字体文件由 CSS 使用相对路径引用，因此 CSS 与对应 WOFF2 子集文件应保持在同一字体目录中。

## GitHub Actions / npm 发布

工作流 `Update and Publish Fonts` 每周一自动运行，也支持手动触发。

需要在仓库配置 npm Trusted Publisher（GitHub Actions OIDC），发布环境使用 npm provenance。若尚未配置 Trusted Publisher，则需要改为使用 `NPM_TOKEN`，并在 workflow 的 publish step 中配置 `NODE_AUTH_TOKEN`。

工作流先从当前 npm 版本恢复已有产物，再逐款检查四款字体的全部变体。上游版本发生变化的字体会重新构建；上游未变化但 npm 包中缺失字体目录、CSS、压缩 CSS 或 WOFF2 子集的字体，也会使用其当前上游 Release 重新构建补齐。因此无论本轮更新几款字体，发布包始终包含配置中的全部四款字体及其全部变体。发布前会再次检查全部字体、变体和产物；任何一项缺失都会阻止发布。每次发布递增 package patch 版本。失败时不会推进字体版本记录，也不会执行发布步骤。

优先建议配置 npm Trusted Publisher（GitHub Actions OIDC）。也可以在仓库 Secrets 中配置 `NPM_TOKEN`，工作流会自动使用该 Token。

## 重要说明

- 不要手动修改 `config/unicode_ranges.json`，除非确实计划调整切片方案。
- 不要手动重命名已发布的 WOFF2 文件；文件名由既有哈希规则生成。
- `data/versions.json` 表示已成功处理的上游版本，不是“检测到的最新版本”。
- 字体构建先写入临时目录，成功后再替换对应字体目录。
- 该仓库不携带上游字体源文件；构建时从各字体仓库的 Release 下载。

## License

本项目采用 MIT License。字体文件的授权条款以各上游字体仓库的 LICENSE 为准。
