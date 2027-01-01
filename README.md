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
canon/world/                  # 正典主讀本（預設檢索範圍）
canon/appendix/               # 同版正典附錄（選用）
library/taste.md              # 讀者品味檔（選用，50 行內）
library/stories/README.md     # 作品總目（選用）
library/stories/              # 定稿作品正文
library/examples/README.md    # 精選範文導覽（選用）
library/examples/             # 按氣質分類的佳作片段
workspace/                    # 進行中稿件、版本與回饋
```

在已初始化的工作環境中啟動 Agent，給具體創作目標即可。說「寫一篇雪奈的故事」會先收到開頭，說「繼續」就再往前寫一段。想一次讀完，直接指定「這次寫完整篇」。支援 AGENTS.md 的宿主可從該檔進入，其他宿主直接使用 writing skill。

## Agent Skills

- [writing](skills/writing/SKILL.md) 預設逐段創作，讀者指定的範圍優先。正文累積在同一份 `draft.md`，隨時可以改變焦點或停下討論。單一作者自行構思與檢索，依當前場面選讀[戰鬥](skills/writing/references/combat.md)或[群像與日常](skills/writing/references/ensemble.md)的寫作工藝。新作預設不載入範文，初稿不預讀 `library/taste.md`。
- [reading](skills/reading/SKILL.md) 僅在讀者要求獨立盲讀時啟用。在獨立上下文閱讀正文並校準讀者品味，不查證正典（正典核對由作者負責或視需要另行單獨委派）。交接正文路徑、使用者要求、回饋輸出路徑，以及存在時的 `library/taste.md`；跨環境無法共檔時，改由宿主內嵌原文並代存回饋。
- [curating](skills/curating/SKILL.md)：僅於使用者驗收完稿或給出真實讀後回饋後啟用，負責作品入庫、更新總目、依真實回饋維護 `library/taste.md` 與精選範文、執行完整性檢查與遠端發布。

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
python harness.py canon tree appendix --meta --story my-story
python harness.py canon search "時雨" --scope appendix --story my-story
python harness.py canon search "時雨" --scope all --story my-story
python harness.py canon outline characters/kamishiro-tsubaki.md --story my-story
python harness.py canon read characters/kamishiro-tsubaki.md --section 與雪奈 --story my-story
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
| canon read PATH... [--section QUERY] [--start N] [--lines N] [--max-bytes N] [--resume N] | 依指定順序完整讀取檔案或章節，附原始行號。只在明確要求時限制輸出。 |
| workspace new NAME | 建立稿件目錄，固定正典 commit |
| workspace list | 列出作品與正典版本 |
| workspace snapshot NAME SOURCE DESTINATION | 保存 Markdown 稿件版本，不覆寫 |
| workspace clean NAME | 安全清除已完成的工作區目錄 |
| library archive NAME SOURCE TITLE --period P --summary S [--note N] | 正規化寫入 `stories/` 並置頂更新 `stories/README.md` |
| library note TITLE --note N [--period P --summary S] | 不需工作區直接更新 `stories/README.md` 評價與備註 |
| library example [QUERY] | 列出精選範文索引，或依 `examples/README.md` 精確行號取出單段 |
| library check | 檢查編碼換行、`stories/` 索引同步、`taste.md` 行數與範文完整性 |

`tree` 與 `search` 預設查 `world/`。要查附錄，指定 `tree appendix` 或 `search QUERY --scope appendix`，也可指定子路徑。用 `all` 同查兩層，排除路徑仍以各自根目錄為準（如 `--exclude appendix/history`）。`outline` 與 `read` 可混讀兩層，附錄路徑須帶 `appendix/`。兩層共用故事鎖定的 Git 版本，沒有附錄的舊版本仍可照常使用。

全域參數（`--canon`、`--workspace`、`--library`、`--story`、`--ref`）可放在命令之前或之後；亦可透過環境變數 `WH_CANON`、`WH_WORKSPACE`、`WH_LIBRARY` 指定路徑。於上層目錄執行時會自動回退解析工具所在目錄下的 `canon/`、`workspace/`、`library/`。正典 Git repo 須有 `world/` 目錄；檢索路徑支援 `/` 或 Windows `\`，可省略 `world/`，亦會自動剝除誤帶的 `canon/` 前綴。無字面命中不代表未設定。

搜尋預設 `--order files`。掃完指定範圍後，每檔先取一筆，優先顯示命中的標題、其次正文，再逐輪補其他命中。只命中連結的檔案也參與首輪；推定為純導覽的結果排在顯示清單末尾，以 `[nav]` 標記。導覽用來找原文，不算另一份設定。

若結果截斷，末行會列出剩餘筆數、已顯示檔數與完整列出的 `--limit`。可縮小 `--scope` 至單一檔案，或用 `canon read PATH --start N --lines N` 讀上下文。需要原始路徑、行號順序和未標記的輸出時，加 `--order path`。

### 讀取正典原文

`tree`、`search` 和 `outline` 用來找位置。`read` 預設輸出所選原文，不限行數或位元組。使用 `--story` 時，請依該篇鎖定版本的目錄選取路徑。以下範例使用《雪奈》分檔版。

```sh
python harness.py canon read characters/sakuya-yukina/overview.md characters/sakuya-yukina/personality-and-dialogue.md
python harness.py canon read characters/sakuya-yukina/school-and-private-life.md --section 神山高中學生
```

`--section` 比對標題中的字串，包含子節，重疊處只印一次。`--start N` 從每份文件的原始第 N 行起選取，`--lines N` 每份最多取 N 行。可搭配章節使用。

若宿主會截斷長輸出，可自行加 `--max-bytes N` 分頁。每頁以 UTF-8 計算，保留完整行，至少輸出一行，續讀提示另計。多檔續讀時保持版本、路徑順序與選取條件不變，依提示加入或更新 `--resume N`，跳過整批已輸出的 N 行原文。舊指令的 `--full` 仍可用，會忽略 `--max-bytes`。

## 測試

```sh
python -m unittest discover -s tests -v
```
