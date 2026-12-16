# 公文解析台

在本机框选政府公文 PDF 的文字，生成可复用的规则，批量填写 Excel 登记表和 Word 处理签。只读取 PDF 文字层，不调用 OCR、版面模型或大语言模型。

[版本记录](CHANGELOG.md) · [使用手册](使用手册.html) · [模拟样例](examples) · [发布页](https://github.com/lqx7626-create/gov-pdf-extractor/releases)

[下载 Windows x64 免安装版](https://github.com/lqx7626-create/gov-pdf-extractor/releases/download/v1.0.0/GovPDF-v1.0.0-Windows-x64.zip) · [SHA-256 校验值](https://github.com/lqx7626-create/gov-pdf-extractor/releases/download/v1.0.0/SHA256SUMS.txt)

完整解压后双击「公文解析台.exe」。无需安装 Python。程序未签名，请核对来源和校验值。

## 开源许可

项目代码采用 [GNU AGPL 第 3 版](LICENSE)（AGPL-3.0-only）。[许可与对应源码](NOTICE.md)列出了本版源码和第三方组件信息。

## 功能

- **可视化提取**　框选主标题、副标题、发文字号、发文机关、主送机关、日期和抄送等字段。切换样例查看候选与最终命中。
- **规则管理**　保存版本，导入或导出 JSON。记录原文、页码、归一化坐标和规则快照。
- **模板填表**　拖放字段到 Excel 单元格或 Word 表格、书签和占位符。支持按文件生成和 Excel 多件汇总。
- **批量复核**　先随机抽样，再运行整批。异常字段留空，导出复核清单与来源记录。
- **本地存储**　FastAPI、SQLite 和 React。仅在本机运行，桌面控制窗口支持备份与恢复。

## 第一次运行

Windows x64 源码用户安装 Python 3.14 x64 和 py 启动器后，双击 start.bat。首次安装需联网。前端已构建。导入 examples/rules/extended.json，上传 examples/pdf 下的 11、12 号模拟公文，再试用 examples/templates 中的模板。

请仅处理获授权的文件。原件、数据库、结果和备份没有加密。不要把真实公文、运行日志、截图或含单位信息的规则提交到公开仓库或 Issues。

## 桌面版说明


普通用户请完整解压公文解析台-Windows-x64.zip，双击公文解析台.exe。详细操作见同目录使用手册.html。程序未签名。仅在可写本机目录使用。数据与备份未加密，恢复时只选自己保管的可信压缩包。

## 源码运行与 Windows 打包

以下为项目根目录的 PowerShell 命令。需 Windows x64、Python 3.14 x64（含 tkinter）及 py 启动器。随附已编译前端。install.bat 优先使用随包的 wheels，GitHub 源码版首次安装会联网下载依赖，构建 EXE 还需安装 PyInstaller。若修改前端，请先按下文重建。请使用空的构建目录。Windows PowerShell 5.1 读取含中文的构建脚本可能有编码问题，建议使用 PowerShell 7。

    .\install.bat
    .\.venv\Scripts\python.exe backend\desktop.py
    # 退出桌面程序后执行
    .\.venv\Scripts\python.exe -m pip install -r scripts\requirements-build.txt
    .\scripts\build_desktop.ps1 -Python (Resolve-Path .\.venv\Scripts\python.exe).Path
    $p = Start-Process -FilePath .\build\dist\GovPDF\公文解析台.exe -ArgumentList '--verify' -PassThru -Wait
    $p.ExitCode
    Get-Content .\build\dist\GovPDF\verify.txt

自检在程序目录下新建临时数据库，使用示例 11、12 验证 HTTP、Excel、Word、备份恢复和重新下载。成功时退出码 0 且报告末行 PASS。若失败请看 service.log。备份测试覆盖损坏文件、缺失原件和恢复中断。启动后通过「使用手册」查看操作流程。不要同时运行源码服务和桌面服务操作同一份数据。

## 源码版备用启动方式（无桌面控制窗口）

Windows x64，使用 Python 3.14 x64 和 py 启动器。把整个目录放在可写的短路径下，双击 start.bat。首次启动将依赖安装到 .venv，缺少离线包时需要联网，后续直接打开 http://127.0.0.1:18765/ 。保持控制台开启，用 Ctrl+C 停止。若端口被占用，请先关闭已运行的实例。

## 快速体验批量任务

1. 打开规则库里已有的规则，或导入 examples/rules/extended.json。若之前保存过抽取规则，请先从下拉菜单打开。无需模板也可以只提取。
2. 如需生成表格，先在 Excel 或 Word 填表页上传模板，配置并保存映射。旧版示例若提示缺少自定义「份数」，请在模板中移除这条映射，再用当前字段重新绑定保存；也可导入本版随附的 Word 示例映射。
3. 点击「批量运行」，一次选 1–500 份本地 PDF。浏览器逐份提交，上传期间请保持页面打开。成功上传的文件会自动选中，上传失败的文件会在左侧单列，不计入任务。已上传文件可直接勾选，显示的序号是批次处理顺序。上传停止后保留已提交的文件。
4. 尝试选取 06、07、11 和 12 号样例，填入批次名称，选择仅提取或已保存映射的模板。填入抽样数 2，点击「随机抽样」。每次随机无放回抽取，结果按勾选顺序排列。抽样完成后可按原配置运行整批，包括抽中的文件。若修改了规则或重新选择了模板，请从左侧新建任务。
5. 任务提交后在本机后台排队，一次运行一个，浏览器关闭不影响已提交任务。保持服务控制台运行。提取后逐份保存结果，完成后再统一生成输出。取消任务会在处理边界停止。服务重启后中断任务可点「继续处理」，复用已保存的提取结果并重新生成输出。已标记失败的文件需重新提交新批次；模板布局冲突请修改映射后新建任务。
6. 右侧显示已处理文件字段统计，点击「复核清单」筛选字段、未命中、冲突、待核或错误。展开条目可查看候选原文、页码和归一化坐标，打开原件检查。按最初约定，异常字段留空，人工核对后可在导出的文件中补录。未提供在线改值回写。
7. 下载「全部结果 ZIP」。包含提取结果、来源追溯、统计 JSON 和复核清单.xlsx，已选模板的任务还含填好的文件。统计中 hit_rate 为 0–1，分母为已处理文件数（含处理失败的文件），missing_files 为未命中文件列表。复核清单包括未映射字段的抽取异常、映射字段的异常和转换问题，因此复核行数不一定等于异常文件数。

运行记录界面展示最近 100 次。任务结果存放在 data/batches，历史配置和逐份结果在 data/app.db。备份整个 data 文件夹，切勿对同一目录同时运行多个服务实例。安装本版时先关闭旧服务，备份数据，并将旧版 data 整体复制到尚未运行的新目录。请保护包含公文内容的数据库、结果包和原始文件。

API 使用 /api/v1 前缀。POST /rulesets/{id}/sample-run 提交 document_ids、rule_version、n，可另传 name、template_id 和 template_version。POST /runs 用 ruleset_id 替代路径参数，不传 n。GET /runs 和 GET /runs/{id} 查询历史和状态。GET /runs/{id}/results、/review、/statistics、/download 获取结果。POST /runs/{id}/cancel、/resume、/full 分别取消、继续和将抽样转为全量。默认每批最多 500 个文件。

负载测试可在项目根目录用 .\\.venv\\Scripts\\python.exe scripts\\test_batch_load.py 500 重现。使用隔离的临时目录，交替上传两份单页模拟文件，核对 12 个字段的命中和 5 列 Excel 汇总顺序。这不是对复杂多页公文的性能承诺。

## 快速体验 Word 填表

1. 从规则库打开「示例市完整公文」，或首次使用时导入 examples/rules/extended.json。选择 examples/pdf 目录的 11 和 12 两份模拟 PDF。
2. 点击顶部「Word 填表」，上传 examples/templates/03_公文处理签.docx。预览中的蓝色按钮表示可写位置。预览使用副本，原件保存在本机 data/templates。
3. 将「主标题」拖到 {{主标题}}，将「发文字号」拖到同名书签。也可以先单击字段再点击目标。点击「按同名标签匹配」可补齐其余位置。自动匹配使用占位符名称、书签名或空白单元格左侧标签，保存前请逐个核对。
4. 在右侧添加转换操作，例如拼接主送机关或将日期改成中文格式。保存映射，勾选 PDF，点击「生成 Word」。如果按钮不可用，请先保存抽取规则和填表映射并检查是否已选 PDF。
5. 每份 PDF 单独生成一个 DOCX。下载全部 ZIP 获取所有成品、复核清单.xlsx 和来源追溯.json。原模板不变。异常字段留空，未映射位置保持原状。导出映射 JSON 可与同结构 Word 模板复用，examples/templates/word-mapping.json 对应随附样例和 extended.json。

### Word 模板说明

- 适用于可信的普通 .docx，文件大小不超过 10 MB。正文表格空白格以表、行、列编号指定，从 1 开始。合并位置使用左上角。带图片、非空文字或复杂对象的位置请改用占位符。请先用副本试填。
- 支持正文及表格普通段落中的 {{字段名}}，同名占位符统一替换，位置保留在追溯中。可以跨相邻普通文字片段，填入值沿用起始片段样式。
- 书签须在同一普通段落内，支持空书签或围住普通文字的书签，保留书签边界。已映射书签的原内容会替换，未命中时清空。书签内部不要再放占位符。
- 本版本不填页眉页脚、文本框、嵌套表格空格、跨段书签和复杂域。预览使用 docx-preview，换行分页可能与 Word 不同。使用 Word 打开核对复杂模板。应用运行本身不需要安装 Office。
- GET /api/v1/templates?target_type=word 列出 Word 模板。模板子路径 /word-targets 获取位置，/word-preview 获取用于前端的标记副本。POST /api/v1/templates/{id}/fill 生成，GET /api/v1/fill-runs/{id}/files/{index} 下载。Word 示例模板由 scripts/generate_sample_word.py 生成。

## 快速体验 Excel 填表

1. 选择已保存的「示例市完整公文」，或导入 examples/rules/extended.json。上传 examples/pdf 中的 11、12 两份模拟公文。
2. 点击顶部「Excel 填表」。上传 examples/templates/01_收文登记.xlsx，保留「每份 PDF 独立生成」。把主标题拖到 B3，或先点主标题、再点 B3。点击「按同名标签匹配」可补充其余映射。检查后点「保存映射」。
3. 勾选两份 PDF，点「生成 Excel」。下载全部 ZIP，内含两份登记单、复核清单及逐单元格来源追溯 JSON。
4. 上传 02_公文汇总.xlsx，选「多份汇总到一张表」，起始行设为 4。点击「按同名标签匹配」或依次拖到 A4 至 F4。保存映射后按预期顺序勾选 PDF 并生成。第 4 行是第一份数据，下一份从第 5 行写入。
5. 自动匹配按工作表中的精确同名标签执行。独立模式写到标签右侧，汇总模式从起始行上一行读取列标题。不会自动保存，请核对地址。日期默认同名匹配采用 Excel 日期类型，手动绑定可在「＋ 转换」中选择日期格式。列表默认换行，可指定拼接符。按添加顺序执行转换，最多八步。
6. 模板、映射和抽取规则分别保存。每次生成使用已保存版本，未保存的修改请先保存。可从模板库重开，或导出映射 JSON 后在同结构模板中导入。切换工作表或生成方式会清空当前映射，保存前可撤销。模板归档仅从列表隐藏。已有输出在 data/outputs 的任务目录。

### 范围及限制

- 仅适用可信、无密码的 .xlsx，模板上限 10 MB。每次配置一个工作表。预览展示单元格内容和合并范围，不还原所有打印格式。请先用副本验证复杂图形、数据透视表、外部链接和特殊控件。程序不计算公式。
- 独立模式仅写空白格，合并格选左上角。汇总按勾选顺序使用连续空行，对无样式目标复制起始行中映射格的样式，不插入行或复制公式。已有内容、公式或重复目标会阻止生成。请确保下方预留足够的空行。
- 只有命中的映射字段可以写入。映射字段未命中、冲突、低分或转换失败时留空，并出现在复核清单中。追溯 JSON 含规则快照、原文、候选、页码、坐标和文件哈希，需与原件同等保护。
- Excel 与 Word 页面保留直接生成方式，样例上传每次 1–3 份。较大的批次请使用「批量运行」。当前安装包附 Windows x64 Python 3.14 的离线依赖，程序默认端口 18765。
- 生成空白模板的脚本为 scripts/generate_sample_excel.py。接口包括 POST/GET /api/v1/templates，GET/PUT/DELETE /api/v1/templates/{id}，以及该路径的 /file、/validate、/export、/fill。下载路径为 /api/v1/excel-runs/{id}/files/{index}，0 为 ZIP，1 为复核表，2 为追溯 JSON，3 起为工作簿。

## 快速体验第二阶段

1. 启动后点击「导入 JSON」，选择 examples/rules/extended.json。它由第 11 份虚构公文的人工标记生成，包含 11 个系统字段和数字字段「份数」。
2. 点击「上传 PDF」，选择 examples/pdf 下的 11 和 12。切换到 12 后核对标题、发文机关、主送机关三项、附件两项、份数 24、成文日期 2025-06-12 和印发日期 2025-06-13。
3. 点击绿色标签查看来源。展开抄送的「调整规则」，添加「含关键词」并填写「档案馆」，再换成不存在的词检查未命中状态。修改每项最大字数或允许值可以触发复核。允许值每行一项，列表逐项检查。
4. 自建规则时先回到标记界面。可展开「＋ 自定义字段」新建文本、日期、数字或列表字段，名称须唯一。框选包含标签的整行（例如「份数：24」），点击字段名。按住 Ctrl 可增减文字块，主送和附件请选全连续行。确认各项后生成、试运行并保存。每份规则支持最多 64 个字段。字段新增后保存在本机；本版尚未提供自定义字段改名和删除。
5. 规则版本 1.1 包含扩展字段，第一阶段的 1.0 文件仍可导入。导入会同步自定义字段定义。不同编号的同名自定义字段会提示冲突，请勿在导入示例前手动新建「份数」。导出的名称、说明、前缀及匹配条件可能包含单位信息，请在分享前检查。

关联字段支持同页上方或下方，并与搜索区域取交集。先执行锚点规则，拒绝循环依赖。缺失锚点时请复核。正向条件可选全部或任一，逐行匹配后合并。排除正则启用时优先排除匹配行。生成的规则依赖样例位置，针对固定版式；若发生较大位移，请重新框选搜索区域。合并相邻行最多 10 行，不跨页。主送和抄送按逗号、顿号、分号和换行分项，附件按编号、分号或换行分项。折行的单一名称、非常规编号和同一行内多个字段需人工核对。数字限 15 位有效数字，保留前导零的编码请选文本。

扩展示例由 scripts/generate_extended.py 生成。API GET /api/v1/fields 返回字典；POST /api/v1/fields 以 name、type、description 创建。试运行结果的列表为 JSON 数组。Excel 填表详见上文。

## 第一阶段示例

点击「上传 PDF」，从 examples/pdf 选择 01、05、10 三份文件。用下拉框切换，核对 01 的中文和字号、05 第二页的日期，以及 10 无可用文字层的提示。09 用于检查旋转后的页面坐标。每次最多选 3 份，每份最多 50 MB。暂不支持密码保护文件。

左侧使用 PDF.js 离线渲染。单击或拖动框选文字，按住 Ctrl 增减文字块。拖动四角调整大小，拖「移动」调整位置。在右侧点击主标题、发文字号或成文日期保存标记。每份文件每字段保留一个选区，可替换或移除。点击页码定位，展开文字块属性查看原文。标记随文档保存在本机 SQLite。bbox 以可见页左上角为原点，依次为左、上、右、下，各值按显示方向宽高归一化。原始字号单位为 pt。

## M5–M6 规则试运行

1. 在 01 样例上依次标记主标题、发文字号和成文日期。点击「生成规则并试运行」。
2. 在试运行界面切换或上传 03，核对三行标题。点击高亮标签查看命中行、原文、页码、坐标、字号和文字块 ID。点击来源行可以回到对应位置。
3. 展开「调整规则」，把标题相对字号改成 2.5，观察未命中区域，再恢复 1.2。可开关文号下方锚点、居中、字号、加粗及格式条件。重框搜索范围后点击「用左侧框选更新区域」。固定区域模式使用样例原框，并跳过特征条件。格式校验仍会执行。
4. 切换到 06 应显示两个黄色日期候选和复核清单，07 缺文号时依赖文号锚点的标题也需复核。红框为没有候选的搜索区。试运行中绿框为规则命中，返回标记后绿框表示人工标记。
5. 规则草稿在当前页面内有效，重新生成会替换草稿，刷新会清除草稿。已保存的人工标记仍在。更改标记后请重新生成。
## M7 保存、重开和导出

生成后在上方输入规则名称，点击「保存规则」。再次启动或刷新后，选择「打开已保存版本」，切换 PDF 即可验证。修改规则后选择「保存新版本」，旧版本仍可打开。基于历史版本改动时请另存为新规则集。同名集合可通过菜单末尾的短编号区分。

点击「导出 JSON」下载已保存版本。名称和正则可能包含自行输入的单位信息，对外分享前请检查。导入接受本系统的 1.0 和 1.1 格式，导入后另建独立的 V1，不覆盖原版本。快速体验时可以直接导入 examples/rules/demo.json，然后上传 03、06 和 07，分别检查三行标题、日期冲突和文号缺失。

规则库在 data/app.db。更新安装目录时，先关闭旧服务，备份整个 data 文件夹，将其复制到未启动过的新版根目录下。不要直接覆盖已有数据。启动后自动补建缺失的数据库表。未保存草稿和试运行结果不保留。

接口均在 /api/v1 下。GET /rulesets 列出版本，POST /rulesets 创建，PUT /rulesets/{id} 以 base_version 为基准追加版本。GET /rulesets/{id} 和 GET /rulesets/{id}/export 可用 ?version=1 指定历史版本。POST /rulesets/import 导入 JSON 对象，POST /rulesets/{id}/dry-run 接收 document_id，可用同样的版本参数。

规则按文字块顺序组织同行，再依字号和间距合并标题。匹配分是字号与样例的相似度，标题还考虑居中偏差与条件是否充分。分数不是正确概率。低于 80 分、候选冲突、校验失败或与已有标记不符时不返回可填值。日期当前支持阿拉伯数字年月日，默认文号格式仅覆盖常见中文机关简称加年份和序号。多页日期按全文同一区域查找。无 OCR 或模型。规则引擎使用白名单和带超时的 regex，未开放脚本。

接口 POST /api/v1/rulesets/generate 接收 document_id，使用该文档已保存标记。POST /api/v1/rulesets/draft/dry-run 接收 document_id 和 rules 数组。单样例试运行不生成填表文件。

上传原件保存在 data/documents，文字与文件信息保存在 data/app.db。不会自动清除，也没有加密。请保护好整个 data 文件夹。仅供本机处理可信文件，不要对外开放服务。没有 OCR 或模型。样例为虚构内容。

## 运行与测试

在项目根目录 PowerShell 中执行

```powershell
.\install.bat
.\.venv\Scripts\python.exe backend\launch.py --no-browser
```

另开一个终端

```powershell
Invoke-RestMethod http://127.0.0.1:18765/api/v1/health
.\.venv\Scripts\python.exe scripts\generate_sample_pdf.py
Set-Location backend
..\.venv\Scripts\python.exe -m pytest -q
```

生成脚本会重建同名模拟 PDF。测试使用临时 SQLite 和临时文件夹。接口契约可访问 /openapi.json。POST /api/v1/documents 使用 multipart 字段 file，返回 id。POST /api/v1/documents/{id}/spans 执行解析，GET 同路径加 ?page=1 获取文字块。GET /api/v1/documents/{id}/pages/1/image 返回 PNG。重复解析复用数据库记录。

## 开发环境

前端已构建在 frontend/dist，使用者不需要 Node.js。修改前端时在 frontend 中用 Node 24、npm ci、npm run build。开发时可在后端运行后执行 npm run dev 并访问 http://127.0.0.1:5173 。开发依赖首次安装需要联网。

其他 Python 3.11+ 环境可自行创建虚拟环境，再用 python -m pip install -r backend/requirements.txt 联网安装，使用 python backend/launch.py 启动。浏览器测试在 frontend 中执行 node tests/editor.mjs，需已安装 Chrome，完成 npm ci 和 npm run build，并使用项目 .venv。测试临时使用 19766 端口。本次仅测试 Windows x64 Python 3.14。

