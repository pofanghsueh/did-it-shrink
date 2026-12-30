# 額度縮水了嗎？（Did it shrink?）

**算出你的 Codex 或 Claude Code 額度，1% 能換到多少用量，有沒有變少。** Claude Code 的部分是實驗性。[English](README.md)

**這是早期版本。** 目前只測過兩個免費的 Codex 帳號和一個 Claude Pro 帳號。如果你用的是付費版 Codex 或 Claude Max，歡迎[開一個 issue](https://github.com/pofanghsueh/did-it-shrink/issues/new) 並附上 `--share` 的內容，這對改進最有幫助。

很多人覺得額度用得比以前快，只好自己手算 token（[claude-code#97074](https://github.com/anthropics/claude-code/issues/97074)、[codex#68137](https://github.com/openai/codex/issues/68137)）。這個工具用你電腦上已經有的紀錄直接算。把 codex#68137 的數字放進去，結果是：

```
Codex, weekly limit (prolite plan)
  SMALLER. 1% now buys 50% less than in the period before (between 68% less and 22% less).

  since        1% buys  range            1% in tokens  100% buys  used  change   what used it
  12 Dec 2026  $10.25   $8.52 to $12.86  18.6M         $1,025     12%   -        gpt-6.3-astra 100%
  15 Dec 2026  $5.12    $4.16 to $6.66   9.4M          $512       12%   SMALLER  gpt-6.3-astra 100%
```

意思是：現在 1% 能換到的用量比上一期少 50%（範圍是少 22% 到少 68%）。那次額度提早三天重置，所以兩期的開始日期很近。回報的人手算是少 52%。

**金額不是你付的錢。** 那是同樣的 token 走 API 要花多少。這樣，用便宜模型的一週和用昂貴模型的一週才能比較。訂閱能換到的用量可以遠超過月費。

大約一秒跑完，不會送出任何資料。

## 使用方法

只有一個檔案，需要 Python 3.9 以上，不用安裝其他東西：

```
curl -O https://raw.githubusercontent.com/pofanghsueh/did-it-shrink/main/skills/did-it-shrink/scripts/did_it_shrink.py
python3 did_it_shrink.py
```

- `--share` 印出不含私人資料的表格，可以直接貼到 issue 或文章。
- `--also DIR` 加入另一台電腦的紀錄。把那台的 `.codex` 或 `.claude` 資料夾複製到這台的任何位置，再給它的路徑，例如 `--also ~/laptop/.codex`。用兩台電腦卻沒加這個，額度會看起來比實際少。
- `--elsewhere` 幫你檢查是不是有別的裝置或產品也用掉了 Codex 額度，做法見[下面](#是不是別處也在用)。
- `--days 90` 往回看 90 天，預設 60 天。Claude Code 自己會在 30 天後刪除紀錄，除非你調高設定裡的 `cleanupPeriodDays`。

也可以裝成外掛，然後直接問「我的額度變少了嗎？」：

| Claude Code | Codex |
|---|---|
| `/plugin marketplace add pofanghsueh/did-it-shrink` | `codex plugin marketplace add pofanghsueh/did-it-shrink` |
| `/plugin install did-it-shrink@did-it-shrink` | `codex plugin add did-it-shrink@did-it-shrink` |

如果終端機說 `command not found: codex`，代表你用的是 ChatGPT 桌面 App 裡的 Codex。在 Mac 上，把 `codex` 換成 `/Applications/ChatGPT.app/Contents/Resources/codex-cli/bin/codex`。

### Claude Code 需要多做一步

Codex 每次回覆都會記下百分比。Claude Code 只在你**碰到上限**時才記錄。如果你常碰到上限，這樣就有初步答案。想要更多資料，就讓它從現在開始記錄：

```
python3 did_it_shrink.py --setup
```

這會在 Claude Code 設定的狀態列加一個小指令。你原本的狀態列會保留，`--undo` 可以完全還原。狀態列只存在於終端機，桌面 App 和 `claude -p` 都沒有。它記下的是整個帳號的百分比，所以在一台電腦上設定就夠了。

## 怎麼看答案

工具會拿一期跟前一期比較。一期是兩次重置之間的時間；短於一天的額度則以一週為一期。

| 答案 | 意思 |
|---|---|
| **SMALLER**（變少） | 就算取範圍裡最輕微的數字，也是變少。先排除下面的原因，再怪公司。 |
| **Larger**（變多） | 相反方向。 |
| **No large cut**（沒有大幅縮水） | 答案會寫出最多可能少了多少，例如 22%。比這小的縮水仍有可能。 |
| **Cannot tell yet**（還看不出來） | 用量不夠，或變化太小。Codex 在我們的測試中，兩期各用掉 15% 通常就看得出少一半，各 30% 看得出少三成。Claude Code 只看得出約 26% 以上的縮水。 |
| **Cannot tell: used elsewhere**（可能用在別處） | 1% 對應的用量不到前一期的十分之一。這比較像是在紀錄以外的地方用掉，而不是額度被砍。 |

其他會讓 1% 看起來變少的原因：在別台電腦或聊天 App 上使用、換方案、促銷結束。工具看不到這些，只有一種例外：Codex 超過一小時沒有回覆的期間增加的百分比。如果超過該期的 5%，就不列入計算，並在「used」欄寫出有多少是休息時增加的。如果大部分集中在一兩次休息，報告會列出是哪幾次和時間，方便你回想當時還用了什麼。`--share` 的版本不含這些時間。**有些付費方案的 ChatGPT 和 Codex 共用額度**，所以跟 Codex 同時使用 ChatGPT，也會讓 Codex 看起來變少。最準的比較，是拿幾乎只用 Codex 的兩期來比。

### 是不是別處也在用？

Codex 可以逐日檢查。Codex 有一個整個帳號的用量頁，而這個工具知道這台電腦的紀錄裡有多少：

1. 執行 `python3 did_it_shrink.py --elsewhere`。它會列出這台電腦每天的用量，並指出值得檢查的日子。
2. 在終端機的 Codex 輸入 `/usage`，打開「View analytics」，再切到「Usage」分頁。按 `r` 看 30 天，按左方向鍵看更早的日子，把那幾天的用量單位抄下來。
3. 把數字交給工具：`python3 did_it_shrink.py --elsewhere 12-07=100 12-08=88.21 12-09=70.1 12-10=82.02`

用自製的數字示範：

```
  day (UTC)   credits  usage page  not in these logs  came in a break
  2026-12-07  212.40   100         nothing
  2026-12-08  96.30    88.21       at least 49%       17% of the weekly limit
  2026-12-09  148.90   70.1        nothing
  2026-12-10  174.20   82.02       nothing
```

有三天，紀錄裡每一點用量對應的頁面單位都相同。12 月 8 日卻將近兩倍，所以那天至少有 49% 是在別的地方用掉的。

至少要有兩天互相吻合，不然工具會說看不出來。**這是新功能，只在一個免費帳號上核對過。** 那個帳號有三天完全吻合，用了兩個模型。如果你用付費方案，歡迎[告訴我們](https://github.com/pofanghsueh/did-it-shrink/issues/new)你的數字合不合。就我們所知，一般的 ChatGPT 聊天不在那一頁上；那一頁最多可能延遲六小時，日期是 UTC 時間。

## 原理

token 的價格不一樣：快取的 token 可以只要新 token 的二十分之一，不同模型也差很多。所以工具用官方 API 價格計算每一次回覆，再跟紀錄裡的百分比比對。

結果是一個數字：1% 能換到多少用量。範圍則包含所有跟最佳答案差不多準的數字（最大誤差最多再多 1 個百分點），因為百分比只有整數，而且可能不按順序出現。價格不能完美解釋百分比，所以範圍至少是上下 5%（Codex）和 15%（Claude Code）。這不是統計學的信賴區間。

如果 Codex 的百分比在休息期間增加，休息前後會各自重新起算，這樣休息時在別處用掉的額度就不會算到 Codex 頭上。代價是範圍會變寬。休息期間增加的百分比也可能是公司比較晚才計入，這種情況下，1% 會看起來比實際多。`--elsewhere` 可以幫你分辨是哪一種。

也會計入 Codex 的加速模式，以及 Haiku 5.5 長提示的較高價格。透過 `claude -p` 或 Agent SDK 的工作，消耗 Claude 額度的速度是 1.8 到 2.9 倍，這是使用者在 claude-code#97074 量到的，Anthropic 沒有公布數字。工具以 2.4 倍計算，範圍涵蓋 1.8 到 2.9。如果你有一期主要這樣用、另一期不是，多半會得到「還看不出來」。

## 測試結果

2026 年 12 月，一台 Mac。規則都在每次測試前寫定。

| | 結果 |
|---|---|
| Codex：價格能不能解釋百分比？ | 30 天額度從 0% 用到 99%，最多差 2.7 個百分點。直接把 token 相加則最多差 4.5。 |
| Codex：把真實用量切段互相比較，假設額度沒變 | 111 段、4,006 次比較，沒有誤報 |
| Codex：同樣資料，模擬額度少一半 | 每段用掉 15% 時，992 次中抓到 93%；用掉 10% 時，2,652 次中抓到 64% |
| Codex：同樣資料，模擬額度少三成 | 每段用掉 30% 時，90 次中抓到 83%；用掉 15% 時，992 次中抓到 29% |
| Codex：真實用量 20 到 90 個百分點，在自製的休息時間加上 2 到 25 個百分點 | 480 次的範圍都包含真值，沒有誤報。0.1.1 版只有 21% 包含真值，39% 誤報。自己用掉 50 個百分點以上時，額度少一半有 98% 到 100% 看得出來；只用 20 個百分點時是 40% 到 82% |
| Codex：把兩位付費用戶在 codex#68137 公開的數字放進自製紀錄 | 少 50%，他手算 52%；少 78%，他手算 78%。這驗證的是算法，不是他們的紀錄。 |
| Codex：用量頁的單位跟紀錄裡的用量一致嗎？ | 在一個免費帳號上，某一天是另一天的 8.36%，頁面和紀錄都是這個數字；直接加 token 則是 5.74%。第三天換了另一個模型，我們在頁面更新前先寫下預測 1.06%，後來頁面顯示的也是 1.06%；直接加 token 則是 0.13%。只有一個帳號、三天、兩個模型，是好跡象，不是證明 |
| Codex：`--elsewhere`，2,000 個自製帳號，每個 4 到 10 天，其中 500 個有一天頁面資料不完整 | 沒有誤報。有 10% 到 90% 用在別處的日子，96% 到 99.6% 抓得到。如果頁面和紀錄有 2% 的隨機誤差，正常日子有 3.5% 會誤報；誤差 3% 時是 16% |
| Claude Code：用兩天的資料定好數值和 `claude -p` 倍數，再用新資料檢查 | **差一點沒過。** 用掉 26% 的過程中最多差 3.04 個百分點，我們的標準是 3.0。所以標成實驗性。 |

**這些都是小型測試。** Codex 只測了兩個免費帳號，Claude Code 只測了一個 Pro 帳號。那些段落互相重疊，所以幾千次比較的份量遠比聽起來小，其他方案的誤報率沒有人知道。如果結果很奇怪，歡迎開 issue 並附上 `--share` 的內容。

## 限制

- 它只能提供證據，不能把額度變回來。
- API 價格是目前公開資料中最好的估計。各家公司沒有公布額度的計算公式。
- 新模型需要在程式裡加上價格。沒有價格時，工具會說明，而且不下結論。
- 在桌面 App 裡啟動的 `claude -p` 會被記成 App，不是 `claude -p`。我們不知道它實際怎麼計算；如果是照 `claude -p` 計算，額度會看起來比實際少。
- 不包含單一模型的額度、點數和額外用量。

## 其他工具

[codex-usage-audit](https://github.com/pshlos46/codex-usage-audit) 為 Codex 回答類似的問題：比較某個日期前後相似的工作，可以依模型、effort 和快取分開看。這個工具則是比較每次重置之間的整段額度，附上誤差範圍，也讀 Claude Code 的紀錄。

[ccusage](https://github.com/ccusage/ccusage) 能詳細顯示你用了多少、值多少錢。它的說明沒有提到跟額度做長期比較。

## 測試

`python3 -m unittest discover -s tests` 使用自製的紀錄，不需要帳號。

MIT 授權。
