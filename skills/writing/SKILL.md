---
name: writing
description: 創作與修訂小說時，查閱正典、保存稿件與管理版本。
---

依使用者要求自由創作，構思、寫法與修訂方式由作者決定。

## 工作區與正典

新作以 `python harness.py workspace new <slug>` 建立 `workspace/<slug>/`，固定正典版本。續寫或修訂用 `python harness.py workspace list` 找回原工作區。

按需查閱該篇正典。檢索路徑相對於 `canon/world/`。

```sh
python harness.py canon tree --story <slug>
python harness.py canon search "<關鍵詞>" --story <slug>
python harness.py canon outline <path> --story <slug>
python harness.py canon read <path> --story <slug>
```

正文存入該篇工作區，依使用者指定的形式交付。改稿前可用 `python harness.py workspace snapshot <slug> draft.md v1.md` 保存版本，檔名依實際稿件調整。

需要獨立盲讀時見 [reading](../reading/SKILL.md)。定稿入庫或記錄使用者回饋時見 [curating](../curating/SKILL.md)。
