---
name: curating
description: 將已驗收的定稿入庫，維護讀者回饋、品味與範文。
---

使用者驗收定稿後才入庫。評價與品味只記錄使用者的真實回饋，沒有評語時保留「待讀」。

## 作品庫操作

有遠端時先用 `python harness.py status --fetch` 檢查同步狀態，保留既有變更。依需要選用以下命令。

```sh
python harness.py library archive <slug> <正文.md> "<篇名>" --period "<時期>" --summary "<摘要>"
python harness.py library note "<篇名>" --note "<讀者評語>"
python harness.py library check
```

- `archive` 同步更新正文與總目，可加 `--note`。確認要替換既有版本時才用 `--overwrite`。
- `note` 可在工作區清理後更新總目。品味記在 `library/taste.md`，保留來源與脈絡，限 50 行。
- 使用者指定為範文的片段按原文收入 `library/examples/`，同步更新該目錄的 `README.md` 與行號範圍。
- 變更後執行 `library check`。依授權在 `library/` 提交與推送。僅在確認已保存且獲准清理後，才執行 `python harness.py workspace clean <slug>`。
