# Tietoa

## Mistä kaikki alkoi: käppyrä

Käppyrä alkoi ruutupaperilla. Jokaiselle Vakio-kohteelle piirrettiin oma viiva kierros kierrokselta:
1 nostaa viivaa, X pitää sen suorana ja 2 laskee. Ajatus oli, että viivoista alkaa erottua kuvioita,
joista voisi päätellä seuraavan merkin.

Käppyräteoria testattiin myöhemmin satojen kierrosten historialla, eikä kuvioista löytynyt ennustavaa voimaa.
Vakiolabra on jatkoa samalle kysymykselle: voiko Vakion rivejä ennustaa, ja jos voi, millä?
Samalla se on koe siitä, mihin omalla koneella pyörivä kielimalli pystyy.

## Miten koe toimii

1. **Lauantaina ennen pelin sulkeutumista** ennusteet lukitaan. Lukitustiedostosta lasketaan SHA-256-tiiviste,
   joka julkaistaan postauksessa. Tiiviste todistaa, ettei ennusteita ole muutettu jälkikäteen.
2. **Paikallinen kielimalli** kirjoittaa kierroksesta lyhyen analyysin. Malli saa vain kierroksen datan;
   kaikki postauksen luvut tulevat suoraan koodista, eivät mallilta.
3. **Sunnuntaina** postaukseen lisätään oikea rivi ja jokaisen variantin osumat.

## Rajoitukset

- Kyse on kokeesta. Tuloksista ei voi tehdä johtopäätöksiä ennen kuin kierroksia on kertynyt riittävästi.
- Tekoälyn kirjoittama analyysi voi sisältää virheitä tai kömpelöä suomea. Sekin on osa koetta.

## Vastuullisesti

Rahapelit ovat aina tappiollisia pitkällä aikavälillä. Pelaa vain viihteeksi ja summilla, joihin sinulla on varaa.
Jos pelaaminen huolestuttaa, apua saa Peluurista: **0800 100 101** ja [peluuri.fi](https://www.peluuri.fi).
