# Writing Harness

Deep canon, thin harness, freehand writer.

獨立的 LLM 小說創作工具。Git 管理正典版本，CLI 負責確定性檢索與稿件持久化，宿主 Agent 負責創作、研究與獨立閱讀。不內建模型 API、不強制工作流。

## 使用

需要 Python 3.10+、Git。無第三方 Python 執行依賴。

```sh
git clone https://github.com/XDkab1g0n/writing-harness.git
cd writing-harness
git clone https://github.com/XDkab1g0n/yukina-repo.git canon
python harness.py workspace new my-story
python harness.py --story my-story canon tree --depth 1
python harness.py --story my-story canon tree characters/sakuya-yukina
python harness.py --story my-story canon search "導航員" --scope characters
python harness.py --story my-story canon read characters/navigator/profile.md
```

將正文寫入 `workspace/my-story/`，自行選擇檔名。需要保存版本時：

```sh
python harness.py workspace snapshot my-story draft.md v1.md
python harness.py workspace list
```

工作區可自由增刪筆記與草稿；snapshot 不覆寫既有版本。每篇作品建立時保存正典 commit 於 `.canon-ref`；使用 `--story` 讀取該版本，避免創作過程混入新版設定。未指定 story 時讀 HEAD，可用 `--ref` 指定版本。CLI 不修改正典。

## Agent Skills

將 [writing](skills/writing/SKILL.md) 提供給主作者；需要時由宿主調用 [research](skills/research/SKILL.md) 或 [reading](skills/reading/SKILL.md)。宿主須具備本地檔案與命令執行能力。子代理由宿主提供，本工具不模擬獨立 Agent。無子代理時可自行查正典，但不能稱為獨立冷讀。

研究與閱讀以問題或稿件路徑交接，不傳遞整份創作上下文。Skills 不需全部預載。

## CLI

| 命令 | 功能 |
|---|---|
| `canon tree [scope] --depth N --limit N` | 語義目錄探索，預設深度 2、80 筆 |
| `canon search QUERY --scope PATH --limit N` | 檔名與正文的字面搜尋，預設 20 筆，附行號 |
| `canon read PATH --start N --lines N` | 讀取原文，預設 100 行 |
| `workspace new NAME` | 建立稿件目錄，固定正典 commit |
| `workspace list` | 列出作品與正典版本 |
| `workspace snapshot NAME SOURCE DESTINATION` | 保存 Markdown 稿件版本，不覆寫 |

全域參數放在命令之前。以 `--canon PATH`、`--workspace PATH` 或環境變數 `WH_CANON`、`WH_WORKSPACE` 指向其他專案；正典 Git repo 須有 `world/` 目錄。路徑可省略 `world/`。搜尋結果不是語義判決，無命中不代表未設定。

使用者作品、範文、品味與正典均留在獨立資料庫或工作區，不屬於工具。

## 測試

```sh
python -m unittest discover -s tests -v
```
