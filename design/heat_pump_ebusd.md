# Wärmepumpen anderer Hersteller: Elco AEROTOP über ebusd (Entwurf)

Stand: Runde 0 umgesetzt (7), Runde 1 beim Nutzer. Ziel: Die Vorlaufregelung (`heat_pump.md`) läuft mit jeder Wärmepumpe, deren
Werte und Stellgrößen in Home Assistant stehen. Alles Gerätespezifische steht im Profil; der Code kennt keinen
Hersteller. Erstes zweites Gerät: Elco AEROTOP SPLIT M-CR(X) (Regler der Ariston-Gruppe, BridgeNet, Energy
Manager), angebunden über ebusd (MQTT-Discovery).

## 1. Was die Elco-Regelung kann (Fachhandwerker-Anleitung 10/2017)

Zone 1, Menü 4 (Zone 2 gleich in Menü 5):

| Parameter | Bedeutung | Bereich (NT / HT) |
|---|---|---|
| 4.0.0 T Tag, 4.0.1 T Nacht | Raum-Soll Komfort / reduziert (Zeitprogramm) | 10–30 °C |
| 4.0.2 T Soll Z1 | Vorlauf-Soll bei „Feste Vorlauftemperatur“ | 4.2.6–4.2.5 |
| 4.2.0 Temperaturbereich | niedrig (NT, Fußboden) / hoch (HT, Heizkörper) | |
| 4.2.1 Art der Temperaturregelung | 0 Feste Vorlauftemperatur, 1 Ein/Aus-Thermostat, 2 nur Raumfühler, 3 nur Außenfühler, 4 Raum- und Außenfühler | |
| 4.2.2 Heizkurve (Steilheit) | | 0,2–1 / 0,4–3,5 |
| 4.2.3 Parallelverschiebung | | ±7 / ±14 K |
| 4.2.4 Raumeinfluss | wie stark ein Raumfühler den Vorlauf korrigiert | 0–20 |
| 4.2.5 / 4.2.6 Max./Min. Vorlauf | | 20–45 / 20–70 °C |
| 4.2.9 Wärmeanforderungsmodus | Standard, RT Time Programs Exclusion, Zwingende Wärmeanforderung | |

- **Fest** = 4.2.1 „Feste Vorlauftemperatur“: die WP fährt den Vorlauf **T Soll Z1** (4.0.2). Anders als bei der
  HPSU (Max T-Vorlauf ist dort eine Obergrenze, unter der sie selbst moduliert) ist das hier der Vorlauf-Soll
  selbst. Wann die Zone heizt, entscheidet die Wärmeanforderung (Zeitprogramm, Raumthermostat oder 4.2.9
  „Zwingende Wärmeanforderung“) – zu klären (6, Punkt 3).
- **Witterungsgeführt** = 4.2.1 „Nur Außenfühler“ (3), oder „Raum- und Außenfühler“ (4) mit Raumeinfluss 0:
  der Regler rechnet den Vorlauf aus Steilheit, Parallelverschiebung, Raum-Soll (T Tag bzw. T Nacht nach
  Zeitprogramm) und Außentemperatur. Die Formel steht nicht in der Anleitung (nur ein Diagramm; die
  HT-Kurven beginnen 10 K höher). Sie wird wie bei der RoCon aus Aufzeichnungen bestimmt (Schritt 3).
- Raumeinfluss > 0 heißt: der Regler korrigiert selbst nach dem Raum – das widerspricht Sunflows Korrektur.
  Sunflow verlangt deshalb Raumeinfluss 0 (Prüfung, sonst `incompatible` mit Grund).
- Weitere Eingriffe des Reglers, die Sunflow erkennen muss: SG-Ready-Eingänge (bis 2 h aus), Sommer/Winter-
  Umschaltung (4.1), Heizen-Status aus, Frostschutz, Abtauen, Warmwasser, Estrichtrocknung, Handbetrieb.

## 2. Entities der Anlage (ebusd, Liste des Bruders)

ebusd legt je Bus-Teilnehmer ein MQTT-Gerät an: `energymgr` (Energy Manager: Zone, Kurve, Sollwerte, Zustand)
und `heatpump` (Außengerät/TDM: Temperaturen, Verdichter, Durchfluss). Dazu `boiler`, `gateway`, `broadcast`.
Die Entities `elco_*` kommen aus der Cloud-Integration (Ariston NET) – Sunflow nutzt sie nicht (lokal, ohne
Cloud), sie bleiben nur Vergleich.

| Rolle Sunflow | Entity (Kandidat) | Menü | sicher? |
|---|---|---|---|
| `flow_temperature` | `sensor.ebusd_heatpump_…_elco_hp_lwt_temp` (LWT) | 17.10.1 | wahrscheinlich |
| `return_temperature` | `sensor.ebusd_heatpump_…_elco_hp_ewt_temp` (EWT) oder `…_elco_hp_return_temp` | 17.10.2 | prüfen, welcher |
| `outside_temperature` | `sensor.ebusd_energymgr_…_ext_temp` (mit Korrektur 17.2.5, wie der Regler rechnet) | | wahrscheinlich |
| `outside_temperature_unit` | `sensor.ebusd_heatpump_…_heatpump_ext_unit_info_ext_temp` | 17.10.0 | optional |
| `flow_setpoint` (wirksam) | `sensor.ebusd_energymgr_…_z1_setpoint_temp` oder `…_setpoint_temp_z1_setpoint_temp` | 4.3 / 17.14.1 | prüfen |
| `compressor` | `sensor.ebusd_heatpump_…_heatpump_compr_frequency` > 0 | 17.12.1 | abgeleitet (3, G2) |
| `compressor_speed` | dieselbe | | |
| `activity` | `sensor.ebusd_energymgr_…_heat_mode` (EM-Status: Heizen, Warmwasser, Enteisen, Stand-by …) | 17.14.0 | Zustände abfragen |
| `heatpump_mode` (neu, optional) | `sensor.ebusd_heatpump_…_heatpump_mode` (WP-Betriebsmodus) | 17.11.0 | optional |
| `flow_rate` (neu) | `sensor.ebusd_heatpump_…_heatpump_flowmeter` (l/min) | 17.11.3 | für die Wärme (G2) |
| `heat_power` | keine – aus Durchfluss × Spreizung (G2) | | |
| `electric_power` | `sensor.ebusd_heatpump_…_heatpump_inverter_nominal_power`? (17.12.0 „Wechselrichterleistung 0–15 kW“) | 17.12.0 | Werte prüfen: Nennwert oder Momentanwert |
| `strategy_select` | `sensor.ebusd_energymgr_…_z1_heat_therm_type_selection` (nur lesbar) | 4.2.1 | Zustände abfragen |
| `program` | `select.elco_ch_mode_zone1` (Cloud) – über ebusd: zu suchen | | offen |
| `max_flow_setpoint` (Fest) | `number.ebusd_energymgr_…_z1_heat_setpoint_temp_set` (T Soll Z1) | 4.0.2 | wahrscheinlich |
| `heating_curve_slope` | `number.ebusd_energymgr_…_z1_heat_slope` | 4.2.2 | |
| `heating_curve_shift` (neu) | `number.ebusd_energymgr_…_z1_heat_offset` | 4.2.3 | |
| `curve_room_setpoint` | `number.ebusd_energymgr_…_z1_day_temp` (T Tag); `z1_night_temp` (T Nacht) | 4.0.0/1 | |
| `curve_range` (neu) | `sensor.ebusd_energymgr_…_z1_heat_temp_range` (NT/HT) | 4.2.0 | |
| `room_influence` (neu, Prüfung) | `number.heating_ebusd_energymgr_…_z1_heat_room_temp_infl` | 4.2.4 | muss 0 sein |
| `flow_min`/`flow_max` | `number.ebusd_energymgr_…_z1_heat_water_min_temp` / `…_max_temp` | 4.2.6/5 | Grenzen |
| `heating_block` | `switch.ebusd_energymgr_…_heating_status_onoff` (Heizen aus) – Wirkung prüfen | | optional |
| `heating_limit` | Sommer/Winter-Grenze 4.1.1 – über ebusd: zu suchen | | optional |
| `error` | `sensor.ebusd_energymgr_…_error_error_code` | | |
| `hot_water_temperature` | `sensor.ebusd_energymgr_…_dhw_store_temp` | | nur Anzeige |

Die Automationen des Bruders, die Sollwerte schreiben (`elco_sollwert_*`, `elco_heizung_set_22grad_*`,
`elco_set_at_sun_30grad_heat`), sind fremde Schreiber (`heat_pump.md` 12) und müssen vor „Lernen + Regeln“ aus.

## 3. Was im Code generisch werden muss

Heute ist die Regelung schon profilgetrieben (Rollen, Zustände, Strategien `direct`/`curve`, weitere Geräte,
Budget, Grenzen). Gerätespezifisch sind noch:

- **G1 Weitere Geräte über MQTT.** `named_devices` sucht weitere Geräte „im selben Config-Entry mit passendem
  Modell“. Bei MQTT teilen sich alle Geräte (Zigbee2MQTT, ebusd …) einen Entry: Das Profil nennt zusätzlich den
  Hersteller (`devices.<name>.manufacturer`, ebusd: „ebusd.eu“), Match ebenso über Hersteller + Modell. Profil-Id
  `mqtt/ebusd_elco_aerotop` (Domain der Integration). Kein ebusd-Code in Sunflow.
- **G2 Abgeleitete Werte im Profil statt im Gerät.** Die Daikin-Integration liefert Verdichter an/aus und
  Wärmeleistung fertig, ebusd nur Rohwerte. Neu, allgemein: eine Rolle mit `on_above: 0` wird aus einer Zahl
  zu an/aus (Verdichter aus der Frequenz; erzeugt dieselben Start/Stopp-Ereignisse); `heat_power` darf im
  Profil `from_flow: {rate: flow_rate, unit: l/min}` sagen: Wärme = Durchfluss · 4,19 · (Vorlauf − Rücklauf),
  wie die Integration rechnet (`logic/derived.thermal_power`).
- **G3 Ohne Spitzenwert des Vorlaufs.** Die Schutzschicht lernt die Schwankung aus `tv_max − tv`. Ohne Rolle
  `flow_temperature_max` nimmt die Aufzeichnung als Spitze den höchsten Minutenwert des Vorlaufs der Zeile;
  die Schwankung wird gröber, aber gelernt (sonst bliebe die Regelung für immer `not_learned`).
- **G4 Eigene Heizkurve der WP allgemein.** `OwnCurve` kennt heute nur die RoCon-Form
  `Raum + Faktor · S · (Raum − Außen)^Exponent`. Neu im Profil-Block `curve`: Rollen `slope`, `room`, `shift`
  (Parallelverschiebung, wird addiert), `range` mit Grundwert je Bereich (Elco HT +10 K), Faktor, Exponent – und
  `write`: welche Parameter Sunflow schreibt (`[slope]`, `[shift]` oder beide) und in welcher Rangfolge. Grund:
  Bei Elco ist die Steilheit grob gestuft (0,1? bei 20 K Abstand ≈ 2 K Vorlauf je Schritt), die
  Parallelverschiebung (1 K oder 0,5 K) feiner – dann stellt Sunflow die Steilheit auf das Gelernte und regelt
  mit der Verschiebung. `OwnCurve.solve` wählt die Werte so, dass der Vorlauf-Soll dem Ziel am nächsten kommt.
  Faktor/Exponent/Grundwert bestimmt ein allgemeines Werkzeug aus der Aufzeichnung (wirksamer Vorlauf-Soll
  gegen Parameter und Außen), wie für die RoCon (`~/sunflow-analysis/rocon_curve/curve.py`).
- **G5 Raum-Soll der eigenen Kurve und Zeitprogramm.** RoCon: nur „Heizen“ nutzt Raumsoll 1 (`programs`). Elco:
  T Tag/T Nacht nach Zeitprogramm. Entweder nur im manuellen Modus regeln (`programs`), oder beide Raum-Soll
  auf denselben Wert schreiben (Profil `curve.room: [day, night]`). Entscheidung offen (6, Punkt 5).
- **G6 Prüfungen aus dem Profil.** Neu `requires_values` (z. B. `room_influence: 0`, Hydraulikschema): Sunflow
  zeigt `incompatible` mit dem Grund, statt gegen den Regler zu arbeiten.
- **G7 Sperre optional** (umgesetzt, `heat_pump.md` 11). Ohne `heating_block` schaltet Sunflow die WP bei
  festem Vorlauf über den kleinsten Stellwert der Entity aus, wenn dieser + gelernter Einschaltabstand nicht
  über dem Raum liegt; sonst hält es sie nicht an. Ein Profil ohne `heating_block` gilt als nie gesperrt.
- **G8 Langsame Werte.** ebusd liest manche Werte nur zyklisch (der Bruder hat eine Automation „ebus
  auslesen“). Je Rolle zählt `last_reported`; ist ein Wert älter als `max_age` (Profil, Standard 5 min), gilt die
  Zeile nicht als gültiger Heizbetrieb (`frozen: stale_value`). Start/Stopp-Erkennung braucht den Verdichter
  mindestens jede Minute.
- **G9 Texte aus dem Profil.** UI, Journal und Doku nennen heute „Max T-Vorlauf“, „HK-Funktion Fest“,
  „Raumsoll 1“, „HPSU“. Neu: Namen der geschriebenen Werte und Strategien aus dem Profil (`label`, `label_en`);
  ohne Angabe der Name der Entity in Home Assistant.
- **G10 Kein Neuschreiben gleicher Logik.** Aufzeichnung, Zustände, Korrektur, Heizkurve, Hausmodell,
  Schutzschicht, Budget, fremde Schreiber, Statistik bleiben gleich; sie lesen nur Rollen und Profilwerte.
  Tests laufen je Profil: die HPSU-Nachbildung (`tests/heat_pump_node.py`) bekommt eine ebusd-Nachbildung
  daneben, dieselben Szenarien laufen mit beiden.

## 4. Profil (Entwurf)

```yaml
profile: mqtt/ebusd_elco_aerotop
name: "Elco AEROTOP SPLIT (ebusd)"
source: {kind: core}
verified: {measure: none, control: none}
match: {integration: mqtt, manufacturer: "ebusd.eu", model: "energymgr"}   # Modellname prüfen
capabilities: [heat_pump]
devices:
  heatpump: {manufacturer: "ebusd.eu", model: "heatpump"}
roles:
  flow_temperature: {key: elco_hp_lwt_temp, device: heatpump, domain: [sensor], unit: "°C"}
  return_temperature: {key: elco_hp_ewt_temp, device: heatpump, domain: [sensor], unit: "°C"}
  outside_temperature: {key: ext_temp, domain: [sensor], unit: "°C"}
  flow_setpoint: {key: z1_setpoint_temp, domain: [sensor], unit: "°C"}
  compressor: {key: heatpump_compr_frequency, device: heatpump, domain: [sensor], on_above: 0}
  flow_rate: {key: heatpump_flowmeter, device: heatpump, domain: [sensor], unit: l/min}
  heat_power: {from_flow: {rate: flow_rate}}
  electric_power: {key: heatpump_inverter_nominal_power, device: heatpump, domain: [sensor], unit: kW, optional: true}
  activity: {key: heat_mode, domain: [sensor]}
  strategy_select: {key: z1_heat_therm_type_selection, domain: [sensor]}
  max_flow_setpoint: {key: z1_heat_setpoint_temp_set, domain: [number], unit: "°C", label: "T Soll Z1"}
  heating_curve_slope: {key: z1_heat_slope, domain: [number], label: "Heizkurve"}
  heating_curve_shift: {key: z1_heat_offset, domain: [number], label: "Parallelverschiebung"}
  curve_room_setpoint: {key: z1_day_temp, domain: [number], unit: "°C", label: "T Tag"}
  curve_range: {key: z1_heat_temp_range, domain: [sensor]}
  room_influence: {key: z1_heat_room_temp_infl, domain: [number, sensor]}
  error: {key: error_error_code, domain: [sensor]}
states:
  activity: {heating: [...], hot_water: [...], defrost: [...], idle: [...]}   # Zustände von ebusd abfragen
flow_control:
  requires_values: {room_influence: 0}
  strategies:
    fixed:
      when: {strategy_select: [...]}          # „Feste Vorlauftemperatur“
      setpoint_kind: direct
      write: {role: max_flow_setpoint, storage: eeprom}
    weather:
      when: {strategy_select: [...]}          # „Nur Außenfühler“, „Raum- und Außenfühler“
      setpoint_kind: curve
      curve:
        slope: {role: heating_curve_slope, storage: eeprom}
        shift: {role: heating_curve_shift, storage: eeprom}
        room: {role: curve_room_setpoint, storage: eeprom}
        outside: outside_temperature
        range: {role: curve_range, base_k: {low: 0, high: 10}}
        factor: ...; exponent: ...            # aus der Aufzeichnung (Schritt 3)
        write: [shift]                        # Steilheit nur auf das Gelernte, Feinregelung über die Verschiebung
  limits: {min: 20, max: 45}
  writes: {min_interval: 5min, per_day: 48, per_hour: 6}   # Speicherart unbekannt: wie EEPROM
```

## 5. Plan

1. **Daten vom Bruder** (vor jeder Zeile Code, siehe 6).
2. **Generisch, ohne neues Gerät:** G1–G3, G6–G10 mit Tests; die HPSU muss sich gleich verhalten (ganze Suite,
   Replays der eigenen Aufzeichnung).
3. **Elco nur lesen:** Profil mit den Leserollen, ebusd-Nachbildung in den Tests; beim Bruder Sunflow Edge mit
   „Nur Lernen“ – Aufzeichnung, Zustände, Heizkurve, Hausmodell, Statistik laufen. Daraus die Formel der
   Elco-Kurve (G4) und die Schwankung ohne Spitzenwert (G3) prüfen.
4. **Fest:** T Soll Z1 schreiben (zuerst virtuell, „würde schreiben“), dann „Lernen + Regeln“ mit dem Bruder.
5. **Witterungsgeführt:** G4/G5, Verschiebung (und Steilheit) schreiben, wie 4.
6. Doku (`docs/geraete.md`, Liste der unterstützten Geräte), Changelog, `verified` im Profil nachziehen.

## 6. Offen (vom Bruder zu liefern bzw. zu klären)

1. Geräteregister der ebusd-Geräte: Hersteller, Modell, `unique_id` je Entity (Export aus HA oder Liste).
2. Zustände/Optionen der Enum-Sensoren: `heat_mode`, `heatpump_mode`, `z1_heat_therm_type_selection`,
   `z1_heat_temp_range`, `heat_request_mode`; Bereich und Schritt der Numbers (Steilheit, Verschiebung, T Soll Z1).
3. **Fest:** Wann fordert die Zone im Modus „Feste Vorlauftemperatur“ Wärme an (Zeitprogramm, Raumthermostat,
   4.2.9)? Test: 4.2.1 auf Fest, T Soll Z1 ändern, `flow_setpoint` und Verdichter beobachten.
4. Welcher Sensor ist der wirksame Vorlauf-Soll; ist `inverter_nominal_power` ein Momentanwert?
5. Zeitprogramm oder manueller Modus (G5); wird T Nacht genutzt?
6. ebusd: wie oft werden die Werte gelesen (Abfrageintervall, `automation.ebus_auslesen`)? Ist Schreiben
   freigegeben? Speichert der Energy Manager die Parameter dauerhaft (Budget)?
7. 2–3 Tage HA-History dieser Entities, möglichst mit einer Änderung von Steilheit/Verschiebung (für die Formel).
8. Raumfühler: welche Raumtemperaturen gibt es (Sunflow braucht Räume, unabhängig vom Regler)?

## 7. Vorgehen in Runden und Stand

Iterativ mit dem Nutzer der Anlage: er installiert Sunflow, übernimmt die Wärmepumpe mit „Nur Lernen“ und
schickt den Datenexport; dessen Diagnose (`heat_pump_device.md` 1.4) beantwortet die offenen Punkte aus 6.

**Runde 0 (umgesetzt):**
- Diagnose im Datenexport (`heat_pump_diagnosis.json`): Geräte, Entities, Zustände, Bereiche, History 7 Tage,
  Bindung der Rollen.
- G1: weitere Geräte über Hersteller und Schlüssel (`devices.<name>.requires`, `resolver.device_fits`);
  MQTT als geteilte Integration (`discovery.SHARED_INTEGRATIONS`): nur unterstützt, wo ein Profil passt.
- G2: `on_above` (Verdichter aus der Frequenz, auch Start/Stopp-Ereignisse), `flow_control.heat_from_flow`
  (Wärme aus Durchfluss · Spreizung, Einheit aus der Entity), `flow_control.fault` (Muster eines Fehlers).
- G3: ohne Rolle `flow_temperature_max` ist die Spitze der Zeile der höchste Minutenwert des Vorlaufs.
- G6: `flow_control.requires_values` (Raumeinfluss 0).
- Bedingungen einer Strategie als Liste (`when: {strategy_select: [a, b]}`); die Zustandsprüfung verlangt je
  Zustand/Bedingung einen angebotenen Schlüssel und lässt Text-Sensoren ohne `options` aus.
- G9 (Teil): Namen der geschriebenen Werte aus dem Profil (`label`, `label_en`; RoCon „Max T-Vorlauf“, Elco
  „T Soll Z1“) in Status, Journal, Verlauf; die langen Hilfetexte nennen noch die HPSU.
- Profil-Entwurf `mqtt/ebusd_elco_aerotop` (nur „Fest“), Nachbildung `tests/ebusd_node.py`, Tests
  `tests/test_heat_pump_ebusd.py`.

**Offen nach Runde 0:** G4/G5 (eigene Kurve der Elco, Formel aus der Aufzeichnung), G8 (langsame Werte; erst
die Abfrageintervalle aus der Diagnose), G9 Rest (Hilfetexte), Zustände und Schlüssel aus der Diagnose.

**Runde 1 (Nutzer der Anlage):**
1. Sunflow Edge (offizielles Repository) installieren und einrichten; unter Einstellungen → Wärmepumpe die
   Räume eintragen.
2. Einrichtung → Geräte: bei „MQTT“ die Wärmepumpe „ebusd energymgr“ übernehmen. Erscheint sie nicht oder
   als „nicht erkannt“: trotzdem weiter mit Schritt 4.
3. Modus „Nur Lernen“ lassen (Standard; Sunflow schreibt nichts an die Wärmepumpe).
4. Sofort Analyse → Schattenbetrieb → „Daten exportieren“ und schicken; nach 1–2 Tagen erneut.
