# 许可与对应源码

公文解析台的项目代码采用 GNU Affero General Public License 第 3 版（SPDX 标识 AGPL-3.0-only）。完整条款见 [LICENSE](LICENSE)。软件按现状提供，无任何担保。第三方组件保留各自的版权和许可。

- [M9.6 项目代码、构建脚本和测试](https://github.com/lqx7626-create/gov-pdf-extractor/tree/main)
- [v1.0.0 项目代码、构建脚本和测试](https://github.com/lqx7626-create/gov-pdf-extractor/tree/v1.0.0)
- [下载 v1.0.0 对应源码](https://github.com/lqx7626-create/gov-pdf-extractor/releases/download/v1.0.0/GovPDF-v1.0.0-source.zip)
- [PyMuPDF 1.26.7 源码](https://github.com/pymupdf/PyMuPDF/tree/1.26.7)
- [MuPDF 1.26.12 源码](https://github.com/ArtifexSoftware/mupdf/tree/1.26.12)

Windows 包使用未修改的 PyMuPDF 1.26.7 及其中的 MuPDF 1.26.12。获取 MuPDF 的第三方子模块时请使用 git clone --recursive --branch 1.26.12 https://github.com/ArtifexSoftware/mupdf.git 。

项目的 Python 依赖及前端依赖分别见 backend/requirements.txt 和 frontend/package-lock.json。构建命令见 README.md。桌面包的 licenses 目录和文件名带 LICENSE 的文本包含第三方许可，PDF.js 许可位于 _internal/frontend/dist/pdfjs/LICENSE。
