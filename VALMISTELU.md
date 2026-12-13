# Valmistelu ennen asennusta (n. 20–30 min)

Tee nämä etukäteen, niin itse asennus sujuu noin puolessa tunnissa. Mitään teknistä ei tarvitse osata:
kaikki tehdään selaimessa klikkaamalla. Jos jokin kohta takkuaa, jätä se kesken ja tehdään yhdessä.

## Tarkistuslista

- [ ] 1. Google-tili toimii
- [ ] 2. Google Cloud -projekti luotu, projektin tunnus kirjattu muistiin
- [ ] 3. Laskutus käytössä (maksukortti lisätty)
- [ ] 4. Budjettihälytys 5 €/kk asetettu
- [ ] 5. Garmin Connect -kirjautuminen toimii selaimessa ja "Oma API-avain" löytyy
- [ ] 6. Kynnysarvot kirjattu ylös (jos löytyvät)
- [ ] 7. Asennuspäivänä mukana tietokone ja puhelin

---

## 1. Google-tili

Tarvitset Google-tilin (esim. Gmail-osoite). Sama tili, jolla kirjaudut Gmailiin, käy.
Hälytykset ja ilmoitukset tulevat tämän tilin sähköpostiin.

## 2. Google Cloud -projekti

1. Mene osoitteeseen **console.cloud.google.com** ja kirjaudu Google-tililläsi.
2. Ensimmäisellä kerralla hyväksy käyttöehdot (maa: Suomi).
3. Ylhäällä vasemmalla on projektivalikko (lukee esim. "Select a project") → **New project**.
4. Nimeksi esim. `garmin-tietovarasto` → **Create**.
5. Kirjaa muistiin **projektin tunnus (Project ID)**. Se näkyy nimen alla ja voi olla esim.
   `garmin-tietovarasto-123456`. Tätä tarvitaan asennuksessa.

## 3. Laskutus

Google vaatii maksukortin, vaikka tämä käyttö mahtuu ilmaiskiintiöihin (arvio 0 € / kk).

1. Vasemman yläkulman valikko (☰) → **Billing** → **Link a billing account** / **Create account**.
2. Täytä tiedot ja maksukortti.
3. Jos Google tarjoaa **ilmaista kokeilua (free trial)**, se on ok. Kokeilu kuitenkin päättyy 90 päivän
   jälkeen ja palvelut pysähtyvät, jos tiliä ei päivitetä. Valitse siis kokeilun jälkeen (tai heti)
   **Activate full account**. Se ei itsessään maksa mitään.
4. Varmista, että juuri luotu projekti on liitetty tähän laskutustiliin (Billing → My projects).

## 4. Budjettihälytys 5 €/kk

Turvaverkko: jos jokin menisi pieleen, saat sähköpostin ennen kuin kuluja ehtii kertyä.

1. ☰ → **Billing** → **Budgets & alerts** → **Create budget**.
2. Nimi esim. `kuukausiraja`, kohde: koko laskutustili.
3. Summa **5 €**, tyyppi: *Specified amount*, kuukausittain.
4. Hälytykset: jätä oletukset (50 %, 90 %, 100 %) ja varmista, että sähköposti menee sinulle → **Finish**.

## 5. Garmin Connect

1. Kirjaudu selaimella osoitteessa **connect.garmin.com** (ei sovelluksessa). Varmista, että muistat salasanan.
2. Avaa oikean yläkulman profiilikuva → **Asetukset** (tai rataskuvake) ja katso, löytyykö kohta
   **Oma API-avain**. **Älä luo avainta vielä**: se näytetään vain kerran, joten luodaan se asennuksen aikana.
   Jos kohtaa ei löydy, kerro siitä etukäteen.
3. Kello kannattaa synkata puhelimen Garmin Connect -sovellukseen normaalisti kuten aina.

## 6. Kynnysarvot (jos löytyvät)

Näillä lasketaan harjoitusten rasitus (TSS). Jos et löydä niitä, ei haittaa: kaikki muu data tallentuu
silti, ja arvot voi lisätä myöhemmin.

| Arvo | Mistä löytyy | Esimerkki |
|---|---|---|
| Juoksun kynnysvauhti | Garmin Connect → Suorituskyky → Laktaattikynnys | 5:10 /km |
| Kynnyssyke | sama paikka | 165 |
| Maksimisyke | Garmin Connect → Asetukset → Käyttäjäasetukset / Sykealueet | 188 |
| Pyöräilyn FTP | Garmin Connect → Suorituskyky → FTP (jos tehomittari) | 230 W |

Lisäksi mieti, **kuinka pitkältä ajalta** haluat historian (suositus 2 vuotta). Historia täyttyy
taustalla noin viikossa.

## 7. Asennuspäivänä

- **Tietokone** (Windows/Mac) ja Chrome- tai Edge-selain. Puhelin tai tabletti ei sovellu tähän.
- **Puhelin** lähellä: Google ja Garmin voivat kysyä vahvistuskoodia.
- Projektin tunnus, kynnysarvot ja historian pituus kirjattuna.
- Itse asennus: README.md, kohdat 2–3 (Cloud Shell → `bash setup.sh`).

## Hyvä tietää

- **Tiedot ovat vain sinun**: ne tallentuvat omaan Google Cloud -projektiisi, eikä niitä lähetetä minnekään muualle.
- Garmin-salasanaa ei tallenneta mihinkään. API-avaimen voi poistaa Garmin Connectissa milloin tahansa,
  jolloin synkka loppuu.
- Jos joku auttaa sinua ylläpidossa, voit myöhemmin lisätä hänet projektiin (☰ → IAM → Grant access).
  Se on oma päätöksesi, ja silloin hän näkee myös terveystietosi.
