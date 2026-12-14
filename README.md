# Writing Harness

Deep canon, thin harness, freehand writer.

獨立的 LLM 小說創作工具。Git 管理正典版本，CLI 負責確定性檢索與稿件持久化；創作由宿主 Agent 自主完成。沒有模型 API 或固定工作流；作者可自行研究或委派宿主子代理。

## 初始化

需要 Python 3.10+、Git（支援 sparse-checkout）。無第三方 Python 依賴。先在創作 Agent 外部完成建置，再於本地目錄開啟新的創作上下文。以下以《雪奈》為例：

```sh
git clone https://github.com/XDkab1g0n/writing-harness.git
cd writing-harness
python bootstrap.py --canon-url https://github.com/XDkab1g0n/yukina-repo.git --library-url https://github.com/XDkab1g0n/yukina-zero-night.git
```

bootstrap 建立 canon 與 workspace；library 選用。既有目錄保留原狀，不自動 pull、覆寫或推送。舊作品庫以 sparse-checkout 取用品味、作品與範文，不在其工作樹展開舊正典與舊流程（Git 物件仍可能包含其他檔案）。也可使用自有的本地 library。

```text
canon/world/                  # 唯一正典
library/taste.md              # 通用品味檔（選用）
library/method/taste_memory.md # 舊《雪奈》品味檔（替代入口）
library/method/idea_log.md    # 作品紀錄（選用）
library/stories/              # 作品庫
library/examples/             # 佳作與片段
workspace/                    # 進行中稿件、版本與回饋
```

在已初始化的工作環境中啟動 Agent，給具體創作目標即可。例如：「讓整個地下世界見識銀色幽靈究竟有多可怕，寫成一篇現在篇小說。」AGENTS.md 是支援該入口的宿主之發現提示；其他宿主直接提供 writing skill。

## Agent Skills

- [writing](skills/writing/SKILL.md)：作者自主取用正典、構思、寫作與修訂，內含按需讀取的戰鬥（[combat.md](skills/writing/references/combat.md)）與少女群像日常（[ensemble.md](skills/writing/references/ensemble.md)）工藝參考。範文選用；品味雷點不作為初稿指令。
- [reading](skills/reading/SKILL.md)：在獨立上下文純盲讀正文並校準讀者品味，不查證正典（正典核對由作者負責或視需要另行單獨委派）。交接正文路徑、使用者要求、回饋輸出路徑，以及存在時的品味檔案路徑（優先 library/taste.md，否則 library/method/taste_memory.md）。

子代理由宿主提供，本工具不模擬獨立 Agent。無子代理時可自審，但不能稱為獨立冷讀。Skills 不需全部預載。

## 讀者品味與作品庫

正典回答人物與世界是什麼；品味與佳作提供使用者偏好的閱讀體驗，不具有正典效力。作者與 Reader 可按需選讀佳作，不把整套範文固定塞入上下文，也不將舊專案的流程約束搬回來。

使用者給出真實讀後回饋時，可依其意圖把偏好與相關作品記入 library 的品味檔，保留來源與脈絡；不要把模型自評寫成讀者回饋。作品經使用者接受後可存入 library/stories/ 並補作品紀錄。library 若是 Git repo，長期保存由使用者或宿主依授權提交、推送；bootstrap 不代為發布。canon、library、workspace 各自獨立，使用者資料不屬於通用工具。

## CLI

```sh
python harness.py workspace new my-story
python harness.py --story my-story canon tree characters/sakuya-yukina
python harness.py --story my-story canon read characters/navigator/profile.md
python harness.py workspace snapshot my-story draft.md v1.md
```

每篇作品建立時保存正典 commit 於 .canon-ref；使用 --story 讀取該版本。未指定 story 時讀 HEAD，可用 --ref 指定版本。CLI 不修改正典。工作區可自由增刪筆記與草稿；snapshot 不覆寫既有版本。

| 命令 | 功能 |
|---|---|
| canon tree [scope] --depth N --limit N | 語義目錄探索，預設深度 2、80 筆 |
| canon search QUERY --scope PATH --limit N --order files/path | 字面搜尋，預設跨檔顯示 20 筆，附行號 |
| canon read PATH --start N --lines N | 讀取原文，預設 100 行 |
| workspace new NAME | 建立稿件目錄，固定正典 commit |
| workspace list | 列出作品與正典版本 |
| workspace snapshot NAME SOURCE DESTINATION | 保存 Markdown 稿件版本，不覆寫 |

全域參數放在命令之前。以 --canon PATH、--workspace PATH 或環境變數 WH_CANON、WH_WORKSPACE 指向其他專案；bootstrap 另接受 --library PATH 或 WH_LIBRARY。自訂路徑請使用相同環境變數或告知宿主。正典 Git repo 須有 world/ 目錄；檢索路徑可省略 world/。無字面命中不代表未設定。

搜尋預設 `--order files`。掃完指定範圍後，每檔先取一筆，優先顯示命中的標題、其次正文，再逐輪補其他命中。只命中連結的檔案也參與首輪；推定為純導覽的結果排在顯示清單末尾，以 `[nav]` 標記。導覽用來找原文，不算另一份設定。

若結果截斷，末行會列出剩餘筆數、已顯示檔數與完整列出的 `--limit`。可縮小 `--scope` 至單一檔案，或用 `canon read PATH --start N --lines N` 讀上下文。需要原始路徑、行號順序和未標記的輸出時，加 `--order path`。

## 測試

```sh
python -m unittest discover -s tests -v
```
