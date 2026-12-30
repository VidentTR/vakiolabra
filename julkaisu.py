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
    l.append(f"- **Kaikki {len(var)} varmaa osuvat:** {pp} %")
    erot = []
    for x in K:
        if not x["kertoimet"]: continue
        for m in "1X2":
            d = 100 * (x["peli"][m] - x["markkina"][m])
            if abs(d) >= 4: erot.append((abs(d), x, m, d))
    erot.sort(key=lambda e: -e[0])
    if erot:
        t = ["", "**Veikkaajat vs. kertoimet** – suurimmat poikkeamat", "",
             "| Kohde | Merkki | Veikkaajat | Kertoimet | Ero |", "|---|---|---|---|---|"]
        for _, x, m, d in erot[:5]:
            t.append(f"| {x['kohde']}. {x['ottelu']} | {m} | {p100(x['peli'][m])} % | {p100(x['markkina'][m])} % | {d:+.0f} %-yks. |")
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

    tul = lue_tulokset(did)
    oikea = tul.oikea_rivi.iloc[0] if tul is not None else None
    pohja = a["pohja"].split()

    def kolmikko(d, kor):
        return " · ".join((f"**{p100(d[m])}**" if m == kor else p100(d[m])) for m in "1X2")

    rivit, varmat_osui, varmoja = [], 0, 0
    for i, x in enumerate(a["kohteet"]):
        varma = x["rooli"] == "varma"
        merkit = f"**{pohja[i]}** 🔒" if varma else pohja[i]
        rivi = (f"| {x['kohde']} | {x['ottelu']} | {kolmikko(x['markkina'], x['suosikki'])} "
                f"| {kolmikko(x['peli'], max(x['peli'], key=x['peli'].get))} | {merkit} |")
        if oikea:
            o = oikea[i]; osui = o in pohja[i]
            if varma: varmoja += 1; varmat_osui += osui
            rivi += f" {o} {'✅' if osui else '❌'} |" if varma else f" {o} |"
        rivit.append(rivi)
    otsikko = "| # | Ottelu | Kertoimet % (1 · X · 2) | Veikkaajat % (1 · X · 2) | Pohja |"
    viiva = "|---|---|---|---|---|"
    if oikea: otsikko += " Tulos |"; viiva += "---|"
    oikein_rivi = sum(r == o for r, o in zip(a["rivi"].split(), oikea)) if oikea else None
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

# Lauantaivakio, viikko {viikko} ({dt.date.fromisoformat(pvm):%d.%m.%Y})

{tila}
{ai_osio}

<!-- more -->

## Kierros lyhyesti

{kooste(a)}

## Kohteet

{otsikko}
{viiva}
{chr(10).join(rivit)}
{tulos_yht}
🔒 = varma. Lihavoitu luku on todennäköisin merkki.

**Todennäköisin rivi:** {a['rivi']}

**Järjestelmäpohja** (7 varmaa + 6 avointa, {a['pohja_rivit']} riviä): {a['pohja']}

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
    return fn


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    tiedostot = os.listdir(LOKI) if os.path.isdir(LOKI) else []
    kaikki_ids = sorted({int(re.match(r"(?:kohteet|ennakko)_(\d+)\.csv$", f).group(1)) for f in tiedostot
                         if re.match(r"(?:kohteet|ennakko)_(\d+)\.csv$", f)})
    if not kaikki_ids: raise SystemExit("data-kansiossa ei ole kohteet- tai ennakkotiedostoja.")
    if args and args[0] == "kaikki": ids = kaikki_ids
    else: ids = [int(args[0]) if args else kaikki_ids[-1]]
    for did in ids:
        postaus(int(did), ai="--ei-ai" not in sys.argv, uusi="--uusi-ai" in sys.argv)
