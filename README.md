# iNELS CU3 pre Home Assistant

Integrácia ovláda centrálnu jednotku **iNELS3 CU3** (ELKO EP) cez jej ASCII protokol (TCP port 1111).
Je súčasťou programu **iNELS Migrátor**, ktorý pripraví *mapu projektu* (čo je svetlo, žalúzia, kúrenie, v ktorej
miestnosti) a nahrá ju do HA.

## Inštalácia (HACS)
1. HACS → ⋮ → Vlastné repozitáre → adresa tohto repozitára, typ *Integration*.
2. Nainštalovať **iNELS CU3**, reštartovať HA.
3. Nastavenia → Zariadenia a služby → Pridať integráciu → **iNELS CU3** → IP adresa CU, port 1111.
4. Mapu nahrá program iNELS Migrátor (služba `inels_cu3.import_map`).

CU musí byť v režime **Vzdialené ovládanie + iDM** (iDM → Konfigurácia centrálnej jednotky).

## Čo podporuje
svetlá a stmievače · spínače a systémové bity · žalúzie (dve relé, vzájomne blokované) · okná, dvere, pohyb,
poruchy · teploty, vlhkosť, tlak, analógové snímače · vodomer (16-bitový čítač s nepretržitým súčtom) ·
kúrenie s plným ovládaním teploty (kontrolér iDM3) alebo prepínaním režimov · scény (tlačidlá) ·
diagnostika spojenia a stavu CU. Miestnosti z mapy sa v HA stanú oblasťami.

---

# iNELS CU3 for Home Assistant (EN)
Controls an **iNELS3 CU3** central unit (ELKO EP) via its ASCII protocol (TCP port 1111). The project map is
prepared and uploaded by the **iNELS Migrator** program. Install via HACS (custom repository, category
Integration), restart HA, add the integration with the CU IP address and port 1111. The CU must be in mode
**Remote control + iDM**.
