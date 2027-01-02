# Unterstützte Geräte

**Deutsch** · [English](en/devices.md)

Sunflow arbeitet mit Profilen (`profiles/`): Ein Profil sagt, welche Entitäten einer
Home-Assistant-Integration welche Werte liefern und wie ein Gerät gesteuert wird. Geräte
ohne Integration bindet Sunflow direkt per Modbus TCP an.

In Sunflow selbst zeigt **Einstellungen → Integrationen → „Welche Geräte unterstützt Sunflow?“**
diese Liste mit Suche und Filter, dazu, ob die Integration in deinem Home Assistant installiert ist
und das Profil genutzt wird. Geräte, die Sunflow findet, aber keinem Profil zuordnen kann, stehen
dort unter **„Nicht erkannt“** mit dem Grund und einem Link **„Gerät melden“**, der auf GitHub ein
vorausgefülltes Formular öffnet.

## Legende

**Prüfstand**

| Zeichen | Bedeutung |
|---|---|
| ✅ | an echter Hardware geprüft |
| 🧪 | gegen ein nachgebildetes Gerät mit den Entitäts-Schlüsseln der Integration getestet, noch nicht an Hardware |
| – | trifft nicht zu |

**Speicher-Aktionen**

| Aktion | Bedeutung |
|---|---|
| Automatik | Eigenverbrauch, das Gerät regelt selbst |
| Halten | nicht entladen, PV darf weiter laden |
| Laden | Laden erzwingen, auch aus dem Netz |
| Entladen | Entladen erzwingen, auch ins Netz |
| Laden begrenzen / Entladen begrenzen | höchstens die geplante Leistung |

Kann ein Gerät eine Aktion nicht, plant Sunflow sie nicht ein oder nimmt die
nächstliegende, z. B. „Halten“ statt „Entladen begrenzen“. Ohne „Laden“ gibt es kein
Laden aus dem Netz.

## Wechselrichter und Speicher

| Gerät | Anbindung | Profil | Messen | Speicher-Aktionen | PV abregeln | Voraussetzungen | Messen geprüft | Steuern geprüft |
|---|---|---|---|---|---|---|---|---|
| Sofar HYD-KTL (2. Gen.) | solax_modbus (Sofar-Plugin) | `solax_modbus/sofar` | PV je String, PV extern, Speicher, Netz, Verbrauch, Zähler | alle, leistungsgenau (Passivmodus-Fenster) | – | Passivmodus (wird beim Übernehmen gesetzt) | ✅ | ✅ |
| Sofar HYD-KTL (2. Gen.) ohne Speicher | solax_modbus (Sofar-Plugin) | `solax_modbus/sofar_without_battery` | PV je String, PV extern, Netz, Verbrauch, Zähler | – | – | – | 🧪 | – |
| SolaX X1/X3 Hybrid Gen4/Gen5 | solax_modbus (SolaX-Plugin) | `solax_modbus/solax_gen4_5` | PV, Speicher, Netz, Verbrauch, Zähler | Automatik, Halten, Laden, Entladen | – | Remote Control Mode 1 der Integration | 🧪 | 🧪 |
| Growatt SPH mit Akku (z. B. SPH 4000–10000TL3 BH-UP) | solax_modbus (Growatt-Plugin) | `solax_modbus/growatt_hybrid` | PV, PV je String, Speicher, Netz (Bezug minus Einspeisung), Verbrauch, Zähler | Automatik, Laden, Entladen (VPP-Fernsteuerung) | – | VPP-Funktion (setzt Sunflow beim Übernehmen und im Gerätetest) | ✅ | ✅ (Laden, Automatik) |
| Growatt MOD/MIN und SPH ohne Akku | solax_modbus (Growatt-Plugin) | `solax_modbus/growatt_pv` | PV, PV je String, Zähler | – | – | – | ✅ | – |
| Deye-Mikrowechselrichter (z. B. SUN-M80G3) | solarman (HACS, davidrapan) | `solarman/deye_micro` | PV (AC), PV je Eingang, Zähler | – | – | – | ✅ | – |
| Huawei SUN2000 mit LUNA2000 | huawei_solar | `huawei_solar/sun2000_luna2000` | PV je String, Speicher, Netz (mit Smart Meter), Zähler | Automatik, Halten, Laden, Entladen | ja | Installateur-Zugang in der Integration | 🧪 | 🧪 |
| Huawei SUN2000 ohne Speicher | huawei_solar | `huawei_solar/pv_only` | PV, PV je String, Zähler | – | ja | Abregeln: Installateur-Zugang | ✅ | 🧪 (Abregeln) |
| SolarEdge StorEdge / Home Hub | solaredge_modbus (Core) | `solaredge_modbus/storedge` | PV, Speicher, Netz (mit Zähler), Verbrauch (aus AC-Leistung und Zähler berechnet), Zähler | alle | – | Speicher-Fernsteuerung (wird beim Übernehmen gesetzt) | 🧪 | 🧪 |
| SolarEdge ohne Speicher (alle Modelle, z. B. SE9K) | solaredge_modbus (Core) | `solaredge_modbus/without_battery` | PV, mit Zähler auch Netz und Verbrauch (aus PV und Netz berechnet), Zähler | – | – | – | 🧪 | – |
| SolarEdge StorEdge / Home Hub | solaredge_modbus (HACS, binsentsu) | `solaredge_modbus/binsentsu_storedge` | PV, Speicher, Netz (mit Zähler), Verbrauch (aus AC-Leistung und Zähler berechnet), Zähler | alle | – | In der Integration Batterie und Zähler einschalten; maximale Lade- und Entladeleistung beim Übernehmen prüfen (die Integration liefert sie nicht); Laden aus dem Netz braucht eine AC-Ladeerlaubnis ≠ „Disabled“ | 🧪 | 🧪 |
| SolarEdge ohne Speicher (alle Modelle) | solaredge_modbus (HACS, binsentsu) | `solaredge_modbus/binsentsu_without_battery` | PV, mit Zähler auch Netz und Verbrauch (aus PV und Netz berechnet), Zähler | – | – | In der Integration den Zähler einschalten | 🧪 | – |
| SolarEdge ohne Speicher (alle Modelle) | solaredge_modbus_multi (HACS, WillCodeForCats) | `solaredge_modbus_multi/without_battery` | PV, bei Synergy je Einheit, mit Zähler auch Netz und Verbrauch (aus PV und Netz berechnet), Zähler; mehrere Wechselrichter einzeln | – | – | – | 🧪 | – |
| SolarEdge StorEdge / Home Hub | solaredge_modbus_multi (HACS, WillCodeForCats) | `solaredge_modbus_multi/storedge` | PV, Speicher, Netz (mit Zähler), Verbrauch (aus AC-Leistung und Zähler berechnet), Zähler | alle | – | In der Integration „Batterien erkennen“ und „Storage Control“ aktivieren (der Zähler wird standardmäßig erkannt); Laden aus dem Netz braucht eine AC-Ladeerlaubnis ≠ „Disabled“ | ✅ | ✅ |
| Fronius Symo/Primo GEN24 Plus | fronius (Core) | `fronius/gen24` | PV, PV je String (bei einem Wechselrichter), Speicher, Netz, Verbrauch, Zähler | Automatik, Halten, Laden begrenzen, Entladen begrenzen | ja | Modbus TCP mit Speichersteuerung im Wechselrichter freigeben; fürs Abregeln „Max. AC-Leistung“ in den Kenndaten eintragen (Nennleistung) | 🧪 | 🧪 |
| Fronius ohne Speicher (GEN24, Symo, Primo) | fronius (Core) | `fronius/without_battery` | PV, PV je String (bei einem Wechselrichter), mit Zähler auch Netz und Verbrauch, Zähler | – | ja (nur GEN24) | Abregeln: Modbus TCP im Wechselrichter freigeben und „Max. AC-Leistung“ in den Kenndaten eintragen (Nennleistung) | 🧪 | 🧪 (Abregeln) |
| GoodWe ET/EH/BT | goodwe (Core) | `goodwe/hybrid` | PV, PV je String, Speicher, Netz, Verbrauch, Zähler | Automatik, Laden, Entladen (nur volle Leistung) | – | – | 🧪 | 🧪 |
| Kostal Plenticore plus / G3 | kostal_plenticore (Core) | `kostal_plenticore/plenticore` | PV je String, Speicher, Netz, Verbrauch | Automatik, Halten | ja | – | 🧪 | 🧪 |
| Victron ESS (GX mit Multi/Quattro) | direkt, Modbus TCP | `modbus/victron_gx` | PV (MPPT und AC-gekoppelt), Speicher, Netz | Automatik, Halten, Laden (nur volle Leistung) | – | Modbus TCP im GX freigeben | 🧪 | 🧪 |
| E3/DC Hauskraftwerke, alle Modelle (z. B. S10 E, S10 E Pro, S10 Mini, S10 X, Quattroporte) | e3dc_rscp (HACS, torbennehmer) | `e3dc_rscp/home_power_station` | PV, weitere Wechselrichter, Speicher, Netz, Verbrauch (berechnet), Zähler | – | – | – | 🧪 | – |
| E3/DC Hauskraftwerke, alle Modelle (z. B. S10 E, S10 E Pro, S10 X, S20 X Pro, E3/DC one) | e3dc (Core, ab Home Assistant 2026.12) | `e3dc/home_power_station` | PV, Speicher, Netz, Verbrauch (berechnet) | – | – | Modbus im Hauskraftwerk einschalten, Protokoll „E3DC“ | 🧪 | – |
| Indevolt SolidFlex / PowerFlex (Steckerspeicher mit PV-Eingängen) | indevolt (Core) | `indevolt/indevolt` | PV, PV je Eingang, Speicher, AC-Ausgang, Zähler | Automatik, Halten, Entladen begrenzen, Laden, Entladen | – | – | 🧪 | 🧪 |
| Homevolt | homevolt (Core) | `homevolt/homevolt` | Speicher | Automatik, Halten, Laden, Entladen | – | Local Mode (setzt Sunflow selbst, wird nicht gespeichert) | 🧪 | 🧪 |
| Marstek Venus E / D / A (Steckerspeicher) | marstek_modbus (HACS, Modbus über RS485-Gateway oder Ethernet) | `marstek_modbus/venus` | Speicher, AC-Leistung, Zähler | Automatik, Halten, Laden, Entladen | – | RS485-Steuerung (setzt Sunflow selbst) | 🧪 | 🧪 |
| Zendure SolarFlow / Hyper / AIO | zendure_ha (HACS, offiziell) über das Gerät „Zendure Manager“ | `zendure_ha/manager` | Speicher (alle Zendure-Geräte zusammen) | Automatik, Halten, Laden, Entladen | – | Hausstromzähler im Zendure Manager für „Automatik“ (smart) | 🧪 | 🧪 |

Hinweise:

- **Flash-Werte:** Huawei, GoodWe, Kostal, Victron und der Betriebsmodus des Sofar speichern ihre
  Einstellungen dauerhaft im Flash. Sunflow schreibt sie nur, wenn sie sich ändern, und
  höchstens so oft am Tag, wie das Profil erlaubt. Zurückgeben (Speicher auf Eigenverbrauch,
  Abregelung aufheben) geht immer, auch wenn das aufgebraucht ist.
- **Direkt angebundene Geräte (Modbus TCP, HTTP):** Antwortet eines nicht, laufen die anderen normal weiter.
  Ist Home Assistant 30 Minuten nicht erreichbar, bekommen sie ihre eigene Regelung zurück.
- **SolarEdge:** Der Wechselrichter verwirft den Befehl der Speicher-Fernsteuerung manchmal von
  sich aus: nach einer Modbus-Unterbrechung von etwa 25 s oder mehr (er kommt mit seinen
  Standardwerten zurück) und beim Wechsel des Status auf MPPT während des Netzladens. Das
  Steuerprotokoll zeigt das als Änderung von außen; Sunflow setzt den Befehl mit dem nächsten
  Steuerschritt neu, meist innerhalb einer Minute.
- **SolarEdge mit Speicher über HACS:** Beide HACS-Integrationen lesen den Speicher erst, wenn er in
  ihren Optionen eingeschaltet ist (WillCodeForCats: „Batterien erkennen“, binsentsu: Batterie 1–3).
  Ohne das kann Sunflow die Anlage für eine ohne Speicher halten; die PV-Leistung ist dann beim Laden zu
  niedrig und beim Entladen zu hoch.
- **SolarEdge mit mehreren Speichern oder Zählern:** Leistung und Ladestand liest Sunflow nur vom ersten
  Speicher am Wechselrichter. Bei mehreren Zählern bitte beim Übernehmen prüfen, ob unter „Netz“ der
  Zähler am Hausanschluss steht, und ihn sonst dort auswählen.
- **E3/DC:** Sunflow misst das Hauskraftwerk bisher nur; ohne einen Speicher, den Sunflow steuern kann,
  gibt es keinen Plan. Die Steuerung ist nur über `e3dc_rscp` möglich und folgt, sobald sie an einem Gerät
  erprobt ist: Wer später steuern möchte, nimmt am besten gleich diese Integration. Einen zweiten
  Wechselrichter misst nur `e3dc_rscp` mit; bei der Integration von Home Assistant bitte als eigenes Gerät
  übernehmen. Bitte das Hauskraftwerk nur über eine der beiden Integrationen übernehmen und bei mehreren
  im Verbund (Farm) entweder den Farm-Controller oder die einzelnen Geräte, nicht beides.
- **Nur volle Leistung:** GoodWe und Victron laden bzw. entladen auf Befehl immer mit voller
  Leistung. Die Planung rechnet noch mit der geplanten Leistung; die Abweichung fängt die
  nächste Neuplanung auf.
- **Abregeln:** Sunflow regelt nur Anlagen ab, die unter „Sunflow steuert“ freigegeben sind, und
  nur wenn Einspeisen kostet (negative Vergütung, über der netzdienlichen Grenze). Eine Grenze, die der
  Wechselrichter schon hatte (z. B. 70 % vom Netzbetreiber), überschreitet Sunflow nie und stellt sie danach
  wieder ein. Liegt die Grenze im Flash (Huawei, Kostal), ändert Sunflow sie erst, wenn der Bedarf anhält.
- **Hybridwechselrichter ohne Speicher:** Viele Integrationen legen die Werte des Speichers auch an, wenn keiner
  angeschlossen ist; der Ladestand steht dann auf genau 0 %. Sunflow wählt in dem Fall das Profil ohne Speicher, wo es
  eines gibt. Wurde das Gerät schon mit Speicher übernommen oder kommt später einer dazu, bietet die Seite des Geräts
  unter Einstellungen → Geräte das Umstellen an.
- **Untergeräte:** Was eine Integration als Teil eines Geräts anlegt (Speicher, Zähler, Batteriemodule,
  bei Huawei „Batteries“ und „Power meter“), zählt für das Gerät darüber. Mehrere Huawei-Wechselrichter
  an einem Dongle (Kaskade) hängen in Home Assistant untereinander; Sunflow zeigt jeden als eigenes Gerät,
  mit Speicher nur den, an dem er hängt.

## Zähler

| Gerät | Anbindung | Profil | Messen | Messen geprüft |
|---|---|---|---|---|
| Tibber Pulse (lokal) | tibber_local | `tibber_local/pulse` | Netzbezug und Einspeisung am Stromzähler, Zählerstände | ✅ |
| Stromzähler mit IR-Lesekopf (EDL21/SML) | edl21 | `edl21/meter` | Netzbezug und Einspeisung am Stromzähler, Zählerstände; viele Zähler senden die Leistung erst nach Eingabe der PIN vom Netzbetreiber | 🧪 |
| HomeWizard P1 Meter | homewizard | `homewizard/p1` | Netzbezug und Einspeisung am P1-Port des Zählers, Zählerstände | 🧪 |
| powerfox poweropti | powerfox (Cloud) | `powerfox/poweropti` | Netzbezug und Einspeisung am Stromzähler (etwa minütlich), Zählerstände | 🧪 |
| inexogy (Discovergy) | discovergy (Cloud) | `discovergy/meter` | Netzbezug und Einspeisung am Stromzähler, Zählerstände | 🧪 |
| Netzzähler von Hand | beliebige Sensoren | `generic/grid_meter` | Netzleistung mit Vorzeichen oder Bezug und Einspeisung getrennt, Zählerstände | 🧪 |
| Verbrauchszähler von Hand | beliebige Sensoren (eigener Zähler, Template) | `generic/load_meter` | Hausverbrauch, Zählerstand | 🧪 |

Erkennt Sunflow deinen Zähler nicht (z. B. Tibber über die Cloud, DSMR, P1 Monitor, Shelly 3EM
oder ein Template-Sensor), legst du ihn unter „Geräte → Zähler → Netzzähler von Hand“ an: entweder
eine Netzleistung mit Vorzeichen (Bezug positiv; wahlweise Einspeisung positiv) oder Bezug und
Einspeisung als zwei Sensoren, dann rechnet Sunflow Bezug minus Einspeisung. Ein Zähler hat
Vorrang vor der Netzmessung des Wechselrichters; unter „Bilanzprüfung“ lässt sich die Quelle ändern.

## Wallboxen und Ladepunkte

| Gerät | Anbindung | Profil | Steuerung | Phasenumschaltung | Fahrzeug-Freigabe | Messen geprüft | Steuern geprüft |
|---|---|---|---|---|---|---|---|
| evcc-Ladepunkt (Wallbox oder Heizstab) | evcc_intg | `evcc_intg/loadpoint` | Modus „Sofort“, „PV“, „Aus“ (ab evcc 0.316 „Sofort“, „Smart“, „Aus“); evcc folgt dem PV-Überschuss selbst. Kauft der Plan nur einen Teil der Leistung: „Min+PV“ | durch evcc selbst (im PV-Modus) | – | ✅ | – (noch nicht bestätigt) |
| go-e Charger mit API v2 (Gemini, HOME+, HOMEfix) | goecharger_mqtt | `goecharger_mqtt/charger` | Laden/Stopp, Ladestrom nach PV-Überschuss (amp, höchstens alle 3 min) | 1 ↔ 3 Phasen durch Sunflow (Schwellen, Verzögerungen, Mindestabstand, Tageslimit in den Kenndaten) | Ladekarte des erkannten Fahrzeugs | ✅ | 🧪 (Phasen), sonst – (noch nicht bestätigt) |
| go-e Charger V4 über MQTT (ohne Zusatz-Integration) | mqtt (Core), in der go-e-App „MQTT Homeassistant“ einschalten | `mqtt/goe_v4` | Laden/Stopp, Ladestrom nach PV-Überschuss (amp direkt an das MQTT-Thema der Box, höchstens alle 3 min). **Empfohlen ist die HACS-Integration goecharger_mqtt** (Zeile darüber) | 1 ↔ 3 Phasen durch Sunflow | – | 🧪 | 🧪 |
| go-e Charger mit API v1 (HOME, ältere Firmware) | goecharger (HTTP) | `goecharger/charger` | Laden erlauben/sperren, Ladestrom minütlich nach PV-Überschuss (amx, ohne Flash-Schreiben) | – (feste Phasen in den Kenndaten) | – | – (noch nicht bestätigt) | – (noch nicht bestätigt) |
| Peblar Home / Business | peblar (Core) | `peblar/charger` | Laden/Stopp, Ladestrom minütlich | 1 ↔ 3 Phasen durch Sunflow (falls die Installation es erlaubt) | – | – | – |
| NRGkick Gen2 | nrgkick (Core) | `nrgkick/charger` | Laden/Pause, Ladestrom minütlich (0,1 A) | 1 ↔ 3 Phasen durch Sunflow | – | – | – |
| OpenEVSE | openevse (Core) | `openevse/charger` | Laden/Stopp über Override, Ladestrom minütlich | – | – | – | – |
| V2C Trydan | v2c (Core) | `v2c/charger` | Laden/Pause, Ladestrom minütlich; dynamischen Modus der Wallbox ausschalten | – | – | – | – |
| Wallbox Pulsar, Commander, Copper | wallbox (Core, Cloud) | `wallbox/charger` | Laden/Pause, Ladestrom höchstens alle 5 min (Cloud) | – | – | – | – |
| Lektrico | lektrico (Core) | `lektrico/charger` | Ladestrom über die dynamische Grenze minütlich, 0 A stoppt | 1 ↔ 3 Phasen durch Sunflow | – | – | – |
| Easee Home / Charge | easee (HACS, Cloud) | `easee/charger` | Laden/Pause, dynamische Grenze höchstens alle 5 min (Cloud) | 1 ↔ 3 Phasen durch Sunflow (Cloud-Einstellung, nur bei Änderung) | – | – | – |
| KEBA KeContact P30 / P40 | keba (HACS, dannerph) | `keba/charger` | Laden/Stopp, temporärer Ladestrom (currtime) minütlich | – | – | – | – |
| Heidelberg Energy Control, Amperfied connect | heidelberg_energy_control (HACS) | `heidelberg_energy_control/charger` | Laden/Stopp, Ladestrom minütlich (RAM); Standby der Box ausschalten | – | – | – | – |
| Webasto / Ampure Unite, Vestel EVC04 | unite_ev_charger (HACS) | `unite_ev_charger/charger` | Laden/Stopp, Ladestrom minütlich; Steuermodus der Integration „external“ | 1 ↔ 3 Phasen durch Sunflow | – | – | – |
| cFos Power Brain Wallbox | cfos_powerbrain (HACS) | `cfos_powerbrain/charger` | Laden/Stopp, Ladestrom minütlich (RAM) | 1 ↔ 3 Phasen durch Sunflow | – | – | – |
| Mennekes AMTRON 4You / 4Business | mennekes_amtron (HACS) | `mennekes_amtron/charger` | HEMS-Strom minütlich, 0 A stoppt; Kommunikations-Timeout der Box 300 s | – | – | – | – |
| SMA EV Charger | smaev (HACS) | `smaev/charger` | Laden/Stopp über den Lademodus, Ladestrom höchstens alle 5 min | – | – | – | – |
| Fronius Wattpilot | wattpilot (HACS) | `wattpilot/charger` | Laden/Stopp (frc), Ladestrom (amp) höchstens alle 3 min | 1 ↔ 3 Phasen durch Sunflow | – | – | – |
| Jede OCPP-1.6-Wallbox (ABB, Alfen, Easee, go-e, KEBA, Wallbox, Zaptec …) | ocpp (HACS) | `ocpp/chargepoint` | Höchststrom als Ladeprofil minütlich, 0 A pausiert | – | – | – | – |

go-e V4 über MQTT: Die Box meldet sich selbst bei Home Assistant an, bietet aber keine Entität für den
Ladestrom. Sunflow sendet ihn deshalb direkt an die Box; ihr MQTT-Themen-Präfix muss dafür auf der Vorgabe
`go-eCharger` stehen. Den vorher eingestellten Strom kann Sunflow so nicht lesen: Beim Zurückgeben stellt es den
höchsten Ladestrom aus den Kenndaten ein. Dieselbe Box nicht zusätzlich über `goecharger_mqtt` übernehmen.

Ladestand des Autos: Sunflow nimmt ihn aus der Integration des Autos (Einstellungen →
Fahrzeuge). Hat das Auto keinen solchen Sensor, gilt der Ladestand, den die Wallbox meldet. Das
können nur Wallboxen, die ihn vom Auto bekommen: evcc, EEBUS und OCPP-Wallboxen mit ISO 15118
(Messwert „SoC“ in der OCPP-Integration aktivieren). Gewöhnliche AC-Wallboxen kennen ihn nicht.

Mehrere Autos an einer Wallbox: Jedes unter Einstellungen → Fahrzeuge mit seinem eigenen
Ladestand-Sensor anlegen und unter Einstellungen → Laden der Wallbox zuordnen. Das Feld „Ladestand
des Fahrzeugs“ bei der Wallbox kennt nur einen Sensor; es entfällt, sobald ihr Fahrzeuge zugeordnet
sind und dort keiner gewählt ist.

Phasenumschaltung (go-e, Kenndaten der Wallbox): Bei geplanter fester Leistung (z. B. aus dem
Netz) wählt Sunflow die Phasen sofort. Beim PV-Überschuss entscheidet das Mittel der letzten
Minuten: hoch auf 3 Phasen erst nach der Hochschalt-Verzögerung und nur, wenn der Plan auch für
die nächste Viertelstunde genug erwartet; herunter schneller, damit kein Netzstrom fließt.
Mindestabstand und Tageslimit verhindern Pendeln bei wechselhaftem Wetter. Beim Zurückgeben
bekommt die Wallbox ihren vorherigen Phasenmodus wieder.

Ladestrom der go-e: Sunflow setzt den Ladestrom „Requested current“ (`amp`), wie evcc bei
API v2 – den temporären Strom `amx` übernimmt die Firmware 56.x nicht. Weil die go-e diesen Wert
behält, ändert Sunflow ihn höchstens alle 3 Minuten (Kenndatum `current_interval_min`) und stellt
den vorher eingestellten Strom wieder her, sobald die Wallbox selbst regelt oder zurückgegeben wird.
Den höchsten Strom der go-e übernimmt Sunflow aus ihrem eingestellten Maximalstrom
(`ama`, z. B. 32 A bei einer 22-kW-Wallbox), in den Kenndaten überschreibbar. Die höchste
Ladeleistung des Autos einphasig und dreiphasig (Einstellungen → Fahrzeuge, z. B. Fiat 500e:
7,4 kW / 11 kW) begrenzt den Strom zusätzlich und geht in die Planung ein.

12-V-Batterie schützen (Einstellungen → Fahrzeuge): Manche Autos, z. B. der Fiat 500e, entladen
ihre 12-V-Bordnetzbatterie, wenn sie lange angesteckt bleiben, ohne zu laden. Mit einem
Spannungssensor aus der Integration des Autos überwacht Sunflow sie, solange das Auto an der
Wallbox steckt. Unter der eingestellten Grenze (Vorgabe 12,2 V) lädt die Wallbox für die
eingestellte Zeit (Vorgabe 5 min) mit dem kleinsten Strom und – wenn sie umschalten kann –
einphasig; dabei lädt das Auto auch die 12-V-Batterie nach. Danach gilt wieder der Plan. Frühestens
nach der Pause (Vorgabe 60 min) beginnt es erneut, damit ein selten aktualisierter Sensor nicht
ständig neu auslöst. Lädt die Wallbox nach Plan ohnehin, bleibt es dabei. Ein evcc-Ladepunkt
lädt dafür im Modus „Min+PV“ (ab evcc 0.316 „Smart“ mit „Immer laden“). Wirkt nur, solange Sunflow die Wallbox steuert.

### Direkt über Modbus TCP

Für Wallboxen ohne passende Integration spricht Sunflow die Wallbox selbst an (Einstellungen →
Geräte → Direkt anbinden). Die Register stammen aus den Treibern von evcc. Hält eine Wallbox
nur mit regelmäßigen Schreibzugriffen den Fernmodus, schreibt Sunflow sie, solange es steuert;
danach fällt die Wallbox auf ihren sicheren Strom zurück.

| Gerät | Profil | Steuerung | Phasenumschaltung | Voraussetzungen | Messen geprüft | Steuern geprüft |
|---|---|---|---|---|---|---|
| ABB Terra AC | `modbus/abb_terra_ac` | Ladestrom minütlich (mA), 0 A pausiert | – | Modbus TCP in der TerraConfig-App freigeben | – | – |
| Alfen Eve Single / Double | `modbus/alfen_eve` | Ladestrom minütlich, alle 20 s erneuert (Gültigkeitsdauer) | 1 ↔ 3 Phasen durch Sunflow | Lizenz „Active Load Balancing“, Datenquelle „Energy Management System“ | – | – |
| Webasto Next / Ampure Unite (neu) | `modbus/webasto_next` | Ladestrom minütlich, Lebenszeichen alle 5 s | – | – | – | – |
| Vestel EVC04, Webasto/Ampure Unite, E.ON vBox | `modbus/vestel_evc04` | Ladestrom minütlich, Lebenszeichen alle 5 s | 1 ↔ 3 Phasen durch Sunflow (Firmware ≥ 3.187) | – | – | – |
| KEBA KeContact P30 c/x | `modbus/keba_p30` | Laden/Stopp, Ladestrom minütlich (mA), Failsafe alle 20 s | – | Modbus per DIP-Schalter oder Weboberfläche freigeben | – | – |
| Bender CC612/CC613 (Mennekes AMTRON Professional, Webasto Live, Garo, Ensto …) | `modbus/bender_cc613` | Ladestrom minütlich, 0 A pausiert | – | „Modbus TCP Server for energy management systems“ freigeben | – | – |
| Mennekes AMTRON Xtra / Premium (HCC3) | `modbus/mennekes_hcc3` | Ladestrom minütlich, 0 A stoppt | – | – | – | – |
| Phoenix Contact EV-ETH (Wallbe, ESL Walli, E3/DC Easy Connect, Compleo Pro) | `modbus/phoenix_ev_eth` | Laden/Stopp (Coil), Ladestrom minütlich | – | DIP-Schalter 10 an | – | – |
| Compleo eBox Solo / Duo, SENEC.Wallbox, Neoom | `modbus/compleo_ebox` | Leistungsgrenze in 100-W-Schritten minütlich | – | – | – | – |
| cFos Power Brain Wallbox (direkt) | `modbus/cfos_powerbrain` | Laden/Stopp, Ladestrom minütlich (0,1 A) | 1 ↔ 3 Phasen durch Sunflow | Port 4701 | – | – |
| Amperfied connect.home / connect.solar | `modbus/amperfied_connect` | Ladestrom minütlich (0,1 A), Standby aus | – | – | – | – |

### Über EEBUS

EEBUS-Wallboxen (Elli Charger Connect/Pro, Porsche, EVBox Livo, Kontron/Steca und andere) steuert
Sunflow über die eigene App „Sunflow EEBUS“. Sie läuft als einzige im Host-Netzwerk, weil EEBUS
Geräte per mDNS findet; Sunflow selbst bleibt im normalen App-Netz. Installieren, die angezeigte
SKI der App in der App der Wallbox eintragen, dann unter Geräte → Direkt anbinden „EEBUS Wallbox“
wählen und die gefundene Wallbox koppeln. Beim ersten Mal zeigt Sunflow einen Schlüssel, der in der
Konfiguration der EEBUS-App unter „token“ eingetragen wird: Ohne ihn antwortet die App niemandem,
so kann keine andere App die Wallbox steuern. Steht die Wallbox in einem anderen Netzsegment (VLAN),
in das mDNS nicht reicht, unter „Wallbox in einem anderen Netzsegment“ ihre SKI und IP eintragen.

| Gerät | Profil | Steuerung | Phasenumschaltung | Voraussetzungen | Messen geprüft | Steuern geprüft |
|---|---|---|---|---|---|---|
| EEBUS-Wallbox | `eebus/wallbox` | Ladestrom je Phase minütlich (OPEV), 0 A pausiert; Ladestand des Autos, wenn es ihn meldet | – | App „Sunflow EEBUS“ | – | – |

## Fahrzeuge

Ein Auto lässt sich von Hand anlegen (Ladestand-, Angesteckt- und 12-V-Sensor wählen) oder aus
einer Integration übernehmen (Einstellungen → Fahrzeuge → Quelle). Dann findet ein Fahrzeugprofil
seine Werte selbst; jede Entität lässt sich durch eine eigene ersetzen, z. B. einen OBD-Dongle.
Der Standard steht in `design/vehicle.md`.

Je Auto lassen sich außerdem einstellen (Einstellungen → Fahrzeuge → Laden):

- **Mindestladestand:** darunter lädt das Auto sofort bis dahin, notfalls aus dem Netz.
- **Unbekannter Ladestand:** Meldet das Auto nichts, zählt Sunflow ab dem Anstecken von leer, was die
  Wallbox lädt. Nimmt das Auto trotz Freigabe nichts mehr (10 Minuten nach dem Laden, 12 Minuten ganz
  ohne Start), gilt es als voll. So kann es über sein Ziel hinaus laden, bis 100 % oder bis zu seiner
  eigenen Ladegrenze. Fehlt die Akkukapazität, regelt die Wallbox selbst; „Pause“ gilt trotzdem.
- **Phasen des Bordladers und kleinster Ladestrom:** zusammen mit der Wallbox gilt das größere
  Minimum, das kleinere Maximum und die kleinere Zahl Phasen. Ohne Eintrag misst Sunflow die Phasen:
  Lädt das Auto 30 Minuten mit der Leistung von weniger Phasen, als die Wallbox gibt, gilt das.
- **Wiederbeginn nach einer Ladepause kostet** (Vorgabe 2 kWh): gemeint ist, dass das Laden ganz
  stoppt und später wieder beginnt, nicht eine Phasenumschaltung oder ein kleinerer Strom. Nach so
  einer Pause heizt das Auto seinen Akku oft erneut. Der Plan unterbricht das Laden nur, wo die
  Pause mehr spart als diese Energie zum Tarifpreis (ohne Netzsignal); sonst lädt das Auto mit dem
  kleinsten Strom weiter. Lädt es gerade, kostet das Weiterladen nichts. 0 erlaubt jede Pause.
- **Grundverbrauch beim Laden** (Vorgabe 300 W): solange das Auto lädt, brauchen Elektronik und
  Akkuheizung zusätzlich Strom, egal mit welcher Leistung. Langsames Laden über viele Stunden
  verliert davon mehr; deshalb lädt der Plan lieber kürzer mit voller Leistung als lange mit
  kleinem Strom.
- **Mehrverschleiß bei voller Ladeleistung** (Vorgabe 0,5 ct/kWh): schnelles Laden altert den Akku
  etwas mehr. Der Betrag gilt je kWh bei voller Leistung und sinkt mit der Leistung bis 0. Je
  höher er ist, desto eher lädt der Plan mit weniger Leistung, wenn genug Zeit ist. Beim Laden mit
  Wechselstrom ist der Effekt klein; der Wert ist eine Schätzung.
- **Ladegrenze im Auto:** begrenzt das Ziel im Plan, denn das Auto hört dort selbst auf.
- **Befehle an das Auto erlauben** (aus als Vorgabe): Sunflow schickt sie höchstens so oft, wie das
  Profil erlaubt. Mit **Ziel als Ladegrenze ins Auto schreiben** setzt Sunflow die Grenze im Auto auf
  das Ziel; empfohlen ist, das Auto auf 100 % zu lassen und am Ziel über die Wallbox aufzuhören.
  Nach dem Abstecken, oder wenn Sunflow die Wallbox nicht mehr steuert, bekommt das Auto seine Grenze zurück.
- **Wecken:** lädt das Auto trotz Freigabe nicht, versucht Sunflow es nach 30 s bis zu sechsmal
  (Wallbox, wenn ihr Profil das kann, sonst „Wecken“ und „Laden starten“ an das Auto), danach eine
  Warnung. Lässt sich das Auto nicht wecken, kommt die Warnung nach derselben Zeit (gut 12 Minuten):
  Meist hält dann eine Ladegrenze oder Abfahrtszeit im Auto das Laden zurück.
- **Beim Anstecken frische Werte holen** (aus, mit erlaubten Befehlen): für Autos, deren Cloud
  selten meldet. Ist der Ladestand älter als das Anstecken an der Wallbox, weckt Sunflow das Auto
  einmal je Steckvorgang, nicht aber bei 12-V-Batterie unter ihrer Grenze. Ob ein Auto angesteckt
  ist, zeigt die Fahrzeugansicht nach der Wallbox, auch wenn das Auto selbst noch „nein“ meldet.

| Auto | Integration | Profil | Werte | Befehle | geprüft |
|---|---|---|---|---|---|
| Renault / Dacia | renault | `renault/vehicle` | Ladestand, Reichweite, angesteckt, lädt, Ladegrenze, Ladeleistung, km-Stand | Ladegrenze, Start, Stopp | – |
| Tesla (Fleet API) | tesla_fleet | `tesla_fleet/vehicle` | Ladestand, Reichweite, angesteckt, lädt, Ladegrenze, Ladeleistung, km-Stand, Höchststrom | Ladegrenze, Start, Stopp, Strom, Wecken | – |
| Tesla (Teslemetry) | teslemetry | `teslemetry/vehicle` | Ladestand, Reichweite, angesteckt, lädt, Ladegrenze, Ladeleistung, km-Stand, Höchststrom | Ladegrenze, Start, Stopp, Strom, Wecken | – |
| Tesla (Tessie) | tessie | `tessie/vehicle` | Ladestand, Reichweite, angesteckt, lädt, Ladegrenze, Ladeleistung, km-Stand, Höchststrom | Ladegrenze, Start, Stopp, Strom, Wecken | – |
| Volvo | volvo | `volvo/vehicle` | Ladestand, Reichweite, angesteckt, lädt, Ladegrenze, Ladeleistung, km-Stand, Kapazität, Höchststrom | nur lesen | – |
| Audi (Audi connect) | audiconnect (HACS) | `audiconnect/vehicle` | Ladestand, Reichweite, angesteckt, Ladegrenze, Ladeleistung, km-Stand, Höchststrom | Ladegrenze, Start, Stopp, Wecken | – |
| BYD | byd_vehicle (HACS) | `byd_vehicle/vehicle` | Ladestand, Reichweite, angesteckt, lädt, Ladeleistung, km-Stand | Start | – |
| Cupra / SEAT (We Connect) | cupra_we_connect (HACS) | `cupra_we_connect/vehicle` | Ladestand, Reichweite, angesteckt, Ladegrenze, Ladeleistung, km-Stand | Ladegrenze, Start, Stopp | – |
| Ford (FordPass) | fordpass (HACS) | `fordpass/vehicle` | Ladestand, Reichweite, Ladegrenze, Ladeleistung, km-Stand | Ladegrenze, Start, Stopp, Strom, Wecken | – |
| Kia / Hyundai (Kia Uvo) | kia_uvo (HACS) | `kia_uvo/vehicle` | Ladestand, Reichweite, angesteckt, lädt, Ladegrenze, Ladeleistung, km-Stand | Ladegrenze, Start, Stopp, Wecken | – |
| Mercedes-Benz (mbapi2020) | mbapi2020 (HACS) | `mbapi2020/vehicle` | Ladestand, Reichweite, lädt, Ladegrenze, Ladeleistung, km-Stand | nur lesen | – |
| Stellantis: Peugeot, Opel, Citroën, DS, Vauxhall; Fiat, Abarth, Jeep, Alfa Romeo, Maserati (Uconnect, beta) | stellantis_vehicles (HACS) | `stellantis_vehicles/vehicle` | Ladestand, Reichweite, angesteckt, lädt, Ladegrenze, km-Stand | Ladegrenze, Start, Stopp, Wecken; über Uconnect nur Start, Wecken | – |
| Fiat, Abarth, Jeep, Alfa Romeo, Maserati … (Uconnect) | uconnect (HACS) | `uconnect/vehicle` | Ladestand, Reichweite, angesteckt, lädt, km-Stand, 12 V | Start, Wecken | – |
| Polestar | polestar_api (HACS) | `polestar_api/vehicle` | Ladestand, Reichweite, angesteckt, lädt, Ladegrenze, Ladeleistung, km-Stand | nur lesen | – |
| smart #1/#3/#5 | smarthashtag (HACS) | `smarthashtag/vehicle` | Ladestand, Reichweite, Ladegrenze, Ladeleistung, km-Stand, 12 V | Ladegrenze, Start, Stopp | – |
| Tesla (Tesla Custom) | tesla_custom (HACS) | `tesla_custom/vehicle` | Ladestand, Reichweite, angesteckt, lädt, Ladegrenze, Ladeleistung, km-Stand | Ladegrenze, Start, Stopp, Strom, Wecken | – |
| Volkswagen (We Connect) | volkswagencarnet (HACS) | `volkswagencarnet/vehicle` | Ladestand, Reichweite, angesteckt, Ladegrenze, Ladeleistung, km-Stand | Ladegrenze, Start, Stopp | – |
| VW-Konzern (VAG Connect) | vag_connect (HACS) | `vag_connect/vehicle` | Ladestand, Reichweite, angesteckt, Ladegrenze, Ladeleistung, km-Stand, 12 V, Höchststrom | Ladegrenze, Start, Stopp, Strom, Wecken | – |
| Zeekr | zeekr_ev (HACS) | `zeekr_ev/vehicle` | Ladestand, Reichweite, angesteckt, lädt, Ladeleistung, km-Stand, 12 V | Ladegrenze, Start, Stopp, Wecken | – |
| Škoda (MySkoda) | myskoda (HACS) | `myskoda/vehicle` | Ladestand, Reichweite, angesteckt, lädt, Ladegrenze, Ladeleistung, km-Stand | Ladegrenze, Start, Stopp, Wecken | – |

## Wärmepumpen

| Gerät | Anbindung | Profil | Messen | Steuern | Voraussetzungen | Messen geprüft |
|---|---|---|---|---|---|---|
| Rotex HPSU, Daikin Altherma, ECH₂O (RoCon-Regler) | Daikin Heat Pump Control (HACS), Gerät „Daikin CAN“, dazu „Daikin UART“ | `daikin_heat_pump_control/rocon` | Vorlauf, Vorlauf-Spitze, Rücklauf, wirksamer Vorlauf-Soll, Wärmeleistung, Außentemperatur, Betriebsmodus, Betriebsart, Bypass-Ventil, Kompressor, Fehlercode; mit UART zusätzlich Vorlauf des Innengeräts, Kompressorstrom und -drehzahl | „Nur Lernen“: Vorlauf-Ziel berechnet; „Lernen + Regeln“: bei HK-Funktion „Fest“ Max T-Vorlauf, bei „Witterungsgeführt“ Heizkurve, Raumsoll 1 und Max T-Vorlauf; Raumthermostat-Sperre | Integration mit CAN-Bus; Bridge-Firmware auf den ESPs | 🧪 |
| Elco AEROTOP SPLIT M-CR(X)/M-R(X) (Regler der Ariston-Gruppe, Energy Manager) | ebusd über MQTT (Geräte „energymgr“ und „heatpump“) | `mqtt/ebusd_elco_aerotop` | Vorlauf, Rücklauf, wirksamer Vorlauf-Soll, Außentemperatur, Zustand, Art der Temperaturregelung, Kompressor (Frequenz), Durchfluss (daraus die Wärme), Inverter-Leistung, Heizkurve, Raum-Soll, Fehlercode | Entwurf: „Nur Lernen“; „Lernen + Regeln“ bei „Feste Vorlauftemperatur“ mit T Soll Z1 – noch nicht am Gerät geprüft, „Witterungsgeführt“ folgt | ebusd mit MQTT-Discovery, Schreiben freigegeben; Raumeinfluss des Reglers 0 | 🧪 |

Die Integration [Daikin Heat Pump Control](https://github.com/wrfz/daikin-heat-pump-control) legt je
Bus ein Gerät an: „Daikin CAN“ (RoCon, lesen und schreiben) und „Daikin UART“ (Innengerät, nur lesen),
beide unter ihrer Bridge, dazu „Daikin Heat Pump“ mit den Werten der Wasserseite (Wärmeleistung,
Vorlauf-Spitze). Sunflow erkennt das CAN-Gerät und übernimmt es; die Wasserseite und das UART-Gerät
desselben Eintrags liest es automatisch mit. Vorlauf, Rücklauf und TVBH nimmt Sunflow von dem Bus, den
du in der Integration unter „Vor- und Rücklauf (CAN/UART)“ gewählt hast. Die Schlüssel der Entities
(Ende der `unique_id`) und die Zustände (`heating`, `hot_water`, `e9001` …) sind sprachunabhängig.

- **Kompatibilität:** Jede Minute prüft Sunflow jede Rolle des Profils: Entity vorhanden und
  aktiviert, passender Typ (z. B. Auswahl), Einheit, alle Zustände, auf die es reagiert, und beim
  Max T-Vorlauf, dass der Bereich die Grenzen abdeckt und die Schrittweite höchstens 0,5 K beträgt.
  Fehlt eine Pflichtrolle oder passt sie nicht, gilt das Gerät als **nicht kompatibel**: Sunflow
  nutzt es nicht und nennt den Grund in der Zusammenfassung und im Protokoll (z. B. „Schlüssel
  max_target_flow_temp fehlt“). Fehlt eine optionale Rolle, fehlt nur diese Funktion. Beim
  Übernehmen schaltet Sunflow deaktivierte Entities ein, die das Profil braucht.
- **Nicht erreichbar:** Sind alle Entities nicht verfügbar (Bridge weg), wartet Sunflow und
  schreibt nichts, bis sie wieder da sind.
- **Gerät nicht gefunden:** Wurde die Integration gelöscht und neu angelegt, ist das Gerät neu zu
  übernehmen; Gelerntes beginnt dann neu.
- **Zustände und Aufzeichnung:** Sunflow liest jede Minute Betriebsmodus, Betriebsart, HK-Funktion,
  Bypass-Ventil, Raumthermostat und Fehlercode und speichert je 5 Minuten die Mittelwerte mit den
  Zuständen (Tabelle `heat_pump_samples`, ein Jahr lang; im Export enthalten). Als **gültiger
  Heizbetrieb** zählt nur: Modus Heizen/Absenken/Automatik, Betriebsart Heizen, Bypass-Ventil seit
  10 Minuten auf 0 %, kein Nachlauf (10 Minuten nach Warmwasser oder Abtauen), keine
  Raumthermostat-Sperre, keine Störung (Fehlercode mit E; Warnungen mit W zählen nicht), bei
  „Witterungsgeführt“ liegt die Außentemperatur nicht über der Heizgrenze, und das Gerät ist erreichbar
  und kompatibel. Nur dann wird geregelt und gelernt. Begrenzt die HPSU den Vorlauf selbst (Vorlauf-Soll länger
  als 5 Minuten mehr als 0,5 K unter Max T-Vorlauf, bei „Witterungsgeführt“ unter dem Wert ihrer Heizkurve;
  z. B. T-Vorlauf Tag oder Nacht), senkt Sunflow von diesem Wert aus; einen höheren schreibt es nicht, er hätte
  keine Wirkung. Das Protokoll nennt unbekannte Zustände, Beginn und Ende einer
  Störung, die Sperre an und aus und den Beginn einer Begrenzung durch die HPSU; den aktuellen Stand
  zeigt `GET /api/v1/heat_pump/status` und Einstellungen → Wärmepumpe.
- **Modus Aus / Nur Lernen / Lernen + Regeln:** Aus Raum-Soll (Thermostat „Haus“) und Raum-Ist berechnet
  Sunflow ein Vorlauf-Ziel und zeigt es an (Einstellungen → Wärmepumpe, Attribute des Thermostats). Bei
  „Nur Lernen“ (Standard) wird nichts an die Wärmepumpe geschrieben; „Lernen + Regeln“ schaltet das
  Schreiben ein (Einstellungen → Wärmepumpe); bei „Aus“ lernt und zeichnet Sunflow nichts auf. Bei
  HK-Funktion „Witterungsgeführt“ stellt Sunflow die Heizkurve der HPSU (Raumsoll 1 = Raum-Soll, Steilheit
  so, dass ihr Vorlauf-Soll dem Stellwert entspricht, Max T-Vorlauf = Obergrenze), nur in der
  Betriebsart „Heizen“ (Einzelheiten: [Einstellungen](einstellungen.md)).
- **Schreiben:** Die Integration schreibt nur, solange sie Master an der Bridge ist, und meldet
  sonst einen Fehler; Sunflow nimmt den Wert dann zurück und versucht es später erneut.

Die früheren ESPHome-Komponenten (`daikin_rotex_can`, `daikin_rotex_uart`) unterstützt Sunflow nicht
mehr. Ein damit übernommenes Gerät entfernt Sunflow beim Update aus der Konfiguration, mit allem, was
darauf verweist (die vorige Fassung bleibt als `config.v<n>.json`, `<n>` ist ihr Stand); die Wärmepumpe ist über die Integration
neu zu übernehmen.

## Eigene Verbraucher

Geräte, die Sunflow nicht von selbst erkennt, legst du in den Einstellungen unter
„Geräte → Eigene Verbraucher“ an. Leistung, Zähler und Temperatur sind optional.

| Art | Profil | Steuerung | Typische Geräte | Steuern geprüft |
|---|---|---|---|---|
| Ein/Aus | `generic/switch` | Schalter (switch, input_boolean) | Shelly, Steckdose, E-Bike-Lader | 🧪 |
| Leistungsstufen | `generic/stepped` | Auswahl (select) mit Stufen in W/kW | ESPHome-Heizstab mit Stufen | 🧪 |
| Leistungsstufen als Zahl | `generic/level_number` | Zahl (number): 0 = aus, 1, 2, 3 …, Leistung je Stufe von Hand | Heizstab-Regler, der die Stufe als Wert nimmt | 🧪 |
| Leistung stufenlos | `generic/setpoint` | Zahl (number), die die Leistung angibt (z. B. 0–100 % oder 0–3000 W) | stufenloser Heizstab-Regler | 🧪 |
| Relais je Phase | `generic/relays` | 1–3 Schalter, je einer pro Phase, mit gleicher Leistung | Heizstab mit 1–3 Heizelementen | 🧪 |
| Ziel-Stromstärke | `generic/current` | Zahl (number) in A, optional Schalter | Wallbox oder Heizstab mit einstellbarem Strom | 🧪 |
| Nur messen | `generic/meter` | keine – Leistungsmessung (sensor), optional Zähler | Herd, Waschmaschine, Trockner, Spülmaschine | – |

Der **Energiebedarf pro Tag** ist, was der Verbraucher jeden Tag bekommen soll, etwa 3 kWh für eine
Poolpumpe. Sunflow plant ihn in die günstigsten Zeiten; was er heute schon bekommen hat, zählt mit.
Der Tag geht bis Mitternacht, mit **Fertig bis** von einer Uhrzeit bis zur nächsten. Leer lernt
Sunflow den Bedarf aus der Leistungsmessung oder dem Zähler. Ohne Leistungsmessung rechnet es mit der
maximalen Leistung, solange es den Verbraucher eingeschaltet hat.

„Nur messen“ schaltet Sunflow nicht von sich aus. Es lernt aus den Stundenwerten der letzten 8 Wochen, wie viel
das Gerät am Tag braucht, an wie vielen Tagen es läuft und zu welcher Stunde meist (werktags und am
Wochenende getrennt); zu sehen unter Analyse → Lernen. In die Verbrauchsprognose gehen die Geräte
einzeln ein, sobald 14 Tage vorliegen und die Prognose damit an den letzten fünf Tagen besser gewesen
wäre als mit dem Haus als Ganzem.

Für Geräte, die du selbst startest, gibt es **Günstigste Startzeit anzeigen**: Aus den 5-Minuten-Werten
der letzten 10 Tage lernt Sunflow einen typischen Lauf (Energie und Dauer, ab zwei Läufen). Unter
Planung → Steuerbare Verbraucher steht dann, wann er in den nächsten 24 Stunden am wenigsten kostet
und was er jetzt kosten würde. In Home Assistant zeigen das je Gerät ein Sensor und ein Binärsensor
(siehe [Sunflow-Integration](integration.md)), z. B. für eine Nachricht aufs Handy.

Lässt sich das Gerät aus Home Assistant starten (z. B. über Home Connect), wählst du unter **Fernstart** die
Taste, das Skript oder den Schalter dafür. Sunflow startet das Gerät trotzdem nie von selbst: Du befüllst es,
gibst den Fernstart am Gerät frei und forderst diesen einen Lauf mit „Günstig starten“ an (oder mit dem Schalter
in Home Assistant), auf Wunsch mit „fertig bis“. Zum günstigsten Zeitpunkt löst Sunflow den Start einmal aus;
läuft das Gerät nach 10 Minuten nicht, steht das dabei. Startest du es vorher selbst, entfällt der Lauf. Solange
Sunflow nicht steuert, startet es nichts.

Läuft ein Gerät gerade, rechnet der Plan mit dem, was es nach seinen letzten Läufen noch braucht. Das gilt nur für
Geräte mit mindestens drei Läufen, bei denen das im Vergleich der Läufe besser trifft als die übliche Annahme.

Ist die Leistungsstufe keine Auswahl, sondern eine Zahl, wählst du bei „Gesteuert über“:

- **Leistungsstufen (Zahl)**: Du gibst die Anzahl der Stufen an (ohne „aus“; vorgeschlagen aus dem
  Höchstwert der Zahl) und dann die Leistung je Stufe. 0 ist „aus“. Sunflow schreibt die größte
  Stufe, die in die geplante Leistung passt.
- **Leistung stufenlos (Zahl)**: Du gibst die volle Leistung, den Wert der Zahl bei voller Leistung
  (z. B. 100 bei Prozent, 3000 bei Watt) und die kleinste Leistung an. Sunflow rechnet die geplante
  Leistung linear um, 0 W ist 0.

### Heizstab mit Relais je Phase

„Relais je Phase (1–3)“ ist ein Heizstab mit bis zu drei Heizelementen, je eines über ein eigenes
Relais (Shelly, Schütz) geschaltet. Angegeben werden die Relais für L1–L3 (eines reicht) und die
Leistung eines Elements. Sunflow schaltet so viele Relais ein, wie in die geplante Leistung
passen (bei 3 × 2 kW also 2, 4 oder 6 kW), und wechselt jeden Tag, welches Relais zuerst kommt,
damit sie gleichmäßig verschleißen.

### Akku laden (E-Bike, Werkzeugakkus)

Manche Verbraucher laden einen eigenen Akku und sind nur manchmal angesteckt, etwa das Ladegerät
eines E-Bikes an einer schaltbaren Steckdose. Unter „Eigene Verbraucher“ lässt sich dafür
**Akku laden** einschalten. Der Verbraucher braucht eine Leistungsmessung.

- **Ladebereit** ist er, wenn die optionale Entität „angesteckt“ an ist. Ohne sie prüft Sunflow es
  mit einer **Probeladung**: Nach dem Auslöser (z. B. die Gartenhaustür wird verriegelt, Zustand
  `locked`; leer heißt bei jeder Änderung) und der eingestellten Wartezeit schaltet es den
  Verbraucher kurz ein. Zieht er dabei mindestens die Schwelle, ist er ladebereit. Ohne
  Ladestand-Entität gilt dafür **Ladebedarf ab**: Ein voller Akku, der angesteckt blieb, zieht nur
  wenig für die Selbstentladung (Erhaltungsladung) – das zählt nicht als ladebereit, und auch
  eingeschaltet gilt er als voll, solange er nie mehr zieht. Ein Wert knapp unter der Leistung zu
  Beginn einer Ladung passt (beim E-Bike z. B. 80 W, wenn es mit 110–145 W lädt). Unter
  **Steuerung** lässt er sich auch von Hand als **Jetzt eingesteckt** (bzw. „Nicht mehr
  eingesteckt“) melden.
- **Eingeplant** wird er nur, solange er ladebereit ist, mit PV-Überschuss oder günstigem Strom und
  wie gewohnt bis „Fertig bis“. Bis dahin ist er ausgeschaltet.
- **Wie viel**: mit Ladestand-Entität und Akkukapazität aus dem Ladestand, sonst mit der Energie je
  Ladung. Den Startwert ersetzt Sunflow durch das Mittel der letzten Ladungen, sobald es sie gemessen
  hat. Ohne Ladestand plant es 25 % Zeit als Reserve ein, falls eine Ladung länger dauert.
- **Am Stück**: Ein Akku lädt möglichst in einem Block, nicht in Stücken (schont ihn, gerade bei
  Kälte). Läuft die Ladung schon, lädt Sunflow bei gleichem Preis einfach weiter.
- **Fenster zu Ende, aber nicht voll**: Sunflow schaltet am Ende des geplanten Fensters ab, der
  Verbraucher bleibt aber ladebereit. Eingeplant wird dann nur noch der Rest der Ladung (mindestens
  ein Fünftel), bis „Fertig bis“ bzw. im nächsten günstigen Fenster.
- **Voll oder abgesteckt**: Bleibt die Leistung beim Laden für die eingestellte Zeit unter der
  Schwelle, schaltet Sunflow ab. Erst der nächste Auslöser bzw. das nächste Anstecken macht ihn wieder
  ladebereit.
- Geschaltet wird nur, wenn Sunflow den Verbraucher steuert (Einstellungen → Sunflow steuert).

## Speichermodule

Werte je Modul eines Speichers zeigt die Live-Ansicht als Turm (Klick auf den Speicher).

| Gerät | Integration | Profil | Werte je Modul | Messen geprüft |
|---|---|---|---|---|
| Sofar BTS 5K | solax_modbus (HACS, mit den erweiterten Batteriedaten) | `solax_modbus/sofar_bts` | Ladestand, Spannung, Strom, Temperatur, Zellspannungen, SOH, Zyklen, Kapazität, Alarme | ✅ |
| Huawei LUNA2000 | huawei_solar (HACS, wlcrs) | `huawei_solar/luna2000` | je Pack: Ladestand, Leistung, Spannung, Strom, Temperatur; ohne Pack-Werte der Turm als ein Modul. Die Entitäten der Türme und Packs sind in der Integration zunächst deaktiviert: in Home Assistant aktivieren | 🧪 |
| SolarEdge-Speicher (z. B. BYD Battery-Box, SolarEdge Home Battery) | solaredge_modbus_multi (HACS, WillCodeForCats) | `solaredge_modbus_multi/battery` | je Speicher: Ladestand, Leistung, Spannung, Strom, Temperatur, SOH, Störung | ✅ |

## Ein Gerät fehlt oder ist geprüft?

Wer ein Gerät aus der Tabelle an echter Hardware geprüft hat, meldet das bitte mit
Integrations-Version und Gerätemodell. Danach wird der Prüfstand hier geändert.
Ein neues Gerät braucht ein Profil in `profiles/` (Schema: `schema/profile.schema.json`).
Die vorhandenen Profile zeigen, wie Rollen, Aktionen und Grenzen beschrieben werden.
Modul-Optimierer haben eigene Profile in `profiles/optimizers/` (Schema:
`schema/optimizer.schema.json`), Speichermodule in `profiles/battery_modules/` (Schema:
`schema/battery_module.schema.json`). Sie nennen die Integration, woran ein Gerät als Optimierer bzw.
Modul erkannt wird und welche Entität welchen Wert liefert. Werte, die eine Integration nicht hat,
bleiben einfach weg.
