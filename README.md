# WebFont

自动跟踪上游字体 Release，使用 fontTools Subsetter 生成 WOFF2 Unicode 子集，并通过 HarfBuzz 对子集排版结果进行独立验证，最终发布到 npm：[`@shingchi/webfont`](https://www.npmjs.com/package/@shingchi/webfont)。

## 项目结构

```text
webfont/
├── .github/
│   └── workflows/
│       └── update-fonts.yml
├── config/
│   ├── unicode_ranges.json
│   └── versions.json
├── src/
│   ├── __init__.py
│   ├── config.py
│   ├── downloader.py
│   ├── font_inspector.py
│   ├── subsetter.py
│   ├── variable_font.py
│   ├── validator.py
│   ├── harfbuzz_validator.py
│   ├── run_compatibility.py
│   ├── css_generator.py
│   ├── builder.py
│   └── utils.py
├── tests/
│   ├── compatibility/
│   │   ├── font_factory.py
│   │   ├── test_static_font.py
│   │   ├── test_variable_font.py
│   │   ├── test_uvs_font.py
│   │   ├── test_font_inspector.py
│   │   └── test_complex_shaping.py
│   ├── fixtures/
│   │   └── manifest.json
│   ├── test_config.py
│   ├── test_compatibility_runner.py
│   ├── test_subsetter.py
│   ├── test_variable_font.py
│   ├── test_validator.py
│   ├── test_css_generator.py
│   └── test_builder.py
├── fonts.json
├── requirements.txt
└── ...
```

所有 Python 代码和命令入口统一位于 `src/`，通过 `python -m src.<module>` 执行；项目不保留旧版 `scripts/` 目录。

## 功能

- 跟踪 `fonts.json` 中配置的上游字体 Release。
- 保留 `config/unicode_ranges.json` 中现有 101 个 Unicode Range 定义及 ID。
- 使用 fontTools Subsetter 处理 TTF、OTF、GSUB/GPOS 和复合字形关系。
- 自动识别 Variable Font，保留并检查变量轴；CSS 映射 `wght`、`wdth`、`ital`、`slnt` 标准轴。
- 使用 HarfBuzz 对照源字体和子集字体的 cluster、advance、offset 与字形边界；不直接比较子集前后的 glyph ID，因为子集化会重新编号。
- 输出 WOFF2、普通 CSS 和压缩 CSS。
- WOFF2 文件名使用最终文件字节 SHA-256 前 12 位。Unicode Range ID 为可选项：有 ID 时追加到文件名，没有 ID 时不追加。静态字体使用 `Font-400-<hash>[.<range-id>].woff2`，可变字体统一使用 `Font-vf-<hash>[.<range-id>].woff2`。
- Range ID 直接使用配置中的数字或英文 ID，不添加、不删除、不转换任何字符。
- 不同 Range ID 使用不同文件名，即使生成内容相同也不会跨 Range 共用文件。
- CSS 仅引用实际生成的 WOFF2 文件，并按实际文件内容生成。
- 字体级并行处理；单款字体所有变体构建及验证成功后才原子替换其目录。
- 任一字体构建失败不会推进版本记录；失败字体旧目录保持不变，未更新字体目录保持完整。

## 支持的字体

目前 `fonts.json` 配置了六款字体：

| 字体名称 | 字体说明 | 类型 | 字重配置 |
|---|---|---|---|
| `LxgwWenkaiGB` | 霞鹜文楷 GB | 静态字体 | 400 |
| `LxgwWenKai` | 霞鹜文楷 | 静态字体 | 400 |
| `SourceHanSerif` | 思源宋体 | 可变字体 | 从 `fvar` 轴读取 |
| `ZhuqueFangsong` | 朱雀仿宋 | 静态字体 | 400 |
| `Chillkai` | 寒蝉正楷体 | 静态字体 | 400 |
| `WenYuanSerif` | 文渊宋体 | 可变字体 | 从 `fvar` 轴读取 |

静态字体使用固定字重构建；可变字体保留原始变量轴，不拆分为多个静态字重文件。

## 配置

`fonts.json` 只描述字体来源，不暴露正则表达式等下载器实现细节。每个文件配置三种来源之一：

- `asset`：Release 中的独立文件名，支持 `*`、`?` 通配符。
- `archive` + `file`：Release 压缩包名称（支持通配符）以及压缩包内字体文件名（精确匹配）。
- `path`：仓库中的文件路径，自动使用当前 Release 的 Tag 下载。

`variant` 用于区分同一字体的不同 face；`weight` 是静态字重，省略时默认为 400。`style` 省略时默认为 `normal`。可变字体无需填写静态字重，程序从 `fvar` 轴读取实际范围。

例如，思源宋体直接从 Adobe 官方仓库的 Release Tag 下载简体中文 TTF 可变字体，不会下载包含所有地区字体的完整压缩包：

```json
{
  "name": "SourceHanSerif",
  "repo": "adobe-fonts/source-han-serif",
  "description": "思源宋体",
  "files": [
    {
      "path": "Variable/TTF/SourceHanSerifSC-VF.ttf",
      "variant": "Variable"
    }
  ]
}
```

文渊宋体使用 Release 中的独立可变字体附件：

```json
{
  "name": "WenYuanSerif",
  "repo": "takushun-wu/WenYuanFonts",
  "description": "文渊宋体",
  "files": [
    {
      "variant": "Variable",
      "asset": "WenYuanSerifSCVF.otf"
    }
  ]
}
```

其他来源示例：

```json
{
  "name": "Example",
  "repo": "owner/repository",
  "files": [
    {
      "asset": "Example-Regular.ttf",
      "variant": "Regular",
      "weight": 400
    },
    {
      "archive": "Example-*.zip",
      "file": "Example-Bold.ttf",
      "variant": "Bold",
      "weight": 700
    }
  ]
}
```

### Unicode Range ID

`config/unicode_ranges.json` 用于定义 Unicode 子集范围。每个条目由 Range ID 和对应的 Unicode 范围组成。

Range ID 是可选的。底层子集构建接口允许调用者不提供 Range ID：

- 提供 Range ID：生成的 WOFF2 文件名追加对应的 ID。
- 不提供 Range ID：生成的 WOFF2 文件名不追加 ID。
- 提供 ID 时，直接使用原始 ID，不添加、不删除、不转换任何字符。

例如，配置中可以使用数字或英文字符串作为 Range ID：

```json
{
  "4": "U+1F1E9-1F1F5",
  "21": "U+....",
  "cyrillic": "U+....",
  "latin-ext": "U+...."
}
```

对应的文件名如下：

| Range ID | WOFF2 文件名 |
|---|---|
| `"4"` | `Font-400-<hash>.4.woff2` |
| `"21"` | `Font-400-<hash>.21.woff2` |
| `"cyrillic"` | `Font-400-<hash>.cyrillic.woff2` |
| `"latin-ext"` | `Font-400-<hash>.latin-ext.woff2` |
| 不提供 ID | `Font-400-<hash>.woff2` |

可变字体使用相同的命名规则，只是字重标识统一为 `vf`：

| Range ID | WOFF2 文件名 |
|---|---|
| `"4"` | `Font-vf-<hash>.4.woff2` |
| `"cyrillic"` | `Font-vf-<hash>.cyrillic.woff2` |
| 不提供 ID | `Font-vf-<hash>.woff2` |

有效 ID 只允许使用英文字母、数字、下划线和连字符，即 `[A-Za-z0-9_-]+`。

不使用方括号，也不对 ID 进行自动转换。例如，`"[4]"` 不属于有效格式，应当被拒绝，而不是自动转换成 `"4"`。

需要注意：当前正式字体构建仍可从 `config/unicode_ranges.json` 读取并传入已有的 Range ID；可选能力主要保证底层 `build_subset()` 接口及不需要 Range ID 的调用场景能够正常工作。无需为了支持可选 ID 而删除现有配置中的 ID。

## 环境

- Python 3.11+
- Node.js 24（npm 发布）
- `fonttools==4.61.1`
- `brotli==1.2.0`
- `requests==2.32.5`
- `uharfbuzz==0.57.0`

安装：

```bash
python -m pip install -r requirements.txt
```

## 本地构建

检查上游更新：

```bash
GITHUB_TOKEN=your_token python -m src.check_updates
```

处理 `.build/updates.json` 中的字体：

```bash
python -m src.process_fonts --threads 2
```

测试：

```bash
python -m unittest discover -s tests -v
```

## 字体兼容性回归测试

测试分为两层：

### 合成字体回归

每次 CI 都运行。

通过 FontBuilder 生成小型、可控的 TTF，分别覆盖：

- 普通静态字体。
- 可变字体 `fvar/wght` 轴。
- cmap format 14 的默认/非默认 UVS。
- GSUB 连字。
- GPOS kerning。
- 字体检查器对静态/可变、UVS、GSUB/GPOS、cmap 格式和脚本标签等能力的识别。

每类测试都验证子集化后的 WOFF2，而不只检查源字体是否能解析。

### 真实字体回归

`tests/fixtures/manifest.json` 记录真实字体的固定 Release Tag、能力类别和必测字符/UVS。

GitHub Actions 每次运行都会执行：

```bash
python -m src.run_compatibility
```

测试程序从固定 Tag 下载或恢复缓存的字体源文件，对 manifest 中配置的每款字体构建代表性 WOFF2 子集，并执行 cmap、WOFF2 回读、UVS/可变轴和 HarfBuzz 验证。

真实字体不提交到 Git，下载源文件缓存在 Actions Cache 中。

新增字体时，应先判断它属于哪些能力类别，并为尚未覆盖的特性补充合成回归用例；随后将该字体加入真实字体基线，并配置固定 Release Tag、能力类别及必要的测试样本。

**注意：`fonts.json` 是字体构建配置，`manifest.json` 是真实字体回归测试配置。新增字体不会仅因为加入 `fonts.json` 就自动进入真实字体回归矩阵。**

合成测试在每次 Actions 运行时执行，真实字体测试按照 manifest 中的配置执行。任何测试失败都会阻止后续发布步骤。

本地运行完整测试：

```bash
python -m compileall -q src tests
python -m unittest discover -s tests -v
```

仅运行合成兼容性矩阵：

```bash
python -m unittest discover -s tests/compatibility -v
```

运行真实字体回归（需要网络访问 GitHub）：

```bash
GITHUB_TOKEN=your_token python -m src.run_compatibility
```

## npm 使用

安装：

```bash
npm install @shingchi/webfont
```

也可以直接使用 jsDelivr CDN，无需安装 npm 包。

### 引用 CSS

例如，使用霞鹜文楷 GB：

```html
<link
    rel="stylesheet"
    href="https://cdn.jsdelivr.net/npm/@shingchi/webfont@latest/LxgwWenkaiGB/LxgwWenkaiGB-Regular.min.css"
>
```

使用思源宋体可变字体：

```html
<link
    rel="stylesheet"
    href="https://cdn.jsdelivr.net/npm/@shingchi/webfont@latest/SourceHanSerif/SourceHanSerif-Variable.min.css"
>
```

使用文渊宋体可变字体：

```html
<link
    rel="stylesheet"
    href="https://cdn.jsdelivr.net/npm/@shingchi/webfont@latest/WenYuanSerif/WenYuanSerif-Variable.min.css"
>
```

### CSS 字体族

字体加载后，使用对应的字体族名称：

```css
body {
    font-family: "LxgwWenkaiGB", serif;
}

.serif {
    font-family: "SourceHanSerif", serif;
    font-weight: 400;
}

.wenyuan {
    font-family: "WenYuanSerif", serif;
    font-weight: 400;
}
```

可变字体的实际字重范围以字体自身的 `fvar` 轴和生成的 CSS 声明为准。

更多使用示例见 [`examples/index.html`](examples/index.html)。

## npm 输出结构

```text
fonts/
├── LxgwWenkaiGB/
│   ├── LxgwWenkaiGB-Regular.css
│   ├── LxgwWenkaiGB-Regular.min.css
│   └── LxgwWenkaiGB-400-<12位SHA-256>[.<range-id>].woff2
├── LxgwWenKai/
│   ├── LxgwWenKai-Regular.css
│   ├── LxgwWenKai-Regular.min.css
│   └── LxgwWenKai-400-<12位SHA-256>[.<range-id>].woff2
├── SourceHanSerif/
│   ├── SourceHanSerif-Variable.css
│   ├── SourceHanSerif-Variable.min.css
│   └── SourceHanSerif-vf-<12位SHA-256>[.<range-id>].woff2
├── ZhuqueFangsong/
│   ├── ZhuqueFangsong-Regular.css
│   ├── ZhuqueFangsong-Regular.min.css
│   └── ZhuqueFangsong-400-<12位SHA-256>[.<range-id>].woff2
├── Chillkai/
│   ├── Chillkai-Regular.css
│   ├── Chillkai-Regular.min.css
│   └── Chillkai-400-<12位SHA-256>[.<range-id>].woff2
├── WenYuanSerif/
│   ├── WenYuanSerif-Variable.css
│   ├── WenYuanSerif-Variable.min.css
│   └── WenYuanSerif-vf-<12位SHA-256>[.<range-id>].woff2
├── package.json
└── versions.json
```

以上为目录和文件命名示意：

- `<12位SHA-256>` 是最终 WOFF2 文件字节的 SHA-256 前 12 位。
- `[.<range-id>]` 表示可选的 Range ID 后缀，不是文件名中的方括号字符。
- 有 Range ID 时，文件名追加 `.<range-id>`。
- 没有 Range ID 时，文件名直接以 `.woff2` 结尾。

字体 CSS 使用同目录相对 URL，发布目录与 npm 包消费方式保持不变。每个 npm 版本包含该版本自己的 CSS 和字体文件；新版本可以采用新的内部文件名。

## 发布

项目通过 GitHub Actions 自动跟踪上游字体更新，并发布到 npm：

[`@shingchi/webfont`](https://www.npmjs.com/package/@shingchi/webfont)。

保留现有 `.github/workflows/update-fonts.yml` 工作流、GitHub Actions 权限、Trusted Publishing/npm provenance 和 npm 发布入口。

工作流先恢复 npm 当前版本，再检查配置中的全部字体；缺失或更新的字体会重建，最终发布前验证完整包。

`config/versions.json` 仅在所有请求的字体构建成功后推进。

发布使用 GitHub Actions OIDC Trusted Publishing，不需要在仓库 Secrets 中保存长期 npm Token。工作流需要具有 `id-token: write` 权限，并确保 npm Trusted Publisher 配置与 GitHub 仓库、工作流文件及环境一致。

旧 npm 包 `@shingchil/webfont` 停止更新，保留已有历史版本。本项目后续版本只发布到 `@shingchi/webfont`。

## License

本项目采用 MIT License。字体文件授权以各上游字体仓库的 LICENSE 为准。
