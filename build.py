#!/usr/bin/env python3
"""모닝 리포트 생성기. 날씨·뉴스·말씀을 모아 귀로 듣기 좋은 글로 바꿔 docs/today.json 을 만든다.
외부 라이브러리 없이 돌아간다. 뉴스 문장은 기사 첫 문장을 그대로 쓰고 지어내지 않는다."""
import concurrent.futures as cf, datetime as dt, email.utils, html, json, pathlib, re, sys
import urllib.parse, urllib.request
import xml.etree.ElementTree as ET

ROOT = pathlib.Path(__file__).parent
KST = dt.timezone(dt.timedelta(hours=9))
NOW = dt.datetime.now(KST)
LAT, LON = 37.4563, 126.7052  # 인천

def get(url, timeout=8):
    req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0 (Macintosh) MorningReport/1.0'})
    for n in range(2):
        try:
            return urllib.request.urlopen(req, timeout=timeout).read()
        except Exception as e:
            err = e
    print('  받기 실패', url[:80], err, file=sys.stderr)
    return None

# ── 문장 다듬기 ─────────────────────────────────────────
HANJA = {'美': '미국 ', '中': '중국 ', '日': '일본 ', '韓': '한국 ', '英': '영국 ', '北': '북한 ', '佛': '프랑스 ',
         '獨': '독일 ', '露': '러시아 ', '軍': '군 ', '靑': '청와대 ', '前': '전 ', '故': '고 ', '新': '신', '對': '대'}

def clean(s):
    s = html.unescape(re.sub(r'<[^>]+>', ' ', html.unescape(s or '')))
    s = re.sub(r'오늘\((\d+일)\)', r'\1', s)
    s = re.sub(r'^\s*[\[【(〔].{0,40}?(기자|특파원|뉴스|=).{0,20}?[\]】)〕]\s*', '', s)
    for _ in range(3):
        s = re.sub(r'\([^()]*\)|\[[^\[\]]*\]|（[^（）]*）|【[^】]*】', '', s)
    s = re.sub(r'^.{0,30}?(기자|특파원)\s*=?\s+', '', s)
    s = re.sub(r'[“”"‘’\'「」『』《》<>]', '', s)
    s = re.sub(r'[…⋯]+|·{2,}|\.{2,}', ', ', s).replace('·', ', ')
    for k, v in HANJA.items():
        s = s.replace(k, v)
    s = s.replace('%p', '%포인트').replace('%', '퍼센트').replace('&', ' 앤 ').replace('∙', ', ').replace('→', '에서 ')
    s = re.sub(r'\s+', ' ', s)
    s = re.sub(r'\s+([,.?!])', r'\1', s)
    return re.sub(r',\s*,', ',', s).strip(' ,-|')

def polite(s):
    """'~했다.' → '~했습니다.' (받침을 보고 바꾼다)"""
    m = re.match(r'^(.*)([가-힣])다\.?$', s)
    if not m:
        return s.rstrip('.') + '.'
    head, ch = m.groups()
    if ch == '니' and head and (ord(head[-1]) - 0xAC00) % 28 == 17:   # 이미 '~습니다/입니다'
        return s.rstrip('.') + '.'
    code = ord(ch) - 0xAC00
    last = code % 28
    if last in (0, 4, 8):      # 받침 없음, ㄴ, ㄹ → ㅂ니다
        return head + chr(0xAC00 + code - last + 17) + '니다.'
    return head + ch + '습니다.'

def first_sentence(desc):
    s = clean(desc)
    m = re.match(r'^(.{18,150}?[가-힣]다)\.(?=\s|[가-힣A-Z]|$)', s)
    if not m:
        return None
    s = m.group(1)
    if re.match(r'^(이날|이번|이에|이어|그는|그러나|하지만|또|한편|이 )', s) or re.search(r'사진|제공\s|방영|기고|필자|저는|나는|우리는|검색에서|글자크기|글자 크기|본문|저작권|로그인|앱에서|구독|기사를 더|무단|관련업계|업계에 따르면', s):
        return None
    return s if not re.search(r'[一-龥]', s) else None

# ── 뉴스 모으기 ────────────────────────────────────────
def when(s):
    s = (s or '').strip()
    try:
        d = email.utils.parsedate_to_datetime(s)
        return d if d.tzinfo else d.replace(tzinfo=KST)
    except Exception:
        pass
    for f in ('%Y-%m-%d %H:%M:%S', '%d %b %Y'):
        try:
            return dt.datetime.strptime(s, f).replace(tzinfo=KST)
        except Exception:
            pass

def rss(url, source=None):
    raw = get(url)
    out = []
    try:
        root = ET.fromstring(raw)
    except Exception:
        return out
    for i in root.iter('item'):
        g = lambda t: (i.findtext(t) or '').strip()
        src = source
        if not src:
            src = next((c.text for c in i if c.tag.lower().endswith('source') and c.text), '')
        d = when(g('pubDate'))
        link = g('link')
        q = urllib.parse.parse_qs(urllib.parse.urlparse(link).query)
        if 'url' in q:
            link = q['url'][0]
        if d:
            out.append(dict(title=re.sub(r'\s+', ' ', html.unescape(g('title'))), desc=g('description')[:1500], src=re.sub(r' on MSN$', '', src.strip()), at=d, link=link))
    return out

def bing(q):
    return rss('https://www.bing.com/news/search?' + urllib.parse.urlencode(dict(q=q, format='rss', cc='kr', setlang='ko-kr', qft='interval="8"')))

def google(q):
    out = rss('https://news.google.com/rss/search?' + urllib.parse.urlencode(dict(q=q, hl='ko', gl='KR', ceid='KR:ko')))
    for o in out:
        o['title'] = re.sub(r'\s+-\s+[^-]+$', '', o['title'])
        o['desc'] = ''
    return out

IVY = r'아이비리그|하버드|예일|프린스턴|컬럼비아대|콜럼비아대|코넬|다트머스|브라운대|펜실베이니아대|유펜|미국 명문대|美 명문대'
BAD = (r'성폭행|성추행|살해|살인|자살|시신|음란|마약|사망|별세|부고|\[인사\]|사설|칼럼|기고|오피니언|시론|포토|사진|화보|기도 ON|365기도|복음 해설|큐티|묵상|설교|'
       r'발매|할인|이벤트|분양|모집|편입|설명회|합격생 배출|국제학교|유학원|박람회|엑스포|전달|수상|취임|MOU|협약|수강|학원|컨설팅|쿠폰|주가|특징주|급등|급락|종목|땅집고|방영|개봉|콘서트|인터뷰|'
       r'탄핵|규탄|시국|대선|총선|민주당|국민의힘|개혁신당|이준석|전한길|부정선거|계엄|고소|고발|의혹|구속')
SECTIONS = {
 'ivy': dict(days=7, n=2, must=IVY, good=r'입시|합격|입학|장학|등록금|학비|학자금|재정|조기전형|정시|지원자|총장|캠퍼스|강의|학위|연구비|유학|교수|SAT|AP|기부',
   src=[(bing, q) for q in ('아이비리그', '하버드대', '예일대', '프린스턴대', '컬럼비아대', '코넬대', '브라운대 다트머스대', '펜실베이니아대', '미국 명문대 조기전형')] +
       [(google, q) for q in ('아이비리그 when:7d', '하버드대 OR 예일대 OR 프린스턴대 when:7d')]),
 'ai': dict(days=2, n=2, must=r'AI|인공지능|GPT|클로드|제미나이|LLM|오픈AI|로봇', good=r'오픈AI|구글|앤트로픽|클로드|제미나이|챗GPT|엔비디아|메타|MS|마이크로소프트|애플|딥시크|공개|출시|모델|에이전트|교육',
   src=[(rss, 'https://www.aitimes.com/rss/allArticle.xml', 'AI타임스'), (rss, 'https://www.aitimes.kr/rss/allArticle.xml', '인공지능신문'), (bing, '오픈AI 구글 앤트로픽'), (bing, '인공지능 신기술')]),
 'church': dict(days=3, n=2, must=r'교회|기독교|개신교|교단|총회|선교|목회|성도|NCCK|교계|크리스천|신학', good=r'한국교회|조사|통계|신뢰|총회|연합|성탄|부활절|다음세대|청년|이웃|구호|지원|협력|세계유산|10대 뉴스',
   src=[(rss, 'https://www.christiandaily.co.kr/rss', '기독일보'), (rss, 'https://www.igoodnews.net/rss/allArticle.xml', '아이굿뉴스'), (rss, 'https://www.christiantoday.co.kr/rss/', '크리스천투데이'),
        (rss, 'https://www.kmib.co.kr/rss/data/kmibChrRss.xml', '국민일보'), (bing, '한국교회'), (bing, '한국교회 조사 발표')]),
 'world': dict(days=5, n=1, must=r'교회|기독교|기독교인|선교사|교황|성경|그리스도인|복음주의|WCC|WEA|성공회', good=r'세계|유럽|미국|영국|아프리카|중동|파키스탄|나이지리아|인도|중국|이스라엘|우크라이나|러시아|튀르키예|시리아|이집트|종교의 자유|인권|무죄|평화|교황|WCC|WEA|로잔',
   src=[(rss, 'https://www.christiantoday.co.kr/rss/', '크리스천투데이'), (rss, 'https://www.christiandaily.co.kr/rss', '기독일보'), (bing, '세계교회 기독교인 박해'), (bing, '교황 레오 평화'), (bing, 'WCC 세계교회협의회')]),
}
OVERSEA = r'유럽|미국|영국|독일|프랑스|아프리카|중동|파키스탄|나이지리아|인도|중국|이스라엘|우크라이나|러시아|튀르키예|시리아|이집트|이란|이라크|교황|바티칸|WCC|WEA|세계교회협의회|로잔|수단|콩고|베트남|네팔'

def toks(s):
    return {re.sub(r'(으로|에서|에게|까지|부터|은|는|이|가|을|를|의|에|도|로|과|와)$', '', w) for w in re.findall(r'[가-힣A-Za-z0-9.]{2,}', clean(s))}

COMMON = set('한국교회 교회 기독교 기독교인 교황 레오 14세 인공지능 공개 발표 출시 구글 오픈AI 2026 2026년 성탄절 성탄 맞아 하버드 하버드대 예일대 아이비리그 미국 대표 목사 총회 세계 모델 위해'.split())

def collect():
    jobs = {}
    with cf.ThreadPoolExecutor(12) as ex:
        for k, c in SECTIONS.items():
            for f, *a in c['src']:
                jobs.setdefault((f.__name__, *a), ex.submit(f, *a))
        wx, air = ex.submit(get, f'https://api.open-meteo.com/v1/forecast?latitude={LAT}&longitude={LON}&daily=temperature_2m_min,temperature_2m_max,apparent_temperature_min,precipitation_probability_max,weather_code,wind_speed_10m_max&timezone=Asia%2FSeoul&forecast_days=1'), \
            ex.submit(get, f'https://air-quality-api.open-meteo.com/v1/air-quality?latitude={LAT}&longitude={LON}&hourly=pm10,pm2_5&timezone=Asia%2FSeoul&forecast_days=1')
    return {k: [dict(i) for f, *a in c['src'] for i in jobs[(f.__name__, *a)].result()] for k, c in SECTIONS.items()}, wx.result(), air.result()

def pick(key, items, used):
    c = SECTIONS[key]
    cand = []
    for i in items:
        age = (NOW - i['at']).total_seconds() / 86400
        txt = i['title'] + ' ' + clean(i['desc'])[:200]
        if not -0.6 <= age <= c['days'] or not re.search(c['must'], i['title'] + clean(i['desc'])[:90]) or re.search(BAD, i['title']):
            continue
        if key == 'world' and (not re.search(OVERSEA, i['title']) or re.search(r'한국|국내|서울|방한|종단', i['title'])):
            continue
        if key == 'church' and re.search(OVERSEA, i['title']):
            continue
        i['tok'] = toks(i['title'])
        s = first_sentence(i['desc'])
        if s and re.search(BAD, s):
            continue
        if key == 'ivy' and not re.search(IVY, i['title'] if not s else s):
            continue
        i['say'] = s
        i['score'] = 3 * bool(s) + min(4, 1.3 * len(set(re.findall(c['good'], txt)))) - age * (1.2 if c['days'] < 4 else .5)
        if key == 'ivy':
            i['score'] += 4.5 * bool(re.search(c['good'], i['title']))
        if s and len(s) > 115:
            i['score'] -= 1.5
        if i['src'] in ('크리스천투데이', '아이굿뉴스') and key == 'church':   # 첫머리에 부제목이 섞여 나오는 곳
            i['score'] -= 2.5
        cand.append(i)
    for i in cand:     # 여러 매체가 함께 다룬 소식을 앞으로
        i['score'] += 1.8 * min(4, len({j['src'] for j in cand if j is not i and j['src'] != i['src'] and len((i['tok'] & j['tok']) - COMMON) >= 2}))
    out, seen = [], list(used)
    for i in sorted(cand, key=lambda x: -x['score']):
        if any(len(i['tok'] & t) >= 3 for t in seen):
            continue
        if not i['say'] and len(clean(i['title'])) < 12:
            continue
        out.append(i); seen.append(i['tok'])
        if len(out) == c['n']:
            break
    return out

def speak(i):
    if i['say']:
        return polite(i['say'])
    t = re.sub(r'[一-龥]+', '', clean(i['title'])).rstrip('.,')
    return t if t[-1] in '?!' else polite(t)

SRC = {'AI타임스': '에이아이타임스'}
def section(intro, items, none):
    if not items:
        return none
    names = list(dict.fromkeys(SRC.get(i['src'], i['src']) for i in items if i['src'] and re.search('[가-힣]', i['src']) and '.' not in i['src']))
    body = speak(items[0])
    for i in items[1:]:
        body += ' 이어서, ' + speak(i)
    return f'{intro} {body}' + (f' {", ".join(names)} 보도였습니다.' if names else '')

# ── 날씨·말씀 ──────────────────────────────────────────
def deg(x):
    x = round(x)
    return '영도' if x == 0 else (f'영하 {-x}도' if x < 0 else f'{x}도')

def weather(wx, air):
    try:
        d = {k: v[0] for k, v in json.loads(wx)['daily'].items()}
        if d['time'] != NOW.strftime('%Y-%m-%d'):
            raise ValueError('날짜가 다름')
    except Exception as e:
        print('  날씨 실패', e, file=sys.stderr)
        return '오늘은 인천 날씨를 받아오지 못했습니다. 나가시기 전에 날씨 앱을 한 번 확인해 주세요.'
    c, rain = d['weather_code'], d['precipitation_probability_max'] or 0
    snow = c in (71, 73, 75, 77, 85, 86)
    sky = ('맑겠습니다' if c <= 1 else '구름이 조금 있겠습니다' if c == 2 else '흐리겠습니다' if c == 3 else '안개가 끼겠습니다' if c in (45, 48)
           else '눈이 오겠습니다' if snow else '비가 오겠습니다')
    if c > 48 and rain < 50:
        sky = '대체로 흐리고, ' + ('눈' if snow else '비') + '이 조금 올 수 있겠습니다' if snow else '대체로 흐리고, 비가 조금 올 수 있겠습니다'
    s = f'먼저 인천 날씨입니다. 오늘은 {sky}. 최저 기온은 {deg(d["temperature_2m_min"])}, 최고 기온은 {deg(d["temperature_2m_max"])}, {"눈" if snow else "비"} 올 확률은 {rain}퍼센트입니다.'
    try:
        h = json.loads(air)['hourly']
        av = lambda k: sum(v for v in h[k][7:21] if v is not None) / max(1, sum(v is not None for v in h[k][7:21]))
        g = lambda v, a: ['좋음', '보통', '나쁨', '매우 나쁨'][sum(v > x for x in a)]
        p, q = g(av('pm10'), (30, 80, 150)), g(av('pm2_5'), (15, 35, 75))
        s += f' 미세먼지와 초미세먼지는 모두 {p} 수준입니다.' if p == q else f' 미세먼지는 {p}, 초미세먼지는 {q} 수준입니다.'
        if '나쁨' in p + q:
            s += ' 마스크를 챙기세요.'
    except Exception as e:
        print('  미세먼지 실패', e, file=sys.stderr)
    lo, hi = d['apparent_temperature_min'], d['temperature_2m_max']
    wear = ('두꺼운 패딩에 목도리와 장갑까지' if lo <= -8 else '두꺼운 외투와 목도리를' if lo <= 0 else '코트나 두툼한 겉옷을' if lo <= 7 else '가벼운 겉옷을' if lo <= 15
            else '얇은 긴소매 옷을' if hi < 26 else '시원한 반소매 옷을')
    s += f' 옷차림은 {wear} 추천해 드려요.'
    if rain >= 50:
        s += ' 우산도 꼭 챙기세요.'
    if d['wind_speed_10m_max'] >= 32:
        s += ' 바람이 강하니 조심하세요.'
    return s

NUM = ['', '일', '이', '삼', '사', '오', '육', '칠', '팔', '구']
def verse():
    vs = json.loads((ROOT / 'data/verses.json').read_text('utf-8'))
    special = {'12-24': ('누가복음', 2, 14), '12-25': ('누가복음', 2, 11), '01-01': ('이사야', 43, 19)}
    key = special.get(NOW.strftime('%m-%d'))
    v = next((x for x in vs if (x['book'], x['ch'], x['v']) == key), None) or vs[(NOW.toordinal() * 29) % len(vs)]
    unit = '편' if v['book'] == '시편' else '장'
    return f'오늘의 말씀은 {v["book"]} {v["ch"]}{unit} {v["v"]}절입니다. {v["text"]}. {v["note"]}.', v

def main():
    news, wx, air = collect()
    hp = ROOT / 'data/history.json'
    hist = json.loads(hp.read_text('utf-8')) if hp.exists() else []
    today = NOW.strftime('%Y-%m-%d')
    hist = [h for h in hist if h['date'] != today][-60:]
    used, got = [set(h['tok']) for h in hist], {}
    for k in SECTIONS:
        got[k] = pick(k, news[k], used + [i['tok'] for v in got.values() for i in v])
        print(k, len(news[k]), '→', [(i['src'], i['title'][:40], round(i['score'], 1)) for i in got[k]], file=sys.stderr)
    vtext, v = verse()
    wd = '월화수목금토일'[NOW.weekday()]
    days = (dt.date(NOW.year, 12, 25) - NOW.date()).days
    xmas = f' 성탄절이 {days}일 앞으로 다가왔습니다.' if 1 < days <= 7 else ' 내일은 성탄절입니다.' if days == 1 else ' 기쁜 성탄절입니다.' if days == 0 else ''
    bless = ['오늘도 하나님의 은혜와 평안이 가정과 일터에 가득하시기를 축복합니다.', '오늘 만나는 모든 사람에게 따뜻함을 전하는 복된 하루 되시기를 축복합니다.',
             '오늘도 하나님이 주시는 지혜와 새 힘으로 승리하는 하루 되시기를 축복합니다.'][NOW.toordinal() % 3]
    parts = {
        '인사': f'{NOW.month}월 {NOW.day}일 {wd}요일, 인천 모닝 리포트입니다.{xmas}',
        '날씨': weather(wx, air),
        '아이비리그': section('아이비리그 소식입니다.', got['ivy'], '오늘은 새로 확인된 아이비리그 소식이 없습니다.'),
        'AI': section('AI 소식입니다.', got['ai'], '오늘은 새로 확인된 AI 소식이 없습니다.'),
        '국내 기독교': section('국내 기독교 소식입니다.', got['church'], '오늘은 새로 확인된 국내 기독교 소식이 없습니다.'),
        '해외 기독교': section('해외 기독교 소식입니다.', got['world'], '오늘은 새로 확인된 해외 기독교 소식이 없습니다.'),
        '말씀': vtext,
        '마무리': bless,
    }
    out = dict(date=today, made=NOW.strftime('%H:%M'), **parts, links={k: [dict(title=i['title'], src=i['src'], link=i['link']) for i in got[s]]
               for k, s in (('아이비리그', 'ivy'), ('AI', 'ai'), ('국내 기독교', 'church'), ('해외 기독교', 'world'))})
    (ROOT / 'docs').mkdir(exist_ok=True)
    (ROOT / 'docs/today.json').write_text(json.dumps(out, ensure_ascii=False, indent=1), 'utf-8')
    (ROOT / 'docs/today.txt').write_text('\n\n'.join(parts.values()) + '\n', 'utf-8')
    hist += [dict(date=today, tok=sorted(i['tok'])) for g in got.values() for i in g]
    hp.write_text(json.dumps(hist, ensure_ascii=False), 'utf-8')
    print('\n\n'.join(parts.values())); print('\n글자 수', sum(map(len, parts.values())))

if __name__ == '__main__':
    main()
