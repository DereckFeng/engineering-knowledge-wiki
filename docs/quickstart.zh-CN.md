# 工程知识 Wiki

查询一条工程结论，同时查看原文行号、适用条件和资料版本。代码、数据库和演示在本地运行。

## Windows 三分钟试用

在项目目录打开 PowerShell。需要带 SQLite FTS5 的 Python 3.11 或更新版本。

```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install .
.\.venv\Scripts\engineering-wiki.exe --db demo.sqlite demo
.\.venv\Scripts\engineering-wiki.exe --db demo.sqlite query "斯蒂芬-玻尔兹曼常数" --include-candidates
.\.venv\Scripts\engineering-wiki.exe --db demo.sqlite query "斯蒂芬-玻尔兹曼常数" --include-candidates --history
```

当前结果指向 NIST 发布的 2022 CODATA 表第 334 行。加上 `--history` 可看 2014 表第 317 行。复制查询结果的完整 `id`，用 `trace ID` 查看原文及状态。

合成网格算例可用 `query "网格差异" --include-candidates` 查看。导入校验保留两个网格规模、相同边界条件和 `< 3%` 限定。演示中把原文所述数字改写为 `< 30%` 会被拒绝。该算例仅用于验证程序。

## 导入自有资料

按[证据包格式](evidence-format.md)准备 UTF-8 原文和对应的 JSON。原文的页码或原始行号由制包者提供。提前使用 PDF 解析器时，保留原始定位并人工核对表格、公式和跨行限定词。

默认记录是候选。业务审核人复核后，导入操作可通过 `--reviewed-by NAME` 留下署名。替换已有资料时，先用 `status` 查看当前 SHA-256，再传入 `--supersedes SOURCE=SHA256`。可用 `export wiki.md --include-candidates` 生成可阅读的结果。

## Codex

装好 Python 命令后，从本目录执行 `codex plugin marketplace add .`。启用插件后，用它查询已选数据库中的当前结论、原文和版本。发布版的宿主验收状态见[验证记录](validation.md)。
