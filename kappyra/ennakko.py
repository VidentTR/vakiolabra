"""
Vakiolabra – perjantain ennakko. Kopioi tämä tiedosto samaan kansioon kuin kappyra.py.

  python ennakko.py      -> tallentaa avoimen Lauantaivakion kohteet, kertoimet ja peliprosentit
                            tiedostoon loki/ennakko_<kierros>.csv

Ennakko EI ole lukitus eikä kuulu tutkimuskokeeseen: se ei kirjoita lukitukset.csv:hen eikä muuta mitään
kappyra.py:n tiedostoja. Varsinaiset ennusteet lukitaan lauantaina tavalliseen tapaan (lukitse, lukitse_h).
"""
import os, datetime as dt
import pandas as pd
import kappyra as K          # kappyra.py:n funktiot; tiedoston pääohjelma ei käynnisty importissa


def ennakko():
    d, P, lahde, close = K.nykyiset_tn()
    did = d["id"]
    if pd.Timestamp.now(tz="Europe/Helsinki") >= close: raise SystemExit("Kierros on jo sulkeutunut.")
    pop, vaihto, _ = K.peliprosentit(did)
    rivit = []
    for i, w in enumerate(d["rows"]):
        rivit.append(dict(kohde=i + 1, koti=w["outcome"]["home"]["name"], vieras=w["outcome"]["away"]["name"],
                          markkina=lahde[i] == "kerroin", lahde=lahde[i],
                          mk1=P[i, 0], mkX=P[i, 1], mk2=P[i, 2], peli1=pop[i, 0], peliX=pop[i, 1], peli2=pop[i, 2],
                          draw_id=did, pvm=str(close.date()), viikko=close.isocalendar()[1],
                          sulkeutuu=close.strftime("%d.%m. klo %H.%M"),
                          luotu=dt.datetime.now().isoformat(timespec="minutes"), pelivaihto_eur=(vaihto or 0) / 100))
    fn = os.path.join(K.LOKI, f"ennakko_{did}.csv")
    pd.DataFrame(rivit).to_csv(fn, index=False)
    K.log(f"Ennakko tallennettu: {fn} (kertoimet {sum(x == 'kerroin' for x in lahde)}/13, pelivaihto {(vaihto or 0) / 100:,.0f} €)")


if __name__ == "__main__":
    ennakko()
