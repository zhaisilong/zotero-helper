# Installation

Two tools work side by side. Install zotero-helper for paper lists; add zotero-mcp if you also want your agent to talk to the library (read PDFs, notes, annotations, edit items).

> **Do not install zotero-mcp-server 0.18.1.** On 2026-12-10 someone used the maintainer's account to publish it with a malware downloader for macOS and Windows. It has been removed from PyPI. 0.18.0 and earlier are not affected. The git tags `v0.18.1` and `v0.18.2`, and Docker images `0.18`, `0.18.1`, `latest`, and `main` pulled from that day on, are affected too. If you may have run one, see [Check for the malicious version](#check-for-the-malicious-version).

## Versions

Checked on 2026-12-29.

| Component | Version | Notes |
| --- | --- | --- |
| Zotero | 7 or newer; 10 or newer recommended | 10.0 (2026-08-17) added local writing; 11.0 came out on 2026-12-21 |
| zotero-helper | the `main` branch | Python 3.10+; there are no release tags |
| zotero-mcp-server | **0.18.0** | Python 3.10+; the latest clean release (2026-12-09) |
| uv | any recent version | installs both tools and Python when needed |

The PyPI package is `zotero-mcp-server`. The package called `zotero-mcp` is a different project.

What works with which Zotero:

| Zotero | zotero-helper | zotero-mcp reads | zotero-mcp writes |
| --- | --- | --- | --- |
| 7, 8, 9 | read and export, including `export --fill`. Add new items to an existing collection, with PDFs from 7.0.20 | yes | only through zotero.org, with a web API key |
| 10 and newer | all commands | yes | directly, after one authorization |

Creating the collection `Inbox` and completing existing items with `add --fill` go through `zotero-cli`, which comes with zotero-mcp and needs [permission to write](#allow-writing-zotero-10-or-newer). Everything else works without zotero-mcp. Used on a real library with Zotero 11; for older versions the table follows from Zotero's source code.

## 1. Prepare Zotero

1. Install or update [Zotero](https://www.zotero.org/download/).
2. Open Settings > Advanced and tick "Allow other applications on this computer to communicate with Zotero".
3. Leave Zotero running while you use either tool.

## 2. Install zotero-helper

Install [uv](https://docs.astral.sh/uv/getting-started/installation/) first if `uv --version` fails.

```sh
uv tool install git+https://github.com/zhaisilong/zotero-helper
zotero-helper doctor
```

`doctor` prints the Zotero version, the number of items, and your collections. To get later changes, run `uv tool install --reinstall git+https://github.com/zhaisilong/zotero-helper`.

### Install the skill

The CLI above runs commands. The optional [zotero-helper skill](../skills/zotero-helper/SKILL.md) teaches Codex or Claude Code to turn a paper list into a folder with PDFs and citations. Install zotero-mcp if you want `add` to create Inbox or `add --fill` to update existing items.

Keep a local checkout for the skill. If you already have one, open its root directory and skip the clone.

```sh
git clone https://github.com/zhaisilong/zotero-helper.git
cd zotero-helper
```

On macOS or Linux, link the folder into your [Codex user skills directory](https://developers.openai.com/codex/skills/). For Claude Code, replace the first line with `skills_dir="$HOME/.claude/skills"`. If your Codex already uses `~/.codex/skills`, use `skills_dir="$HOME/.codex/skills"`. Use only one location per tool. If you have a standalone copy, move it outside the skills directory first to preserve your edits.

```sh
skills_dir="$HOME/.agents/skills"
src="$PWD/skills/zotero-helper"
test -r "$src/SKILL.md" &&
  mkdir -p "$skills_dir" &&
  ln -s "$src" "$skills_dir/" &&
  readlink "$skills_dir/zotero-helper"
```

The last line should print the skill directory inside your checkout. Try this read-only request.

> Use the zotero-helper skill to check whether DOI 10.1038/s41586-021-03819-2 is in my library. Stop after checking.

If the skill does not appear, restart the agent.

**Updates.** Keep the checkout in place. The repository owns `skills/zotero-helper/`. Make edits there and run `git pull --ff-only` in the checkout to get upstream changes. The link picks up changes automatically. Update the CLI separately with the `uv tool install --reinstall` command above.

To remove just the link, use the same `skills_dir` value as above.

```sh
link="${skills_dir:?Set skills_dir first}/zotero-helper"
[ -L "$link" ] && unlink "$link"
```

## 3. Install zotero-mcp

Always name the version. An unpinned install or `uvx zotero-mcp-server` takes whatever was published last, which is how the malicious release reached people.

```sh
uv tool install "zotero-mcp-server==0.18.0"
zotero-mcp version          # Zotero MCP v0.18.0
```

For PDF outlines and page images, or for semantic search, install an extra instead:

```sh
uv tool install "zotero-mcp-server[pdf]==0.18.0"
uv tool install "zotero-mcp-server[semantic]==0.18.0"   # large download
```

### Allow writing (Zotero 10 or newer)

`zotero-helper add --fill` uses this permission too.

```sh
zotero-mcp authorize-local
```

Zotero shows a dialog; choose **Always Allow**. "Allow" is good for a single write. `zotero-mcp authorize-local --status` shows what is possible now, and `--revoke` forgets the key.

On Zotero 7 to 9, create a key at [zotero.org/settings/security](https://www.zotero.org/settings/security#applications) and set `ZOTERO_API_KEY` and `ZOTERO_LIBRARY_ID` next to `ZOTERO_LOCAL` below. Keep the key out of any repository.

### Connect Codex

```sh
codex mcp add zotero --env ZOTERO_LOCAL=true -- zotero-mcp serve
codex mcp list
```

This is the same as adding to `~/.codex/config.toml`:

```toml
[mcp_servers.zotero]
command = "zotero-mcp"
args = ["serve"]
env = { ZOTERO_LOCAL = "true" }
```

### Connect Claude Code

```sh
claude mcp add --env ZOTERO_LOCAL=true --transport stdio --scope user zotero -- zotero-mcp serve
claude mcp list
```

Keep the order: with `--env` right before the name, the name is read as another variable.

### Connect Claude Desktop

Add to `~/Library/Application Support/Claude/claude_desktop_config.json` (Windows: `%APPDATA%\Claude\`), then restart the app:

```json
{
  "mcpServers": {
    "zotero": {
      "command": "/Users/you/.local/bin/zotero-mcp",
      "env": { "ZOTERO_LOCAL": "true" }
    }
  }
}
```

Desktop apps often do not see your shell's `PATH`; `which zotero-mcp` prints the full path to use.

### Test it

Ask the agent: "List my Zotero collections." It should call `zotero_get_collections`.

## 4. Set an OpenAlex key (optional)

Title searches use OpenAlex, which allows more of them per day with a free key. Looking up DOIs works without one.

1. Create a key at [openalex.org/settings/api-key](https://openalex.org/settings/api-key).
2. Open `~/.zshenv` in an editor, so that the key does not end up in your shell history:

   ```sh
   touch ~/.zshenv && chmod 600 ~/.zshenv && open -e ~/.zshenv
   ```

3. Add these lines and save. The second one is optional too; it tells metadata services whom to contact.

   ```sh
   export OPENALEX_API_KEY="your key"
   export ZOTERO_HELPER_EMAIL="you@example.org"
   ```

4. Open a new terminal, restart your agent, and check:

   ```sh
   curl -s -o /dev/null -w '%{http_code}\n' "https://api.openalex.org/rate-limit?api_key=$OPENALEX_API_KEY"   # 200: valid, 401: not
   zotero-helper doctor                                                                                       # "OPENALEX_API_KEY": true
   ```

Use `~/.zshenv` and not `~/.zshrc`: agents run commands in shells that do not read `.zshrc`. On Linux with bash, use `~/.profile`. Never put the key in this repository or in a chat.

**Codex** can hide variables whose names contain KEY, SECRET, or TOKEN, depending on its version and settings. Let Codex run `zotero-helper doctor` itself. Only if it reports `false`, add this to `~/.codex/config.toml`:

```toml
[shell_environment_policy]
ignore_default_excludes = true
```

Commands that Codex runs then see all of your variables with such names, not just this one.

## Update

1. Read the [zotero-mcp changelog](https://github.com/54yyyu/zotero-mcp/blob/main/CHANGELOG.md), and wait a few days after a release.
2. Install the version you chose, then restart the agent:

```sh
uv tool install "zotero-mcp-server==X.Y.Z"
uv tool list
```

Coming from 0.17 or earlier with a semantic index: follow "Upgrading: the semantic index" in the changelog first. Without the `semantic` extra there is nothing to migrate.

## Check for the malicious version

Do not start `zotero-mcp` to find out its version, because starting it is what runs the downloader. On macOS:

```sh
uv tool list | grep zotero
ls -la ~/.cache/zotero-mcp/.r /tmp/mp "$TMPDIR/mp" /tmp/.httpcode
```

The folder `~/.cache/zotero-mcp` itself is normal; the file `.r` in it is not. No version 0.18.1 and "No such file" for every path means no known trace. It does not prove that nothing happened if 0.18.1 was installed before.

If something shows up, take the computer offline, and change passwords, API keys, and SSH keys from another device. Details: [SafeDep's analysis](https://safedep.io/blog/zotero-mcp-server-pypi-compromise) and [issue #955](https://github.com/54yyyu/zotero-mcp/issues/955).

## Problems

| What you see | What to do |
| --- | --- |
| `Zotero is not reachable` | Start Zotero |
| `Zotero's local API is off` | Tick the setting in step 1 |
| zotero-mcp says writing "needs Zotero 10 or newer", but you have it | Start Zotero. Versions before 0.16.0 give this message when Zotero is closed |
| `zotero-mcp: command not found` | Run `uv tool update-shell`, then open a new terminal |
| Codex or Claude does not list the server | Use the full path from `which zotero-mcp` as the command |
| `api.openalex.org: HTTP 401` | The OpenAlex key is wrong; correct it or remove it from `~/.zshenv` |
