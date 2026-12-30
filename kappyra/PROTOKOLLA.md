# Käppyräteoria – ennakkoon lukittu seurantakoe (lukittu 31.10.2026)

Variantit (ei muutoksia ilman uutta versionumeroa ja uutta seurantajaksoa):
- A Elo K20 Top-N 240 riviä
- B Elo Peitto 240 riviä (otanta Elo-todennäköisyyksistä, siemen = viikko)
- C Arvo-Elo Top-N 240 riviä, q ~ p_elo * (p_elo/peli%)^0.5
- D Peliprosentit Top-N 240 riviä (vertailu)
- E Satunnainen 240 riviä (vertailu)

Säännöt:
1. Rivit muodostetaan ja tallennetaan (SHA256) ennen kierroksen sulkeutumista.
2. Vain Valioliiga + Championship -kierrokset. Sekasarjakierrokset kirjataan erikseen, ei pääanalyysiin.
3. Jos Elon tulosdata on yli 7 päivää vanhaa, kierros raportoidaan erikseen "vanhentunut data" -ryhmässä.
4. Mittarit: paras osuma, rivejä >=10/11/12/13, myöhemmin voitonjaoista ROI (tuntematon = avoin).
6. Tulosdatan lähteet: openfootball/england (20.9.2026 asti) + vavel.com tulossivut (9.10.–30.10.2026), päivitetään ennen jokaista lukitusta.
5. Arviointi aikaisintaan 20 pääanalyysikierroksen jälkeen. Ei välitarkastelun perusteella tehtyjä muutoksia.

Kirjatut kierrokset:
| Viikko | Pvm | Elo-data asti | Ryhmä | SHA256 (alku) | Oikea rivi |
|---|---|---|---|---|---|
| 44 | 31.10.2026 | 20.9.2026 | vanhentunut data (vertailu) | 79b8ef46 | (täytetään) |
| 44 | 31.10.2026 | 30.10.2026 | pääanalyysi, jos lukittu ennen kierroksen sulkeutumista | 65cc2ff7 | (täytetään) |

## v2 – lisätty 1.11.2026 (ennen kierroksen 45 kohteiden julkaisua)
Uudet variantit, arvioidaan omana ryhmänään kierroksesta 45 alkaen (ei takautuvasti):
- F Arvoharava −2 3+4 (18 riviä, 4,50 €) – Veikkauksen virallinen harava (haravaopas 10/2022)
- G Arvoharava −1 4+4 (128 riviä, 32 €) – Veikkauksen virallinen harava
Pohja: todennäköisyys = markkinakertoimet (football-data fixtures.csv, marginaali poistettu; Elo varalla),
arvopainotus Q ~ p·(p/peli%)^0,5, peliprosentit lukitushetkeltä. Triplat ja tuplat valitaan maksimoimalla
Q-pohjan osumatodennäköisyys. Panos lasketaan variantin rivimäärästä. Variantteja A–E ei muuteta.

## v3 – variantti H, lisätty 1.11.2026 (arvioidaan kierroksesta 45 alkaen)
- Lukitus lauantaina klo 16.35 (kokoonpanot julki), erillinen ajo `lukitse_h`.
- Todennäköisyys: markkinakertoimet (Elo varalla), sekoitettuna kansan peliprosentteihin log-painolla W_OMA = 0,5.
- Kansan malli: muiden täysosumien odotusarvo λ = (pelivaihto / 0,25 €) × Π peli% × KAPPA, KAPPA = 1
  (tarkistettu 31.10.2026: ennuste 4,8 vs. toteutunut 4 täysosumaa).
- EV(rivi) = P × [e^−λ × max(takuupotti, potti13) + potti13 × ((1−e^−λ)/λ − e^−λ)], potti13 = 0,27 × pelivaihto.
- 240 riviä suurimman EV:n mukaan. Pelisuodatin: "pelataan", jos ennustettu EV13 ≥ 40 % panoksesta, muuten "suodatettu"
  (rivit kirjataan silti, jotta suodattimen hyöty voidaan arvioida).
- Arviointi: toteutunut palautus sekä ennustetun EV:n kalibrointi (ennuste vs. toteutunut).

## v4 – Elo + Dixon–Coles varamalliksi, 1.11.2026 (ennen F-, G- ja H-varianttien ensimmäistä kierrosta 45)
- Varianttien F, G ja H todennäköisyys: markkinakertoimet, ja jos kerrointa ei ole, Elo + Dixon–Coles -keskiarvo
  (aiemmin pelkkä Elo). DC: 3 vuoden opetusikkuna, aikapaino e^(−0,002·vrk), uudelleensovitus joka lukituksessa.
- Perustelu: walk-forward 2022–2026, 3 972 ottelua: log loss Elo 1,0318, DC 1,0276, yhdistelmä 1,0246
  (ero Eloon −0,0072, 95 % väli −0,0104…−0,0042; parempi jokaisella kaudella).
- Variantit A–E pysyvät ennallaan (Elo).

## v5 – tuoreet kertoimet lukitushetkellä, 2.11.2026 (ennen F–H:n ensimmäistä kierrosta 45)
- Kertoimet ensisijaisesti The Odds API:sta lukitushetkellä (Pinnacle, muuten kirjojen marginaalittomien
  todennäköisyyksien mediaani). Varalla football-data fixtures.csv, sitten Elo + DC.
- Klo 16.35 lukituksessa kertoimet sisältävät kokoonpanotiedon (avainpelaajien poissaolot).
- Kertoimien lähde ja päivitysaika kirjataan lukituslokiin.

## v6 – variantit I ja J, 2.11.2026 (ennen ensimmäistä seurantakierrosta 45)
Perustelu: laaja testi 198 kierroksella (2020–2026): markkinan Top-N 240 riviä palautti 60,2 % (ilman parasta 47,0 %),
odotusarvo- ja kansan malli (H:n logiikka) vain 16–18 %. H jää seurantaan vertailukohdaksi.
- I: markkinan todennäköisimmät 240 riviä (60 €), lukitus klo 16.35 tuoreilla kertoimilla (Elo + DC varalla).
- J: suosikkipohjainen −1 4+4 -harava (128 riviä, 32 €), pohja maksimoi pohjan osumatodennäköisyyden; pohja kirjataan lokiin.

## v8 – League One ja Two kertoimet, 4.11.2026
- Kertoimet haetaan myös sarjoista League One ja League Two (The Odds API), ja kohteiden nimet yhdistetään
  sumealla vastaavuudella. Vaikuttaa vain kertoimia käyttäviin varianttiin F–J ja porukkatyökaluihin;
  A–E (Elo) ennallaan. Alempien sarjojen kohteilla ei ole Elo- tai DC-varamallia.
