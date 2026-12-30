# Menetelmät

Tällä sivulla selitetään, mitä postausten taulukot ja variantit tarkoittavat.

## Peruskäsitteet

**Kertoimet.** Vedonvälittäjien kertoimista lasketaan, kuinka todennäköinen kukin merkki (1, X tai 2) on.
Kertoimiin sisältyvä välittäjän kate poistetaan, jolloin kolmen merkin todennäköisyydet ovat yhteensä 100 %.
Kertoimet ovat yleensä paras yksittäinen arvio, koska niihin on hinnoiteltu kaikki julkinen tieto, kuten
loukkaantumiset ja kokoonpanot.

**Veikkaajat eli pelijakauma.** Veikkauksen julkaisema tieto siitä, kuinka suuri osa pelatuista riveistä on
pelannut kutakin merkkiä. Se kertoo, mitä Vakion pelaajat uskovat, ei sitä, mitä todennäköisesti tapahtuu.

**Veikkaajat vs. kertoimet.** Kun veikkaajat pelaavat merkkiä selvästi enemmän kuin kertoimet antavat aihetta,
merkki on *ylipelattu*: jos se osuu, voitto jaetaan useamman kesken. Alipelattu merkki osuu harvemmin,
mutta osuessaan se maksaa paremmin.

**Varma ja avoin kohde.** Järjestelmäpohjassa seitsemän todennäköisintä kohdetta pelataan yhdellä merkillä
(varma, 🔒), ja loput kuusi kaikilla kolmella merkillä (avoin). Pohjassa on silloin 3⁶ = 729 riviä.

**Harava.** Järjestelmä, jossa täysjärjestelmästä pelataan vain osa riveistä. Rivit on valittu niin, että tulos
on taattu tietyllä varauksella: **−1-harava** takaa vähintään 12 oikein ja **−2-harava** vähintään 11 oikein,
jos kaikki pohjan merkit osuvat. Täysosumaa harava ei takaa, mutta se on paljon halvempi kuin täysjärjestelmä.
Vakiolabra käyttää Veikkauksen haravaoppaan virallisia haravarivejä.

**Elo-malli.** Shakista tuttu vahvuusluku, jossa jokaisella joukkueella on luku, joka nousee voitoista ja laskee
tappioista. Isompi maaliero muuttaa lukua enemmän, ja kotijoukkue saa pienen edun. Lukujen erosta lasketaan
1X2-todennäköisyydet. Elo-malli käyttää pelkkiä tuloksia, joten se on kertoimia karkeampi, mutta täysin
riippumaton vedonvälittäjistä. Malli on rakennettu vain Valioliigan ja Championshipin otteluille.

**Arvopainotus.** Mallin todennäköisyyttä korotetaan merkeille, joita veikkaajat pelaavat vähemmän kuin malli
antaa aihetta, ja lasketaan ylipelatuille. Tavoite on rivi, joka osuessaan jaetaan harvemman kesken.

## Variantit

Jokainen variantti on lukittu etukäteen ennen tutkimuksen alkua, eikä niitä muuteta tulosten perusteella.
Panos on laskennallinen (0,25 € rivi). Vakiolabra ei pelaa mitään, se vain kirjaa.

| Variantti | Rivejä | Mitä se tekee |
|---|---|---|
| Elo-malli: 240 todennäköisintä riviä | 240 | Elo-mallin mukaan todennäköisimmät rivit |
| Elo-malli: 240 arvottua riviä | 240 | Rivit arvotaan Elo-mallin todennäköisyyksillä, jolloin ne hajautuvat enemmän |
| Elo-malli, alipelatut merkit painotettuina | 240 | Elo-malli ja arvopainotus |
| Kansan suosikit: 240 pelatuinta riviä | 240 | Rivit, joita veikkaajat pelaavat eniten |
| Satunnaiset rivit (vertailukohta) | 240 | Täysin sattumanvaraiset rivit. Jos menetelmä ei voita tätä, se ei toimi. |
| Arvoharava −2, 18 riviä | 18 | Kertoimet ja arvopainotus, 3 tuplaa ja 4 triplaa −2-haravana |
| Arvoharava −1, 128 riviä | 128 | Kertoimet ja arvopainotus, 4 tuplaa ja 4 triplaa −1-haravana |
| Odotusarvo: kertoimet ja pelijakauma | 240 | Rivit, joiden odotettu voitto on suurin, kun huomioidaan sekä osumatodennäköisyys että se, kuinka moni muu pelaa saman rivin |
| Kertoimet: 240 todennäköisintä riviä | 240 | Kertoimien mukaan todennäköisimmät rivit |
| Suosikkiharava −1, 128 riviä | 128 | Kertoimien suosikit ilman arvopainotusta, 4 tuplaa ja 4 triplaa −1-haravana |

Kolme viimeistä lukitaan lauantaina klo 16 jälkeen, jolloin kertoimet ja pelijakauma ovat tuoreimmillaan.

## Analyysiryhmät

- **Pääanalyysi:** kaikki 13 kohdetta ovat Valioliigasta tai Championshipistä. Vain nämä kierrokset ratkaisevat,
  toimiiko menetelmä.
- **Sekasarja:** mukana on myös alempien sarjojen otteluita, joihin Elo-mallilla ei ole dataa.
- **Ei Englanti:** esimerkiksi kesän kotimaiset kierrokset.

## Lukitus

Jokainen ennuste lukitaan ennen kierroksen sulkeutumista. Lukitustiedostosta lasketaan SHA-256-tiiviste, joka
julkaistaan postauksessa. Tiiviste muuttuisi, jos tiedostoon koskettaisiin jälkikäteen, joten kuka tahansa voi
tarkistaa, ettei ennusteita ole muokattu tulosten jälkeen. Lukitustiedostot ovat repossa kansiossa
[`kappyra/loki`](https://github.com/VidentTR/vakiolabra/tree/main/kappyra/loki).

## Tekoälyn ingressi

Postausten alussa oleva lyhyt teksti on omalla koneella pyörivän kielimallin kirjoittama. Malli saa vain koodin
laskemat faktat, eikä se keksi lukuja tai taustatietoja. Luvut tulevat aina suoraan datasta.
