# Vakiolabra

Vakio-ennusteiden avoin koe. Lauantaina lukitut ennusteet ja paikallisen kielimallin kirjoittama analyysi,
sunnuntaina tulokset. Sivu: https://videnttr.github.io/vakiolabra/

## Rakenne

| Polku | Sisältö |
|---|---|
| `data/` | lukitukset, kohteet ja tulokset (kopio `kappyra.py`:n loki-kansiosta) |
| `data/analyysi/` | kielimallin kirjoittamat analyysit, yksi tiedosto per kierros |
| `docs/` | sivuston sisältö (MkDocs Material) |
| `julkaisu.py` | tekee postaukset `data/`-kansiosta |
| `skriptit/vie_data.cmd` | kone A: vie uusimman datan GitHubiin |
| `skriptit/julkaise.cmd` | kone B: hakee datan, ajaa kielimallin ja julkaisee postaukset |

## Kulku

```
Kone A: kappyra.py lukitse_h / tulokset  ->  vie_data.cmd  ->  GitHub
Kone B: julkaise.cmd  ->  git pull  ->  julkaisu.py (Ollama)  ->  git push  ->  GitHub Actions  ->  sivu
```

## Paikallinen esikatselu

```
pip install -r requirements-sivu.txt
mkdocs serve
```
