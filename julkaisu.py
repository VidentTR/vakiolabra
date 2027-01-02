"""
Vakiolabra – blogijulkaisu. Lukee data/-kansion (kopio kappyra.py:n loki/-tiedostoista) ja kirjoittaa postaukset.

  python julkaisu.py                 -> uusin lukittu kierros
  python julkaisu.py 100584          -> tietty kierros
  python julkaisu.py kaikki          -> kaikki kierrokset, joille löytyy kohteet_*.csv
  lisävalitsimet:  --ei-ai  (ilman Ollamaa)   --uusi-ai  (kirjoita analyysi uudelleen)

Postaukset: docs/blog/posts/.  Tekoälyn teksti talletetaan data/analyysi/, joten sunnuntain tulospäivitys
ei kirjoita lauantain analyysiä uudelleen.

Paikallinen malli (Ollama):  OLLAMA_URL (oletus http://localhost:11434), OLLAMA_MODEL (oletus gemma4:12b)
Periaate: kaikki luvut tulevat koodista; malli kirjoittaa vain sanallisen tulkinnan annetusta datasta.
"""
import os, sys, json, re, time, datetime as dt
import numpy as np, pandas as pd, requests

BASE = os.path.dirname(os.path.abspath(__file__))
# Lukitukset, ennakot ja tulokset: kappyra/loki (GitHub Actions ajaa kappyra.py:n repossa).
# Vanha rakenne (data/) toimii varalla siirtymävaiheessa.
_oletus = os.path.join(BASE, "kappyra", "loki")
LOKI = os.environ.get("KAPPYRA_DATA", _oletus if os.path.isdir(_oletus) else os.path.join(BASE, "data"))
POSTS = os.path.join(BASE, "docs", "blog", "posts")
ANALYYSI = os.path.join(BASE, "data", "analyysi")
OLLAMA_URL = os.environ.get("OLLAMA_URL", "http://localhost:11434")
OLLAMA_MODEL = os.environ.get("OLLAMA_MODEL", "gemma4:12b")
M = "1X2"


def pct(x): return f"{100 * x:.0f} %"


# ---------- data ----------
def lue_kierros(did):
    """Palauttaa (k, luk, P, pop, markkina-lippu, ennakko). Lukittu data (kohteet_*.csv) ensisijaisesti,
    muuten perjantain ennakko (ennakko_*.csv), joka ei ole lukitus."""
    kf, ef = os.path.join(LOKI, f"kohteet_{did}.csv"), os.path.join(LOKI, f"ennakko_{did}.csv")
    ennakko = pd.read_csv(ef) if os.path.exists(ef) else None
    if os.path.exists(kf):
        k = pd.read_csv(kf)
        luk = pd.read_csv(os.path.join(LOKI, "lukitukset.csv")); luk = luk[luk.draw_id == did]
        if luk.empty: raise SystemExit(f"Kierrosta {did} ei löydy lukitukset.csv:stä.")
        P = []
        for r in k.itertuples():                   # markkina, jos saatavilla; muuten yhdistelmämalli; muuten Elo
            if bool(r.markkina): P.append([r.mk1, r.mkX, r.mk2])
            elif not pd.isna(getattr(r, "yhd1", np.nan)): P.append([r.yhd1, r.yhdX, r.yhd2])
            else: P.append([r.elo1, r.eloX, r.elo2])
    elif ennakko is not None:
        k, luk = ennakko, None
        P = k[["mk1", "mkX", "mk2"]].to_numpy(float).tolist()
    else:
        raise SystemExit(f"Kierrokselle {did} ei löydy kohteet- eikä ennakkotiedostoa.")
    P = np.array(P, float); P /= P.sum(1, keepdims=True)
    pop = k[["peli1", "peliX", "peli2"]].to_numpy(float)
    return k, luk, P, pop, k.markkina.astype(bool).to_numpy(), ennakko


def analysoi(k, P, pop, mk_lippu=None):
    fav = P.argmax(1); pf = P.max(1)
    varmat = set(np.argsort(-pf)[:7].tolist())
    pohja = [M[fav[i]] if i in varmat else "1X2" for i in range(13)]
    p_pohja = float(np.prod([pf[i] for i in varmat]))
    kohteet = []
    for i, r in enumerate(k.itertuples()):
        ero = pop[i] - P[i]                        # + = kansa pelaa enemmän kuin markkina
        j = int(np.argmax(np.abs(ero)))
        kohteet.append(dict(
            kohde=i + 1, ottelu=f"{r.koti} – {r.vieras}", koti=r.koti, vieras=r.vieras,
            kertoimet=bool(mk_lippu[i]) if mk_lippu is not None else True,
            elo=(bool(r.elo) if hasattr(r, "elo") and not pd.isna(r.elo)
                 else getattr(r, "lahde", "kerroin") != "ei tietoa"),
            markkina={M[x]: round(float(P[i, x]), 3) for x in range(3)},
            peli={M[x]: round(float(pop[i, x]), 3) for x in range(3)},
            suosikki=M[fav[i]], suosikin_tn=round(float(pf[i]), 3),
            rooli="varma" if i in varmat else "auki",
            vahvuus="vahva" if pf[i] >= 0.65 else ("kohtalainen" if pf[i] >= 0.55 else "heikko"),
            suurin_ero=dict(merkki=M[j], peli_miinus_markkina_pp=round(100 * float(ero[j]), 1))))
    return dict(rivi=" ".join(M[x] for x in fav), pohja=" ".join(pohja), pohja_rivit=3 ** pohja.count("1X2"),
                p_pohja=round(p_pohja, 4), kohteet=kohteet)


# ---------- Ollama ----------
def p100(x): return f"{100 * x:.0f}"

def merkki_teksti(x, m):
    return {"1": f"merkkiä 1 ({x['koti']} voittaa)", "X": "merkkiä X (tasapeli)", "2": f"merkkiä 2 ({x['vieras']} voittaa)"}[m]

def faktat(a):
    """Koodi tekee tulkinnan valmiiksi: suunnat, vahvuudet ja erot. Kielimalli vain muotoilee nämä tekstiksi."""
    K = a["kohteet"]; var = [x for x in K if x["rooli"] == "varma"]; auki = [x for x in K if x["rooli"] == "auki"]
    nimi = lambda x: {"1": f"kotivoitto ({x['koti']})", "X": "tasapeli", "2": f"vierasvoitto ({x['vieras']})"}[x["suosikki"]]
    pp_txt = f"{100 * a['p_pohja']:.1f}".replace(".", ",")
    vahvin = max(var, key=lambda x: x["suosikin_tn"]); heikoin = min(var, key=lambda x: x["suosikin_tn"])
    auki_k = [x for x in auki if x["kertoimet"]]        # ilman kertoimia todennäköisyydet ovat oletusarvoja
    tasaisin = min(auki_k, key=lambda x: x["suosikin_tn"]) if auki_k else None
    yleis = [f"Kierroksella on {len(var)} varmaa ja {len(auki)} avointa kohdetta.",
             f"Vahvin varma on kohde {vahvin['kohde']} {vahvin['ottelu']}: {nimi(vahvin)}, todennäköisyys {p100(vahvin['suosikin_tn'])} %.",
             f"Heikoin varma on kohde {heikoin['kohde']} {heikoin['ottelu']}: {nimi(heikoin)}, todennäköisyys {p100(heikoin['suosikin_tn'])} %.",
             f"Kaikki varmat osuvat yhtä aikaa noin {pp_txt} %:n todennäköisyydellä."]
    if tasaisin:
        yleis.append(f"Tasaisin avoin kohde on {tasaisin['kohde']} {tasaisin['ottelu']}: yhdenkään merkin todennäköisyys "
                     f"ei ole yli {p100(tasaisin['suosikin_tn'])} %.")
    erot = []
    for x in K:
        if not x["kertoimet"]: continue
        for m in "1X2":
            pp = 100 * (x["peli"][m] - x["markkina"][m])
            if abs(pp) >= 4: erot.append((abs(pp), x, m, pp))
    erot.sort(key=lambda e: -e[0]); ero_l = []
    for _, x, m, pp in erot[:3]:
        suunta = "enemmän" if pp > 0 else "vähemmän"
        ero_l.append(f"Kohteessa {x['kohde']} {x['ottelu']} veikkaajat pelaavat {merkki_teksti(x, m)} {abs(pp):.0f} "
                     f"prosenttiyksikköä {suunta} kuin kertoimet antavat aihetta (pelijakauma {p100(x['peli'][m])} %, "
                     f"kertoimien mukaan {p100(x['markkina'][m])} %).")
    if not ero_l: ero_l = ["Veikkaajien pelijakauma vastaa kaikissa kohteissa melko tarkasti kertoimia."]
    puuttuu = [str(x["kohde"]) for x in K if not x["kertoimet"]]
    if puuttuu: ero_l.append(f"Kohteisiin {', '.join(puuttuu)} ei löytynyt kertoimia, joten niiden arvio on epävarmempi.")
    return yleis, ero_l


PROMPT = """Kirjoita lyhyt suomenkielinen ingressi Vakio-kierroksen blogipostaukseen. Käytä VAIN alla olevia faktoja.

Säännöt:
- 2–3 lausetta, yhteensä 40–70 sanaa. Yksi kappale, ei otsikoita eikä luetteloita.
- Kerro kierroksen luonne: onko kierros helppo vai vaikea, ja mikä on kierroksen kiinnostavin havainto.
- Mainitse enintään kaksi lukua. Tarkat luvut näytetään lukijalle erikseen taulukossa, joten älä luettele niitä.
- Älä muuta lukuja, joukkueiden nimiä tai suuntia (enemmän/vähemmän). Älä lisää mitään uutta tietoa,
  kuten sarjatilanteita, pelaajia, loukkaantumisia tai arvioita joukkueiden vahvuudesta.
- Kirjoita elävästi kuin urheilulehden johdanto, mutta asiallisesti. Vältä kankeita ilmauksia
  kuten "on havaittavissa" tai "kertoimet antavat aihetta".
- Veikkaajat tarkoittaa Vakion pelaajia, ei jalkapalloilijoita eikä joukkueita.
- Älä kehota pelaamaan tai lyömään vetoa.

FAKTAT:
{yleis}
{erot}
"""


_POHJAT = None
def pohjat_aiemmin():
    """Kaikkien kierrosten 'kaikki varmat osuvat' -todennäköisyydet vertailua varten (lasketaan kerran per ajo)."""
    global _POHJAT
    if _POHJAT is None:
        _POHJAT = {}
        for f in os.listdir(LOKI) if os.path.isdir(LOKI) else []:
            m = re.match(r"(?:kohteet|ennakko)_(\d+)\.csv$", f)
            if not m or int(m.group(1)) in _POHJAT: continue
            try:
                k, _, P, pop, mk, _ = lue_kierros(int(m.group(1)))
                _POHJAT[int(m.group(1))] = analysoi(k, P, pop, mk)["p_pohja"]
            except Exception: pass
    return _POHJAT

def pohja_vertailu(did, p):
    """Sijoittaa kierroksen aiempiin: helppo / tavallinen / vaikea. Tyhjä, jos vertailukierroksia on alle 5."""
    muut = sorted(v for k, v in pohjat_aiemmin().items() if k != did)
    if len(muut) < 5: return ""
    q1, med, q3 = np.percentile(muut, [25, 50, 75])
    luokka = "keskimääräistä helpompi" if p > q3 else "keskimääräistä vaikeampi" if p < q1 else "tavallinen"
    f = lambda x: f"{100 * x:.1f}".replace(".", ",")
    return (f" – {luokka} kierros (muilla {len(muut)} kierroksella mediaani {f(med)} %, "
            f"puolet välillä {f(q1)}–{f(q3)} %)")


KUPONKI_CSS = ""   # tyylit: docs/stylesheets/vakiolabra.css

def kuponki(a, oikea=None):
    """Rivit kupongin muodossa: kohteet sarakkeina. Varmat kehystetty, tulokset vihreä ✓ / punainen ✗."""
    pohja = a["pohja"].split(); rivi = a["rivi"].split()
    otsake = "".join(f"<th>{i + 1}</th>" for i in range(13))
    r_rivi = "".join(f"<td>{m}</td>" for m in rivi)
    r_pohja = "".join(f'<td class="{"t" if len(m) == 3 else "v"}">{m}</td>' for m in pohja)
    osat = [KUPONKI_CSS, '<div class="vl-kuponki"><table class="vl-k">', f"<thead><tr><th></th>{otsake}</tr></thead><tbody>",
            f'<tr><th title="Todennäköisin rivi">Rivi</th>{r_rivi}</tr>', f"<tr><th>Pohja</th>{r_pohja}</tr>"]
    if oikea:
        solut = "".join(f'<td class="{"ok" if o in pohja[i] else "ei"}">{o}<span class="s">{"✓" if o in pohja[i] else "✗"}</span></td>' for i, o in enumerate(oikea))
        osat.append(f'<tr><th title="Oikea rivi">Tulos</th>{solut}</tr>')
    osat.append("</tbody></table></div>")
    return "".join(osat)


# ---------- mallien rivit ja tietopalkki ----------
TIETO_CSS = ""     # tyylit: docs/stylesheets/vakiolabra.css

SELITE = ('<div class="vl-selite"><span><i class="c-varma"></i>varma</span><span><i class="c-avoin"></i>avoin</span>'
          '<span><i class="c-ok"></i>osui</span><span><i class="c-ei"></i>ohi</span>'
          '<span><i class="c-1"></i>1</span><span><i class="c-x"></i>X</span><span><i class="c-2"></i>2</span></div>')

def tietopalkki(a, luk, ennakko, oikea, varmat_osui):
    vaihto = None
    if luk is not None and "pelivaihto_eur" in luk and luk.pelivaihto_eur.notna().any():
        vaihto = luk.pelivaihto_eur.dropna().iloc[0]
    elif ennakko is not None and "pelivaihto_eur" in ennakko:
        vaihto = ennakko.pelivaihto_eur.iloc[0]
    pp = f"{100 * a['p_pohja']:.1f}".replace(".", ",")
    kortit = [(f"{a['pohja_rivit']} riviä", "järjestelmäpohja"), (f"{pp} %", "kaikki 7 varmaa osuvat")]
    if vaihto: kortit.append((f"{vaihto:,.0f} €".replace(",", " "), "pelivaihto lukitushetkellä" if luk is not None else "pelivaihto ennakossa"))
    luokat = [""] * len(kortit)
    if oikea:
        kortit.append((f"{varmat_osui}/7", "varmaa osui")); luokat.append("ok" if varmat_osui >= 5 else "ei" if varmat_osui <= 3 else "")
    return (TIETO_CSS + '<div class="vl-tieto">'
            + "".join(f'<div class="{c}"><b>{b}</b><span>{t}</span></div>' for (b, t), c in zip(kortit, luokat)) + "</div>" + SELITE)

KIRJAIMET = "ABCDEFGHIJ"

def mallien_rivit(did):
    """Kaikkien lukittujen varianttien rivit yhdestä kierroksesta: {variantti: [rivi, ...]}."""
    rivit = {}
    for nimi in (f"lukitus_{did}.csv", f"lukitus_H_{did}.csv", f"lukitus_IJ_{did}.csv"):
        fn = os.path.join(LOKI, nimi)
        if not os.path.exists(fn): continue
        df = pd.read_csv(fn, dtype={"rivi": str})
        for v, g in df.groupby("variantti", sort=False): rivit[v] = list(g.rivi)
    return dict(sorted(rivit.items()))

def mallit_osio(did, oikea, tul, a=None):
    R = mallien_rivit(did)
    if not R: return ""
    vs = list(R)
    otsake = "".join(f'<th title="{VARIANTIT.get(v, v)}">{v[0]}</th>' for v in vs)
    rivit = []
    for i in range(13):
        solut = []
        for v in vs:
            merkit = [r[i] for r in R[v] if len(r) == 13]
            n = len(merkit) or 1
            osuus = {m: merkit.count(m) / n for m in "1X2"}
            mukana = [m for m in "1X2" if osuus[m] >= 0.10] or [max(osuus, key=osuus.get)]
            paa = max(osuus, key=osuus.get)
            teksti = "".join(f"<b>{m}</b>" if m == paa and len(mukana) > 1 else m for m in mukana)
            title = " · ".join(f"{m} {100 * osuus[m]:.0f} %" for m in "1X2" if osuus[m] > 0)
            luokka = ""
            if oikea: luokka = ' class="ok"' if oikea[i] in mukana else ' class="ei"'
            solut.append(f'<td{luokka} title="{title}">{teksti}</td>')
        nimi = a["kohteet"][i]["ottelu"] if a else ""
        rivit.append(f'<tr><th title="{nimi}">{i + 1}</th>{"".join(solut)}</tr>')
    alarivi = f"<tr><th>Rivejä</th>{''.join(f'<td>{len(R[v])}</td>' for v in vs)}</tr>"
    if tul is not None:
        paras = dict(zip(tul.variantti, tul.paras))
        alarivi += f"<tr><th>Paras</th>{''.join(f'<td>{paras.get(v, chr(8211))}</td>' for v in vs)}</tr>"
    selite = " · ".join(f"**{v[0]}** {VARIANTIT.get(v, v)}" for v in vs)
    huom = []
    if a:
        ei_elo = [str(x["kohde"]) for x in a["kohteet"] if not x.get("elo", True)]
        ei_k = [str(x["kohde"]) for x in a["kohteet"] if not x["kertoimet"]]
        if ei_elo: huom.append(f"Kohteissa {', '.join(ei_elo)} Elo-mallilla ei ollut dataa, koska ottelut eivät ole "
                               "Valioliigasta tai Championshipistä. Siksi Elo-mallit A–C jakoivat merkit niissä tasan.")
        if ei_k: huom.append(f"Kohteisiin {', '.join(ei_k)} ei löytynyt kertoimia (kertoimet haetaan Englannin "
                             "neljältä ylimmältä sarjatasolta), joten kertoimiin perustuvat mallit käyttivät niissä Elo-mallia "
                             "tai, jos sitäkään ei ollut, tasajakoa.")
    return ("## Mallien rivit\n\nMitä merkkejä kukin malli pelasi kussakin kohteessa. Merkki on mukana, jos vähintään 10 % "
            "mallin riveistä pelasi sitä, ja lihavoitu merkki on mallin yleisin. Hiiren alla näkyvät tarkat osuudet."
            + (" Vihreä = oikea merkki oli mukana, yliviivattu punainen = ei ollut." if oikea else "") + "\n\n"
            + KUPONKI_CSS
            + '<div class="vl-kuponki vl-m"><table class="vl-k">'
            + f"<thead><tr><th>Kohde</th>{otsake}</tr></thead><tbody>{''.join(rivit)}{alarivi}</tbody></table></div>\n\n"
            + ("!!! note \"Puuttuva data\"\n    " + " ".join(huom) + "\n\n" if huom else "")
            + f"<small>{selite}. Lisätietoa [Menetelmät](../../menetelmat.md#variantit)-sivulla.</small>\n")


def kooste(a):
    """Lukijalle silmäiltävä tiivistelmä: tärkeimmät luvut listana ja veikkaajien poikkeamat taulukkona."""
    K = a["kohteet"]; var = [x for x in K if x["rooli"] == "varma"]; auki = [x for x in K if x["rooli"] == "auki"]
    vahvin = max(var, key=lambda x: x["suosikin_tn"]); heikoin = min(var, key=lambda x: x["suosikin_tn"])
    pp = f"{100 * a['p_pohja']:.1f}".replace(".", ",")
    l = [f"- **Vahvin varma:** {vahvin['kohde']}. {vahvin['ottelu']} – merkki {vahvin['suosikki']}, {p100(vahvin['suosikin_tn'])} %",
         f"- **Heikoin varma:** {heikoin['kohde']}. {heikoin['ottelu']} – merkki {heikoin['suosikki']}, {p100(heikoin['suosikin_tn'])} %"]
    auki_k = [x for x in auki if x["kertoimet"]]
    if auki_k:
        t = min(auki_k, key=lambda x: x["suosikin_tn"])
        l.append(f"- **Tasaisin kohde:** {t['kohde']}. {t['ottelu']} – mikään merkki ei ylitä {p100(t['suosikin_tn'])} %")
    l.append(f"- **Kaikki {len(var)} varmaa osuvat:** {pp} %{a.get('vertailu', '')}")
    erot = []
    for x in K:
        if not x["kertoimet"]: continue
        for m in "1X2":
            d = 100 * (x["peli"][m] - x["markkina"][m])
            if abs(d) >= 4: erot.append((abs(d), x, m, d))
    erot.sort(key=lambda e: -e[0])
    if erot:
        t = ["", "**Veikkaajat vs. kertoimet** – suurimmat poikkeamat", "",
             "| Kohde ja merkki | Veikkaajat | Kertoimet | Ero |", "|---|---|---|---|"]
        for _, x, m, d in erot[:5]:
            t.append(f"| {x['kohde']}. {x['ottelu']}: **{m}** | {p100(x['peli'][m])} % | {p100(x['markkina'][m])} % | {d:+.0f} |")
        t += ["", "Ero prosenttiyksikköinä. Plus = veikkaajat pelaavat merkkiä enemmän kuin kertoimet antavat aihetta."]
        l += t
    return "\n".join(l)


def ai_teksti(data, did, uusi=False, vaihe=""):
    """Palauttaa (teksti, malli). Valmis analyysi luetaan tiedostosta; uusi kirjoitetaan vain tarvittaessa.
    Perjantain ennakolla on oma tiedostonsa, joten lauantain lukitukselle kirjoitetaan tuore analyysi."""
    fn = os.path.join(ANALYYSI, f"analyysi_{did}{vaihe}.md")
    if os.path.exists(fn) and not uusi:
        rivit = open(fn, encoding="utf-8").read().split("\n", 1)
        return rivit[1].strip(), rivit[0].replace("malli:", "").strip()
    teksti = _ollama(data)
    if teksti:
        os.makedirs(ANALYYSI, exist_ok=True)
        with open(fn, "w", encoding="utf-8") as f: f.write(f"malli: {OLLAMA_MODEL}\n{teksti}\n")
        return teksti, OLLAMA_MODEL
    return None, None


def tarkista_luvut(teksti, sallitut):
    """Palauttaa tekstin luvut, joita ei ole faktoissa (mahdolliset keksityt luvut)."""
    norm = lambda t: t.replace(",", ".")
    ok = {norm(x) for x in re.findall(r"\d+(?:[.,]\d+)?", sallitut)}
    return sorted({x for x in re.findall(r"\d+(?:[.,]\d+)?", teksti) if norm(x) not in ok})


def _ollama(data):
    """Kutsuu paikallista mallia. Ajattelevilta malleilta (esim. qwen3.5) pyydetään vastaus ilman ajatteluvaihetta;
    jos malli ei tue asetusta, yritetään ilman sitä. Mahdollinen <think>-osuus siivotaan pois."""
    yleis, erot = faktat(data)
    prompt = PROMPT.format(yleis="\n".join("- " + f for f in yleis), erot="\n".join("- " + f for f in erot))
    t0 = time.time()
    print(f"Ollama ({OLLAMA_MODEL}) kirjoittaa analyysiä kierrokselle {data.get('kierros')} …", flush=True)
    for think in (False, None):
        body = dict(model=OLLAMA_MODEL, prompt=prompt, stream=False, options=dict(temperature=0.3, num_predict=800))
        if think is not None: body["think"] = think
        try:
            r = requests.post(f"{OLLAMA_URL}/api/generate", timeout=1800, json=body)
            if r.status_code == 404:
                print(f"HUOM: mallia '{OLLAMA_MODEL}' ei löydy (tarkista OLLAMA_MODEL ja 'ollama list')."); return None
            if r.status_code == 400 and think is not None: continue          # malli ei tue think-asetusta
            r.raise_for_status()
            teksti = re.sub(r"<think>.*?</think>", "", r.json().get("response", ""), flags=re.S).strip()
            if teksti:
                print(f"  valmis {time.time() - t0:.0f} s, {len(teksti.split())} sanaa")
                vieraat = tarkista_luvut(teksti, "\n".join(yleis + erot))
                if vieraat: print(f"  VAROITUS: tekstissä lukuja, joita ei ole faktoissa: {', '.join(vieraat)} – tarkista analyysi.")
                return teksti
            print("HUOM: malli palautti tyhjän vastauksen.")
            if think is not None: continue
        except Exception as e:
            print(f"HUOM: Ollama-analyysi epäonnistui ({e}).")
        return None
    return None


# ---------- postaus ----------
VARIANTIT = {
    "A_Elo_TopN": "Elo-malli: 240 todennäköisintä riviä",
    "B_Elo_Peitto": "Elo-malli: 240 arvottua riviä",
    "C_Arvo_Elo": "Elo-malli, alipelatut merkit painotettuina",
    "D_Peli_TopN": "Kansan suosikit: 240 pelatuinta riviä",
    "E_Satunnainen": "Satunnaiset rivit (vertailukohta)",
    "F_Arvoharava_m2_3p4": "Arvoharava −2, 18 riviä",
    "G_Arvoharava_m1_4p4": "Arvoharava −1, 128 riviä",
    "H_EV_kansa": "Odotusarvo: kertoimet ja pelijakauma",
    "I_Markkina_TopN": "Kertoimet: 240 todennäköisintä riviä",
    "J_Suosikkiharava_m1_4p4": "Suosikkiharava −1, 128 riviä",
}
def eur(x): return f"{x:,.2f}".replace(",", " ").replace(".", ",") + " €"

def lue_tulokset(did):
    T = os.path.join(LOKI, "tulokset.csv")
    if not os.path.exists(T): return None
    t = pd.read_csv(T); t = t[t.draw_id == did]
    return None if t.empty else t

def tulos_osio(t):
    if t is None: return ""
    paras = t.sort_values(["paras", "palautus_eur"], ascending=False).iloc[0]
    voitolla = t[t.palautus_eur > 0]
    yht = (f"Paras tulos: **{paras.paras} oikein**, {VARIANTIT.get(paras.variantti, paras.variantti)}. "
           + (f"Voittoja sai {len(voitolla)}/{len(t)} varianttia, yhteensä {eur(voitolla.palautus_eur.sum())}."
              if len(voitolla) else "Yksikään variantti ei saanut voittoa."))
    s = ["## Tulokset", "", f"Oikea rivi: **{' '.join(t.oikea_rivi.iloc[0])}**", "", yht, "",
         '??? note "Näytä kaikki variantit"', "",
         "    | Variantti | Paras | 12 | 11 | 10 | Panos | Palautus |", "    |---|---|---|---|---|---|---|"]
    for r in t.itertuples():
        s.append(f"    | {VARIANTIT.get(r.variantti, r.variantti)} | {r.paras} | {r.n12} | {r.n11} | {r.n10} "
                 f"| {eur(r.panos_eur)} | {eur(r.palautus_eur)} |")
    s += ["", "    *12, 11 ja 10 = rivien määrä, joilla oli niin monta oikein.*"]
    return "\n".join(s) + "\n"


def postaus(did, ai=True, uusi=False):
    k, luk, P, pop, mk, ennakko = lue_kierros(did)
    a = analysoi(k, P, pop, mk)
    a["vertailu"] = pohja_vertailu(did, a["p_pohja"])
    on_ennakko = luk is None
    lahde = ennakko if on_ennakko else luk
    pvm = str(lahde.pvm.iloc[0]); viikko = int(lahde.viikko.iloc[0])
    # ennakolla oma analyysi jokaiselle ennakkopäivälle (esim. ke ja pe), lukitulla oma
    vaihe = f"_ennakko_{dt.datetime.fromisoformat(ennakko.luotu.iloc[0]):%Y%m%d}" if on_ennakko else ""
    teksti, malli = ai_teksti(dict(kierros=did, pvm=pvm, **a), did, uusi, vaihe) if ai else (None, None)
    suljettu = on_ennakko and (dt.date.fromisoformat(pvm) < dt.date.today() or
                               (dt.date.fromisoformat(pvm) == dt.date.today() and dt.datetime.now().hour >= 17))
    if suljettu:
        e = ennakko.iloc[0]
        tila = (f'!!! warning "Kierrosta ei lukittu"\n'
                f"    Ennakko julkaistiin {dt.datetime.fromisoformat(e.luotu):%d.%m. klo %H.%M}, mutta lauantain ajastettu lukitus "
                f"jäi tekemättä. Kierros ei siksi ole mukana tutkimuskokeessa.\n")
    elif on_ennakko:
        e = ennakko.iloc[0]; vaihto = f"{e.pelivaihto_eur:,.0f}".replace(",", " ")
        tila = (f'!!! info "Ennakko {dt.datetime.fromisoformat(e.luotu):%d.%m. klo %H.%M} – ei vielä lukittu"\n'
                f"    Tämä on ennakko. Lopullinen ennuste lukitaan lauantaina, ja postaus päivittyy silloin.\n"
                f"    Pelivaihto ennakon hetkellä oli {vaihto} €, joten pelijakauma voi vielä muuttua."
                f" Kierros sulkeutuu {e.sulkeutuu}.\n")
    elif ennakko is not None:
        e = ennakko.iloc[0]
        tila = (f'!!! success "Lukittu"\n    Ennakko julkaistiin {dt.datetime.fromisoformat(e.luotu):%d.%m. klo %H.%M}. '
                f"Tämä on lauantain lukittu versio.\n")
    else:
        tila = ""
    ai_osio = teksti or ""
    malli_rivi = f"Ingressi: paikallinen kielimalli ({malli}). " if teksti else ""
    otsikon_tila = ""   # täytetään, kun tulokset tiedetään

    tul = lue_tulokset(did)
    oikea = tul.oikea_rivi.iloc[0] if tul is not None else None
    pohja = a["pohja"].split()

    def kolmikko(d, kor):
        palkki = ('<span class="vl-pb">' + "".join(f'<i class="p{m.lower()}" style="width:{100 * d[m]:.0f}%"></i>' for m in "1X2")
                  + "</span>")
        luvut = " · ".join((f"<b>{p100(d[m])}</b>" if m == kor else p100(d[m])) for m in "1X2")
        return f'{palkki}<span class="vl-pn">{luvut}</span>'


    rivit, varmat_osui, varmoja = [], 0, 0
    for i, x in enumerate(a["kohteet"]):
        varma = x["rooli"] == "varma"
        if oikea and varma: varmoja += 1; varmat_osui += oikea[i] in pohja[i]
        kerr = (kolmikko(x['markkina'], x['suosikki']) if x["kertoimet"]
                else '<span class="vl-pn">ei kertoimia' + (" – Elo-malli: " + " · ".join(p100(x['markkina'][m]) for m in "1X2")
                                                           if x.get("elo") else " – merkit tasan") + "</span>")
        rivit.append(f"| {x['kohde']} | {x['ottelu']}{' 🔒' if varma else ''} | {kerr} "
                     f"| {kolmikko(x['peli'], max(x['peli'], key=x['peli'].get))} |")
    otsikko = "| # | Ottelu | Kertoimet % 1·X·2 | Veikkaajat % 1·X·2 |"
    viiva = "|---|---|---|---|"
    oikein_rivi = sum(r == o for r, o in zip(a["rivi"].split(), oikea)) if oikea else None
    otsikon_tila = (f" – tulokset: {varmat_osui}/7 varmaa" if oikea else " – ei lukittu" if suljettu
                    else " – ennakko" if on_ennakko else " – lukittu")
    tulos_yht = (f"\n**Varmat osuivat {varmat_osui}/{varmoja}.** Todennäköisin rivi sai {oikein_rivi}/13 oikein.\n"
                 if oikea else "")
    p_txt = f"{100 * a['p_pohja']:.1f}".replace(".", ",")
    if suljettu:
        lukitus_osio = "## Lukitukset\n\nKierrosta ei lukittu ennen sulkeutumista.\n"
    elif on_ennakko:
        lukitus_osio = "## Lukitukset\n\nEnnusteita ei ole vielä lukittu. Lukitukset ja niiden tarkistussummat lisätään lauantaina.\n"
    else:
        sha = "\n".join(f"    | {r.ryhma} | {dt.datetime.fromisoformat(str(r.lukittu)):%d.%m. klo %H.%M} | `{r.sha256[:16]}…` |" for r in luk.itertuples())
        lukitus_osio = (f"## Lukitukset\n\nEnnusteet lukittiin {dt.datetime.fromisoformat(str(luk.lukittu.iloc[0])):%d.%m.%Y klo %H.%M} "
                        f"ennen kierroksen sulkeutumista.\n\n"
                        f'??? info "Tarkistussummat"\n\n'
                        f"    SHA-256-tiiviste todistaa, ettei lukitustiedostoa ole muutettu jälkikäteen. "
                        f"Lukitustiedostot ovat repossa kansiossa `kappyra/loki`. Analyysiryhmä: {luk.ryhma.iloc[0]}.\n\n"
                        f"    | Variantti | Lukittu | SHA-256 |\n    |---|---|---|\n{sha}\n")

    md = f"""---
date: {pvm}
categories:
  - Kierrokset
slug: kierros-{did}
---

# Lauantaivakio {dt.date.fromisoformat(pvm):%d.%m.%Y}{otsikon_tila}

{tila}
{tietopalkki(a, luk, ennakko, oikea, varmat_osui)}

{ai_osio}

<!-- more -->

## Kierros lyhyesti

{kooste(a)}

## Rivi ja järjestelmäpohja

{kuponki(a, oikea)}
{tulos_yht}
Rivi = todennäköisin rivi. Pohjassa on 7 varmaa (kehystetty) ja 6 avointa kohdetta, yhteensä {a['pohja_rivit']} riviä.

## Kohteet

{otsikko}
{viiva}
{chr(10).join(rivit)}

🔒 = varma. Palkki ja luvut järjestyksessä 1 · X · 2, lihavoitu luku on todennäköisin merkki.

{mallit_osio(did, oikea, tul, a) if not on_ennakko else ""}
{tulos_osio(tul)}
{lukitus_osio}
---
*{malli_rivi}Vakiolabra on kokeellinen tutkimusprojekti, ei voittava pelimenetelmä. Rahapelit ovat aina tappiollisia
pitkällä aikavälillä. Pelaa vain viihteeksi ja summilla, joihin sinulla on varaa. Apua: Peluuri, 0800 100 101.*
"""
    os.makedirs(POSTS, exist_ok=True)
    fn = os.path.join(POSTS, f"{pvm}-kierros-{did}.md")
    with open(fn, "w", encoding="utf-8") as f: f.write(md)
    print(f"Postaus kirjoitettu: {fn}" + ("" if teksti else "  (ilman sanallista analyysiä)"))
    tila_lyhyt = ("Tulokset" if oikea else "Ei lukittu" if suljettu else "Ennakko" if on_ennakko else "Lukittu")
    return dict(did=did, pvm=pvm, viikko=viikko, tiedosto=os.path.basename(fn), tila=tila_lyhyt, teksti=teksti,
                a=a, oikea=oikea, tulos_yht=tulos_yht.strip(), sulkeutuu=(ennakko.sulkeutuu.iloc[0] if ennakko is not None else None))


# ---------- etusivu, tulokset ja menetelmät ----------
DOCS = os.path.join(BASE, "docs")

def etusivu(info):
    d = info
    pv = dt.date.fromisoformat(d["pvm"])
    merkki = {"Ennakko": "🕑 Ennakko – ei vielä lukittu", "Lukittu": "🔒 Lukittu", "Tulokset": "✅ Tulokset valmiina",
              "Ei lukittu": "⚠️ Kierrosta ei lukittu"}[d["tila"]]
    osat = [f"# Vakiolabra", "", "**Paikallisen tekoälyn Vakio-analyysit, lukittuna ennen peliä.**", "",
            f"## Tämän viikon kierros: Lauantaivakio {pv:%d.%m.%Y}", "", f"**{merkki}**"
            + (f" · sulkeutuu {d['sulkeutuu']}" if d["tila"] == "Ennakko" and d["sulkeutuu"] else ""), ""]
    if d["teksti"]: osat += [d["teksti"], ""]
    osat += [kooste(d["a"]), "", kuponki(d["a"], d["oikea"]), ""]
    if d["oikea"]: osat += [f"Oikea rivi: **{' '.join(d['oikea'])}**. {d['tulos_yht'].replace('**', '')}", ""]
    osat += [f"[Koko kierros →](blog/posts/{d['tiedosto']}){{ .md-button .md-button--primary }} "
             f"[Kaikki tulokset →](tulokset.md){{ .md-button }} [Miten tämä toimii? →](menetelmat.md){{ .md-button }}", "",
             "---", "",
             "Joka viikko tänne julkaistaan Lauantaivakion kohteet, kertoimista lasketut todennäköisyydet ja veikkaajien "
             "pelijakauma: ensin ennakko keskiviikkona ja perjantaina, sitten lauantaina ennen peliä lukittu ennuste ja "
             "sunnuntaina tulokset. Huonot tulokset julkaistaan siinä missä hyvätkin.", "",
             '!!! note "Tutkimuskoe, ei vinkkipalvelu"',
             "    Vakiolabra ei ole voittava pelimenetelmä. Rahapelit ovat pitkällä aikavälillä aina tappiollisia.", ""]
    with open(os.path.join(DOCS, "index.md"), "w", encoding="utf-8") as f: f.write("\n".join(osat))


KAAVIO = [("I_Markkina_TopN", "#257de0", "#338ced"), ("A_Elo_TopN", "#f47230", "#e76624"),
          ("D_Peli_TopN", "#00b894", "#00a888"), ("G_Arvoharava_m1_4p4", "#f2a600", "#d28e05"),
          ("E_Satunnainen", "#ee7fac", "#e24d8b")]

def kaavio_svg(t):
    """Kumulatiivinen netto (palautus − panos) kierroksittain viidelle päävariantille. Pelkkää SVG:tä."""
    kierr = sorted(t.draw_id.unique())
    if len(kierr) < 2: return ""
    W, H, ml, mr, mt, mb = 760, 300, 56, 170, 16, 36
    sarjat = {}
    for v, _, _ in KAAVIO:
        tv = t[t.variantti == v].groupby("draw_id")[["palautus_eur", "panos_eur"]].sum()
        if tv.empty: continue
        y, kum = [], 0.0
        for k in kierr:                       # puuttuva kierros = variantti ei ollut mukana (ei lukittu): ei pistettä
            if k in tv.index: kum += float(tv.loc[k, "palautus_eur"] - tv.loc[k, "panos_eur"]); y.append(kum)
            else: y.append(None)
        sarjat[v] = y
    if not sarjat: return ""
    kaikki = [x for v in sarjat.values() for x in v if x is not None]
    ymin, ymax = min(kaikki), max(kaikki)
    ymin, ymax = min(ymin, 0), max(ymax, 0)
    if ymax - ymin < 1: ymax += 1
    X = lambda i: ml + i * (W - ml - mr) / (len(kierr) - 1)
    Y = lambda v: mt + (ymax - v) * (H - mt - mb) / (ymax - ymin)
    o = [f'<svg viewBox="0 0 {W} {H}" role="img" aria-label="Kumulatiivinen netto kierroksittain" '
         f'style="width:100%;max-width:{W}px;height:auto;font:12px sans-serif">',
         "<style>.vl-txt{fill:currentColor}.vl-ax{stroke:currentColor;opacity:.25}.vl-0{stroke:currentColor;opacity:.6}"]
    for i, (v, c, cd) in enumerate(KAAVIO):
        o.append(f".vl-s{i}{{stroke:{c};fill:{c}}}[data-md-color-scheme=slate] .vl-s{i}{{stroke:{cd};fill:{cd}}}")
    o.append("</style>")
    # vaakaviivat
    step = max(1, round((ymax - ymin) / 4 / 50) * 50) or 1
    g = (int(ymin // step)) * step
    while g <= ymax:
        o.append(f'<line class="vl-ax" x1="{ml}" x2="{W - mr}" y1="{Y(g):.1f}" y2="{Y(g):.1f}" stroke-width="1"/>')
        o.append(f'<text class="vl-txt" x="{ml - 6}" y="{Y(g) + 4:.1f}" text-anchor="end">{g:+.0f} €</text>')
        g += step
    o.append(f'<line class="vl-0" x1="{ml}" x2="{W - mr}" y1="{Y(0):.1f}" y2="{Y(0):.1f}" stroke-width="1"/>')
    for i, k in enumerate(kierr):
        if len(kierr) <= 12 or i % 2 == 0:
            o.append(f'<text class="vl-txt" x="{X(i):.1f}" y="{H - 12}" text-anchor="middle" opacity=".7">{k}</text>')
    loput = []
    for i, (v, c, cd) in enumerate(KAAVIO):
        if v not in sarjat: continue
        y = sarjat[v]; idx = [j for j, val in enumerate(y) if val is not None]
        pts = " ".join(f"{X(j):.1f},{Y(y[j]):.1f}" for j in idx)
        o.append(f'<polyline class="vl-s{i}" points="{pts}" fill="none" stroke-width="2" stroke-linejoin="round" style="fill:none"/>')
        for j in idx:
            o.append(f'<circle class="vl-s{i}" cx="{X(j):.1f}" cy="{Y(y[j]):.1f}" r="4"><title>{VARIANTIT[v]}, kierros {kierr[j]}: {y[j]:+.2f} €</title></circle>')
        loput.append([Y(y[idx[-1]]), i, v, y[idx[-1]], len(idx)])
    loput.sort()
    for n in range(1, len(loput)):                      # päätenimien lomitus, ettei teksti mene päällekkäin
        if loput[n][0] - loput[n - 1][0] < 15: loput[n][0] = loput[n - 1][0] + 15
    for yy, i, v, val, n in loput:
        lyh = {"I_Markkina_TopN": "Kertoimet", "A_Elo_TopN": "Elo-malli", "D_Peli_TopN": "Kansan suosikit",
               "G_Arvoharava_m1_4p4": "Arvoharava −1", "E_Satunnainen": "Satunnainen"}[v]
        o.append(f'<circle class="vl-s{i}" cx="{W - mr + 10}" cy="{yy - 4:.1f}" r="4"/>'
                 f'<text class="vl-txt" x="{W - mr + 18}" y="{yy:.1f}">{lyh} {val:+.0f} € ({n})</text>')
    o.append("</svg>")
    # div on lohkoelementti, joten Markdown jättää SVG:n koskematta; yksi rivi ilman tyhjiä rivejä
    return '<div class="vl-kaavio">' + "".join(o) + "</div>"


def tulokset_sivu():
    T = os.path.join(LOKI, "tulokset.csv"); L = os.path.join(LOKI, "lukitukset.csv")
    osat = ["# Tulokset", ""]
    if not os.path.exists(T):
        osat.append("Tuloksia ei ole vielä.")
    else:
        t = pd.read_csv(T)
        luk = pd.read_csv(L) if os.path.exists(L) else pd.DataFrame(columns=["draw_id", "ryhma"])
        paa = set(luk[luk.ryhma == "pääanalyysi"].draw_id)
        n_paa = len(paa & set(t.draw_id))
        osat += [f"Tuloksia on {t.draw_id.nunique()} kierrokselta, joista **{n_paa} kuuluu pääanalyysiin** "
                 "(kaikki 13 kohdetta Valioliigasta tai Championshipistä).", "",
                 '!!! warning "Liian aikaista johtopäätöksille"',
                 "    Tutkimuksen protokollan mukaan tuloksia arvioidaan aikaisintaan 20 pääanalyysikierroksen jälkeen. "
                 "Siihen asti yksittäinen 12 oikein voi kääntää minkä tahansa variantin voitolle.", "",
                 "## Kehitys", "", "Kumulatiivinen netto (palautus miinus panos) viidellä päävariantilla. Suluissa kierrosten määrä: "
                 "Kertoimet-variantti lukitaan lauantai-iltapäivänä, ja se puuttuu kierroksilta, joilla tuo lukitus jäi tekemättä.", "",
                 kaavio_svg(t), ""]
        def taulu(df):
            g = df.groupby("variantti").agg(k=("draw_id", "nunique"), panos=("panos_eur", "sum"), pal=("palautus_eur", "sum"),
                                             paras=("paras", "max"), n12=("n12", "sum"))
            g["pct"] = 100 * g.pal / g.panos
            r = ["| Variantti | Kierroksia | Panos | Palautus | Palautus % | Paras | 12 oikein |", "|---|---|---|---|---|---|---|"]
            for v, x in g.sort_values("pct", ascending=False).iterrows():
                r.append(f"| {VARIANTIT.get(v, v)} | {int(x.k)} | {eur(x.panos)} | {eur(x.pal)} | {x.pct:.0f} % | {int(x.paras)} | {int(x.n12)} |")
            return "\n".join(r)
        osat += ["## Kaikki kierrokset", "", taulu(t), ""]
        if n_paa: osat += ["## Pääanalyysi", "", taulu(t[t.draw_id.isin(paa)]), ""]
        osat += ["Mitä variantit tarkoittavat? Katso [Menetelmät](menetelmat.md).", "", "## Kierrokset", "",
                 "| Kierros | Oikea rivi | Paras tulos |", "|---|---|---|"]
        pv = dict(zip(luk.draw_id, luk.pvm)) if "pvm" in luk else {}
        for k in sorted(t.draw_id.unique(), reverse=True):
            tk = t[t.draw_id == k]; b = tk.sort_values(["paras", "palautus_eur"], ascending=False).iloc[0]
            p = pv.get(k); post = f"{p}-kierros-{k}.md" if p else None
            nimi = f"[{dt.date.fromisoformat(p):%d.%m.%Y}](blog/posts/{post})" if post and os.path.exists(os.path.join(POSTS, post)) else str(k)
            osat.append(f"| {nimi} | {' '.join(tk.oikea_rivi.iloc[0])} | {int(b.paras)} oikein, {VARIANTIT.get(b.variantti, b.variantti)} |")
    with open(os.path.join(DOCS, "tulokset.md"), "w", encoding="utf-8") as f: f.write("\n".join(osat) + "\n")


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    tiedostot = os.listdir(LOKI) if os.path.isdir(LOKI) else []
    kaikki_ids = sorted({int(re.match(r"(?:kohteet|ennakko)_(\d+)\.csv$", f).group(1)) for f in tiedostot
                         if re.match(r"(?:kohteet|ennakko)_(\d+)\.csv$", f)})
    if not kaikki_ids: raise SystemExit("data-kansiossa ei ole kohteet- tai ennakkotiedostoja.")
    if args and args[0] == "kaikki": ids = kaikki_ids
    else: ids = [int(args[0]) if args else kaikki_ids[-1]]
    ai, uusi = "--ei-ai" not in sys.argv, "--uusi-ai" in sys.argv
    tiedot = {did: postaus(int(did), ai=ai, uusi=uusi) for did in ids}
    uusin = kaikki_ids[-1]
    if uusin not in tiedot: tiedot[uusin] = postaus(uusin, ai=ai)
    etusivu(tiedot[uusin]); tulokset_sivu()
    print("Etusivu ja tulossivu päivitetty.")
