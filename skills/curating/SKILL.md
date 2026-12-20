---
name: curating
description: 完稿驗收後將正文入庫、依真實讀者回饋維護品味與精選範文，並同步發布至 library。
---

# Curating｜完稿入庫與讀者品味維護

僅在使用者明確驗收定稿或提供真實讀後回饋後啟用，寫作與盲讀階段不載入本指令。

1. **檢查遠端同步**：先執行 `python harness.py status --fetch` 確認 `library/` 處於最新且乾淨狀態（未同步時先告知使用者處理，不強行覆寫）。
2. **正文入庫或補記評價（CLI）**：
   - **新定稿入庫**（確認檔案僅含純正文）：
     `python harness.py library archive <story> <source.md> <篇名> --period "<時期>" --summary "<一句話發展>" [--note "<讀者評語>"]`
     - 若僅更新既有作品的正文或整列欄位且工作區仍在，可加 `--overwrite`。
   - **工作區已清理，僅補記或更新既有作品評價**（如將 `待讀` 更新為真實評語）：
     `python harness.py library note <篇名> --note "<讀者評語>"`
   - 嚴禁把模型自評或盲讀審稿充當讀者回饋寫入；未讀時 `--note` 維持 `待讀`。
3. **品味調整**：僅在收到使用者真實讀後回饋時，視其意圖更新 `library/taste.md`（保留作品名稱與具體脈絡）。全檔維持 50 行以內；超限時合併或精簡已穩定內化的舊條目。
4. **範文精選與表現層採礦（選用）**：
   - 當使用者特別肯定某段寫法值得作為標竿時，原字節錄至 `library/examples/` 對應主題檔並附簡評，同步更新 `library/examples/README.md` 的標竿表與精確行號（`Lstart–Lend`）。
   - 若本次有極具代表性的台詞或視知覺，可補 1–2 句至 `library/voices/` 對應角色卡（全檔維持 80 行內）。
   - 若某輪修訂明確修正了反覆出現的 AI 慣性，可將該處「Before → After」萃取為 1 張精簡 `### ` 卡片存入 `library/contrasts/`。
   - 若定稿留下值得延續的街頭傳聞或生活痕跡，可於 `library/echoes.md` 補 1 行非正典餘波（全檔維持 50 行內）。
5. **驗證、發布與清理**：
   - 執行 `python harness.py library check`，確認編碼、換行、總目連結、`taste.md`／`echoes.md`／`voices/` 行數、`contrasts/` 與 `storylets/` 卡片結構及範文行號完整性全數通過。
   - 依使用者授權於 `library/` 內 `git commit`並 `git push`。
   - 確認雲端同步後，依需求執行 `python harness.py workspace clean <story>` 清理已完成的工作區。
