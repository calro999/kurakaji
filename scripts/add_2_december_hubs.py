with open('scripts/genres_config.py', 'r', encoding='utf-8') as f:
    text = f.read()

extra_hubs = """        ,{
            "slug": "december-winter-humidifier-air-care",
            "title": "【12月最新】冬の乾燥・ウイルス対策！加湿空気清浄機＆スチーム加湿器特集",
            "category": "加湿・空気清浄",
            "keywords": ["スチーム式加湿器 象印 一人暮らし", "加湿空気清浄機 シャープ プラズマクラスター", "卓上 加湿器 静音"],
            "lead_text": "12月の本格的な冬到来とともに気をつけたいのが室内の乾燥と空気環境。雑菌が繁殖しにくいスチーム式加湿器や、花粉・ハウスダストまで除去する加湿空気清浄機の中から、お手入れが簡単で電気代も抑えられる人気モデルを厳選しました。",
            "buying_guide": [
                {
                    "title": "衛生面を最優先するなら水を沸騰させるスチーム式",
                    "desc": "ヒーターで一度沸騰させてから加湿するため雑菌やカビが繁殖しにくく、フィルター掃除の手間も最小限で済みます。"
                },
                {
                    "title": "電気代と静かさを両立するハイブリッド・気化式",
                    "desc": "寝室やテレワーク部屋で長時間つけっぱなしにする場合は、DCモーター搭載の静音・省エネモデルが最適です。"
                },
                {
                    "title": "給水タンクの広口設計と丸洗いしやすさを確認",
                    "desc": "毎日水を入れ替える家電だからこそ、手を入れて底まで洗える広口タンクやクエン酸洗浄対応モデルを選ぶと長続きします。"
                }
            ],
            "faq_list": [
                {
                    "q": "スチーム式加湿器は電気代が高くなりませんか？",
                    "a": "湯沸かし時は消費電力が上がりますが、室温を保ちながら清潔に加湿できるため暖房設定温度を下げられるメリットもあります。自動湿度コントロール機能付きがおすすめです。"
                },
                {
                    "q": "寝室に置く場合、適切な湿度の目安は何%ですか？",
                    "a": "ウイルス対策と結露防止のバランスが良い40%〜60%が理想です。湿度センサー付きのモデルなら加湿しすぎを自動で防げます。"
                }
            ]
        },
        {
            "slug": "december-year-end-relax-gift-appliances",
            "title": "【12月最新】年末年始のご褒美＆快眠に！ホットアイマスク・マッサージ・着る毛布特集",
            "category": "快眠・リラックス家電",
            "keywords": ["ホットアイマスク 充電式 コードレス", "ネックマッサージャー EMS 温熱", "着る毛布 電気 usb"],
            "lead_text": "1年の疲れを癒やす年末年始のリラックスタイムや、冬のプレゼントにも喜ばれる癒やし家電特集。目元や首元をじんわり温めるコードレスケア機器から、電気代わずか数円で全身ポカポカの着る毛布まで、QOLを高める名品をデータ検証しました。",
            "buying_guide": [
                {
                    "title": "コードレス＆USB充電式ならソファやベッドで自由自在",
                    "desc": "電源コードを気にせず横になりながら使える充電式モデルなら、就寝前のリラックス習慣として毎日無理なく続けられます。"
                },
                {
                    "title": "自動で切れるオフタイマー機能で寝落ちしても安心",
                    "desc": "15分〜30分で自動停止するタイマー搭載モデルを選べば、そのまま眠ってしまっても低温やけどやバッテリー消耗を防げます。"
                },
                {
                    "title": "肌に触れるカバーが洗える清潔仕様をチェック",
                    "desc": "直接肌に触れるアイマスクや着る毛布は、カバーを取り外して洗濯できるモデルを選ぶと長く清潔に愛用できます。"
                }
            ],
            "faq_list": [
                {
                    "q": "充電式ホットアイマスクは1回の充電で何回使えますか？",
                    "a": "多くのモデルが1回のフル充電（約1〜2時間）で、15分コースを約4〜6回程度連続使用できます。"
                },
                {
                    "q": "年末年始のギフトとして選ぶ際のポイントは？",
                    "a": "相手を選ばないシンプルなカラーと、Type-C充電対応・日本語説明書付きの国内流通モデルを選ぶと失敗がありません。"
                }
            ]
        }"""

# Insert before the closing ] of 12: [ ... ]
pos_12 = text.find('12: [')
pos_end = text.find('\n}\n', pos_12)
# Find the last ] before \n}\n
last_bracket = text.rfind(']', pos_12, pos_end)
if last_bracket != -1 and 'december-winter-humidifier-air-care' not in text:
    text = text[:last_bracket] + extra_hubs + "\n    " + text[last_bracket:]

# Update ACTIVE_FEATURE_SLUGS to include December 4 articles
old_active = "ACTIVE_FEATURE_SLUGS = ['november-winter-heating-super-guide', 'november-humidifier-dryness-prevention', 'november-compact-kotatsu-warmth', 'november-electric-blanket-carpet', 'november-clothes-dryer-dehumidifier']"
new_active = """ACTIVE_FEATURE_SLUGS = [
    'december-year-end-cleaning-cleaners',
    'december-winter-party-cooking',
    'december-winter-humidifier-air-care',
    'december-year-end-relax-gift-appliances',
    'november-winter-heating-super-guide',
    'november-humidifier-dryness-prevention',
    'november-compact-kotatsu-warmth',
    'november-electric-blanket-carpet',
    'november-clothes-dryer-dehumidifier'
]"""
if old_active in text:
    text = text.replace(old_active, new_active)
else:
    # fallback regex
    import re
    text = re.sub(r'ACTIVE_FEATURE_SLUGS\s*=\s*\[.*?\]', new_active, text, flags=re.DOTALL)

with open('scripts/genres_config.py', 'w', encoding='utf-8') as f:
    f.write(text)
print("Updated genres_config.py with 4 December hubs and ACTIVE_FEATURE_SLUGS.")
