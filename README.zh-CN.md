# zotero-helper

[English](README.md) · **简体中文**

给 agent（Codex、Claude Code）用的命令行工具：读一份论文清单，查哪些已经在 Zotero 里，给缺的补上正确的元数据并导入，最后导出一个包含 BibTeX、RIS 和 PDF 的文件夹。

工具只用 JSON 报告事实。读清单、判断两个标题是不是同一篇、选哪个版本，都交给 agent，按[指南里的流程](docs/guide.md)来做。

## 快速开始

需要 [uv](https://docs.astral.sh/uv/) 和 Zotero 7 以上。在 Zotero 的 设置 > 高级 里勾选“允许此计算机上的其他应用程序与 Zotero 通信”，并保持 Zotero 运行。

```sh
uv tool install git+https://github.com/zhaisilong/zotero-helper
zotero-helper doctor
```

`doctor` 会列出 Zotero 版本、条目数和分类。zotero-mcp 的安装、版本说明以及 Codex / Claude 的接入，见[安装文档](docs/installations.md)。然后对 agent 说：

> 读 zotero-helper 的 docs/guide.md，然后处理 papers.md：我没有的加到分类“Reading”，全部导出到 refs/。

## 命令

| 命令 | 作用 | Zotero |
| --- | --- | --- |
| `zotero-helper doctor` | 版本、条目数、分类 | 只读 |
| `zotero-helper find 查询...` | 在“我的文库”里查 | 只读 |
| `zotero-helper lookup 查询... -o 前缀` | 查元数据，写出 `前缀.json`、`.bib`、`.ris` | 不需要 |
| `zotero-helper add 前缀.json -c 分类` | 导入这些条目；加 `--arxiv-pdf` 会附上 arXiv 的 PDF | 写入 |
| `zotero-helper pdf 编号... -o 目录` | 从 arXiv 下载 PDF | 不需要 |
| `zotero-helper export KEY... -o 目录` | 写出 `references.bib`、`references.ris`、`pdfs/`、`manifest.json` | 只读 |

查询可以是 DOI、arXiv 编号、`PMID:123`、含有它们的网址，或者标题。`-f 文件` 每行读一个查询。

## 元数据从哪来

查的是登记机构和开放接口，不抓取出版社网站；只有登记机构给不出数据时，才读论文页面里的引文标签（多见于中文 DOI）。

主源是 doi.org，它会转给登记这个 DOI 的机构（Crossref、DataCite 等）。辅源是 OpenAlex，负责按标题检索、补主源的空字段，并在主源没有回应时顶上。每条记录都写明来源 `source`、补过的字段 `filled` 和仍然缺的字段 `missing_fields`。按标题检索只返回候选，由 agent 比对作者和年份后决定。完整流程和访问频率见[架构文档](ARCHITECTURE.md#how-metadata-is-found)。

可选的环境变量：`ZOTERO_HELPER_EMAIL`（发给元数据服务的联系邮箱）、`OPENALEX_API_KEY`（免费，不设的话每天能做的标题检索较少）。写在哪里见[安装文档](docs/installations.md#4-set-an-openalex-key-optional)。

## 已知限制

- 目前只在模拟的 Zotero 上测试过，还没在真实文库上跑过。第一次用 `add` 请先导入到测试分类。
- 只从 arXiv 下载 PDF，附加到 Zotero 需要 7.0.20 以上。其他论文请在 Zotero 里用自己的权限获取，再导出。
- 只处理“我的文库”，不含群组文库。
- 分类要先在 Zotero 里建好。
- 不能修改已有条目，请在 Zotero 里改，或用 [zotero-mcp](https://github.com/54yyyu/zotero-mcp)。
- 知网登记的 DOI 往往只有标题和作者。
- 标题检索要求每个词都出现在标题里，清单里有错字就可能搜不到，减少几个词再试。
