"""매일 GitHub Actions에서 실행: 지니 차트(막히면 멜론→벅스)를 받아
유튜브 영상 ID까지 붙여 docs/charts.json 으로 저장. 웹 플레이어가 이 파일을 읽음."""
import datetime as dt, json, re, sys, time, urllib.parse
from pathlib import Path
import requests
from bs4 import BeautifulSoup

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
S = requests.Session(); S.headers.update({"User-Agent": UA, "Accept-Language": "ko-KR,ko;q=0.9"})
ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "docs" / "charts.json"
# 지니 장르 차트는 큰 장르만 있음 (genrecode M0100~M0800)
GENIE_GENRES = {"가요": "M0100", "팝": "M0200", "OST": "M0300", "J-POP": "M0400",
                "재즈": "M0500", "클래식": "M0600", "뉴에이지": "M0700", "CCM": "M0800"}
# 가요 세부 장르: 지니 가요 차트에서 못 나누므로 멜론 → 벅스 장르 차트 사용
KPOP_SUB = {"발라드": ("GN0100", "kpop/ballad"), "댄스": ("GN0200", "kpop/dance"),
            "랩/힙합": ("GN0300", "kpop/rh"), "R&B/Soul": ("GN0400", "kpop/rnb"),
            "인디": ("GN0500", "kpop/indie"), "록/메탈": ("GN0600", "kpop/rock"),
            "트로트": ("GN0700", "kpop/trot"), "포크/블루스": ("GN0800", "kpop/folk")}

def get(url, ref=""):
    for tryno in range(2):   # 연결 끊김은 한 번 더 시도
        time.sleep(1 + 2 * tryno)
        try:
            r = S.get(url, timeout=20, headers={"Referer": ref} if ref else None)
            r.raise_for_status(); return r.text
        except requests.ConnectionError:
            if tryno: raise

def bugs_genre_paths():
    """벅스 장르 메뉴에서 실제 링크를 읽어 '발라드' → 'kpop/ballad' 식으로 매핑 (코드가 바뀌어도 따라감)"""
    out = {}
    try:
        soup = BeautifulSoup(get("https://music.bugs.co.kr/genre/chart/kpop/dance/total/day"), "html.parser")
        for a in soup.select('a[href*="/genre/chart/kpop/"]'):
            m = re.search(r"/genre/chart/(kpop/[\w]+)/", a.get("href", ""))
            t = a.get_text(" ", strip=True)
            if m and t and m.group(1) != "kpop/total": out.setdefault(t, m.group(1))
        print("벅스 장르 메뉴:", out)
    except Exception as e:
        print("벅스 장르 메뉴 실패", e, file=sys.stderr)
    return out

def match_bugs(paths, name, default):
    keys = {"발라드": ["발라드"], "댄스": ["댄스"], "랩/힙합": ["랩", "힙합"], "R&B/Soul": ["R&B", "알앤비"],
            "인디": ["인디"], "록/메탈": ["록", "락"], "트로트": ["트로트", "성인가요"], "포크/블루스": ["포크"]}[name]
    for t, path in paths.items():
        if any(k.lower() in t.lower() for k in keys): return path
    return default

def clean(s): return re.sub(r"^(TITLE|19금)\s*", "", re.sub(r"\s+", " ", s or "").strip()).strip()

def rows(html, row_sel, t_sel, a_sel):
    out = []
    for tr in BeautifulSoup(html, "html.parser").select(row_sel):
        t, a = tr.select_one(t_sel), tr.select_one(a_sel)
        if t and a: out.append({"title": clean(t.get_text()), "artist": clean(a.get_text())})
    seen, res = set(), []
    for x in out:
        k = (x["title"].lower(), x["artist"].lower())
        if k not in seen: seen.add(k); res.append(x)
    return res

genie = lambda h: rows(h, "tr.list", "a.title", "a.artist")
melon = lambda h: rows(h, "tr.lst50, tr.lst100", "div.rank01 a, div.rank01 span", "div.rank02 a, div.rank02 span")
bugs = lambda h: rows(h, "table.trackList tbody tr, table.byChart tbody tr", "p.title a, p.title", "p.artist a, p.artist")

def first_ok(name, attempts, limit=100):
    for src, fn in attempts:
        try:
            songs = fn()
            if songs:
                print(f"[{name}] {src} {len(songs)}곡"); return src, songs[:limit]
            print(f"[{name}] {src} 비어 있음")
        except Exception as e:
            print(f"[{name}] {src} 실패: {e}", file=sys.stderr)
    return None, []

def yt_id(q, cache):
    if q in cache: return cache[q]
    try:
        h = get("https://www.youtube.com/results?search_query=" + urllib.parse.quote(q))
        m = re.search(r'"videoRenderer":\{"videoId":"([\w-]{11})"', h) or re.search(r'"videoId":"([\w-]{11})"', h)
        cache[q] = m.group(1) if m else None
    except Exception as e:
        print("yt 실패", q, e, file=sys.stderr); cache[q] = None
    return cache[q]

def main():
    old = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {}
    cache = old.get("yt", {})
    today = dt.date.today()
    ym = (today.replace(day=1) - dt.timedelta(days=1)).strftime("%Y%m")
    ymd = (today - dt.timedelta(days=1)).strftime("%Y%m%d")
    G = "https://www.genie.co.kr/"
    charts = []
    src, s = first_ok("월간", [
        ("지니", lambda: sum((genie(get(f"{G}chart/top200?ditc=M&rtm=N&ymd={ym}01&pg={p}", G)) for p in (1, 2)), [])),
        ("멜론", lambda: melon(get(f"https://www.melon.com/chart/month/index.htm?classCd=GN0000&moved=Y&rankMonth={ym}", "https://www.melon.com/"))),
        ("벅스", lambda: bugs(get("https://music.bugs.co.kr/chart/track/week/total"))),
    ])
    charts.append({"key": "monthly", "label": f"월간 Top100 ({ym[:4]}.{ym[4:]})", "source": src, "songs": s})
    # 가요만: 지니 가요 장르 월간 (안 되면 일간 가요)
    src, s = first_ok("가요 월간", [
        ("지니", lambda: sum((genie(get(f"{G}chart/genre?ditc=M&ymd={ym}01&genrecode=M0100&pg={p}", G)) for p in (1, 2)), [])),
        ("지니", lambda: sum((genie(get(f"{G}chart/genre?ditc=D&ymd={ymd}&genrecode=M0100&pg={p}", G)) for p in (1, 2)), [])),
    ])
    charts.append({"key": "kpop", "label": f"가요 Top100 ({ym[:4]}.{ym[4:]})", "source": src, "songs": s})
    for g, gc in GENIE_GENRES.items():
        src, s = first_ok(g, [
            ("지니", lambda: sum((genie(get(f"{G}chart/genre?ditc=D&ymd={ymd}&genrecode={gc}&pg={p}", G)) for p in (1, 2)), [])),
        ], 50)
        charts.append({"key": "genre:" + g, "label": g, "source": src, "songs": s})
    bpaths = bugs_genre_paths()
    for g, (mc, bc) in KPOP_SUB.items():
        bc = match_bugs(bpaths, g, bc)
        src, s = first_ok(g, [
            ("멜론", lambda: melon(get(f"https://www.melon.com/genre/song_list.htm?gnrCode={mc}", "https://www.melon.com/"))),
            ("벅스", lambda: bugs(get(f"https://music.bugs.co.kr/genre/chart/{bc}/total/day"))),
        ], 50)
        charts.append({"key": "genre:가요-" + g, "label": "가요 · " + g, "source": src, "songs": s})
    artists = [a.strip() for a in (ROOT / "artists.txt").read_text(encoding="utf-8").splitlines() if a.strip() and not a.startswith("#")]
    for a in artists:
        q = urllib.parse.quote(a); key = re.sub(r"\s", "", a).lower()
        only = lambda l: [x for x in l if key in re.sub(r"\s", "", x["artist"]).lower()] or l
        src, s = first_ok(a, [
            ("지니", lambda: only(genie(get(f"{G}search/searchSong?query={q}&pagesize=50", G)))),
            ("벅스", lambda: only(bugs(get(f"https://music.bugs.co.kr/search/track?q={q}")))),
        ], 30)
        charts.append({"key": "artist:" + a, "label": a, "source": src, "songs": s})
    for c in charts:
        for x in c["songs"]:
            x["id"] = yt_id(f'{x["artist"]} {x["title"]}', cache)
        c["songs"] = [x for x in c["songs"] if x["id"]]
    # 실패한 차트는 이전 데이터 유지
    prev = {c["key"]: c for c in old.get("charts", []) if old.get("v") == 2}
    charts = [c if c["songs"] else prev.get(c["key"], c) for c in charts]
    OUT.write_text(json.dumps({"v": 2, "updated": dt.datetime.now(dt.timezone(dt.timedelta(hours=9))).strftime("%Y-%m-%d %H:%M"),
                               "charts": charts, "yt": cache}, ensure_ascii=False, indent=0), encoding="utf-8")

if __name__ == "__main__":
    main()
