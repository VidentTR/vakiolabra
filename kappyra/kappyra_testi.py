"""
Käppyrä-menetelmän takautuva testi (erillinen kappyra.py:stä, ei muuta lukituksia).

  python kappyra_testi.py hae [kierroksia]   -> hakee historialliset Lauantaivakiot välimuistiin (oletus 220)
  python kappyra_testi.py testaa             -> ajaa vertailun välimuistin datalla
  Asetukset ympäristömuuttujina:  VARMOJA=4 (oletus 7),  SARJA=kaikki | englanti | paa
    englanti = Englannin kierrokset (Valioliiga, Championship, League One/Two), paa = vain Valioliiga + Championship

Alkuperäinen käppyrä: jokaiselle kohteelle (1–13) oma viiva, 1 = ylös, X = suoraan, 2 = alas.
Säännöt opitaan kunkin kohteen omasta historiasta (viimeiset HIST kierrosta):
  A  kohteen luonne: merkkien osuudet tämän kohteen historiassa
  B  putki katkeaa: jos nykyinen putki on yhtä pitkä kuin pisin tämän merkin putki historiassa, merkki pois
  C  ei toistoa: jos edellinen merkki ei ole historiassa kertaakaan toistunut peräkkäin, merkki pois
Lisäksi koko historiasta: kohteen luonne (A_koko_historia) ja kuviohaku 3, 4 ja 5 merkin pätkille
(mitä kohteessa on aiemmin seurannut samaa k merkin kuviota).
Jokainen variantti pelaa saman rakenteen: 13 kohdetta, joista TUPLIA tuplataan (2^TUPLIA riviä).
Arviointi on walk-forward: kierroksen t ennuste käyttää vain kierroksia ennen t:tä.
"""
import os, sys, json, time
import numpy as np, pandas as pd, requests

BASE = os.path.dirname(os.path.abspath(__file__))
CACHE = os.path.join(BASE, "loki", "historia"); os.makedirs(CACHE, exist_ok=True)
VK = "https://www.veikkaus.fi"
HDR = {"Accept": "application/json", "X-ESA-API-Key": "ROBOT", "User-Agent": "kappyra-tutkimus/1.0"}
HIST, RIVIHINTA, SATUNNAISTOISTOJA = 20, 0.25, 200
VARMOJA = int(os.environ.get("VARMOJA", "7")); TUPLIA = 13 - VARMOJA     # loput kohteet tuplataan
SARJA = os.environ.get("SARJA", "kaikki").lower()                          # kaikki | englanti | paa
M = "1X2"; OUT = {"home": 0, "tie": 1, "away": 2}


# ---------- haku ----------
def viimeisin_kierros():
    """Uusin lukittu kierros lukitukset.csv:stä, muuten avoin kierros miinus yksi."""
    L = os.path.join(BASE, "loki", "lukitukset.csv")
    if os.path.exists(L): return int(pd.read_csv(L).draw_id.max())
    j = requests.get(VK + "/api/sport-open-games/v1/games/SPORT/draws", headers=HDR, timeout=30).json()
    return int([x for x in j if x.get("listIndex") == "1"][0]["id"]) - 1

def hae(n=220):
    did, saatu, ohi = viimeisin_kierros(), 0, 0
    while saatu < n and ohi < 15:
        fn = os.path.join(CACHE, f"{did}.json")
        if not os.path.exists(fn):
            try:
                r = requests.get(f"{VK}/api/sport-results/v1/games/SPORT/draws/{did}", headers=HDR, timeout=30)
                if r.status_code != 200: raise ValueError(f"HTTP {r.status_code}")
                d = r.json(); json.dump(d, open(fn, "w", encoding="utf-8"))
            except Exception as e:
                print(f"  kierros {did}: ei saatu ({e})"); ohi += 1; did -= 1; continue
            time.sleep(0.25)
        rivi = lue_rivi(json.load(open(fn, encoding="utf-8")))
        if rivi is None: ohi += 1
        else: saatu += 1; ohi = 0
        if saatu % 20 == 0 and rivi is not None: print(f"  {saatu}/{n} kierrosta, viimeisin {did}")
        did -= 1
    print(f"Valmis: {saatu} kierrosta välimuistissa ({CACHE}).")

def lue_rivi(d):
    """Palauttaa (oikea rivi 0/1/2 x13, voitonjako {oikeita: €}) tai None, jos ei kelpaa."""
    rows = d.get("rows") or []
    if len(rows) != 13: return None
    oo = [list(((w.get("result") or {}).get("outcome") or {}).keys()) for w in rows]
    if any(len(o) != 1 or o[0] not in OUT for o in oo): return None
    pay = {}
    for p in d.get("prizeTiers", []):
        if p.get("additionalPrizeTier"): continue
        try: pay[int(str(p["name"]).split()[0])] = p.get("shareAmount", 0) / 100
        except Exception: pass
    return np.array([OUT[o[0]] for o in oo]), pay


# ---------- sarjarajaus ----------
# Englantilaiset joukkueet tunnistetaan matches.csv:n (Valioliiga + Championship 2019–) nimistä.
#   pää      = kaikki 26 joukkuetta Valioliigasta/Championshipistä (sama kuin kappyra.py:n pääanalyysi)
#   englanti = vähintään 60 % joukkueista tunnistetaan englantilaisiksi (mukana myös League One/Two -kohteita)
#   muu      = Veikkausliiga, maajoukkueet, muut maat
import re as _re
def _nz(t):
    t = t.lower().replace("&", " and ").replace("manchester", "man").replace("utd", "united").replace("nott'm", "nottingham")
    t = _re.sub(r"[^a-z0-9 ]", " ", t)
    t = _re.sub(r"\b(fc|afc|town|city|united|u|c|a|w|t|rovers|athletic|wanderers|alexandra|county|hotspur|albion)\b", " ", t)
    return _re.sub(r"\s+", " ", t).strip()

def englanti_nimet():
    fn = os.path.join(BASE, "matches.csv")
    if not os.path.exists(fn): raise SystemExit("matches.csv puuttuu – sitä tarvitaan englantilaisten joukkueiden tunnistukseen.")
    m = pd.read_csv(fn); s = {_nz(x) for x in set(m.home) | set(m.away)}
    s |= {"wolverhampton", "wolves", "sheffield", "west brom", "west bromwich", "brighton"}
    return s | {x.split()[0] for x in s if x}          # myös lyhenteet, esim. "Crystal P" -> crystal

def on_englanti(nimi, eng):
    n = _nz(nimi)
    return bool(n) and (n in eng or n.split()[0] in eng)

def joukkueet(d):
    out = []
    for w in d.get("rows") or []:
        o = w.get("outcome") or {}
        h, a = (o.get("home") or {}).get("name"), (o.get("away") or {}).get("name")
        if not (h and a) and isinstance(w.get("name"), str) and " - " in w["name"]: h, a = w["name"].split(" - ", 1)
        if not (h and a):
            tt = w.get("teams") or w.get("competitors") or []
            if len(tt) == 2: h, a = (tt[0].get("name") if isinstance(tt[0], dict) else tt[0]), (tt[1].get("name") if isinstance(tt[1], dict) else tt[1])
        if h and a: out += [h, a]
    return out

def luokittele(d, eng):
    j = joukkueet(d)
    if len(j) < 20: return "nimet_puuttuvat", []
    tunn = [on_englanti(x, eng) for x in j]; osuus = sum(tunn) / len(j)
    return ("pää" if osuus == 1 else "englanti" if osuus >= 0.6 else "muu"), [x for x, t in zip(j, tunn) if not t]


# ---------- käppyräsäännöt ----------
def pisin_putki(h, m):
    best = cur = 0
    for x in h:
        cur = cur + 1 if x == m else 0; best = max(best, cur)
    return best

def nykyinen_putki(h):
    if len(h) == 0: return None, 0
    m, n = h[-1], 0
    for x in h[::-1]:
        if x != m: break
        n += 1
    return m, n

def kappyra_kohde(h, B=True, C=True):
    """h = kohteen aiemmat merkit (vanhin ensin). Palauttaa (pisteet[3], pois-joukko)."""
    s = np.bincount(h, minlength=3) + 1.0; s /= s.sum()            # A, Laplace-tasoitus
    pois = set()
    m, n = nykyinen_putki(h)
    if m is not None:
        if B and n >= 2 and n >= pisin_putki(h[:-1], m): pois.add(m)  # putki yhtä pitkä kuin pisin aiempi → katkeaa
        if C and not any(h[i] == h[i + 1] == m for i in range(len(h) - 1)): pois.add(m)  # merkki ei ole koskaan toistunut
    if len(pois) >= 3: pois = set()
    return s, pois

def jarjestelma(S, pois=None):
    """S = 13x3 pisteet. Valitaan suosikki jokaiseen, tuplataan TUPLIA epävarminta kohdetta."""
    pois = pois or [set()] * 13
    valinnat = []
    for i in range(13):
        jarj = [x for x in np.argsort(-S[i]) if x not in pois[i]] or list(np.argsort(-S[i]))
        valinnat.append(jarj)
    toka = np.array([S[i, v[1]] if len(v) > 1 else -1 for i, v in enumerate(valinnat)])
    tuplat = set(np.argsort(-toka)[:TUPLIA].tolist())
    return [set(v[:2]) if i in tuplat else {v[0]} for i, v in enumerate(valinnat)]


# ---------- kuviohaku koko historiasta ----------
KUVIOT, KUTISTUS = (3, 4, 5), 3.0
def luonne(h):
    s = np.bincount(h, minlength=3) + 1.0; return s / s.sum()

def kuvio_ennuste(h, k):
    """Etsi kohteen koko historiasta kohdat, joissa viimeiset k merkkiä esiintyivät, ja laske mitä niitä seurasi.
    Vähäiset havainnot kutistetaan kohti kohteen omaa luonnetta (KUTISTUS = näennäishavaintojen määrä)."""
    base = luonne(h)
    if len(h) <= k: return base, 0
    ctx = tuple(h[-k:]); c = np.zeros(3)
    for j in range(k, len(h)):
        if tuple(h[j - k:j]) == ctx: c[h[j]] += 1
    n = c.sum(); return (c + KUTISTUS * base) / (n + KUTISTUS), int(n)


# ---------- arviointi ----------
def tulos(jarj, oikea, pay):
    """Täysjärjestelmän rivien osumat: lasketaan kombinatorisesti, ei rivejä yksitellen."""
    kpl = [len(x) for x in jarj]; osui = [int(oikea[i] in jarj[i]) for i in range(13)]
    # jakauma: osumien määrä yli kaikkien rivien (generoiva funktio)
    dist = np.zeros(14); dist[0] = 1
    for k, o in zip(kpl, osui):
        nd = np.zeros(14)
        for h in range(14):
            if dist[h] == 0: continue
            if o: nd[h + 1] += dist[h]; nd[h] += dist[h] * (k - 1)
            else: nd[h] += dist[h] * k
        dist = nd
    eur = sum(dist[h] * pay.get(h, 0) for h in (10, 11, 12, 13))
    return dict(paras=int(max(h for h in range(14) if dist[h] > 0)), n13=int(dist[13]), n12=int(dist[12]),
                n11=int(dist[11]), n10=int(dist[10]), palautus=eur, panos=np.prod(kpl) * RIVIHINTA,
                varmat_oikein=sum(o for o, k in zip(osui, kpl) if k == 1), varmoja=sum(k == 1 for k in kpl),
                kaikki_varmat=float(all(o for o, k in zip(osui, kpl) if k == 1)))

def testaa():
    data, luokat, tuntemattomat = [], {}, {}
    eng = englanti_nimet()
    for fn in sorted(os.listdir(CACHE), key=lambda x: int(x.split(".")[0])):
        d = json.load(open(os.path.join(CACHE, fn), encoding="utf-8"))
        r = lue_rivi(d)
        if r is None: continue
        luokka, tunt = luokittele(d, eng); luokat[luokka] = luokat.get(luokka, 0) + 1
        for t in tunt: tuntemattomat[t] = tuntemattomat.get(t, 0) + 1
        if SARJA == "kaikki" or (SARJA == "englanti" and luokka in ("pää", "englanti")) or (SARJA == "paa" and luokka == "pää"):
            data.append((int(fn.split(".")[0]), *r))
    print("Kierrokset luokittain: " + ", ".join(f"{k} {v}" for k, v in sorted(luokat.items())) + f"   → mukana ({SARJA}): {len(data)}")
    if luokat.get("nimet_puuttuvat"):
        print("HUOM: joukkueiden nimiä ei löytynyt tulosdatasta – lähetä yksi loki/historia/*.json, niin korjataan haku.")
    if SARJA != "kaikki" and tuntemattomat:
        top = sorted(tuntemattomat.items(), key=lambda x: -x[1])[:12]
        print("Yleisimmät ei-tunnistetut joukkueet: " + ", ".join(f"{t} ({n})" for t, n in top))
    if len(data) <= HIST: raise SystemExit(f"Liian vähän kierroksia ({len(data)}) – hae lisää: python kappyra_testi.py hae 450")
    R = np.array([d[1] for d in data]); print(f"{len(data)} kierrosta, testattavia {len(data) - HIST} (historia {HIST}, tuplia {TUPLIA} → {2 ** TUPLIA} riviä)")
    rng = np.random.default_rng(1); out = []; osumat_kuvio = {k: [] for k in KUVIOT}
    for t in range(HIST, len(data)):
        did, oikea, pay = data[t]; H = R[t - HIST:t]                        # vain aiemmat kierrokset
        Sk, Pk = zip(*[kappyra_kohde(H[:, i]) for i in range(13)])
        SA, _ = zip(*[kappyra_kohde(H[:, i], B=False, C=False) for i in range(13)])
        yleinen = np.bincount(H.ravel(), minlength=3) + 1.0; yleinen /= yleinen.sum()
        V = {"K_kappyra_ABC": jarjestelma(np.array(Sk), list(Pk)),
             "K_vain_A": jarjestelma(np.array(SA)),
             "Yleinen_jakauma": jarjestelma(np.tile(yleinen, (13, 1)) + rng.random((13, 3)) * 1e-6)}
        Hk = R[:t]                                                             # koko aiempi historia
        V["A_koko_historia"] = jarjestelma(np.array([luonne(Hk[:, i]) for i in range(13)]))
        for k in KUVIOT:
            Sx = []
            for i in range(13):
                sc, n = kuvio_ennuste(Hk[:, i], k); Sx.append(sc); osumat_kuvio[k].append(n)
            V[f"Kuvio_{k}_merkkia"] = jarjestelma(np.array(Sx))
        for v, j in V.items(): out.append(dict(draw_id=did, variantti=v, **tulos(j, oikea, pay)))
        sat = [tulos(jarjestelma(rng.random((13, 3))), oikea, pay) for _ in range(SATUNNAISTOISTOJA)]
        out.append(dict(draw_id=did, variantti="Satunnainen_ka", **{k: np.mean([s[k] for s in sat]) for k in sat[0]}))
    T = pd.DataFrame(out); T.to_csv(os.path.join(BASE, "loki", "kappyra_testi.csv"), index=False)
    Y = T.groupby("variantti", sort=False).agg(kierroksia=("draw_id", "count"), paras_ka=("paras", "mean"),
            varmat_osuma_pct=("varmat_oikein", "sum"), varmoja=("varmoja", "sum"), kaikki_varmat_pct=("kaikki_varmat", "mean"),
            n13=("n13", "sum"), n12=("n12", "sum"),
            palautus=("palautus", "sum"), panos=("panos", "sum"))
    Y["varmat_osuma_pct"] = (100 * Y.varmat_osuma_pct / Y.varmoja).round(1); Y = Y.drop(columns="varmoja")
    Y["kaikki_varmat_pct"] = (100 * Y.kaikki_varmat_pct).round(1)
    Y["palautus_pct"] = (100 * Y.palautus / Y.panos).round(1); Y["paras_ka"] = Y.paras_ka.round(2); Y["palautus"] = Y.palautus.round(0)
    print(Y.to_string())
    print("\nKuvio löytyi kohteen historiasta keskimäärin: " + ", ".join(f"{k} merkkiä {np.mean(v):.1f} kertaa" for k, v in osumat_kuvio.items()))
    print(f"\nvarmat_osuma_pct = kuinka usein yksittäiseksi valittu merkki osui.  kaikki_varmat_pct = kierrokset, joilla kaikki {VARMOJA} varmaa osuivat.")
    print("Tarkemmat tiedot: loki/kappyra_testi.csv")
    print("Huom: palautus_pct riippuu paljon muutamasta isosta voitosta; katso myös paras_ka ja varmat_osuma_pct.")


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "hae": hae(int(sys.argv[2]) if len(sys.argv) > 2 else 220)
    elif cmd == "testaa": testaa()
    else: print(__doc__)
