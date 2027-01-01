# 程式證明：缺口分析與前人經驗

這是對 [proofs.md](proofs.md) 的檢討。標「憑記憶」的地方沒有查到原始資料，引用前要再確認。

## 結論

1. 方向有前例可循。「證明成立／不成立／不知道就留檢查」就是 2006 年的 hybrid type checking；「平常不強求、關鍵處才要求」接近 SPARK 的分級導入。
2. 有現成的 Python 驗證工具，但查到的都是檢查工具，沒有查到把證明結果拿來讓 Python 程式變快的。這是我們最有機會的地方。
3. 原來的筆記最大的缺口有四個：規格本身對不對、迴圈不變量從哪裡來、證明依賴的假設何時失效、「不知道」的地方要怎麼讓人看見。
4. 建議先做「哪些例外不會發生」，不要從 `eval` 開始。

## 前人做過什麼

| 系統 | 做法 | 對我們的意義 |
|---|---|---|
| [Hybrid type checking](https://courses.cs.washington.edu/courses/cse590p/06wi/popl06-hybrid.pdf)（Flanagan 2006） | 能證就證，能否定就報錯，其餘自動插入執行時檢查 | 與我們的三種結果相同，語意可以直接參考 |
| [SPARK/Ada](https://www.adacore.com/uploads/techPapers/spark_avocs_2018.pdf) | 分五級：符合子集、資料流、沒有執行時錯誤、關鍵性質、完整功能 | 工業界實際導入的順序。官方建議從小範圍、不太難的目標開始，例如「沒有執行時錯誤」 |
| [Nagini](https://github.com/marcoeilers/nagini)（ETH） | 驗證有型別標註的 Python，用「權限」處理別名與執行緒 | 最接近的 Python 前例，能證記憶體安全、無資料競爭與使用者寫的斷言，但規格要人寫 |
| [ESBMC-Python](https://arxiv.org/pdf/2407.03472) | 有界模型檢查：除以零、溢位、索引越界 | 2024 年的論文只支援 int、float、bool 和基本結構；曾在以太坊共識規格中找到真的問題 |
| [CrossHair](https://crosshair.readthedocs.io/en/latest/limitations.html) | 符號執行，找反例 | 適合「不成立」那一格。文件明說找不到反例不等於成立；浮點數以實數近似，所以從不宣稱證完 |
| [ESC/Java](https://www.cs.utexas.edu/~tdillig/cs395/esc.pdf) 與 [Houdini](https://typeset.io/pdf/houdini-an-annotation-assistant-for-esc-java-3deoe0a2z2.pdf) | 前者刻意不求完備也不求絕對正確；後者先猜一大堆標註，再逐一淘汰 | 標註負擔是推廣的主要障礙；「先猜再驗」可以用在迴圈不變量 |
| [Unevalizer](https://www.cs.au.dk/~amoeller/papers/unevalizer/)（ISSTA 2012） | 用資料流分析把 JavaScript 的 `eval` 改寫成一般程式 | 正是例子一的做法 |
| [LiteralString](https://peps.python.org/pep-0675/)（PEP 675）、[Pysa](https://pyre-check.org/docs/pysa-basics/) | 前者用型別標明字串來自程式碼，後者追蹤外部輸入流到 `eval` | 比完整證明便宜很多，可以當第一層。Pysa 看不到原始碼的函數時會失準 |
| [Counting Immutable Beans](https://arxiv.org/abs/1908.05647v1)（Lean）、[Perceus](https://www.microsoft.com/en-us/research/publication/perceus-garbage-free-reference-counting-with-reuse/)（Koka） | 編譯器推導哪些參數只是「借用」，並精確插入計數 | 例子三、四的直接參考。它們的語言以不可變資料為主，Python 的可變別名更難 |
| [CPython 3.14 的 LOAD_FAST_BORROW](https://github.com/python/cpython/pull/130708) | 區域變數活得比堆疊久時，不動計數 | CPython 自己已在做最簡單的一種，證明這條路走得通 |
| [CUDA Rust 預覽版](https://nvidia.github.io/cuda-rust/cuda-oxide/gpu-safety/verified-kernels.html) | Lean 4 證明成立後，編譯器才刪掉邊界檢查 | 「證明換速度」的實例，還在早期 |

## 筆記的缺口

**1. 例子一原本就有錯。** 實測找到兩個（已在 proofs.md 改正）：

- `repr(-1.5)` 的語法樹是「負號加常數」，不是常數。
- `str`、`float` 的子類別可以改寫 `__format__`、`__repr__`。這種物件能通過 `in FUNCS` 和 `isfinite`，放進 f-string 卻變成任意文字。所以事實裡必須有「**剛好**是 `str`」，不能只是「是一種 `str`」。

短短四行、特意挑的例子都會漏，說明人寫的理由不可靠，必須由工具檢查，還要用反例去撞。

**2. 規格對不對，沒有人證明。** 工具只能證「程式符合規格」。規格寫錯或太弱，證明成立也沒用。至少要能檢查規格不是空話，例如前置條件有沒有輸入能滿足，並拿規格跑隨機測試。

**3. 迴圈完全沒提。** 筆記的例子都沒有迴圈，但真正的程式幾乎都卡在迴圈不變量。可以分三層：區間分析（已有）、Houdini 式的先猜再驗、請 AI 提議再由工具驗證。

**4. 「不成立」要更嚴格。** 證明器給的反例可能是任何呼叫者都不會傳的值，或只是模型太粗糙。只有拿反例實際執行並重現，才能報錯；否則只能算「不知道」。

**5. 假設會失效。** 證明依賴「`FUNCS` 沒被改」「這個 method 沒被換掉」。每個證明要連同假設一起記錄，假設被打破就作廢。這點已有小雛形：新流程會監看當成常數的模組變數，一變就丟棄編好的程式碼。但正在執行中的函數還不會停下來，這是已知的洞。

**6. 證明不穩定。** [Mariposa](https://www.andrew.cmu.edu/user/bparno/papers/mariposa.pdf) 測了六個驗證專案的 17,043 個 SMT 查詢，有的專案多達 5% 會因無關的小改動而時好時壞，換新版 solver 常常更糟。對我們就是「改一行註解，程式突然變慢」。所以證明結果要快取，資源上限要用固定的步數而不是時間，常用的最佳化不要依賴 SMT。

**7. 「不知道」不能悄悄發生。** 語意不變，但速度會變。要能列出：哪一行還留著檢查、缺哪個事實。

**8. 例外的介面。** Java 的 checked exceptions 是最大的前車之鑑：底層多一種例外，上面每一層都得改；很多人乾脆寫空的 `catch`（批評的來源憑記憶是 Hejlsberg 2003 年的訪談）。因此：

- 模組內由編譯器推導，只有對外的函數才寫出來。
- 傳入的函數要能表示「它拋什麼，我就拋什麼」。
- 沒處理只提醒，不強迫，才符合「大家都是成年人」。

**9. 數字的語意。** native int 溢位會拋例外，證明時要用 64 位元而不是無限大的整數；浮點數不能當實數，`nan` 和捨入都要算進去。

**10. 釋放時間也看得見。** 省掉計數可能讓 `__del__`、檔案關閉的時間改變。另外，循環參照沒有唯一的擁有者，例子四的做法不適用，仍要靠 gc。

**11. 證明器自己會錯。** 最佳化一旦相信錯的證明，少掉檢查就是記憶體錯誤，比一般的錯更嚴重。每種省略都要有「保留檢查並比對」的測試模式，配合現有的模糊測試。

## AI 帶來的改變

過去這類工具難推廣，主因是標註和證明太花人力。[2025 年的一個基準](https://arxiv.org/abs/2509.22908)有 12,504 個規格，現成模型的成功率是 Dafny 82%、Verus 44%、Lean 27%。

這適合我們：AI 寫的證明不必相信，工具檢查過才算。但瓶頸會移到規格，也就是缺口 2：AI 可能寫出證得過、卻不是你要的規格。人的工作從寫證明變成看規格，所以規格必須好讀，最好就是普通的 Python 運算式。

## 建議的順序

| 步驟 | 內容 | 為什麼 |
|---|---|---|
| 1 | 每個函數推導「可能拋出的例外」，並列出每個留下的檢查 | 中間碼的每個錯誤出口本來就標明了，成本最低，也直接對應例子二 |
| 2 | 事實跟著控制流走：非空、非 None、key 存在、範圍 | 讓步驟 1 的清單變短，同時讓程式變快 |
| 3 | 函數摘要：借用、會留下、會改變哪些參數 | 省 ref count 的前提，Lean 已有現成做法 |
| 4 | `require` 之類的寫法：這裡一定要證出來 | 有前三步才有實用價值 |
| 5 | 有限集合的字串，處理 `eval`、SQL、shell | 先做 LiteralString 等級的追蹤，再做語法樹形狀 |
| 6 | SMT 與 Lean，加上 AI 提議不變量 | 最強也最不穩定，只用在使用者要求的地方 |

判斷成敗的標準：拿現有的 benchmark 和 PyPI 套件，量「有多少檢查被證明不需要」和「快了多少」。如果步驟 1、2 之後數字很小，就該重新考慮後面的投入。
