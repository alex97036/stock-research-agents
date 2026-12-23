# 前人研究整理

## 目的

本專案嘗試由波克夏的實際買賣反推選股方式，並以模型模仿此方式。類似的問題已有學術研究處理過，包括「好公司」的量化定義、以持股資料推論投資人偏好、科技公司的會計問題，以及語言模型分析財報時的偏誤。先整理這些研究，可以避免重複發明已知的方法，也能指出本專案的結果應與哪些既有結論比較。

本文件依 2026-12-24 的網路搜尋整理。多數研究只讀過摘要與二手摘錄，未逐篇讀完全文；引用具體數字前應回到原文核對。標示「業界」者為投資公司的自家研究，未經同儕審查。

## 一、直接研究波克夏或巴菲特的文獻

| 研究 | 方法與發現 | 對本專案的用途 |
| --- | --- | --- |
| Martin、Puthenpurackal，Imitation is the Sincerest Form of Flattery: Warren Buffett and Berkshire Hathaway（工作論文，資料期間 1976 至 2006 年） | 在波克夏持股公開後才跟著買進，仍有超額報酬；各版本數字不同，約每年 10% 至 14%。作者認為這是選股能力，而非承擔較高風險。 | 說明由公開持股學習其選擇是有意義的：公開後的資訊仍含有價值。 |
| Frazzini、Kabiller、Pedersen，Buffett's Alpha（Financial Analysts Journal，2018） | 以 13F 持股計算波克夏持有的上市公司表現；控制「低 beta」與「品質」因子後，超額報酬降至不顯著（年化約 0.3%），另估計平均槓桿約 1.7 倍。上市持股的表現優於其整體，作者認為報酬主要來自選股，而非對管理層的影響。 | 提供可檢驗的預期：被買的公司應在品質與安全上優於同業，價格不貴。 |
| Bowen、Rajgopal、Venkatachalam，Is Warren Buffett's Commentary on Accounting, Governance, and Investing Practices Reflected in the Investment Decisions and Subsequent Influence of Berkshire Hathaway?（The Accounting Review，2014） | 將波克夏投資的公司與對照公司比較，檢驗是否符合巴菲特公開說法。被投資公司高度符合其投資哲學，部分符合其偏好的會計作法；買進前就已較符合，買進後變化不大。作者 2018 年的摘要文章另稱：被投資公司的業主盈餘較高、業主盈餘波動較低、營收較持續、競爭較少、財務槓桿較低。 | 與本專案擬做的「選擇比較」幾乎相同，且已涵蓋各產業。科技股的研究應沿用其變數，並以其結論作為事前預期。2018 年的五項發現為二手摘要，需核對原文。 |
| Kai Wu，Buffett's Intangible Moats（Sparkline Capital，2025，業界） | 以因子分解波克夏的超額報酬，稱約 87% 可由「無形資產價值」、「品質」與傳統價值因子解釋；後期傳統價值不再有額外解釋力。 | 支持在價格判斷中調整無形資產。屬業界研究，數字來自二手報導。 |

## 二、好公司的量化定義

| 研究 | 定義或發現 | 對本專案的用途 |
| --- | --- | --- |
| Asness、Frazzini、Pedersen，Quality Minus Junk（Review of Accounting Studies，2019） | 品質分為四個面向：獲利能力（每單位帳面價值的獲利）、成長（過去五年獲利能力的成長）、安全（低槓桿、獲利波動低、信用風險低、低 beta）、配發（獲利中發還股東的比例）。由 Gordon 成長模型推得：股價淨值比 = 獲利能力 × 配發率 /（要求報酬 − 成長）。 | 與現行六項好公司標準大致對應，可作為對照組比較的特徵清單。 |
| Novy-Marx，The Other Side of Value（Journal of Financial Economics，2013） | 毛利除以總資產預測報酬的能力與帳面市值比相當；獲利高的公司即使估值較高，平均報酬仍較高。作者認為毛利是最乾淨的經濟獲利衡量。 | 毛利不受研發與行銷費用化的影響，適合科技公司。 |
| Piotroski，F-score（Journal of Accounting Research，2000） | 以九個財報訊號（資產報酬率與營業現金流為正、資產報酬率改善、應計項目低、槓桿下降、流動比率上升、未增發新股、毛利率與資產周轉率改善）各計一分，在高帳面市值比的公司中區分贏家與輸家。作者自承指標的選擇具任意性，近年研究的效果不一。 | 屬於「變化」而非「水準」的訊號，可用於判斷體質是否正在改善。 |
| Greenblatt，神奇公式（暢銷書，非學術論文） | 以資本報酬率（營業利益 /（淨固定資產 + 營運資金））與盈餘殖利率（營業利益 / 企業價值）合併排名，買進兩者都高的公司。學術檢驗的結果不一，部分研究認為其超額報酬可由風險解釋，或在 2010 年後消失。 | 一種把「好公司」與「便宜」結合為單一規則的簡化版，可作為程式基準的對照。 |
| Sloan（1996）與後續研究 | 應計項目（獲利中非現金的部分）高的公司，之後的報酬較低；投資人高估了應計獲利的持續性。後續研究指出，可靠性較低的應計項目問題較大。 | 獲利是否有現金支撐，是「獲利品質」的指標。 |
| Cooper、Gulen、Schill，Asset Growth and the Cross-Section of Stock Returns（Journal of Finance，2008） | 總資產成長率高的公司，之後的報酬較低；後續研究對效果的範圍與成因有爭論。 | 大幅擴張（包括大量收購）可能是警訊，與巴菲特重視資本配置的說法一致。 |
| Mauboussin，Death, Taxes, and Reversion to the Mean（2007，業界） | 約 1,000 家非金融公司 1997 至 2006 年的投入資本報酬率有回歸平均的趨勢；1997 年最高五分之一的公司，九年後約 41% 仍在最高組。商業模式是較有希望的解釋因素。 | 提供「護城河」的可檢驗定義：高資本報酬能否持續。也提醒持續性的一部分可能只是運氣。 |
| Morningstar 經濟護城河評等（業界） | 以無形資產、成本優勢、轉換成本、有效規模、網路效應五種來源評定護城河；其自家研究稱寬護城河公司的資本報酬較高，但獨立檢驗的結果不一。未找到直接衡量轉換成本或網路效應的同儕審查研究。 | 護城河難以直接量化，宜以資本報酬的持續性等結果間接衡量。 |

## 三、回購與股利

| 研究 | 發現 | 對本專案的用途 |
| --- | --- | --- |
| Ikenberry、Lakonishok、Vermaelen，Market Underreaction to Open Market Share Repurchases（Journal of Financial Economics，1995） | 1980 至 1990 年宣布公開市場回購的公司，之後四年平均每年有約 2.9% 的超額報酬；價值股最明顯，高估值的熱門股則沒有。後續研究對此現象是否持續有爭論。 | 支持把「回購」視為管理層認為股價被低估的訊號，但僅在價格不貴時較有意義。與先前波克夏分析中「買進前常提高回購或股利」的發現方向一致。 |

## 四、由持股推論投資人的偏好

| 研究 | 方法與發現 | 對本專案的用途 |
| --- | --- | --- |
| Koijen、Yogo，A Demand System Approach to Asset Pricing（Journal of Political Economy，2019） | 以 13F 季度持股估計各機構對股票特徵的需求，特徵包括市值、帳面市值比、獲利能力、投資、股利與 beta。作者指出股價與需求互相影響，直接迴歸會有偏誤，因此使用工具變數。 | 「選擇比較」的正式版本。本專案樣本小，只能採用其精神，以描述性比較為主。 |
| Cohen、Lu、Nguyen，Mimicking Finance（NBER w34849，2026） | 以機器學習依基金經理人過去的行為預測其交易方向，約 71% 可預測，基準約 52%。紀錄越長、類別競爭越少的經理人越容易預測；最難預測的經理人表現最好。 | 說明「模仿」可行，但最有價值的決定可能最難模仿。 |
| 反向最佳化與反向強化學習（例如 arXiv 2010.01687、2510.06986、2604.24280） | 由觀察到的持股配置反推投資人的風險偏好或報酬函數，假設投資人接近最佳化。 | 多數處理整體配置與風險偏好，而非個股特徵；需要的樣本遠大於本專案。 |
| Learning to Manage Investment Portfolios beyond Simple Utility Functions（arXiv 2510.26165） | 以生成對抗網路，從持股資料學習個別基金經理人的策略，屬於行為模仿。 | 僅作方法參考。 |
| Don't Model the Price, Model the Investors（arXiv 2611.37390） | 以 13F 資料訓練語言模型的 AI 角色，模擬不同類型投資人的持股，再加總為需求以預測股價。 | 與本專案最接近的作法，但對象是投資人類型，目的是預測股價。 |
| Beyond Behavioral Accuracy（arXiv 2610.26524） | 語言模型模擬個別投資人的準確度有限，不宜視為真人的替代。 | 支持本專案不宣稱「重現巴菲特」，只報告與其行動的一致程度。 |
| 複製 13F 持股的研究與實務 | 跟著申報的持股買進，長期可能接近原經理人的報酬；但申報有延遲，且不含空單、海外持股與衍生性商品。 | 本專案使用 13F 的限制與此相同。 |

## 五、科技公司的會計與評價問題

| 研究 | 內容 | 對本專案的用途 |
| --- | --- | --- |
| Lev、Sougiannis（1996）及後續研究 | 美國會計準則要求研發支出當期費用化；將研發資本化後，獲利與帳面價值更能解釋股價。 | 科技公司的帳面獲利與資本報酬可能失真，應另算研發資本化後的數字。 |
| Chan、Lakonishok、Sougiannis，The Stock Market Valuation of Research and Development Expenditures（Journal of Finance，2001） | 有研發與無研發的公司平均報酬相近；但研發占市值比例高、過去表現差的公司，之後有較高的超額報酬，作者解讀為市場未充分肯定研發投資。結果依研發的衡量方式而異。 | 研發多不代表好或壞，要與市值和過去表現一起看。 |
| Peters、Taylor，Intangible Capital and the Investment-q Relation（Journal of Financial Economics，2017） | 無形資本由知識資本（累積研發）與組織資本（部分銷管費用）構成。 | 提供計算無形資本的具體方法。 |
| Eisfeldt、Kim、Papanikolaou，Intangible Value（NBER w28056） | 將銷管費用以永續盤存法累積為無形資產，加入帳面價值並扣除商譽；以此調整後的價值因子不再出現傳統價值因子近年的失效。 | 「便宜」的判斷應考慮無形資產，否則科技公司幾乎永遠顯得昂貴。 |
| Lev、Srivastava，Explaining the Recent Failure of Value Investing（Critical Finance Review，2022） | 傳統價值投資近年失效，原因是無形資產的會計處理扭曲帳面價值，以及經濟結構改變削弱了回歸平均。另有研究指出歐洲與日本的價值因子同樣不佳，無形資產不足以完全解釋。 | 對科技股套用傳統的「便宜」標準須謹慎。 |
| 員工股票報酬的研究與評論 | 現金流量表把員工股票報酬加回，使自由現金流偏高；有研究指出多數分析師忽略此費用，且與高估有關。巴菲特多次在股東信中主張股票選擇權是真實的成本（1992 與 1998 年的信件常被引用，原文待核對）。 | 科技公司的自由現金流應扣除員工股票報酬後再比較。 |
| 巴菲特對科技股的公開說法（新聞報導） | 2012 年表示不知道如何評價 Google 或 Apple；2017 年稱 Apple 更像消費品公司，並承認 IBM 的投資論點有誤，2018 年底前出清 IBM；也承認錯過 Google。 | 他買進的科技公司可能具有消費品的特質。此為可檢驗的假設，非結論。 |
| 波克夏科技股的決定者（新聞報導） | 2016 年第一季首筆 Apple 由 Combs 或 Weschler 買進，巴菲特本人於 2017 年證實；2025 年的 Alphabet 多數報導認為可能由兩人之一建立，尚無定論；Amazon 與 HP 的決定者本次未查到可靠來源。 | 科技股的多數決定未必出自巴菲特本人，結論應稱為「波克夏的選擇」。 |

## 六、語言模型分析財報時的偏誤與評估

| 研究 | 發現 | 對本專案的用途 |
| --- | --- | --- |
| Glasserman、Lin，Assessing Look-Ahead Bias in Stock Return Predictions Generated by GPT Sentiment Analysis（arXiv 2309.17322，2023） | 隱去公司名稱後，GPT-3.5 判斷新聞好壞的表現反而較好；作者稱為「分心效應」，即模型對知名公司的既有印象干擾判斷，大公司更明顯。 | 支持盲測隱去名稱的作法；也預示模型認出公司時，結果不一定偏向正確答案。 |
| Lopez-Lira、Tang、Zhu，The Memorization Problem: Can We Trust LLMs' Economic Forecasts?（arXiv 2504.14765，2025） | 模型能背出經濟數據的精確數值；只要模型看過實際結果，就無法分辨預測能力與記憶。遮蔽資料也無法完全解決：表現變差時，無法分辨是能力不足還是遮蔽過度。 | 本專案盲測的根本限制。結論只能說「與巴菲特的行動一致的程度」，不能說「模型具有判斷能力」。 |
| Gao、Jiang、Yan，A Test of Lookahead Bias in LLM Forecasts（arXiv 2512.23847，2025） | 提出檢驗前視偏差的統計方法，發現記憶大幅放大了模型預測看起來的能力。 | 可作為日後檢驗盲測結果的方法。 |
| 時間點語言模型（ChronoBERT／ChronoGPT，arXiv 2502.21206；Kelly 等，NBER w35247；Look-Ahead-Bench，arXiv 2601.13770） | 只用某日之前的文字訓練的模型，從根本上沒有前視偏差；但能力通常不如一般模型。Look-Ahead-Bench 報告一般開源模型有顯著的前視偏差。 | 若要嚴格驗證，可改用此類模型；代價是判斷品質下降。 |
| Kim、Muhn、Nikolaev，Financial Statement Analysis with Large Language Models（arXiv 2407.17866） | 曾宣稱以隱去名稱與年份的財報預測盈餘方向，準確率優於分析師；2025 年 2 月作者因資料與分析不一致撤回。 | 其隱去年份的作法可參考，但結果不可引用。 |
| Islam 等，FinanceBench（arXiv 2311.11944，2023） | 40 家公司、361 份申報的問答資料集；GPT-4-Turbo 搭配檢索時，150 題中有 81% 答錯或拒答。 | 說明財報問答即使使用檢索仍常出錯，支持本專案逐字核對引文與由程式計算數字的作法；也可作為日後評估搜尋模組的公開資料集。 |
| FinRobot（arXiv 2411.08804）與 FinRpt（arXiv 2511.07322） | FinRobot 以多個代理分工撰寫個股研究報告；FinRpt 提出研究報告的評估資料集與 11 項指標，並批評一般文字相似度指標不足，主張檢查現金流等關鍵數字的正確性。 | 本專案評估指標的參考；未找到 FinRobot 或 FinMem 的錯誤率數據。 |

## 七、對本專案的啟示

1. 「選擇比較」已有前例。Bowen 等人（2014）已比較波克夏投資的公司與對照公司，本專案的科技股研究應沿用其變數，並把其結論當作事前預期，而不是重新歸納。
2. 好公司的定義已有成熟的量化版本：品質因子的四個面向、毛利率、應計項目與資產成長。現行六項標準與之大致對應，可補上「獲利是否有現金支撐」與「是否過度擴張」。
3. 科技公司需要調整會計數字：研發與部分銷管費用屬於投資，員工股票報酬屬於成本。不調整時，資本報酬、自由現金流與便宜程度都會失真。
4. 波克夏的科技股決定多數未必出自巴菲特本人，科技股的結論應稱為「波克夏的選擇」，且樣本很小。
5. 隱去名稱無法完全消除模型記憶的影響。盲測的結論應限縮為「與波克夏行動一致的程度」；若需嚴格驗證，可考慮時間點語言模型。
6. 本專案的定位應放在既有研究較少處理的部分：每個判斷都能追溯到當時的財報原文，並以未參與歸納的案例檢驗。

## 尚未處理

- 尚未讀完各篇全文，數字引用前須核對；Bowen 等人 2014 年論文的原始變數定義與結果尤其需要讀全文。
- 巴菲特關於股票選擇權的原文，需由股東信確認年份與文字。
- 銀行與保險業的評價研究尚未整理。
- Amazon 與 HP 的決定者尚未找到可靠來源。

## 來源

一、波克夏與巴菲特
- [Imitation is the Sincerest Form of Flattery（GuruFocus 摘要）](https://www.gurufocus.com/news/17637/imitation-is-the-sincerest-form-of-flattery-warren-buffett-and-berkshire-hathaway)
- [Buffett's Alpha（NBER）](https://nber.org/papers/w19681)
- [Buffett's Alpha（Financial Analysts Journal）](https://www.tandfonline.com/doi/full/10.2469/faj.v74.n4.3)
- [Bowen、Rajgopal、Venkatachalam（Duke Scholars）](https://scholars.duke.edu/publication/1048603)
- [Bowen、Rajgopal、Venkatachalam 2018 摘要（Journal of Applied Corporate Finance）](https://ideas.repec.org/a/bla/jacrfn/v30y2018i3p55-75.html)
- [Buffett's Intangible Moats（Sparkline）](https://www.sparklinecapital.com/post/buffetts-intangible-moats)
- [Warren Buffett Was Never Just a Value Investor（Morningstar）](https://www.morningstar.com/markets/warren-buffett-was-never-just-value-investor-heres-real-secret-his-investing-success)

二、好公司
- [Quality Minus Junk（SSRN）](https://papers.ssrn.com/abstract=2312432)
- [The Other Side of Value（NBER）](https://www.nber.org/papers/W15940)
- [Piotroski F-score 摘要（Chicago Booth Review）](https://www.chicagobooth.edu/review/separating-winners-losers)
- [Magic formula investing（Wikipedia）](https://en.wikipedia.org/wiki/Magic_formula_investing)
- [Do Simple Stock-Picking Formulas Still Work?（Morningstar）](https://www.morningstar.com/stocks/do-simple-stock-picking-formulas-still-work)
- [Asset Growth and the Cross-Section of Stock Returns（NBER w13525）](https://www.nber.org/papers/w13525.pdf)
- [ROIC and Reversion to the Mean（GuruFocus 摘要）](https://www.gurufocus.com/news/90583/roic-and-reversion-to-the-mean-part-1)
- [Economic Moats Matter（Morningstar）](https://www.morningstar.com/portfolios/economic-moats-matter-heres-evidence)

三、回購
- [Market Underreaction to Open Market Share Repurchases（IDEAS）](https://ideas.repec.org/a/eee/jfinec/v39y1995i2-3p181-208.html)

四、推論投資人偏好
- [A Demand System Approach to Asset Pricing（SSRN）](https://papers.ssrn.com/abstract=2537559)
- [Mimicking Finance（NBER）](https://www.nber.org/papers/w34849)
- [Learning Risk Preferences from Investment Portfolios Using Inverse Optimization](https://arxiv.org/pdf/2010.01687)
- [Inverse Portfolio Optimization with Synthetic Investor Data](https://arxiv.org/abs/2510.06986v2)
- [Model-Free Inference of Investor Preferences](https://arxiv.org/abs/2604.24280)
- [Learning to Manage Investment Portfolios beyond Simple Utility Functions](https://arxiv.org/pdf/2510.26165)
- [Don't Model the Price, Model the Investors](https://arxiv.org/html/2611.37390v1)
- [Beyond Behavioral Accuracy](https://arxiv.org/pdf/2610.26524)
- [Better Than the Original? The Relative Success of Copycat Funds（CFA Institute 摘要）](https://rpc.cfainstitute.org/research/cfa-digest/2013/11/better-than-the-original-the-relative-success-of-copycat-funds-digest-summary)

五、科技公司
- [The Stock Market Valuation of R&D Expenditures（NBER）](https://www.nber.org/papers/w7223)
- [Intangible Capital and the Investment-q Relation（工作論文）](https://www.stern.nyu.edu/sites/default/files/assets/documents/Wharton-Peters_taylor_Intangible%20capital%20%26%20Q.pdf)
- [Intangible Value（VoxEU）](https://cepr.org/voxeu/columns/intangible-value)
- [Explaining the Recent Failure of Value Investing（EconPapers）](https://econpapers.repec.org/RePEc:now:jnlcfr:104.00000115)
- [The Value Factor's Pain: Are Intangibles to Blame?（CFA Institute）](https://rpc.cfainstitute.org/blogs/enterprising-investor/2020/the-value-factors-pain-are-intangibles-to-blame)
- [Stock-based Compensation, Financial Analysts, and Equity Overvaluation（Columbia Blue Sky）](https://clsbluesky.law.columbia.edu/2019/09/05/stock-based-compensation-financial-analysts-and-equity-overvaluation/?noamp=mobile)
- [Stock-based compensation in the tech sector（Wellington）](https://www.wellington.com/en/insights/stock-based-compensation-tech-sector)
- [Buffett on Using Options as Compensation（GuruFocus）](https://www.gurufocus.com/news/917402/buffett-on-using-options-as-compensation)
- [Buffett Says His IBM Thesis Was Flawed（Bloomberg）](https://www.bloomberg.com/news/articles/2017-05-06/buffett-says-thesis-was-flawed-on-ibm-he-blew-it-missing-google)
- [Warren Buffett's Berkshire and Apple（Fortune，2016）](https://fortune.com/2016/05/16/warren-buffett-apple-berkshire/)
- [Berkshire reveals new Alphabet stake（Barchart）](https://www.barchart.com/story/news/36139347/berkshire-hathaway-reveals-new-4-3-billion-alphabet-googl-stake-trims-apple-and-bank-of-america-holdings)

六、語言模型
- [Assessing Look-Ahead Bias in GPT Sentiment Analysis](https://arxiv.org/abs/2309.17322)
- [The Memorization Problem](https://arxiv.org/abs/2504.14765v2)
- [A Test of Lookahead Bias in LLM Forecasts](https://arxiv.org/html/2512.23847v1)
- [ChronoBERT and ChronoGPT](https://arxiv.org/html/2502.21206v2)
- [Scaling Point-in-Time Language Models（NBER）](https://www.nber.org/papers/w35247)
- [Look-Ahead-Bench](https://arxiv.org/abs/2601.13770v1)
- [Financial Statement Analysis with Large Language Models（已撤回）](https://arxiv.org/abs/2407.17866v3)
- [FinanceBench](https://arxiv.org/abs/2311.11944v1)
- [FinRobot](https://arxiv.org/abs/2411.08804v1)
- [FinRpt](https://arxiv.org/html/2511.07322v2)
