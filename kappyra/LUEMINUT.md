# Käppyräteoria – ajastettu viikkoseuranta

Skripti kirjaa joka viikko viiden lukitun variantin rivit Lauantaivakioon ennen sulkeutumista
ja laskee seuraavana päivänä osumat ja todellisen voitonjaon mukaiset eurot. Se ei pelaa mitään.

## Asennus (kerran)
1. Asenna Python 3.10+ ja aja kansiossa: `pip install -r requirements.txt` (sisältää nyt myös statsmodels-kirjaston Dixon–Coles-mallia varten)
2. Pura kansio esim. `C:\kappyra\`
3. Testaa käsin: `python kappyra.py yhteenveto`

## Ajastus Windowsissa (Tehtävien ajoitus)
Aja komentokehotteessa (polku omaksi):

    schtasks /Create /SC WEEKLY /D SAT /ST 12:00 /TN "Kappyra lukitse" /TR "C:\kappyra\lukitse.bat"
    schtasks /Create /SC WEEKLY /D SAT /ST 16:35 /TN "Kappyra H" /TR "C:\kappyra\lukitse_h.bat"
    schtasks /Create /SC WEEKLY /D SUN /ST 10:00 /TN "Kappyra tulokset" /TR "C:\kappyra\tulokset.bat"

Avaa sen jälkeen Tehtävien ajoitus -> tehtävän ominaisuudet -> Asetukset ja ruksaa
"Suorita tehtävä mahdollisimman pian, jos ajoitettu käynnistys ohitettiin". Kone on oltava päällä
lauantaina ennen klo 16.58, muuten sen viikon lukitus jää väliin (tulokset-ajo hakee kaikki rästit).

## macOS / Linux (cron)
    0 12 * * 6  cd ~/kappyra && python3 kappyra.py lukitse  >> loki/ajoloki.txt 2>&1
    35 16 * * 6 cd ~/kappyra && python3 kappyra.py lukitse_h >> loki/ajoloki.txt 2>&1
    0 10 * * 0  cd ~/kappyra && python3 kappyra.py tulokset >> loki/ajoloki.txt 2>&1

## Tiedostot
- `loki/lukitukset.csv` – jokainen lukitus, SHA256-tarkiste, Elo-datan päivämäärä, ryhmä
- `loki/lukitus_<id>.csv` – lukitut rivit (älä muokkaa, tarkiste paljastaa muutoksen)
- `loki/kohteet_<id>.csv` – Elo-todennäköisyydet ja peliprosentit lukitushetkellä
- `loki/tulokset.csv` – osumat ja eurot variantti kerrallaan
- `loki/ajoloki.txt` – ajojen tulosteet ja varoitukset

## Huomioita
- Tulosdata päivittyy football-data.co.uk:n CSV-tiedostoista. Jos uusia joukkuenimiä ilmestyy,
  ajoloki varoittaa ja nimi lisätään `FD_MAP`-sanakirjaan. Kauden vaihtuessa päivitä `KAUSI` ja `FD_KAUSI`.
- Veikkauksen rajapinnat (avoimet kierrokset, peliprosentit, tulokset) on tarkistettu 31.10.2026.
- Säännöt: PROTOKOLLA.md. v2 lisäsi arvoharavat F (−2 3+4, 4,50 €) ja G (−1 4+4, 32 €) sekä markkinakertoimet (football-data fixtures.csv). Arviointi aikaisintaan 20 pääanalyysikierroksen jälkeen.

- v3: variantti H lukitaan klo 16.35 omalla ajastuksellaan (kansan malli, takuupotti, tuoreet kertoimet ja peliprosentit).

## Rivien pelaaminen Veikkaukseen (pelaa.py)
Veikkauksen virallinen pelirobottirajapinta. Hyväksy ensin Veikkauksen pelirobottien lisenssiehdot:
https://github.com/VeikkausOy/sport-games-robot/wiki/Lisenssisopimus

    python pelaa.py loki/lukitus_H_<id>.csv           # vain tarkistus, ei veloitusta
    python pelaa.py loki/lukitus_H_<id>.csv --pelaa   # tarkistus + vahvistus + pelaaminen

Turvarajat: oletuksena vain tarkistus; oikea peli vaatii --pelaa-lipun ja summan kirjoittamisen vahvistukseksi;
enimmäissumma 60 € (--max); muokattuja tai jo pelattuja tiedostoja ei pelata; suodatettuja kierroksia ei pelata
ilman --ohita-suodatin; salasanaa ei tallenneta. Pelatut kirjataan tiedostoon loki/pelatut.csv.
Veikkauksen omat pelirajat ovat aina voimassa.

## Tuoreet kertoimet (The Odds API)
1. Hae ilmainen avain: https://the-odds-api.com (ilmaistaso 500 krediittiä/kk; skripti käyttää noin 70/kk, kun mukana on myös League One ja Two).
2. Tallenna avain kerran komentokehotteessa:  `setx ODDS_API_KEY "oma-avain"`  ja avaa uusi pääte.
3. Ajastetut tehtävät käyttävät avainta automaattisesti. Ilman avainta skripti käyttää perjantain kertoimia (football-data).
Lokissa näkyy jokaisella lukituksella kertoimien lähde, päivitysaika ja jäljellä olevat krediitit.

## Porukkapelin valinta
- Lauantaina klo 12 lukituksen yhteydessä ajolokiin tulostuu PORUKAN TARKISTUSLISTA: 7 varmaksi sopivaa
  (vahvimmat suosikit) ja 6 avointa kohdetta todennäköisyyksineen.
- Tarkistuslistan saa milloin tahansa:      py kappyra.py porukka
- Porukan merkkien arviointi:               py kappyra.py porukka 1 1X 1X2 2 X 1 12 1 1X2 1 1X2 1 1
  (13 kohdetta järjestyksessä). Tulos: kunkin kohteen kattavuus, todennäköisyys että kaikki merkit osuvat
  verrattuna ihannerakenteeseen, sekä varoitukset heikoista varmoista.
- Jokainen ajo käyttää 4 The Odds API -krediittiä.

## Veikkauksen porukkapelien vertailu
    py kappyra.py porukat        (tai: py kappyra.py porukat 30  -> näyttää 30 parasta)
Hakee kaikki myynnissä olevat Lauantaivakion porukat (pelaajaporukat) Veikkauksen sivun omasta rajapinnasta,
arvioi jokaisen merkit mallilla ja järjestää ne: täysosuman todennäköisyys per käytetty euro, painotettuna
testien tuloksilla (täysjärjestelmä > −1 > −2 > −3) ja rangaistuna heikoista tai vääristä varmoista.
Täysi lista tallentuu tiedostoon loki/porukat_<kierros>.csv. Mitään ei osteta.

## Pitkävedon ylikertoimet
    py kappyra.py ylikertoimet            -> Englannin 4 sarjaa, raja +3 %
    py kappyra.py ylikertoimet 5 laaja    -> raja +5 %, mukana myös Euroopan pääsarjat ja eurocupit (enemmän krediittejä)
Tulostaa jokaiselle ottelulle reilun kertoimen (Pinnaclen marginaaliton) ja rajan, jonka Veikkauksen kertoimen pitää
ylittää, jotta veto on ylikerroin. Vertaa Veikkauksen Pitkävedon kertoimia rajoihin itse.
    py kappyra.py veto 12 X 3.60 5        -> kirjaa vedon (nro listasta, merkki, Veikkauksen kerroin, panos)
    py kappyra.py vedot                   -> lyödyt vedot, odotettu ja toteutunut tuotto (merkitse tulos loki\vedot.csv: voitto/tappio)
Krediitit: 1 per sarja (Englanti 4, laaja 12).
