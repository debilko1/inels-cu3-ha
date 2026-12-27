# iNELS CU3 pre Home Assistant

> **Neoficiálny projekt.** Nie je spojený s firmou ELKO EP, s.r.o., ani ňou podporovaný.
> iNELS je ochranná známka ELKO EP, s.r.o. Integrácia používa otvorený ASCII protokol centrálnej jednotky CU3
> a do CU nič nenahráva. Používate ju na vlastnú zodpovednosť (licencia MIT, bez záruky).

Integrácia ovláda centrálnu jednotku **iNELS3 CU3** (ELKO EP) cez jej ASCII protokol (TCP port 1111).
Je súčasťou programu **iNELS Migrátor**, ktorý pripraví *mapu projektu* (čo je svetlo, žalúzia, kúrenie, v ktorej
miestnosti) a nahrá ju do HA.

## Inštalácia
**Home Assistant 2026.11 a novší (Marketplace, nahradil HACS):**
1. Nastavenia → Marketplace → *Pridať z odkazu* → `debilko1/inels-cu3-ha` (typ *Integrácia*).
2. Nainštalovať **iNELS CU3**, reštartovať HA.

**Starší Home Assistant (HACS):** HACS → ⋮ → Vlastné repozitáre → adresa tohto repozitára, typ *Integration*;
nainštalovať **iNELS CU3**, reštartovať HA.

Potom:
1. Nastavenia → Zariadenia a služby → Pridať integráciu → **iNELS CU3** → IP adresa CU, port 1111.
2. Mapu nahrá program iNELS Migrátor (služba `inels_cu3.import_map`).

CU musí byť v režime **Vzdialené ovládanie + iDM** (iDM → Konfigurácia centrálnej jednotky).

## Čo podporuje
svetlá a stmievače · spínače a systémové bity · žalúzie (dve relé, vzájomne blokované) · okná, dvere, pohyb,
poruchy · teploty, vlhkosť, tlak, analógové snímače · vodomer (16-bitový čítač s nepretržitým súčtom) ·
kúrenie s plným ovládaním teploty (kontrolér iDM3) alebo prepínaním režimov · scény (tlačidlá) ·
diagnostika spojenia a stavu CU. Miestnosti z mapy sa v HA stanú oblasťami.

---

# iNELS CU3 for Home Assistant (EN)

> **Unofficial project.** Not affiliated with or endorsed by ELKO EP, s.r.o. iNELS is a trademark of
> ELKO EP, s.r.o. The integration uses the open ASCII protocol of the CU3 central unit and never uploads
> anything to the CU. Use at your own risk (MIT license, no warranty).
Controls an **iNELS3 CU3** central unit (ELKO EP) via its ASCII protocol (TCP port 1111). The project map is
prepared and uploaded by the **iNELS Migrator** program. Install via Settings → Marketplace → Add from link
(Home Assistant 2026.11+) or via HACS as a custom repository (older versions), restart HA, add the integration with the CU IP address and port 1111. The CU must be in mode
**Remote control + iDM**.

---
Licencia / License: [MIT](LICENSE)
