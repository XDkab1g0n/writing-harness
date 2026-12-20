# Writing Harness

Deep canon, thin harness, freehand writer.

獨立的 LLM 小說創作工具。Git 管理正典版本，CLI 負責確定性檢索與稿件持久化；創作由宿主 Agent 自主完成。沒有模型 API 或固定工作流；作者可自行研究或委派宿主子代理。

## 初始化

需要 Python 3.10+ 與 Git。無第三方 Python 依賴。本地已有 `canon/` 或 `library/` 時直接沿用不覆寫；缺少任一目錄時執行 `bootstrap.py` 從遠端取得。以下以《雪奈》為例：

```sh
git clone https://github.com/XDkab1g0n/writing-harness.git
cd writing-harness
python bootstrap.py --canon-url https://github.com/XDkab1g0n/yukina-repo.git --library-url https://github.com/XDkab1g0n/yukina-library.git --fetch
```

`bootstrap.py` 僅在目標不存在時完整 clone 遠端，既有目錄保留原狀，不自動 pull、覆寫或推送；加 `--fetch` 會向遠端檢查本地分支是否落後或有未提交變更。`library` 選用，也可使用自有的本地資料夾。

```text
canon/world/                  # 唯一正典
library/taste.md              # 讀者品味檔（選用，50 行內）
library/stories/README.md     # 作品總目（選用）
library/stories/              # 定稿作品正文
library/examples/README.md    # 精選範文導覽（選用）
library/examples/             # 按氣質分類的佳作片段
library/voices/               # 非正典角色語體卡（選用，每檔 80 行內）
library/contrasts/            # Before → After 品味對照卡（選用）
library/storylets/            # 張力種子與形式制約卡（選用）
library/echoes.md             # 非正典街頭餘波簿（選用，50 行內）
workspace/                    # 進行中稿件、版本與回饋
```

在已初始化的工作環境中啟動 Agent，給具體創作目標即可。例如：「讓整個地下世界見識銀色幽靈究竟有多可怕，寫成一篇現在篇小說。」AGENTS.md 是支援該入口的宿主之發現提示；其他宿主直接提供 writing skill。

## Agent Skills

- [writing](skills/writing/SKILL.md)：作者自主取用正典（預設起草用 `--view prose`）、破題發散後自由起草與修訂，內含按需讀取的戰鬥（[combat.md](skills/writing/references/combat.md)）、少女群像日常（[ensemble.md](skills/writing/references/ensemble.md)）及跨模型選角／多演員排演協議（[casting-and-rehearsal.md](skills/writing/references/casting-and-rehearsal.md)）。範文與語體卡選用；品味雷點不作為初稿指令。
- [reading](skills/reading/SKILL.md)：在獨立上下文純盲讀正文，以實際閱讀魅力與雙向節奏校準為主，只抓結構安全牌與出戲硬傷、不追會計總帳，不查證正典。交接正文路徑、使用者要求、回饋輸出路徑，以及存在時的 `library/taste.md`。
- [curating](skills/curating/SKILL.md)：僅於使用者驗收完稿或給出真實讀後回饋後啟用，負責作品入庫、更新總目、依真實回饋維護 `library/taste.md`、精選範文及選用的 `voices/`、`contrasts/`、`echoes.md`、執行完整性檢查與遠端發布。

子代理由宿主提供，本工具不模擬獨立 Agent。無子代理時可自審，但不能稱為獨立冷讀。Skills 不需全部預載。

## 讀者品味與作品庫

正典回答人物與世界是什麼；品味與佳作提供使用者偏好的閱讀體驗，不具有正典效力。作者與 Reader 可按需選讀佳作，不把整套範文固定塞入上下文，也不將舊專案的流程約束搬回來。

使用者給出真實讀後回饋時，可依 [curating](skills/curating/SKILL.md) 把偏好與作品記入 `library/taste.md` 與 `library/stories/`，保留來源與脈絡；不要把模型自評寫成讀者回饋。`library` 若是 Git repo，長期保存由使用者或宿主依授權提交、推送；`bootstrap.py` 不代為發布。`canon`、`library`、`workspace` 各自獨立，使用者資料不屬於通用工具。

## CLI

```sh
python harness.py status --fetch
python harness.py workspace new my-story
python harness.py canon tree characters/sakuya-yukina --meta --story my-story
python harness.py canon search "銀色幽靈 假釋" --exclude history --story my-story
python harness.py canon outline characters/sakuya-yukina/equipment/zero-night.md --story my-story
python harness.py canon read characters/navigator/profile.md --section 能力 --story my-story
python harness.py library example 熱牛奶
python harness.py workspace snapshot my-story draft.md v1.md
python harness.py library archive my-story draft.md 篇名 --period "18 歲現在篇" --summary "故事摘要"
python harness.py library note 篇名 --note "讀者評語"
python harness.py library check
```

每篇作品建立時保存正典 commit 於 .canon-ref；使用 --story 讀取該版本。未指定 story 時讀 HEAD，可用 --ref 指定版本。CLI 不修改正典。工作區可自由增刪筆記與草稿；snapshot 與 library archive 預設不覆寫既有版本。

| 命令 | 功能 |
|---|---|
| status [--fetch] | 檢視 canon／library 本地與遠端同步狀態及工作區稿件數 |
| canon tree [scope] --depth N --limit N [--meta] | 語義目錄探索，預設深度 2、80 筆；`--meta` 附行數與標題 |
| canon search QUERY [--scope PATH] [--exclude PATH] [--regex \| --any] --limit N --order files/path | 批次檢索正典，預設多詞 AND 與跨檔首輪覆蓋 |
| canon outline PATH... | 列出正典檔案的標題層級與起訖行號（可多檔） |
| canon read PATH... [--start N --lines N \| --section QUERY] [--view spec/prose] | 批次讀取正典原文或指定章節；`--view prose` 略過規格表、純參數清單與 `spec-only` 區塊 |
| workspace new NAME | 建立稿件目錄，固定正典 commit |
| workspace list | 列出作品與正典版本 |
| workspace snapshot NAME SOURCE DESTINATION | 保存 Markdown 稿件版本，不覆寫 |
| workspace telemetry NAME SOURCE | 輸出稿件引號密度、HUD 數值、全庫中位數對照與重複／飽和母題遙測（唯讀） |
| workspace clean NAME | 安全清除已完成的工作區目錄 |
| library archive NAME SOURCE TITLE --period P --summary S [--note N] | 正規化寫入 `stories/` 並置頂更新 `stories/README.md` |
| library note TITLE --note N [--period P --summary S] | 不需工作區直接更新 `stories/README.md` 評價與備註 |
| library example [QUERY] | 列出精選範文索引，或依 `examples/README.md` 精確行號取出單段 |
| library voice [QUERY] | 列出或讀取 `library/voices/` 非正典角色語體卡 |
| library contrast [QUERY] | 列出或讀取 `library/contrasts/` 的 Before → After 品味對照卡 |
| library spark [--count N] [--seed S] [--no-echo] | 跨類抽取 `library/storylets/` 張力種子與可選 `echoes.md` 餘波 |
| library check | 檢查編碼換行、`stories/` 索引同步、`taste.md`／`echoes.md`／`voices/` 行數、卡片結構與範文完整性 |

全域參數（`--canon`、`--workspace`、`--library`、`--story`、`--ref`）可放在命令之前或之後；亦可透過環境變數 `WH_CANON`、`WH_WORKSPACE`、`WH_LIBRARY` 指定路徑。於上層目錄執行時會自動回退解析工具所在目錄下的 `canon/`、`workspace/`、`library/`。正典 Git repo 須有 `world/` 目錄；檢索路徑支援 `/` 或 Windows `\`，可省略 `world/`，亦會自動剝除誤帶的 `canon/` 前綴。無字面命中不代表未設定。

搜尋預設 `--order files`。掃完指定範圍後，每檔先取一筆，優先顯示命中的標題、其次正文，再逐輪補其他命中。只命中連結的檔案也參與首輪；推定為純導覽的結果排在顯示清單末尾，以 `[nav]` 標記。導覽用來找原文，不算另一份設定。

若結果截斷，末行會列出剩餘筆數、已顯示檔數與完整列出的 `--limit`。可縮小 `--scope` 至單一檔案，或用 `canon read PATH --start N --lines N` 讀上下文。需要原始路徑、行號順序和未標記的輸出時，加 `--order path`。

## 測試

```sh
python -m unittest discover -s tests -v
```
