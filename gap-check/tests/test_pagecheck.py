import time
import unittest

from gapcheck.pagecheck import (
    decode, html_text, is_cloaked, is_placeholder, page_evidence, page_signals, page_type, phishing_hit, same_site_links, site_evidence,
)


class TestHtmlText(unittest.TestCase):
    def test_drops_script_style_and_tags(self):
        html = "<html><head><style>.a{}</style><script>var 根治=1</script><title>標題</title></head>" \
               "<body><p>內文&amp;說明</p></body></html>"
        self.assertEqual(html_text(html), "標題 內文&說明")

    def test_decode_uses_charset_and_tolerates_garbage(self):
        self.assertEqual(decode("貨到付款".encode("big5"), "big5"), "貨到付款")
        self.assertEqual(decode(b"\xff\xfeabc", None), "��abc")
        self.assertEqual(decode("abc".encode(), "no-such-charset"), "abc")
        self.assertEqual(decode("貨到付款".encode(), "rot13"), "貨到付款")  # 查得到但不是文字編碼


class TestPageType(unittest.TestCase):
    def test_one_page_shop(self):
        html = "<h1>限時特價 倒數 3 小時</h1><button>立即購買</button><p>全館貨到付款</p>"
        risk, signals = page_type(html)
        self.assertEqual(risk, "shop_scam")
        self.assertEqual(signals, ["cod", "order", "urgency"])

    def test_line_link_counts_as_signal(self):
        html = '<p>超商取貨付款</p><a href="https://line.me/ti/p/abc">客服</a>'
        self.assertEqual(page_type(html), ("shop_scam", ["cod", "line"]))

    def test_negated_cash_on_delivery_does_not_count(self):
        self.assertIsNone(page_type("<p>商品不提供貨到付款。有問題隨時加line問我們！</p>"))

    def test_report_reason_pornographic_is_not_adult(self):
        self.assertIsNone(page_type('<p>{"name":"Report | Pornographic materials | Sexual abuse"}</p>'))
        self.assertEqual(page_signals('<p>Report | Pornographic materials</p>'), [])

    def test_single_shop_signal_is_not_enough(self):
        self.assertIsNone(page_type("<p>本店提供貨到付款</p>"))

    def test_shop_needs_cash_on_delivery(self):
        # 第 4 批人工審核：沒有貨到付款的 6 筆有 5 筆是一般商店（LINE、立即購買、限時字眼很常見）
        self.assertIsNone(page_type("<p>限時優惠</p><a href='https://line.me/x'>加入LINE</a>"))
        self.assertIsNone(page_type("<p>限時搶購 立即購買</p><a href='https://line.me/x'>客服</a>"))
        self.assertEqual(page_type("<p>限時搶購 立即購買 根治 無副作用</p>"), ("false_ad", ["根治", "無副作用"]))

    def test_vape_shop_is_illegal_goods(self):
        # 2026-12-26：一頁式電商規則抓到的電子煙站，人工審核都改 illegal_goods（不算詐騙）
        html = "<h1>RELX 悅刻 煙彈 現貨</h1><p>全館貨到付款</p><a href='https://line.me/x'>客服</a>"
        self.assertEqual(page_type(html), ("illegal_goods", ["relx", "悅刻", "煙彈"]))
        self.assertEqual(page_type("<p>加熱菸 電子菸 限時下殺 超商取貨付款</p>"), ("illegal_goods", ["加熱菸", "電子菸"]))

    def test_one_vape_word_keeps_shop_scam(self):
        # 一般假購物站的分類選單偶爾有一個電子煙字眼，要 2 個詞才改判
        html = "<p>服飾 3C 電子煙 限時搶購 全館貨到付款</p>"
        self.assertEqual(page_type(html), ("shop_scam", ["cod", "urgency"]))

    def test_vape_words_without_shop_rule_are_not_flagged(self):
        # 甲案：只改判一頁式電商命中的頁面，不新增偵測（popeir.com.tw 人工判 benign）
        self.assertIsNone(page_type("<p>電子煙危害健康，加熱菸、煙彈都有尼古丁</p>"))

    def test_false_ad_needs_two_claims_and_ignores_spacing(self):
        self.assertEqual(page_type("<p>三天見效，100 % 有效，無副作用</p>"),
                         ("false_ad", ["100%有效", "天見效", "無副作用"]))
        self.assertIsNone(page_type("<p>本產品無副作用</p>"))

    def test_gambling_pages_in_several_languages(self):
        self.assertEqual(page_type("<title>dkmjx.bond - สล็อตอันดับ 1</title>"), ("gambling", ["สล็อต"]))
        self.assertEqual(page_type("<p>線上娛樂城 真人百家樂</p>"), ("gambling", ["娛樂城", "百家樂"]))
        self.assertEqual(page_type("<p>Kiss918 online casino</p>"), ("gambling", ["casino", "kiss918"]))

    def test_a_lone_common_english_gambling_word_is_not_enough(self):
        self.assertIsNone(page_type("<p>Football results. Ad: casino bonus</p>"))
        self.assertEqual(page_type("<p>Live casino and baccarat</p>"), ("gambling", ["baccarat", "casino"]))

    def test_adult_pages(self):
        self.assertEqual(page_type("<p>無碼 成人影片</p>"), ("adult", ["成人影片", "無碼"]))
        self.assertEqual(page_type("<p>free porn</p>"), ("adult", ["porn"]))

    def test_no_false_positive_for_ordinary_words(self):
        for html in ("<p>Book a time slot</p>", "<p>成人教育課程</p>", "<p>環境污染 博物館</p>", "<p>poker face</p>"):
            self.assertIsNone(page_type(html), html)

    def test_indonesian_and_bengali_gambling(self):
        self.assertEqual(page_type("<title>ZEUSE: Situs Gacor Satu Spin Buka Jackpot</title>")[0], "gambling")
        self.assertEqual(page_type("<p>Pola Slot Receh Berbuah Maxwin</p>")[0], "gambling")
        self.assertEqual(page_type("<title>Mostpl – বাংলাদেশের সেরা অনলাইন বেটিং ও ক্যাসিনো সাইট</title>")[0], "gambling")

    def test_prescription_drug_sales_are_false_ad(self):
        self.assertEqual(page_type("<title>威而鋼、犀利士、必利勁正品購買專區丨台灣線上藥局</title>"),
                         ("false_ad", sorted(["犀利士", "威而鋼", "必利勁"])))

    def test_words_inside_encoded_blobs_are_ignored(self):
        blob = "w8ziayllpzq6+e0cfdpsi7klsryeasadgv4c+hmvqbugbn9zyecnrjq+kyuej1lptaqng0afjnd++vpqporn6ivyncg5ietgy1yx2u"
        self.assertIsNone(page_type(f"<title>Lovely Robot — Art & Design</title><p>{blob}</p>"))

    def test_gore_words_are_not_flagged(self):
        self.assertIsNone(page_type("<p>獵奇 斬首影片 血腥 虐殺 屍體</p>"))

    def test_false_ad_ignores_text_inside_off_site_links(self):
        link = "<p>假髮專賣</p><a class='x' href='{}'>根治落髮 無副作用</a><p>門市資訊</p>"
        for href in ("https://other.com/x", "//other.com", "HTTP://user@Other.com:8080/a.tw", "https://nota.tw/"):
            self.assertIsNone(page_type(link.format(href), host="a.tw"), href)
        for href in ("/x", "x.html", "#top", "", "tel:02", "https://a.tw/x", "https://www.a.tw", "//shop.a.tw:443/x", "http://a.tw./"):
            self.assertEqual(page_type(link.format(href), host="a.tw"), ("false_ad", ["根治", "無副作用"]), href)
        self.assertIsNotNone(page_type(link.format("https://a.tw/"), host="www.shop.a.tw"))  # 上層網域也算站內
        self.assertIsNotNone(page_type(link.format("https://other.com/x")))  # 沒給主機名稱時照算

    def test_false_ad_keeps_text_around_off_site_links(self):
        off = '<a href="https://o.com/">外站</a>'
        self.assertIsNotNone(page_type(f"<p>根治</p>{off}<p>無副作用</p>", host="a.tw"))
        self.assertIsNotNone(page_type('<a href="https://o.com/">根治 無副作用', host="a.tw"))  # 沒有結尾的連結照算
        self.assertIsNotNone(page_type('<a href="https://o.com/">外站<a href="/x">根治 無副作用</a>', host="a.tw"))
        self.assertIsNotNone(page_type('<a data-href="https://o.com/" href="/x">根治 無副作用</a>', host="a.tw"))
        self.assertIsNotNone(page_type('<abbr href="https://o.com/">根治 無副作用</abbr>', host="a.tw"))
        self.assertIsNotNone(page_type(f"<script>'<a href=\"https://o.com/\">'</script><p>根治 無副作用</p>{off}", host="a.tw"))

    def test_commented_out_link_does_not_swallow_the_text_after_it(self):
        html = '<!-- <a href="//o.com"> --><p>根治 無副作用</p><a href="/x">首頁</a>'
        self.assertIsNotNone(page_type(html, host="a.tw"))

    def test_off_site_links_still_count_for_other_rules(self):
        self.assertEqual(page_type("<a href='https://o.com/'>百家樂 娛樂城</a>", host="a.tw")[0], "gambling")

    def test_keywords_inside_script_are_ignored(self):
        self.assertIsNone(page_type("<script>貨到付款 立即購買 根治 無副作用</script><p>Hello</p>"))

    def test_ordinary_page(self):
        self.assertIsNone(page_type("<title>Welcome to nginx!</title>"))


# 加密頁面（12/08 曝光點取樣漏抓的 APK 下載頁的結構）：隨機英文填充字＋一個巨大 script，
# 偵測自動化瀏覽器、XOR 解開編碼內容後 document.write
PAYLOAD = "QUJD" * 30_000  # 120,000 字元的 base64
CLOAKED = ("<html><body><p>" + "brief digest manual batch summary chapter " * 200 + "</p><script>(function(){"
           "if(navigator.webdriver){return;}var d='" + PAYLOAD + "';var k='x';d=atob(d);var s='';"
           "for(var i=0;i<d.length;i++){s+=String.fromCharCode(d.charCodeAt(i)^k.charCodeAt(0));}"
           "document['open']();document['wr'+'ite'](s);document['close']();})();</script></body></html>")
REAL_PAGE = "<h1>華筑設計印刷</h1><p>名片、海報、型錄設計與印刷，歡迎來電洽詢報價，台北市中山區營業中。</p>"


class TestPlaceholder(unittest.TestCase):
    def test_parking_pages(self):
        for html in ("<h1>This domain is for sale!</h1><p>Buy this domain today. Inquire now.</p>",
                     '<p>Parked free</p><a href="https://www.sedoparking.com/x">Sedo</a>',
                     "<h1>此域名正在出售</h1><p>联系我们获取报价，安全交易，快速过户，专业域名经纪服务</p>",
                     "<title>Parking Page</title><p>momo-gpt.icu registered at Spaceship. Get it online with hosting.</p>"):
            self.assertTrue(is_placeholder(html), html)

    def test_registrar_expired_page(self):
        html = "<title>Porkbun</title><h1>This domain has expired</h1><p>Is this your domain? Renew it now at porkbun.</p>"
        self.assertTrue(is_placeholder(html))
        porkbun = "<p>porkbun.com | expired domain</p><p>This domain is expired. bczpya.asia is registered at porkbun.</p>"
        self.assertTrue(is_placeholder(porkbun))

    def test_china_beian_block_page(self):
        html = "<p>网站暂时无法访问</p><p>该网站未根据工信部相关法律规则进行备案 DNSPod</p>"
        self.assertTrue(is_placeholder(html))

    def test_blank_or_nearly_blank_page(self):
        for html in ("", '<div id="root"></div><script>render()</script>', "<p>精彩马上呈现</p>"):
            self.assertTrue(is_placeholder(html), html)

    def test_more_placeholder_pages_seen_in_labels(self):
        for html in ("<p>Please access via the domain name.</p><p>This server only answers by domain.</p>",
                     "<title>Coming soon</title><p>We are working hard on something new for you.</p>",
                     "<p>近日中に公開</p><p>tw-intl.com 作成中です。しばらくお待ちください。</p>",
                     "<title>Próximamente</title><p>Estamos preparando algo especial para ti.</p>",
                     "<p>The domain tsnbd.bond is powered by NicNames.com Customer Support</p>",
                     "<h1>Whoops! We couldn't find the page you were looking for.</h1>",
                     "<title>Agents.beer: Parked Domain | LaunchDomain</title><p>Inquire about this name</p>",
                     "<title>Domainoo - Page d'attente : lvmh.asia</title><p>Ce domaine est réservé</p>",
                     "<title>メンテナンス中</title><p>ただいまメンテナンス中です。しばらくお待ちください。</p>",
                     "<title>404 Not Found</title><h1>404 Not Found</h1><hr><center>nginx</center>",
                     "<h1>Database Error</h1><p>Unable to connect to the database. Error details: locked</p>"):
            self.assertTrue(is_placeholder(html), html)

    def test_real_page_is_not_placeholder(self):
        self.assertFalse(is_placeholder(REAL_PAGE))


class TestPageEvidence(unittest.TestCase):
    def test_placeholder_never_counts_even_with_matching_words(self):
        self.assertEqual(page_evidence("<h1>This domain is for sale</h1><p>casino baccarat ads</p>"), (None, False, [], "", "", ()))

    def test_real_page_with_and_without_hit(self):
        self.assertEqual(page_evidence(REAL_PAGE), (None, True, [], "", "", ()))
        shop = REAL_PAGE + "<p>全館貨到付款 立即購買</p>"
        self.assertEqual(page_evidence(shop), (("shop_scam", ["cod", "order"]), True, [], "", "", ()))

    def test_placeholder_has_no_signals(self):
        self.assertEqual(page_evidence("<h1>This domain is for sale</h1><p>貨到付款 casino</p>").signals, [])


class TestPhishing(unittest.TestCase):
    LOGIN = '<title>蝦皮購物 - 會員登入</title><p>歡迎回來，請登入您的帳號</p><input name="u"><input type="password">'

    def test_brand_login_on_unofficial_domain(self):
        got = site_evidence(self.LOGIN, [], "shopee-tw-login.top")
        self.assertEqual(got.hit, ("phishing", ["brand:shopee", "password"]))

    def test_official_and_gov_domains_are_skipped(self):
        for host in ("shopee.tw", "seller.shopee.tw", "x.gov.tw"):
            self.assertIsNone(site_evidence(self.LOGIN, [], host).hit, host)

    def test_needs_brand_in_title_and_credential_field(self):
        self.assertIsNone(phishing_hit("<title>蝦皮賣家教學</title><p>文章內容</p>", "blog.top"))
        self.assertIsNone(phishing_hit('<title>登入</title><p>蝦皮</p><input type="password">', "a.top"))
        self.assertEqual(phishing_hit('<title>中華郵政 包裹改派</title><p>請輸入信用卡號</p><input name="c">', "post-tw.cc"),
                         ("phishing", ["brand:post", "card"]))


class TestCivilSocietyBrands(unittest.TestCase):
    """與 test/shared.test.mjs 同一份 brands.json，兩邊結果要一致。"""

    def test_global_brands_on_unofficial_domains(self):
        cases = {"Sign in - Google Accounts": "google", "Proton Mail: Sign in": "proton",
                 "Log in to Facebook": "meta", "Telegram Web": "telegram", "臺灣銀行 個人網路銀行": "bot"}
        for title, key in cases.items():
            self.assertEqual(phishing_hit(f'<title>{title}</title><input type="password">', "login-verify.top"),
                             ("phishing", [f"brand:{key}", "password"]), title)

    def test_official_domains_and_ordinary_words(self):
        login = '<title>Sign in - Google Accounts</title><input type="password">'
        self.assertIsNone(phishing_hit(login, "accounts.google.com"))
        self.assertEqual(phishing_hit(login, "sites.google.com"), ("phishing", ["brand:google", "password"]))
        for title in ("Trading Signals Pro - Login", "BBCode editor login", "Metaverse club login", "信用卡安全支付",
                      "高鐵假期 會員登入", "悠遊卡自動加值 申請"):
            self.assertIsNone(phishing_hit(f'<title>{title}</title><input type="password">', "a.top"), title)

    def test_english_verification_code(self):
        html = '<title>Telegram Web</title><p>Enter the verification code we sent</p><input name="code">'
        self.assertEqual(phishing_hit(html, "telegram-web.top"), ("phishing", ["brand:telegram", "otp"]))
        card = '<title>Apple ID</title><p>Card number</p><p>Security code</p><input name="c">'
        self.assertEqual(phishing_hit(card, "apple-id.top"), ("phishing", ["brand:apple", "card"]))


class TestMalformedPagesStayFast(unittest.TestCase):
    """抓取上限 1MB：大量沒有結尾的標籤不能讓頁面規則二次方變慢、拖住每日排程。"""
    PAGES = {"沒結尾的 script": "<script " * 125_000, "沒結尾的標籤": "<a " * 330_000,
             "沒結尾的 title": "<title " * 140_000,
             "大量站外連結": "根治無副作用" + "<a href='//o.com'>" * 55_000, "沒結尾的註解": "根治無副作用<a>" + "<!-- " * 200_000, "href 沒有值": "根治無副作用<a" + " href=" * 160_000 + ">"}

    def test_every_page_check_finishes_quickly(self):
        checks = (page_signals, lambda h: page_type(h, host="x.top"), is_placeholder, html_text, lambda h: same_site_links(h, "x.top", 10),
                  lambda h: phishing_hit(h, "x.top"), lambda h: site_evidence(h, [], "x.top"))
        for name, html in self.PAGES.items():
            start = time.monotonic()
            for check in checks:
                check(html)
            # 線性時本機約 1.4 秒、CI runner 約 8 秒；二次方時 80KB 就要 189 秒，1MB 要數小時
            self.assertLess(time.monotonic() - start, 30, name)

    def test_unclosed_script_keeps_the_text_after_it(self):
        self.assertEqual(html_text("<p>前</p><script>x=1<p>後</p>"), "前 x=1 後")
        self.assertEqual(html_text("<p>a</p><STYLE>p{}</style ><script>s</script><p>b</p><script>c"), "a b c")


class TestPageSignals(unittest.TestCase):
    def test_weak_signals_by_category(self):
        cases = {"<p>台灣復刻錶官方店——專注於頂級1:1復刻名錶</p>": ["counterfeit"],
                 "<p>知音學堂 一起看懂市場 自選股 問答</p>": ["investment"],
                 "<p>免充值,先遊玩</p>": ["gambling"], "<title>澳門彩票有限公司</title>": ["gambling"],
                 "<p>QQ扑克电脑版与竞技娱乐平台</p>": ["gambling"], "<p>污贼直播聚合官网</p>": ["adult"],
                 "<p>本店提供貨到付款</p>": [], "<p>本產品無副作用</p>": [], "<p>8折優惠倒數計時</p>": [],
                 "<p>Football results. Ad: casino bonus</p>": ["gambling"]}
        for html, want in cases.items():
            self.assertEqual(page_signals(html), want, html)

    def test_apk_download_link_is_a_signal(self):
        for html in ('<a href="/dl/app-release.apk">下載APP</a>', '<a href="https://cdn.x.top/a.APK?v=2">安裝</a>',
                     "<script>location.href='https://x.top/police.apk'</script>"):
            self.assertEqual(page_signals(html), ["apk"], html)
        for html in ("<p>如何安裝 APK 檔案</p>", '<a href="/apk-guide">教學</a>', '<a href="/x.apkg">卡片</a>'):
            self.assertEqual(page_signals(html), [], html)

    def test_cloaked_page_is_a_signal(self):
        # 超過抓取上限被截斷：script 沒有結尾，尾端的解碼程式也沒抓到，只剩開頭的自動化瀏覽器檢查
        truncated = CLOAKED[:CLOAKED.index("var k=")]
        typed = CLOAKED.replace("<script>", '<script data-type="x" type="text/javascript">')
        for html in (CLOAKED, truncated, typed, CLOAKED.replace("if(navigator.webdriver){return;}", "")):
            self.assertEqual(page_signals(html), ["cloaked"])
        self.assertEqual(page_signals(truncated.replace("navigator.webdriver", "navigator.language")), [])

    def test_large_inline_data_is_not_cloaking(self):
        filler = "<p>" + "brief digest manual batch summary " * 30 + "</p>"
        cases = {
            "沒有解碼": f"{filler}<script>var d='{PAYLOAD}';</script>",
            "編碼字串太短": f"<p>x</p><script>atob('{PAYLOAD[:50_000]}')</script>",
            "script 只佔小部分": f"<p>{'正常內容' * 100_000}</p><script>atob('{PAYLOAD}')</script>",
            "data URI 圖片": f"<p>x</p><script>img.src='data:image/png;base64,{PAYLOAD}';atob(k)</script>",
            "只偵測 webdriver": "<p>x</p><script>if(navigator.webdriver){track()}</script>",
            "不執行的資料 script": f"<p>x</p><script type=\"text/plain\">{PAYLOAD} atob(</script>",
            "內容在 img 不在 script": f'<p>x</p><img src="data:image/png;base64,{PAYLOAD}"><script>atob(k)</script>',
        }
        for name, html in cases.items():
            self.assertEqual(page_signals(html), [], name)

    def test_script_type_parameters_and_old_names_still_run(self):
        for tag in ('<script type="text/javascript; charset=utf-8">', '<script type="application/x-javascript">'):
            self.assertEqual(page_signals(CLOAKED.replace("<script>", tag)), ["cloaked"], tag)

    def test_unclosed_script_tags_stay_fast(self):
        start = time.monotonic()
        is_cloaked("<script " * 125_000)
        self.assertLess(time.monotonic() - start, 2)

    def test_ordinary_pages_have_no_signals(self):
        for html in (REAL_PAGE, "<title>Nix & NixOS | Reproducible builds and deployments</title>",
                     "<p>Ezpay · Pembayaran tercatat, bisnis tetap berjalan</p>",
                     "<p>dropae skins · Compre, venda e troque skins de CS2</p>"):
            self.assertEqual(page_signals(html), [], html)



class TestSameSiteLinks(unittest.TestCase):
    def test_keeps_same_host_pages_in_order_and_dedups(self):
        html = ('<a href="/about">a</a><a href="products.html">p</a><a href="http://shop.top/about">dup</a>'
                '<a href="https://www.shop.top/contact#x">c</a><a href="https://other.com/x">o</a>'
                '<a href="/">home</a><a href="#top">t</a><a href="mailto:a@b.c">m</a><a href="javascript:void(0)">j</a>'
                '<a href="/logo.png">i</a><a href="/app.js?v=1">s</a><a href="//cdn.shop.top/x">cdn</a>')
        self.assertEqual(same_site_links(html, "shop.top", 10),
                         ["http://shop.top/about", "http://shop.top/products.html", "https://www.shop.top/contact"])

    def test_caps_number_of_links(self):
        html = "".join(f'<a href="/p{i}">x</a>' for i in range(20))
        self.assertEqual(len(same_site_links(html, "a.top", 10)), 10)

    def test_malformed_links_are_skipped(self):
        for bad in ("http://[bad", "//[x]y/", "http://a]b/", "http://\u2100.top/x"):
            html = f'<a href="{bad}">x</a><a href="/ok">ok</a>'
            self.assertEqual(same_site_links(html, "a.top", 10), ["http://a.top/ok"], bad)

    def test_link_from_www_homepage(self):
        self.assertEqual(same_site_links('<a href="http://a.top/x">x</a>', "www.a.top", 10), ["http://a.top/x"])


class TestSiteEvidence(unittest.TestCase):
    def test_subpage_hit_counts_and_records_url(self):
        shop = "<p>全館貨到付款 立即購買 限時搶購 今天下單明天到貨</p>"
        got = site_evidence(REAL_PAGE, [("http://a.top/about", REAL_PAGE), ("http://a.top/buy", shop)])
        self.assertEqual(got, (("shop_scam", ["cod", "order", "urgency"]), True, [], "http://a.top/buy", "", ()))

    def test_subpages_need_more_shop_signals(self):
        guide = "<h2>購物須知</h2><p>全館支援貨到付款，有問題隨時加LINE客服詢問，我們會盡快回覆您。</p>"
        self.assertIsNone(site_evidence(REAL_PAGE, [("http://a.top/guide", guide)]).hit)
        self.assertEqual(page_type(guide)[0], "shop_scam")
        no_cod = "<p>限時搶購 立即購買 今天下單明天到貨，新品上市歡迎選購</p><a href='https://line.me/x'>客服</a>"
        self.assertIsNone(site_evidence(REAL_PAGE, [("http://a.top/buy", no_cod)]).hit)

    def test_false_ad_links_are_judged_by_each_pages_final_domain(self):
        ad = REAL_PAGE + '<a href="https://b.top/x">根治 無副作用</a>'
        self.assertIsNone(site_evidence(ad, [], "a.top").hit)
        self.assertEqual(site_evidence(ad, [], "a.top", {"": "https://www.b.top/"}).hit[0], "false_ad")
        sub = [("http://a.top/p", ad)]
        self.assertIsNone(site_evidence(REAL_PAGE, sub, "a.top", {"": "https://b.top/"}).hit)
        self.assertEqual(site_evidence(REAL_PAGE, sub, "a.top", {"http://a.top/p": "https://b.top/p"}).hit_url, "http://a.top/p")

    def test_phishing_is_judged_by_the_original_domain(self):
        login = '<title>蝦皮購物 - 會員登入</title><p>歡迎回來，請登入您的帳號</p><input type="password">'
        self.assertIsNone(site_evidence(login, [], "shopee.tw", {"": "https://x.top/"}).hit)
        self.assertEqual(site_evidence(login, [], "x.top", {"": "https://shopee.tw/"}).hit[0], "phishing")

    def test_homepage_hit_wins(self):
        home = REAL_PAGE + "<p>線上娛樂城 真人百家樂</p>"
        got = site_evidence(home, [("http://a.top/buy", "<p>全館貨到付款 立即購買 限時搶購 今天下單明天到貨</p>")])
        self.assertEqual((got.hit[0], got.hit_url), ("gambling", ""))
        self.assertEqual(got.signals, ["gambling"])

    def test_signals_are_merged_and_placeholder_subpages_ignored(self):
        got = site_evidence(REAL_PAGE, [("http://a.top/x", "<p>台灣復刻錶官方店——專注於頂級1:1復刻名錶</p>"),
                                        ("http://a.top/y", "<h1>404 Not Found</h1><p>貨到付款 casino 百家樂 bonus</p>"),
                                        ("http://a.top/z", None)])
        self.assertEqual(got, (None, True, ["counterfeit"], "", "", ("復刻@/x",)))

    def test_placeholder_homepage_ignores_subpages(self):
        got = site_evidence("<h1>This domain is for sale</h1>", [("http://a.top/x", "<p>線上娛樂城 真人百家樂 歡迎光臨本站</p>")])
        self.assertEqual(got, (None, False, [], "", "", ()))

    def test_records_which_signal_words_hit_on_which_page(self):
        home = REAL_PAGE + "<p>Ad: casino bonus</p>"
        got = site_evidence(home, [("http://a.top/game?id=1", "<p>澳門彩票 QQ撲克 歡迎光臨本站遊玩，每日更新開獎結果與玩法說明</p>"),
                                   ("http://a.top/live", "<p>直播聚合 一起看 歡迎光臨本站觀賞，每日更新熱門頻道與節目表</p>")])
        self.assertEqual(got.signals, ["adult", "gambling"])
        self.assertEqual(got.signal_words, ("casino@/", "彩票@/game", "撲克@/game", "直播聚合@/live"))

    def test_signal_word_paths_cannot_break_the_evidence_format(self):
        got = site_evidence(REAL_PAGE, [("http://a.top/a;b|c=d/" + "x" * 80, "<p>澳門彩票 歡迎光臨本站遊玩，每日更新開獎結果與玩法說明</p>")])
        (word,) = got.signal_words
        self.assertTrue(word.startswith("彩票@/abc=d/"), word)
        self.assertLessEqual(len(word.split("@", 1)[1]), 40)
        self.assertNotRegex(word, r"[;| ]")


class TestSharedPlaceholders(unittest.TestCase):
    def test_reads_the_list_shared_with_the_kit_fingerprint(self):
        from gapcheck.pagecheck import PLACEHOLDER_SIGNS
        self.assertIn("parkingpage", PLACEHOLDER_SIGNS)
        self.assertIn("dnsresolutionerror", PLACEHOLDER_SIGNS)

    def test_host_error_and_sunset_pages_are_placeholders(self):
        body = "<p>" + "x " * 40 + "</p>"
        for title in ("DNS Resolution Error - Domain Not Found", "ConnectYourDomain Error | Wix.com", "Codeanywhere is sunsetting"):
            self.assertTrue(is_placeholder(f"<html><head><title>{title}</title></head><body>{body}</body></html>"), title)


if __name__ == "__main__":
    unittest.main()
