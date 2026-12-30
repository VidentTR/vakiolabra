"""
Käppyräteoria – viikoittainen seurantakoe (ajastettava).

  python kappyra.py lukitse   -> lauantaina ennen klo 16.58: lukitsee 5 varianttia avoimelle Lauantaivakiolle
  python kappyra.py tulokset  -> sunnuntaina: hakee oikean rivin ja voitonjaon, laskee osumat ja eurot
  python kappyra.py lukitse_h -> lauantaina klo 16.35: variantti H (kansan malli, tuoreet kertoimet ja peliprosentit)
  python kappyra.py porukat              -> hakee Veikkauksen Lauantaivakion porukkapelit ja järjestää ne
  python kappyra.py porukka               -> tarkistuslista porukkapelin valintaan (varmat ja avoimet kohteet)
  python kappyra.py porukka 1 1X 1X2 ...  -> arvioi porukkapelin 13 merkkiä
  python kappyra.py ylikertoimet [raja%] [laaja] -> reilut kertoimet ja ylikerroinrajat Pitkävetoon
  python kappyra.py veto <nro> <1|X|2> <kerroin> <panos>  -> kirjaa lyödyn vedon;  python kappyra.py vedot -> seuranta
  python kappyra.py yhteenveto

Variantit (lukittu 31.10.2026, PROTOKOLLA.md): A Elo Top-N, B Elo Peitto, C Arvo-Elo, D Peli-% Top-N, E Satunnainen.
240 riviä / variantti, laskennallinen panos 0,25 €/rivi. Skripti EI pelaa mitään, se vain kirjaa.
Tiedostot: matches.csv (tulosdata), loki/ (lukitukset, peliprosentit, tulokset).
"""
import sys, os, json, hashlib, itertools, datetime as dt, io, time
import numpy as np, pandas as pd, requests
from scipy.optimize import minimize, minimize_scalar
from scipy.stats import poisson

BASE = os.path.dirname(os.path.abspath(__file__))
LOKI = os.path.join(BASE, "loki"); os.makedirs(LOKI, exist_ok=True)
MATCHES = os.path.join(BASE, "matches.csv")
VK = "https://www.veikkaus.fi"
HDR = {"Accept": "application/json", "X-ESA-API-Key": "ROBOT", "User-Agent": "kappyra-tutkimus/1.0"}
N, K, H_ADV, REG, LAMBDA, RIVIHINTA = 240, 20, 60, 0.2, 0.5, 0.25
KAUSI, FD_KAUSI = "2026-27", "2627"   # päivitä kauden vaihtuessa

# ---------- nimien yhtenäistys ----------
VK_MAP = {"Wolverhampton":"Wolves","Ipswich T":"Ipswich","Norwich C":"Norwich","Sheffield U":"Sheffield Utd",
 "Newcastle U":"Newcastle","Bristol C":"Bristol City","Oxford U":"Oxford","Manchester C":"Man City","West Bromwich":"West Brom",
 "Coventry C":"Coventry","Crystal P":"Crystal Palace","Sheffield W":"Sheffield Wed","Cardiff C":"Cardiff","Leeds U":"Leeds",
 "Plymouth A":"Plymouth","Manchester U":"Man United","Lincoln C":"Lincoln"}
FD_MAP = {"Nott'm Forest":"Nottingham","Sheffield United":"Sheffield Utd","Sheffield Weds":"Sheffield Wed",
 "Wolverhampton":"Wolves","Brighton & Hove Albion":"Brighton"}

def log(msg): print(f"[{dt.datetime.now():%Y-%m-%d %H:%M}] {msg}")

# ---------- tulosdatan päivitys (football-data.co.uk) ----------
def paivita_tulokset():
    m = pd.read_csv(MATCHES, parse_dates=["date"])
    tunnetut = set(m.home) | set(m.away)
    uudet = []
    for div, lg in [("E0", "EPL"), ("E1", "CH")]:
        url = f"https://www.football-data.co.uk/mmz4281/{FD_KAUSI}/{div}.csv"
        try:
            r = requests.get(url, timeout=30); r.raise_for_status()
            f = pd.read_csv(io.StringIO(r.content.decode("latin-1")))
        except Exception as e:
            log(f"VAROITUS: {url} ei saatavilla ({e}); käytetään olemassa olevaa dataa"); continue
        f = f.dropna(subset=["FTHG", "FTAG"])
        for x in f.itertuples():
            h, a = FD_MAP.get(x.HomeTeam, x.HomeTeam), FD_MAP.get(x.AwayTeam, x.AwayTeam)
            uudet.append(dict(date=pd.to_datetime(x.Date, dayfirst=True), season=KAUSI, league=lg, home=h, away=a,
                              hg=int(x.FTHG), ag=int(x.FTAG)))
    if not uudet: return m
    u = pd.DataFrame(uudet); u["res"] = np.select([u.hg > u.ag, u.hg == u.ag], ["1", "X"], "2")
    tuntemattomat = (set(u.home) | set(u.away)) - tunnetut
    if tuntemattomat: log(f"HUOM: uusia joukkuenimiä (tarkista FD_MAP): {sorted(tuntemattomat)}")
    # football-data korvaa kuluvan kauden ottelut; vanhemmat jäävät ennalleen
    vanha = m[m.season != KAUSI]
    kausi = pd.concat([m[m.season == KAUSI], u]).drop_duplicates(["home", "away"], keep="last")
    m = pd.concat([vanha, kausi]).sort_values("date").reset_index(drop=True)
    m.to_csv(MATCHES, index=False); log(f"tulosdata päivitetty, viimeisin ottelu {m.date.max().date()}")
    return m

# ---------- Elo ----------
def elo_malli(df, ennen):
    df = df[df.date < ennen].reset_index(drop=True)
    R, prev, d = {}, None, np.zeros(len(df))
    for i, r in df.iterrows():
        if r.season != prev:
            for t in R: R[t] = 1500 + (R[t] - 1500) * (1 - REG)
            prev = r.season
        for t in (r.home, r.away): R.setdefault(t, 1500 if r.league == "EPL" else 1400)
        dd = R[r.home] + H_ADV - R[r.away]; d[i] = dd
        E = 1 / (1 + 10 ** (-dd / 400)); S = {"1": 1, "X": .5, "2": 0}[r.res]
        g = abs(r.hg - r.ag); mm = np.log(g + 1) + 1 if g > 0 else 1
        R[r.home] += K * mm * (S - E); R[r.away] -= K * mm * (S - E)
    Y = df.res.map({"1": 0, "X": 1, "2": 2}).values
    tr = ((df.season >= "2020-21") & (df.season < KAUSI)).values
    def probs(p, x):
        b, c1, c2 = p; sig = lambda z: 1 / (1 + np.exp(-z))
        pa = sig(c1 - b * x); ph = 1 - sig(c2 - b * x); px = np.clip(1 - pa - ph, 1e-6, 1)
        P = np.vstack([ph, px, pa]).T; return P / P.sum(1, keepdims=True)
    ll = lambda P, y: -np.mean(np.log(P[np.arange(len(y)), y]))
    p = minimize(lambda q: ll(probs(q, d[tr]), Y[tr]), [0.005, -1, 1], method="Nelder-Mead", options={"maxiter": 4000}).x
    return lambda h, a: probs(p, np.array([R[h] + H_ADV - R[a]]))[0] if h in R and a in R else None


# ---------- v4: Dixon–Coles ja Elo+DC-yhdistelmä varamalliksi (lisätty 1.11.2026) ----------
# Walk-forward-testi 2022–2026 (3 972 ottelua): log loss Elo 1,0318, DC 1,0276, yhdistelmä 1,0246 (paras joka kaudella).
DC_XI, DC_VUODET = 0.002, 3
def dc_malli(df, ennen):
    import statsmodels.api as sm, scipy.sparse as sp
    ennen = min(pd.Timestamp(ennen), df.date.max() + pd.Timedelta(days=1))
    tr = df[(df.date < ennen) & (df.date >= ennen - pd.Timedelta(days=365 * DC_VUODET))].reset_index(drop=True)
    teams = sorted(set(tr.home) | set(tr.away)); ix = {t: i for i, t in enumerate(teams)}; n, m = len(teams), len(tr)
    H, A = tr.home.map(ix).values, tr.away.map(ix).values; rows = np.arange(2 * m)
    att = sp.csr_matrix((np.ones(2 * m), (rows, np.r_[H, A])), shape=(2 * m, n)); dfn = sp.csr_matrix((np.ones(2 * m), (rows, np.r_[A, H])), shape=(2 * m, n))
    X = sp.hstack([sp.csr_matrix(np.ones((2 * m, 1))), sp.csr_matrix(np.r_[np.ones(m), np.zeros(m)].reshape(-1, 1)), att[:, 1:], dfn[:, 1:]]).toarray()
    w = np.exp(-DC_XI * (tr.date.max() - tr.date).dt.days.values)
    b = sm.GLM(np.r_[tr.hg.values, tr.ag.values], X, family=sm.families.Poisson(), freq_weights=np.r_[w, w]).fit(method="lbfgs", maxiter=200).params
    mu, ha, at, de = b[0], b[1], np.r_[0, b[2:2 + n - 1]], np.r_[0, b[2 + n - 1:]]
    lh, la, hg, ag = np.exp(mu + ha + at[H] + de[A]), np.exp(mu + at[A] + de[H]), tr.hg.values, tr.ag.values
    def tau(r):
        t = np.ones(m); k = (hg == 0) & (ag == 0); t[k] = 1 - lh[k] * la[k] * r
        k = (hg == 0) & (ag == 1); t[k] = 1 + lh[k] * r; k = (hg == 1) & (ag == 0); t[k] = 1 + la[k] * r; t[(hg == 1) & (ag == 1)] = 1 - r
        return np.clip(t, 1e-9, None)
    rho = minimize_scalar(lambda r: -(w * np.log(tau(r))).sum(), bounds=(-0.3, 0.3), method="bounded").x
    G = np.arange(11)
    def ennuste(h, a):
        if h not in ix or a not in ix: return None
        l1 = np.exp(mu + ha + at[ix[h]] + de[ix[a]]); l2 = np.exp(mu + at[ix[a]] + de[ix[h]])
        S = np.outer(poisson.pmf(G, l1), poisson.pmf(G, l2)); S[0, 0] *= 1 - l1 * l2 * rho; S[0, 1] *= 1 + l1 * rho; S[1, 0] *= 1 + l2 * rho; S[1, 1] *= 1 - rho
        S /= S.sum(); return np.array([np.tril(S, -1).sum(), np.trace(S), np.triu(S, 1).sum()])
    return ennuste

def yhdistelma(elo, dcm):
    """Elo + Dixon–Coles keskiarvo; jos toinen puuttuu, käytetään toista."""
    def f(h, a):
        p1, p2 = elo(h, a), dcm(h, a)
        if p1 is None: return p2
        if p2 is None: return p1
        p = (p1 + p2) / 2; return p / p.sum()
    return f

# ---------- Veikkaus ----------
def avoin_lauantaivakio():
    j = requests.get(VK + "/api/sport-open-games/v1/games/SPORT/draws", headers=HDR, timeout=30).json()
    d = [x for x in j if x.get("listIndex") == "1"]
    if not d: raise SystemExit("Avointa Lauantaivakiota ei löytynyt.")
    return d[0]

def peliprosentit(draw_id):
    j = requests.get(f"{VK}/api/sport-popularity/v1/games/SPORT/draws/{draw_id}/popularity", headers=HDR, timeout=30).json()
    P = {}
    for x in j["resultPopularities"]: P.setdefault(x["eventId"], {})[x["outcomes"][0]] = x["percentage"] / 10000
    return np.array([[P[i]["1"], P[i]["X"], P[i]["2"]] for i in sorted(P)]), j.get("exchange"), j.get("timestamp")

CODES = np.array(list(itertools.product(range(3), repeat=13)), dtype=np.int8)
def topn(P):
    lp = np.log(np.clip(P, 1e-9, 1))[np.arange(13)[None, :], CODES].sum(1)
    return CODES[np.argsort(-lp, kind="stable")[:N]]
def peitto(P, seed):
    rng = np.random.default_rng(seed); seen, out = set(), []
    while len(out) < N:
        t = tuple(int(rng.choice(3, p=P[i])) for i in range(13))
        if t not in seen: seen.add(t); out.append(t)
    return np.array(out)

# ---------- v2: markkinakertoimet ja arvoharavat (lisätty 1.11.2026, ks. PROTOKOLLA v2) ----------
HARAVAT = json.load(open(os.path.join(BASE, "haravat.json")))   # Veikkauksen haravaoppaan 10/2022 viralliset rivit
# ---------- v5: tuoreet kertoimet lukitushetkellä (The Odds API), lisätty 2.11.2026 ----------
KERROIN_LAHDE = ""
ODDS_SPORTS = {"soccer_epl": "EPL", "soccer_efl_champ": "CH", "soccer_england_league1": "L1", "soccer_england_league2": "L2"}
TAYSI_NIMI = {"Manchester City": "Man City", "Manchester United": "Man United", "Nottingham Forest": "Nottingham",
 "Brighton and Hove Albion": "Brighton", "Brighton & Hove Albion": "Brighton", "Wolverhampton Wanderers": "Wolves",
 "Tottenham Hotspur": "Tottenham", "West Ham United": "West Ham", "Newcastle United": "Newcastle", "Leeds United": "Leeds",
 "Leicester City": "Leicester", "Norwich City": "Norwich", "Cardiff City": "Cardiff", "Swansea City": "Swansea", "Hull City": "Hull",
 "Stoke City": "Stoke", "Ipswich Town": "Ipswich", "Luton Town": "Luton", "Coventry City": "Coventry", "Birmingham City": "Birmingham",
 "Huddersfield Town": "Huddersfield", "Derby County": "Derby", "West Bromwich Albion": "West Brom", "Sheffield Wednesday": "Sheffield Wed",
 "Sheffield United": "Sheffield Utd", "Queens Park Rangers": "QPR", "Blackburn Rovers": "Blackburn", "Preston North End": "Preston",
 "Plymouth Argyle": "Plymouth", "Oxford United": "Oxford", "Charlton Athletic": "Charlton", "Lincoln City": "Lincoln",
 "Bolton Wanderers": "Bolton", "Wrexham AFC": "Wrexham", "AFC Bournemouth": "Bournemouth", "Bristol City": "Bristol City",
 "Millwall": "Millwall", "Middlesbrough": "Middlesbrough", "Portsmouth": "Portsmouth", "Watford": "Watford", "Southampton": "Southampton",
 "Burnley": "Burnley", "Sunderland": "Sunderland", "Brentford": "Brentford", "Fulham": "Fulham", "Everton": "Everton", "Chelsea": "Chelsea",
 "Arsenal": "Arsenal", "Liverpool": "Liverpool", "Aston Villa": "Aston Villa", "Crystal Palace": "Crystal Palace", "Rotherham United": "Rotherham"}
def nimi(t):
    t = t.strip()
    if t in TAYSI_NIMI: return TAYSI_NIMI[t]
    for suf in (" FC", " AFC"):
        if t.endswith(suf): t = t[: -len(suf)]
    return TAYSI_NIMI.get(t, t)

def markkina_live():
    """Tuoreet kertoimet The Odds API:sta (ympäristömuuttuja ODDS_API_KEY). Todennäköisyys = kirjojen marginaalittomien
    todennäköisyyksien mediaani (Pinnacle yksinään, jos saatavilla). Palauttaa ({(koti,vieras): p}, viimeisin päivitysaika)."""
    key = os.environ.get("ODDS_API_KEY")
    if not key: return {}, None
    out, viim = {}, None
    for sport in ODDS_SPORTS:
        try:
            r = requests.get(f"https://api.the-odds-api.com/v4/sports/{sport}/odds", timeout=30,
                             params=dict(apiKey=key, regions="eu,uk", markets="h2h", oddsFormat="decimal"))
            log(f"Odds API {sport}: HTTP {r.status_code}, krediittejä jäljellä {r.headers.get('x-requests-remaining')}")
            r.raise_for_status(); data = r.json()
        except Exception as e:
            log(f"VAROITUS: Odds API {sport} epäonnistui ({e})"); continue
        for ev in data:
            h, a = ev["home_team"], ev["away_team"]; ps, pin = [], None
            for bm in ev.get("bookmakers", []):
                for mk in bm.get("markets", []):
                    if mk.get("key") != "h2h": continue
                    o = {x["name"]: x["price"] for x in mk["outcomes"]}
                    if h in o and a in o and "Draw" in o:
                        p = 1 / np.array([o[h], o["Draw"], o[a]], float); p /= p.sum(); ps.append(p)
                        if bm.get("key") == "pinnacle": pin = p
                        lu = pd.Timestamp(mk.get("last_update") or bm.get("last_update"))
                        viim = lu if viim is None or lu > viim else viim
            if ps:
                p = pin if pin is not None else np.median(np.vstack(ps), 0); out[(nimi(h), nimi(a))] = p / p.sum()
    return out, viim

import re as _re, difflib as _dl
def _nz(t):
    t = t.lower().replace("&", " and ").replace("manchester", "man").replace("utd", "united")
    t = _re.sub(r"[^a-z0-9 ]", " ", t); t = _re.sub(r"\b(fc|afc|town|city|united|u|c|a|rovers|athletic|wanderers|alexandra|county)\b", " ", t)
    return _re.sub(r"\s+", " ", t).strip()
def hae_kerroin(mk, h, a):
    """Kertoimet kohteelle: ensin tarkka nimi, sitten sumea vastaavuus (alemmat sarjat, nimimuodot)."""
    hh, aa = VK_MAP.get(h, h), VK_MAP.get(a, a)
    if (hh, aa) in mk: return mk[(hh, aa)]
    best, bs = None, 0
    for (x, y), p in mk.items():
        sc = _dl.SequenceMatcher(None, _nz(h), _nz(x)).ratio() + _dl.SequenceMatcher(None, _nz(a), _nz(y)).ratio()
        if sc > bs: best, bs = p, sc
    return best if bs >= 1.6 else None

def markkina_tn():
    """Ensisijaisesti tuoreet kertoimet (Odds API), muuten football-data fixtures.csv."""
    global KERROIN_LAHDE
    live, aika = markkina_live()
    KERROIN_LAHDE = f"OddsAPI {aika}" if live else "football-data fixtures.csv"
    fd = markkina_fd()
    if live:
        lisatty = {k: v for k, v in fd.items() if k not in live}
        log(f"kertoimet: The Odds API {len(live)} ottelua + football-data täydennys {len(lisatty)} ottelua, viimeisin päivitys {aika}")
        return {**lisatty, **live}
    return fd

def markkina_fd():
    """football-data.co.uk fixtures.csv: tulevien otteluiden kertoimet -> marginaaliton tn. Palauttaa {(koti,vieras): [p1,pX,p2]}"""
    try:
        r = requests.get("https://www.football-data.co.uk/fixtures.csv", timeout=30); r.raise_for_status()
        f = pd.read_csv(io.StringIO(r.content.decode("utf-8-sig", errors="replace")), on_bad_lines="skip")
        f.columns = [str(c).strip().lstrip("\ufeff").lstrip("ï»¿") for c in f.columns]
    except Exception as e:
        log(f"VAROITUS: football-data-kertoimia ei saatu ({e})"); return {}
    if "Div" not in f or "HomeTeam" not in f:
        log(f"VAROITUS: football-data fixtures.csv odottamaton muoto (sarakkeet: {list(f.columns)[:6]}) – ohitetaan"); return {}
    f = f[f.Div.isin(["E0", "E1", "E2", "E3"])]
    cols = next((c for c in [("AvgH","AvgD","AvgA"),("B365H","B365D","B365A"),("PSH","PSD","PSA")] if all(x in f for x in c)), None)
    if cols is None: return {}
    out = {}
    for x in f.itertuples():
        o = np.array([getattr(x, c) for c in cols], float)
        if np.isnan(o).any(): continue
        p = 1 / o; p /= p.sum()
        out[(FD_MAP.get(x.HomeTeam, x.HomeTeam), FD_MAP.get(x.AwayTeam, x.AwayTeam))] = p
    return out

def arvopohja(P, pop, nD, nT):
    """Arvopainotettu tn Q ~ p*(p/peli%)^0.5; valitaan nT triplaa ja nD tuplaa maksimoiden Q-pohjan osumistn (DP)."""
    Q = P * (P / np.clip(pop, 1e-3, 1)) ** LAMBDA; Q /= Q.sum(1, keepdims=True)
    o = np.argsort(-Q, 1); s = Q[np.arange(13), o[:, 0]]; dd = s + Q[np.arange(13), o[:, 1]]
    best = {(0, 0): (0.0, [])}
    for i in range(13):
        nb = {}
        for (a, b), (v, ch) in best.items():
            for t, da, db, val in [("S", 0, 0, np.log(s[i])), ("T", 1, 0, 0.0), ("D", 0, 1, np.log(dd[i]))]:
                k = (a + da, b + db)
                if k[0] > nT or k[1] > nD: continue
                if k not in nb or v + val > nb[k][0]: nb[k] = (v + val, ch + [t])
        best = nb
    return best[(nT, nD)][1], o

def harava_rivit(P, pop, nD, nT, taulu):
    ch, o = arvopohja(P, pop, nD, nT); C = np.array(taulu); M = np.zeros((len(C), 13), int); di = ti = 0
    for i, t in enumerate(ch):
        if t == "S": M[:, i] = o[i, 0]
        elif t == "D": M[:, i] = np.where(C[:, di] == 0, min(o[i, 0], o[i, 1]), max(o[i, 0], o[i, 1])); di += 1
        else: M[:, i] = C[:, nD + ti]; ti += 1
    pohja = ["1X2" if t == "T" else ("".join("1X2"[x] for x in sorted(o[i, :2])) if t == "D" else "1X2"[o[i, 0]]) for i, t in enumerate(ch)]
    return M, pohja

def lukitse():
    m = paivita_tulokset()
    d = avoin_lauantaivakio(); did = d["id"]
    close = pd.Timestamp(d["closeTime"], unit="ms", tz="UTC").tz_convert("Europe/Helsinki")
    if pd.Timestamp.now(tz="Europe/Helsinki") >= close: raise SystemExit("Kierros on jo sulkeutunut – ei lukitusta.")
    viikko = close.isocalendar()[1]; fn = os.path.join(LOKI, f"lukitus_{did}.csv")
    if os.path.exists(fn): raise SystemExit(f"Kierros {did} on jo lukittu ({fn}) – lukitusta ei muuteta.")
    ennuste = elo_malli(m, pd.Timestamp(close.date()))
    pop, vaihto, ts = peliprosentit(did)
    kohteet, Pelo, ec = [], np.full((13, 3), 1 / 3), 0
    for i, w in enumerate(d["rows"]):
        h, a = w["outcome"]["home"]["name"], w["outcome"]["away"]["name"]
        pe = ennuste(VK_MAP.get(h, h), VK_MAP.get(a, a))
        if pe is not None: Pelo[i] = pe; ec += 1
        kohteet.append(dict(kohde=i + 1, koti=h, vieras=a, elo=pe is not None,
                            elo1=Pelo[i, 0], eloX=Pelo[i, 1], elo2=Pelo[i, 2], peli1=pop[i, 0], peliX=pop[i, 1], peli2=pop[i, 2]))
    yhd = yhdistelma(ennuste, dc_malli(m, pd.Timestamp(close.date())))
    Pm = Pelo.copy()
    for i, w in enumerate(d["rows"]):
        h, a = w["outcome"]["home"]["name"], w["outcome"]["away"]["name"]; py = yhd(VK_MAP.get(h, h), VK_MAP.get(a, a))
        if py is not None: Pm[i] = py; kohteet[i].update(yhd1=py[0], yhdX=py[1], yhd2=py[2])
    mk = markkina_tn(); nm = 0
    for i, w in enumerate(d["rows"]):
        h, a = w["outcome"]["home"]["name"], w["outcome"]["away"]["name"]
        p = hae_kerroin(mk, h, a)
        if p is not None: Pm[i] = p; nm += 1
        kohteet[i].update(markkina=p is not None, mk1=Pm[i, 0], mkX=Pm[i, 1], mk2=Pm[i, 2])
    log(f"markkinakertoimet {nm}/13 kohteeseen")
    Q = Pelo * (Pelo / np.clip(pop, 1e-3, 1)) ** LAMBDA; Q /= Q.sum(1, keepdims=True)
    V = {"A_Elo_TopN": topn(Pelo), "B_Elo_Peitto": peitto(Pelo, viikko), "C_Arvo_Elo": topn(Q),
         "D_Peli_TopN": topn(pop), "E_Satunnainen": np.random.default_rng(viikko + 1000).integers(0, 3, (N, 13))}
    # v2: arvoharavat markkina-tn:llä (Elo varalla) – Veikkauksen viralliset haravat
    MF, pohjaF = harava_rivit(Pm, pop, 3, 4, HARAVAT["m2_3p4"]); V["F_Arvoharava_m2_3p4"] = MF
    MG, pohjaG = harava_rivit(Pm, pop, 4, 4, HARAVAT["m1_4p4"]); V["G_Arvoharava_m1_4p4"] = MG
    log("F pohja (-2 3+4, 18 r): " + " ".join(pohjaF)); log("G pohja (-1 4+4, 128 r): " + " ".join(pohjaG))
    rows = [dict(draw_id=did, variantti=k, rivi_nro=i + 1, rivi="".join("1X2"[x] for x in r)) for k, v in V.items() for i, r in enumerate(v)]
    pd.DataFrame(rows).to_csv(fn, index=False)
    sha = hashlib.sha256(open(fn, "rb").read()).hexdigest()
    pd.DataFrame(kohteet).to_csv(os.path.join(LOKI, f"kohteet_{did}.csv"), index=False)
    ryhma = "pääanalyysi" if ec == 13 else ("sekasarja" if ec >= 10 else "ei_englanti")
    rec = dict(draw_id=did, pvm=str(close.date()), viikko=viikko, lukittu=dt.datetime.now().isoformat(timespec="seconds"),
               sha256=sha, elo_kohteita=ec, ryhma=ryhma, elo_data_asti=str(m.date.max().date()), pelivaihto_eur=(vaihto or 0) / 100, markkina_kohteita=nm, F_pohja=" ".join(pohjaF), G_pohja=" ".join(pohjaG))
    _append(os.path.join(LOKI, "lukitukset.csv"), rec)
    porukka_lista(d, Pm, ["kerroin" if kk.get("markkina") else "Elo+DC" for kk in kohteet])
    log(f"LUKITTU kierros {did} ({close:%d.%m.%Y}), {ec}/13 Elo-kohdetta, ryhmä {ryhma}, SHA256 {sha[:8]}")

# ---------- v3: variantti H (lisätty 1.11.2026) ----------
# Lukitus klo 16.35 (kokoonpanot julki, tuoreet kertoimet ja peliprosentit). Rivit valitaan täysosumaluokan odotusarvolla:
#   EV(rivi) = P(rivi) * J / (1 + lambda),  lambda = muiden odotettu täysosumamäärä = (pelivaihto/0,25) * prod(peli%) * KAPPA
#   J = max(takuupotti, F13 * pelivaihto).  P = markkinakertoimet (Elo varalla).
# Pelisuodatin: kierros merkitään pelattavaksi vain, jos valittujen rivien ennustettu EV13 >= H_RAJA * panos.
H_N, KAPPA, F13, H_RAJA, W_OMA = 240, 1.0, 0.27, 0.40, 0.5
# W_OMA: oman arvion paino suhteessa kansaan (log-sekoitus). Testit osoittivat, ettei Elo ole kansaa parempi, joten
# omaan arvioon ei luoteta täysin. Takuupotti maksetaan vain AINOALLE täysosumalle, mikä huomioidaan EV-kaavassa.

def lukitse_h():
    m = paivita_tulokset()
    d = avoin_lauantaivakio(); did = d["id"]
    close = pd.Timestamp(d["closeTime"], unit="ms", tz="UTC").tz_convert("Europe/Helsinki")
    if pd.Timestamp.now(tz="Europe/Helsinki") >= close: raise SystemExit("Kierros on jo sulkeutunut – ei H-lukitusta.")
    fn = os.path.join(LOKI, f"lukitus_H_{did}.csv")
    if os.path.exists(fn): raise SystemExit(f"H on jo lukittu kierrokselle {did}.")
    ennuste = yhdistelma(elo_malli(m, pd.Timestamp(close.date())), dc_malli(m, pd.Timestamp(close.date())))
    pop, vaihto, ts = peliprosentit(did); mk = markkina_tn()
    P = np.full((13, 3), 1 / 3); nm = ne = 0
    for i, w in enumerate(d["rows"]):
        h, a = w["outcome"]["home"]["name"], w["outcome"]["away"]["name"]; hh, aa = VK_MAP.get(h, h), VK_MAP.get(a, a)
        if hae_kerroin(mk, h, a) is not None: P[i] = hae_kerroin(mk, h, a); nm += 1
        else:
            pe = ennuste(hh, aa)
            if pe is not None: P[i] = pe; ne += 1
    vaihto_eur = (vaihto or 0) / 100
    jp = max([j.get("amount", 0) / 100 for j in d.get("jackpots", [])] + [0])
    pool13 = F13 * vaihto_eur; J = max(jp, pool13)
    Pw = np.exp(W_OMA * np.log(np.clip(P, 1e-6, 1)) + (1 - W_OMA) * np.log(np.clip(pop, 1e-4, 1))); Pw /= Pw.sum(1, keepdims=True)
    lp = np.log(Pw)[np.arange(13)[None, :], CODES].sum(1)
    lpop = np.log(np.clip(pop, 1e-4, 1))[np.arange(13)[None, :], CODES].sum(1)
    lam = np.maximum((vaihto_eur / RIVIHINTA) * np.exp(lpop) * KAPPA, 1e-9)
    # K ~ Poisson(lam) muuta voittajaa: K=0 -> max(takuupotti, potti); K>=1 -> potti/(1+K)
    ev = np.exp(lp) * (np.exp(-lam) * J + pool13 * ((1 - np.exp(-lam)) / lam - np.exp(-lam)))
    sel = np.argpartition(-ev, H_N - 1)[:H_N]; sel = sel[np.argsort(-ev[sel])]
    ev_sum = float(ev[sel].sum()); pelaa = ev_sum >= H_RAJA * H_N * RIVIHINTA
    pd.DataFrame([dict(draw_id=did, variantti="H_EV_kansa", rivi_nro=i + 1, rivi="".join("1X2"[x] for x in CODES[k]),
                       ev13=round(float(ev[k]), 4), muita_voittajia=round(float(lam[k]), 3)) for i, k in enumerate(sel)]).to_csv(fn, index=False)
    sha = hashlib.sha256(open(fn, "rb").read()).hexdigest()
    rec = dict(draw_id=did, pvm=str(close.date()), viikko=close.isocalendar()[1], lukittu=dt.datetime.now().isoformat(timespec="seconds"),
               sha256=sha, ryhma="H_" + ("pelataan" if pelaa else "suodatettu"), tiedosto=os.path.basename(fn),
               markkina_kohteita=nm, elo_kohteita=ne, pelivaihto_eur=vaihto_eur, takuupotti_eur=jp, J_eur=round(J), kertoimet=KERROIN_LAHDE, ev13_pct=round(100 * ev_sum / (H_N * RIVIHINTA), 1))
    _append(os.path.join(LOKI, "lukitukset.csv"), rec)
    lukitse_ij(d, P, close, nm, ne)
    log(f"H LUKITTU {did}: markkina {nm}/13, Elo {ne}/13, J={J:,.0f} €, ennustettu EV13 {rec['ev13_pct']} % -> {'PELATAAN' if pelaa else 'suodatettu (ei peliä)'}, SHA {sha[:8]}")

# ---------- v6: variantit I ja J (lisätty 2.11.2026 laajan 198 kierroksen testin perusteella) ----------
# I: markkinan todennäköisimmät 240 riviä (60 €).  J: suosikkipohjainen −1 4+4 -harava (128 riviä, 32 €).
# Todennäköisyys: tuoreet kertoimet klo 16.35 (Elo + DC varalla), ei arvopainotusta. Lukitaan H:n ajon yhteydessä.
def lukitse_ij(d, P, close, nm, ne):
    did = d["id"]; fn = os.path.join(LOKI, f"lukitus_IJ_{did}.csv")
    if os.path.exists(fn): log(f"I/J on jo lukittu kierrokselle {did}"); return
    MI = topn(P); MJ, pohjaJ = harava_rivit(P, P, 4, 4, HARAVAT["m1_4p4"])
    rows = [dict(draw_id=did, variantti=v, rivi_nro=i + 1, rivi="".join("1X2"[x] for x in r))
            for v, M in [("I_Markkina_TopN", MI), ("J_Suosikkiharava_m1_4p4", MJ)] for i, r in enumerate(M)]
    pd.DataFrame(rows).to_csv(fn, index=False); sha = hashlib.sha256(open(fn, "rb").read()).hexdigest()
    _append(os.path.join(LOKI, "lukitukset.csv"), dict(draw_id=did, pvm=str(close.date()), viikko=close.isocalendar()[1],
        lukittu=dt.datetime.now().isoformat(timespec="seconds"), sha256=sha, ryhma="IJ", tiedosto=os.path.basename(fn),
        markkina_kohteita=nm, elo_kohteita=ne, kertoimet=KERROIN_LAHDE, J_pohja=" ".join(pohjaJ)))
    log(f"I/J LUKITTU {did}: J-harava (-1 4+4, 32 €) pohja: {' '.join(pohjaJ)} | SHA {sha[:8]}")
    for i, (w, p) in enumerate(zip(d["rows"], pohjaJ)):
        log(f"   {i + 1:2d}. {w['outcome']['home']['name']} – {w['outcome']['away']['name']}: {p}   ({'/'.join(f'{x*100:.0f}' for x in P[i])})")

# ---------- v7: porukkapelin valinta (lisätty 2.11.2026) ----------
# Testien paras rakenne (228 kierrosta): 7 vahvinta suosikkia varmoiksi, 6 epävarminta auki (täysjärjestelmä tai −1-harava).
def nykyiset_tn():
    """Avoin Lauantaivakio + todennäköisyydet: tuoreet kertoimet, muuten Elo + DC."""
    m = paivita_tulokset(); d = avoin_lauantaivakio()
    close = pd.Timestamp(d["closeTime"], unit="ms", tz="UTC").tz_convert("Europe/Helsinki")
    vara = yhdistelma(elo_malli(m, pd.Timestamp(close.date())), dc_malli(m, pd.Timestamp(close.date())))
    mk = markkina_tn(); P = np.full((13, 3), 1 / 3); lahde = []
    for i, w in enumerate(d["rows"]):
        h, a = w["outcome"]["home"]["name"], w["outcome"]["away"]["name"]; hh, aa = VK_MAP.get(h, h), VK_MAP.get(a, a)
        km = hae_kerroin(mk, h, a)
        if km is not None: P[i] = km; lahde.append("kerroin")
        elif vara(hh, aa) is not None: P[i] = vara(hh, aa); lahde.append("Elo+DC")
        else: lahde.append("ei tietoa")
    return d, P, lahde, close

def porukka_lista(d, P, lahde):
    nimet = [f"{w['outcome']['home']['name']} – {w['outcome']['away']['name']}" for w in d["rows"]]
    fav = P.max(1); jarj = np.argsort(-fav); varmat = set(jarj[:7].tolist())
    log("PORUKAN TARKISTUSLISTA (paras rakenne: 7 varmaa + 6 auki)")
    for i in jarj:
        merkki = "1X2"[P[i].argmax()]; luokka = "VARMA" if i in varmat else "AUKI "
        huom = "" if i not in varmat else ("  <- vahva" if fav[i] >= 0.65 else ("  <- kohtalainen" if fav[i] >= 0.55 else "  <- HEIKKO varma"))
        log(f"   {luokka} {i + 1:2d}. {nimet[i]:34s} {'/'.join(f'{x * 100:.0f}' for x in P[i])}  suosikki {merkki}{huom}  [{lahde[i]}]")
    log(f"   Ihannepohjan osumatn (7 varmaa osuu): {np.prod(fav[jarj[:7]]) * 100:.1f} %")

def arvioi_porukka(merkit):
    """Arvioi porukkapelin merkit, esim. '1 1X 1X2 2 X 1 12 1 1X2 1 1X2 1 1'."""
    m = merkit.replace(",", " ").split()
    if len(m) != 13 or any(not x or set(x) - set("1X2") for x in m): raise SystemExit("Anna 13 kohdetta, esim. 1 1X 1X2 ...")
    d, P, lahde, close = nykyiset_tn()
    nimet = [f"{w['outcome']['home']['name']} – {w['outcome']['away']['name']}" for w in d["rows"]]
    kat = np.array([sum(P[i, "1X2".index(c)] for c in set(m[i])) for i in range(13)])
    rivit = int(np.prod([len(set(x)) for x in m])); fav = P.max(1)
    ideaali = np.prod(np.sort(fav)[-7:])
    print(f"\nKierros {d['id']} (sulkeutuu {close:%d.%m. klo %H.%M}) – porukan arvio\n")
    print(f"{'#':>2} {'ottelu':34s} {'1/X/2 %':12s} {'porukka':7s} kattaa")
    ongelmat = []
    for i in range(13):
        print(f"{i + 1:2d} {nimet[i]:34s} {'/'.join(f'{x * 100:.0f}' for x in P[i]):12s} {m[i]:7s} {kat[i] * 100:5.1f} %  [{lahde[i]}]")
        if len(set(m[i])) == 1 and kat[i] < 0.55: ongelmat.append(f"kohde {i + 1}: varma vain {kat[i] * 100:.0f} %:n merkillä")
        if len(set(m[i])) == 1 and m[i] != "1X2"[P[i].argmax()]: ongelmat.append(f"kohde {i + 1}: varma ei ole suosikki")
        if len(set(m[i])) == 1 and fav[i] < 0.5: ongelmat.append(f"kohde {i + 1}: tasaväkinen ottelu ({fav[i] * 100:.0f} %) varmana")
    print(f"\nTäysjärjestelmänä {rivit} riviä ({rivit * 0.25:.2f} €). Haravan rivimäärä voi olla pienempi.")
    print(f"Todennäköisyys, että kaikki porukan merkit osuvat: {np.prod(kat) * 100:.2f} %  (ihannerakenne: {ideaali * 100:.2f} %)")
    print(f"Varmoja {sum(len(set(x)) == 1 for x in m)}, tuplia {sum(len(set(x)) == 2 for x in m)}, triploja {sum(len(set(x)) == 3 for x in m)}")
    print("Huomiot:", "; ".join(ongelmat) if ongelmat else "ei ongelmia – rakenne vastaa testien parasta")
    print("Muista: jos porukka on harava (−1/−2), täysosuma ei ole taattu vaikka merkit osuvat; −1 on selvästi parempi kuin −2/−3.")

# ---------- v8: Veikkauksen porukkapelien haku ja vertailu (lisätty 4.11.2026) ----------
PORUKKA_URL = (VK + "/api/ffs/v1/wagers?limit=50&orderby=closeTime&order=asc&product=%22SPORT%22"
               "&fractionPrice%3C=100000&fractionPrice%3E=100&totalFractions%3C=50&totalFractions%3E=2")
def hae_porukat(draw_id):
    out = []
    for off in range(0, 3000, 50):
        try: j = requests.get(PORUKKA_URL + f"&offset={off}", headers=HDR, timeout=30).json()
        except Exception as e: log(f"VAROITUS: porukoiden haku epäonnistui ({e})"); break
        w = j.get("wagers") or []; out += [x for x in w if str(x.get("drawId")) == str(draw_id)]
        if len(w) < 50: break
        time.sleep(0.3)
    return out

def porukat(nayta=15):
    d, P, lahde, close = nykyiset_tn(); W = hae_porukat(d["id"]); fav = P.max(1)
    ideaali = np.prod(np.sort(fav)[-7:]); rows = []
    for w in W:
        bs = w["wagerData"]["boards"]; bt = bs[0]["betType"]; price = w["wagerData"]["price"] / 100
        sel = [[set(s["outcomes"]) for s in b["selections"]] for b in bs]
        if len(sel[0]) != 13: continue
        if bt == "Regular":
            tyyppi = "yksittäisrivit"; p13 = sum(np.prod([P[i, "1X2".index(next(iter(x)))] for i, x in enumerate(r)]) for r in sel)
            pohja = None; kat = None
        else:
            u = sel[0]; kat = np.array([sum(P[i, "1X2".index(c)] for c in u[i]) for i in range(13)]); pohja = float(np.prod(kat))
            taysi = int(np.prod([len(x) for x in u])); nrows = w.get("boardCount") or taysi
            if bt.startswith("Free"): tyyppi = "täysjärjestelmä"; p13 = pohja * min(1, nrows / taysi)
            else:
                g = 13 - int(bt.split("_")[1].split("+")[0]); tyyppi = f"−{g} harava"; p13 = pohja * nrows / taysi
        varoit = []
        if kat is not None:
            for i, x in enumerate(sel[0]):
                if len(x) == 1 and kat[i] < 0.5: varoit.append(f"k{i + 1} heikko varma {kat[i] * 100:.0f}%")
                if len(x) == 1 and "1X2"[P[i].argmax()] not in x: varoit.append(f"k{i + 1} varma ei suosikki")
        merkit = " ".join("".join(sorted(x, key="1X2".index)) for x in sel[0]) if bt != "Regular" else f"{len(bs)} erillistä riviä"
        nr = w.get("boardCount") or len(bs)
        kortti = f"{nr} riviä, " + ("Järjestelmä" if bt.startswith("Free") else ("Rivit" if bt == "Regular" else f"Harava, paras tulos-{13 - int(bt.split('_')[1].split('+')[0])}"))
        kortti += f" · Osuus 1/{w.get('totalFractions')} · Maksa {w['fractionPrice'] / 100:.2f} €".replace(".", ",")
        rows.append(dict(kortti=kortti, tyyppi=tyyppi, tunnus=bt, hinta=price, osuus=w["fractionPrice"] / 100, vapaana=w.get("availableFractions"),
            osuuksia=w.get("totalFractions"), varmoja=(sum(len(x) == 1 for x in sel[0]) if bt != "Regular" else None),
            p_pohja=pohja, p13=p13, p13_per_100e=100 * p13 / price, varoitukset="; ".join(varoit), merkit=merkit))
    R = pd.DataFrame(rows)
    if R.empty: print("Ei porukoita tälle kierrokselle (vielä)."); return
    R = R[R.vapaana.fillna(1) > 0]
    # testien perusteella: täysjärjestelmä > −1 > −2 > −3; tehokkuus = täysosuman tn per 100 €
    paino = R.tyyppi.map({"täysjärjestelmä": 1.0, "−1 harava": 0.8, "−2 harava": 0.5, "−3 harava": 0.35}).fillna(0.5)
    nvar = R.varoitukset.map(lambda x: 0 if not x else x.count(";") + 1)
    R["pisteet"] = R.p13_per_100e * paino * (0.4 ** nvar)      # jokainen heikko/väärä varma pudottaa sijoitusta selvästi
    R = R.sort_values("pisteet", ascending=False)
    R.to_csv(os.path.join(LOKI, f"porukat_{d['id']}.csv"), index=False)
    print(f"\nKierros {d['id']}, sulkeutuu {close:%d.%m. klo %H.%M} – {len(R)} porukkaa myynnissä (kaikki {len(W)})")
    print(f"Ihannerakenne (7 vahvinta varmaa): kaikki varmat osuvat {ideaali * 100:.2f} %\n")
    for _, r in R.head(nayta).iterrows():
        print(f"{r.tyyppi:16s} {r.tunnus:16s} hinta {r.hinta:7.2f} €  osuus {r.osuus:6.2f} € ({r.vapaana}/{r.osuuksia} vapaana)"
              f"  varmoja {'' if r.varmoja is None or pd.isna(r.varmoja) else int(r.varmoja)}")
        print(f"   Veikkauksen sivulla: {r.kortti}")
        print(f"   merkit: {r.merkit}")
        print(f"   kaikki merkit osuvat {'' if pd.isna(r.p_pohja) else f'{r.p_pohja * 100:.2f} %'} | täysosuman tn {r.p13 * 100:.3f} % | per 100 € {r.p13_per_100e * 100:.3f} %"
              + (f" | ! {r.varoitukset}" if r.varoitukset else ""))
    print(f"\nKoko lista: loki/porukat_{d['id']}.csv. Järjestys: täysosuman todennäköisyys per käytetty euro, painotettuna testien järjestelmätyypin tuloksilla.")

# ---------- v9: Pitkävedon ylikertoimet (lisätty 14.11.2026) ----------
# Reilu kerroin = 1 / Pinnaclen marginaaliton todennäköisyys (muuten kirjojen mediaani). Ylikerroin = Veikkauksen kerroin,
# joka on vähintään RAJA % reilua kerrointa suurempi. Vedot kirjataan tiedostoon loki/vedot.csv seurantaa varten.
YLI_SARJAT = {"soccer_epl": "Valioliiga", "soccer_efl_champ": "Championship", "soccer_england_league1": "League One",
              "soccer_england_league2": "League Two", "soccer_germany_bundesliga": "Bundesliiga", "soccer_spain_la_liga": "La Liga",
              "soccer_italy_serie_a": "Serie A", "soccer_france_ligue_one": "Ligue 1", "soccer_netherlands_eredivisie": "Eredivisie",
              "soccer_spl": "Skotlanti", "soccer_uefa_champs_league": "Mestarien liiga", "soccer_uefa_europa_league": "Eurooppa-liiga"}

def reilut_kertoimet(sarjat):
    key = os.environ.get("ODDS_API_KEY")
    if not key: raise SystemExit("ODDS_API_KEY puuttuu.")
    out = []
    for sp in sarjat:
        try:
            r = requests.get(f"https://api.the-odds-api.com/v4/sports/{sp}/odds", timeout=30,
                             params=dict(apiKey=key, regions="eu", markets="h2h", oddsFormat="decimal"))
            if r.status_code != 200: continue
            data = r.json(); log(f"{YLI_SARJAT.get(sp, sp)}: {len(data)} ottelua, krediittejä jäljellä {r.headers.get('x-requests-remaining')}")
        except Exception as e:
            log(f"VAROITUS {sp}: {e}"); continue
        for ev in data:
            h, a = ev["home_team"], ev["away_team"]; ps, pin = [], None
            for bm in ev.get("bookmakers", []):
                for mk in bm.get("markets", []):
                    o = {x["name"]: x["price"] for x in mk.get("outcomes", [])}
                    if mk.get("key") == "h2h" and h in o and a in o and "Draw" in o:
                        p = 1 / np.array([o[h], o["Draw"], o[a]], float); p /= p.sum(); ps.append(p)
                        if bm.get("key") == "pinnacle": pin = p
            if ps:
                p = pin if pin is not None else np.median(np.vstack(ps), 0); p /= p.sum()
                out.append(dict(sarja=YLI_SARJAT.get(sp, sp), alkaa=pd.Timestamp(ev["commence_time"]).tz_convert("Europe/Helsinki"),
                                koti=h, vieras=a, p1=p[0], pX=p[1], p2=p[2], lahde="Pinnacle" if pin is not None else f"mediaani {len(ps)}"))
    return pd.DataFrame(out).sort_values("alkaa").reset_index(drop=True)

def ylikertoimet(raja=0.03, laajat=False):
    sarjat = list(YLI_SARJAT) if laajat else list(YLI_SARJAT)[:4]
    D = reilut_kertoimet(sarjat)
    if D.empty: print("Ei otteluita."); return
    D = D[D.alkaa > pd.Timestamp.now(tz="Europe/Helsinki")].head(80).reset_index(drop=True)
    D.to_csv(os.path.join(LOKI, "reilut_kertoimet.csv"), index=False)
    print(f"\nReilut kertoimet ja ylikerroinrajat (raja +{raja * 100:.0f} %). Lyö vetoa vain, jos Veikkauksen kerroin on vähintään rajan suuruinen.\n")
    print(f"{'nro':>3} {'alkaa':11s} {'sarja':12s} {'ottelu':40s} {'reilu 1/X/2':20s} {'raja 1 / X / 2':20s}")
    for i, r in D.iterrows():
        f = 1 / np.array([r.p1, r.pX, r.p2]); lim = f * (1 + raja)
        print(f"{i:3d} {r.alkaa:%d.%m. %H.%M} {r.sarja[:12]:12s} {(r.koti + ' – ' + r.vieras)[:40]:40s} "
              f"{f[0]:5.2f} {f[1]:5.2f} {f[2]:5.2f}   {lim[0]:5.2f} {lim[1]:5.2f} {lim[2]:5.2f}")
    print("\nKirjaa lyöty veto: py kappyra.py veto <nro> <1|X|2> <Veikkauksen kerroin> <panos €>")

def kirjaa_veto(nro, merkki, kerroin, panos):
    D = pd.read_csv(os.path.join(LOKI, "reilut_kertoimet.csv")); r = D.iloc[int(nro)]
    p = {"1": r.p1, "X": r.pX, "2": r.p2}[merkki.upper()]; ev = p * float(kerroin) - 1
    rec = dict(kirjattu=dt.datetime.now().isoformat(timespec="minutes"), alkaa=r.alkaa, sarja=r.sarja, koti=r.koti, vieras=r.vieras,
               merkki=merkki.upper(), kerroin=float(kerroin), panos=float(panos), reilu_kerroin=round(1 / p, 3), odotusarvo_pct=round(100 * ev, 1), tulos="")
    _append(os.path.join(LOKI, "vedot.csv"), rec)
    print(f"Kirjattu: {r.koti} – {r.vieras}, {merkki.upper()} @ {kerroin}, panos {panos} €. Reilu kerroin {1 / p:.2f}, odotusarvo {100 * ev:+.1f} %."
          + ("  HUOM: ei ylikerroin!" if ev < 0 else ""))

def vedot():
    fn = os.path.join(LOKI, "vedot.csv")
    if not os.path.exists(fn): print("Ei kirjattuja vetoja."); return
    V = pd.read_csv(fn, dtype={"tulos": str})
    print(V[["alkaa", "koti", "vieras", "merkki", "kerroin", "panos", "reilu_kerroin", "odotusarvo_pct", "tulos"]].to_string(index=False))
    rat = V[V.tulos.isin(["voitto", "tappio"])]
    print(f"\nVetoja {len(V)}, panokset {V.panos.sum():.2f} €, odotettu tuotto {(V.panos * V.odotusarvo_pct / 100).sum():+.2f} €")
    if len(rat):
        tuotto = (rat.panos * np.where(rat.tulos == "voitto", rat.kerroin, 0)).sum() - rat.panos.sum()
        print(f"Ratkenneet {len(rat)}: toteutunut tuotto {tuotto:+.2f} € (merkitse tulos sarakkeeseen 'tulos': voitto/tappio)")

def tulokset():
    L = os.path.join(LOKI, "lukitukset.csv")
    if not os.path.exists(L): raise SystemExit("Ei lukituksia.")
    luk = pd.read_csv(L); T = os.path.join(LOKI, "tulokset.csv")
    if "tiedosto" not in luk: luk["tiedosto"] = np.nan
    luk["tiedosto"] = [t if isinstance(t, str) else f"lukitus_{d}.csv" for t, d in zip(luk.tiedosto, luk.draw_id)]
    tehty = set(pd.read_csv(T).tiedosto) if os.path.exists(T) and "tiedosto" in pd.read_csv(T, nrows=0) else set()
    for r in luk.itertuples():
        if r.tiedosto in tehty: continue
        fn = os.path.join(LOKI, r.tiedosto)
        if hashlib.sha256(open(fn, "rb").read()).hexdigest() != r.sha256:
            log(f"VIRHE: lukitustiedosto {r.draw_id} on muuttunut – ohitetaan"); continue
        d = requests.get(f"{VK}/api/sport-results/v1/games/SPORT/draws/{r.draw_id}", headers=HDR, timeout=30).json()
        oo = [list((w.get("result") or {}).get("outcome", {}).keys()) for w in d["rows"]]
        if any(len(o) != 1 for o in oo): log(f"kierros {r.draw_id}: tulokset eivät vielä valmiit"); continue
        truth = np.array([{"home": 0, "tie": 1, "away": 2}[o[0]] for o in oo])
        pay = {int(p["name"].split()[0]): p["shareAmount"] / 100 for p in d.get("prizeTiers", []) if not p.get("additionalPrizeTier")}
        lk = pd.read_csv(fn)
        for var, g in lk.groupby("variantti", sort=False):
            V = np.array([[ "1X2".index(c) for c in s] for s in g.rivi]); h = (V == truth).sum(1)
            eur = sum(int((h == k).sum()) * pay.get(k, 0) for k in [10, 11, 12, 13])
            _append(T, dict(draw_id=r.draw_id, tiedosto=r.tiedosto, pvm=r.pvm, ryhma=r.ryhma, variantti=var, oikea_rivi="".join("1X2"[x] for x in truth),
                            paras=int(h.max()), n10=int((h == 10).sum()), n11=int((h == 11).sum()), n12=int((h == 12).sum()),
                            n13=int((h == 13).sum()), palautus_eur=round(eur, 2), panos_eur=len(g) * RIVIHINTA,
                            p13=pay.get(13), p12=pay.get(12), p11=pay.get(11), p10=pay.get(10)))
        log(f"tulokset kirjattu kierrokselle {r.draw_id} ({r.pvm})")
    yhteenveto()

def yhteenveto():
    T = os.path.join(LOKI, "tulokset.csv")
    if not os.path.exists(T): print("Ei tuloksia vielä."); return
    t = pd.read_csv(T)
    for ryhma, g in t.groupby("ryhma"):
        s = g.groupby("variantti").agg(kierroksia=("draw_id", "nunique"), paras_ka=("paras", "mean"),
                                       palautus=("palautus_eur", "sum"), panos=("panos_eur", "sum"))
        s["palautus_%"] = (100 * s.palautus / s.panos).round(1)
        print(f"\n== {ryhma} ==\n{s.round(2)}")
    print("\nMuista protokolla: arviointi aikaisintaan 20 pääanalyysikierroksen jälkeen, ei muutoksia välitulosten perusteella.")

def _append(path, rec):
    new = pd.DataFrame([rec])
    if os.path.exists(path):
        old = pd.read_csv(path)
        if list(old.columns) != list(new.columns):          # sarakkeet eroavat -> yhdistetään ja kirjoitetaan koko tiedosto
            pd.concat([old, new], ignore_index=True).to_csv(path, index=False); return
    new.to_csv(path, mode="a", header=not os.path.exists(path), index=False)

if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    {"lukitse": lukitse, "lukitse_h": lukitse_h, "porukat": lambda: porukat(int(sys.argv[2]) if len(sys.argv) > 2 else 15), "porukka": lambda: arvioi_porukka(" ".join(sys.argv[2:])) if len(sys.argv) > 2 else porukka_lista(*nykyiset_tn()[:3]), "ylikertoimet": lambda: ylikertoimet(float(sys.argv[2]) / 100 if len(sys.argv) > 2 else 0.03, "laaja" in sys.argv),
     "veto": lambda: kirjaa_veto(*sys.argv[2:6]), "vedot": vedot, "tulokset": tulokset, "yhteenveto": yhteenveto}.get(cmd, lambda: print(__doc__))()
