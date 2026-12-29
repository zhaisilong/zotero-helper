# zotero-helper

[English](README.md) · **简体中文**

给 agent（Codex、Claude Code）一份论文清单，拿回一个文件夹或压缩包：改好名的 PDF，加上 BibTeX。过程中可以顺便补全你的 Zotero 文库：加入缺的条目、填上空字段、附上 PDF。

工具只用 JSON 报告事实。读清单、判断两个标题是不是同一篇、选哪个版本，都交给 agent，按[一页长的技能](skills/zotero-helper/SKILL.md)来做。

## 快速开始

需要 [uv](https://docs.astral.sh/uv/) 和 Zotero 7 以上。在 Zotero 的 设置 > 高级 里勾选“允许此计算机上的其他应用程序与 Zotero 通信”，并保持 Zotero 运行。

```sh
uv tool install git+https://github.com/zhaisilong/zotero-helper
zotero-helper doctor
```

`doctor` 会列出 Zotero 版本、条目数和分类。[安装技能](docs/installations.md#install-the-skill)后，在任何项目里都能用。zotero-mcp 的配置见[安装文档](docs/installations.md)。然后对 agent 说：

> 用 zotero-helper 技能处理 papers.md：我没有的加到分类“Reading”，再把所有 PDF 和 bib 打包成压缩包给我。

## 命令

| 命令 | 作用 | Zotero |
| --- | --- | --- |
| `zotero-helper doctor` | 版本、条目数、分类 | 只读 |
| `zotero-helper find 查询...` | 在“我的文库”里查 | 只读 |
| `zotero-helper lookup 查询... -o 前缀` | 查元数据，写出 `前缀.json` 和 `前缀.bib` | 不需要 |
| `zotero-helper add 前缀.json [-c 分类]` | 导入这些条目；加 `--fill` 会补全已有条目 | 写入 |
| `zotero-helper pdf 编号... -o 目录` | 从 arXiv 下载 PDF | 不需要 |
| `zotero-helper export -f 清单.json -o 目录 --zip` | 改好名的 PDF、`references.bib`、`manifest.json` 和压缩包 | 只读 |

查询可以是 DOI、arXiv 编号、`PMID:123`、含有它们的网址，或者标题。`-f 文件` 每行读一个查询。

## 元数据从哪来

主源是 doi.org，它会转给登记这个 DOI 的机构（Crossref、DataCite 等）。辅源是 OpenAlex，负责按标题检索、补主源的空字段，并在主源没有回应时顶上。不抓取出版社网站；只有登记机构给不出数据时，才读论文页面里的引文标签（多见于中文 DOI）。

每条记录都写明来源 `source`、补过的字段 `filled` 和仍然缺的字段 `missing_fields`。按标题检索只返回候选，由 agent 比对作者和年份后决定。完整流程和访问频率见[架构文档](ARCHITECTURE.md#how-metadata-is-found)。

## 导入 Zotero

`add` 支持 Zotero 7 以上，不需要密钥。DOI、arXiv 编号或 PMID 已在库里的论文报告为 `exists`，不会重复导入。加 `--dry-run` 只预览。

`add` 和 `export` 都会先检查整份清单，再动手写：

- 标识符冲突或本地 PDF 有问题，整批停下，按 `problems` 里的行号改好再跑。没有 PDF 就不写 `pdf`。
- 库里有重复条目的论文只跳过那一篇，重复的条目列在 `keys` 里；在清单里用 `key` 指定一个即可。
- 重复列出的论文只处理一次，后面几行给的 PDF 也能用。

## 补全文库

`add --fill` 只填空字段，只给没有 PDF 的条目附加 PDF，不改已有内容，写完会重新读取确认。它通过 zotero-mcp 自带的 `zotero-cli` 写入，需要 Zotero 10 以上。

## arXiv 的 PDF

`add --arxiv-pdf` 给导入的 arXiv 论文下载并附上 PDF；`pdf` 只下载到文件夹。两者都取最新版本。PDF 下载失败时条目照样导入，原因写在 `pdf_error` 里。

## 导出

一篇论文只导出一个 PDF 和一条引文。补充材料（SI）和多余的副本留在 Zotero，名字列在 `other_pdfs` 里。PDF 文件名和 BibTeX 引用键一致，以 Zotero 里的引用键为准；没有的才用清单里给的名字。

引文默认照搬 Zotero。想补齐空字段，加 `--fill`：

```sh
zotero-helper export -f list.json -r new.json --fill -o refs --zip
```

它只补导出的这一份，Zotero、引用键和文件名都不变，每个补入字段的来源记在 `manifest.json` 的 `filled` 里。各字段含义见[指南](docs/guide.md)。

## 设置

两个环境变量都可以不设，写在哪里见[安装文档](docs/installations.md#4-set-an-openalex-key-optional)。

| 变量 | 用途 |
| --- | --- |
| `ZOTERO_HELPER_EMAIL` | 发给元数据服务的联系邮箱，留了邮箱的访问会得到更好的待遇 |
| `OPENALEX_API_KEY` | openalex.org 的免费密钥；不设的话每天能做的标题检索较少 |

## 已知限制

- 给已有条目补 PDF（`add --fill`）还只做过模拟测试。查询、导入、导出和补空字段都在 Zotero 11 的真实文库上用过。
- 只从 arXiv 下载 PDF，附加到 Zotero 需要 7.0.20 以上。其他论文请在 Zotero 里用自己的权限获取，再导出。
- 只处理“我的文库”，不含群组文库。
- 不指定分类时，新条目放进 `Inbox`，没有会自动新建；用 `-c` 指定的分类要先建好。
- 不会改正已有条目里的错误内容，请在 Zotero 里改，或用 [zotero-mcp](https://github.com/54yyyu/zotero-mcp)。
- 知网登记的 DOI 往往只有标题和作者。
- 标题检索要求每个词都出现在标题里，清单里有错字就可能搜不到，减少几个词再试。

## 文档

[架构](ARCHITECTURE.md) · [安装](docs/installations.md) · [指南](docs/guide.md) · [计划](docs/plan.md) · [更新记录](CHANGELOG.md)，均为英文。
