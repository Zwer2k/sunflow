# Geräteanbindung der Wärmepumpe (Integration, Profil, Kompatibilität)

Ergänzung zu `heat_pump.md`: wie Sunflow eine Wärmepumpe erkennt, ihre Entities findet und prüft. Umgesetzt.

## 1. Geräteanbindung

### 1.1 Integration Daikin Heat Pump Control

Die Rotex HPSU / Daikin Altherma (RoCon-Regler) bindet die HA-Integration Daikin Heat Pump Control
(Domain `daikin_heat_pump_control`, HACS) an; die ESPs laufen nur als Bridge. Ein Config-Entry je
HA-Instanz, darin:

| Gerät | Modell | Inhalt |
|---|---|---|
| „Daikin Bridge …“ (je ESP) | `CAN bridge`, `UART bridge`, `CAN + UART bridge` | Diagnose des ESP |
| „Daikin CAN“ (unter seiner Bridge) | `RoCon (CAN)` | Regler, lesen und schreiben |
| „Daikin UART“ (unter seiner Bridge) | `Indoor unit (UART)` | Innengerät, nur lesen |
| „Daikin Heat Pump“ (ohne Bridge) | `Water side (CAN/UART)` | Werte der Wasserseite (thermische Leistung, Spreizung, `tv_max`, Differenzen), gerechnet aus der in der Integration gewählten Quelle von Tv, Tr und TvBH (CAN oder UART) |

Für Sunflow wichtig:
- `unique_id` = `<entry_id>_<bus>_<schlüssel>`; der Schlüssel (`tv`, `max_target_flow_temp`, …) ist stabil
  und unabhängig von Sprache und Namen. Rollen finden ihre Entity deshalb wie bei jeder Integration über
  das Ende der `unique_id` (`bind_roles`).
- Zustände sind sprachneutrale Schlüssel: Auswahlen (`select`) und Text-Sensoren (`sensor` mit
  Geräteklasse `enum`) zeigen Schlüssel (`heating`, `hot_water`, `defrosting`, Fehlercodes `no_error`,
  `e9001`, Warnungen `w8006`), ihre möglichen Werte stehen im Attribut `options`; Ein/Aus-Einstellungen
  sind `switch`, Zustände wie der Kompressor `binary_sensor`.
- Die Werte der Wasserseite tragen die gewählten Quellen als Attribute `flow_source`, `return_source`,
  `tvbh_source` (`can`/`uart`); ihre `unique_id` behält das Präfix des Busses (`<entry_id>_can_thermal_power`).
- Zahlen (`number`) melden `min`, `max`, `step` als Attribute (Max T-Vorlauf 20–90 °C in 0,1 K).
- Schreiben: `number.set_value`, `switch.turn_on/off`, `select.select_option`. Die Integration schreibt
  nur bei echter Änderung, liest sofort zurück und meldet Fehler (z. B. nicht Master an der Bridge); ein
  Budget legt sie nicht fest – das macht Sunflow (`heat_pump.md` 12).

### 1.2 Erkennung, weitere Geräte und Quellen

- Profil `daikin_heat_pump_control/rocon` (`profiles/heat_pumps/`): `match` auf die Integration, das
  Modell `RoCon (CAN)` und die Schlüssel `tv`, `max_target_flow_temp`. Übernommen wird das CAN-Gerät.
- Die Bus-Geräte hängen unter ihrer Bridge (`via_device_id`). Ein Untergerät, dessen Modell ein Profil
  nennt, wird als eigenes Gerät erkannt (`discovery.py`, `match_profile(by_model=True)`); die Bridge
  selbst gilt dann nicht als „nicht erkannt“.
- **Weitere Geräte** (Profilfeld `devices`, Name → Modell, Hersteller und/oder Schlüssel `requires`): je das
  eine andere Gerät desselben Config-Entrys, das zu allen Angaben passt (`resolver.device_fits`); kein oder mehr
  als ein passendes Gerät: keins (`resolver.named_devices`). Schlüssel unterscheiden die Geräte einer
  Integration, die sich viele teilen (MQTT, `heat_pump_ebusd.md`). Eine Rolle mit `device` wird an diesem Gerät gesucht (`bind_device_roles`):
  `water` (Pflicht: thermische Leistung, `tv_max`) und `uart` (`optional: true`: Tv des Innengeräts,
  Kompressorstrom und -drehzahl; fehlt das Gerät, entfallen diese Rollen ohne Meldung). Weitere Geräte
  erscheinen in der Erkennung nicht als „nicht erkannt“. Ob CAN und UART auf einem oder zwei ESPs
  laufen, spielt keine Rolle.
- **Quelle** (Rollenfeld `source`): Tv, TvBH und Tr liest Sunflow von dem Bus, den der Nutzer in der
  Integration gewählt hat (der Fühler des anderen Busses kann falsch laufen). Das Attribut
  (`flow_source`, `tvbh_source`, `return_source`) einer Entity der Wasserseite nennt den Bus; `uart`
  liest den Schlüssel am UART-Gerät (`tv`, `tv_bh`, `tr`), sonst gilt der eigene (CAN). Fehlt das Gerät
  der gewählten Quelle, ist die Rolle leer – kein stilles Ausweichen.
- Gespeichert wird wie bei allen Geräten nur `ha_device_id` des CAN-Geräts. Wird die Integration
  gelöscht und neu angelegt, ist das Gerät neu zu übernehmen.

### 1.3 Kompatibilität und Erreichbarkeit

Sunflow prüft genau das, was es benutzt, aus dem, was Home Assistant meldet (`heat_pump/entities.py`:
Registry und Zustands-Attribute; `heat_pump/compat.py`: Anforderungen je Rolle aus dem Profil,
`role_requirements`). Je Rolle (Rollen eines fehlenden optionalen Geräts ausgenommen):
- Entity vorhanden und aktiviert (eine deaktivierte wird genannt; beim Übernehmen schaltet Sunflow die
  nötigen ein);
- Domain passt (Rollenfeld `domain`, bei der beschriebenen Rolle immer `number`);
- Einheit passt (`unit_of_measurement`);
- Zustände: je kanonischem Zustand, je Bedingung einer Strategie (`flow_control.strategies.*.when`, ein
  Schlüssel oder eine Liste) und je Stellung von `flow_control.heating_block` ist mindestens ein Schlüssel in
  `options` bzw. on/off. Ein Text-Sensor ohne `options` (ebusd) lässt sich nicht prüfen; unbekannte Zustände
  stehen dann im Journal, wenn sie vorkommen;
- Werte, die der Regler haben muss (`flow_control.requires_values`, z. B. Raumeinfluss 0), sonst
  `incompatible` mit „steht auf … , Sunflow braucht …“;
- beschriebene Rolle (`flow_control.strategies.*.write.role`, HPSU `max_flow_setpoint`): `min`/`max`
  decken `flow_control.limits`, Schrittweite höchstens `MAX_SETPOINT_STEP_K` = `DEADBAND_K` (0,5 K); die
  Rollen der eigenen Kurve (`strategies.*.curve.slope`/`room`) sind `number`, Bereich und Schrittweite nimmt
  Sunflow von ihrer Entity.

Einheit, Zustände und Bereich werden nur an einer erreichbaren Entity geprüft (HA zeigt ohne Wert keine
Attribute).

Ergebnis (`heat_pump/link.py`, `HeatPumpLinks`, jede Minute vor der Aufzeichnung und gleich nach dem
Übernehmen):
- `not_found`: HA-Gerät fehlt.
- `unavailable`: alle gebundenen Entities nicht verfügbar (Bridge weg); nicht gemeldet, Sunflow schreibt
  nichts.
- `incompatible`: eine Pflichtrolle fehlt oder passt nicht → nicht nutzbar, nicht schreiben
  (`heat_pump.md` 12), Grund in Zusammenfassung und Journal („Schlüssel `max_target_flow_temp` fehlt“).
- `compatible`: nutzbar; fehlende optionale Rollen als Hinweis.
Jede Änderung des Ergebnisses steht einmal im Journal und im Log. Stand je Gerät:
`GET /api/v1/heat_pump/status`.

Felder, die Sunflow nicht nutzt, werden nicht geprüft und können sich frei ändern.

### 1.4 Diagnose im Datenexport

Der Datenexport enthält `heat_pump_diagnosis.json` (`heat_pump/diagnosis.py`), um Wärmepumpen anderer
Hersteller anzubinden oder eine nicht erkannte zu verstehen, ohne Rückfrage:
- **Kandidaten:** übernommene Wärmepumpen, Geräte, die mindestens 3 Schlüssel der Rollen eines
  Wärmepumpen-Profils ihrer Integration tragen (auch wenn das Profil nicht passt), deren weitere Geräte und
  Geräte desselben Herstellers im selben Config-Entry. Sonst nichts aus Home Assistant.
- Je Gerät: Registereintrag (Hersteller, Modell, Config-Entry, Integration), passendes oder nächstes Profil
  mit dem, was fehlt, und je Entity `unique_id`, Zustand, Attribute (Optionen, Bereich, Schritt) und
  `last_changed`/`last_reported`.
- Die Recorder-History dieser Entities der letzten 7 Tage ohne Attribute (je Entity höchstens 20 000 Werte).
- Je übernommene Wärmepumpe: Status der Prüfung und je Rolle Entity, Rohwert, Wert und was die Entity bietet.
Ein Fehler steht in der Datei, der Export selbst gelingt trotzdem. Nicht im Import.

### 1.5 Hersteller ohne eigene Integration (MQTT)

Eine Integration, die sich viele Geräte teilen (`SHARED_INTEGRATIONS`: MQTT mit Zigbee2MQTT, ebusd …), gilt
in der Erkennung nur als unterstützt, wenn ein Gerät zu einem Profil passt (oder dessen weiteres Gerät ist);
ein Gerät ohne Profil wird nur erklärt („nicht erkannt“), wenn es einen Schlüssel trägt, den ein Profil
verlangt. Wer ebusd nicht hat, sieht von MQTT also nichts Neues. Ändert sich das Profil,
steigt `version`; die Zusammenfassung weist auf Geräte hin, die mit einer älteren Version übernommen
wurden.

---

## 2. Geräteprofil (umgesetzt, `profiles/heat_pumps/daikin_heat_pump_control/rocon.yaml`)

Sunflow beschreibt Geräte über Profile (`profiles/`, Schema `schema/profile.schema.json`): Erkennung,
Rollen, Steuerung und Grenzen. Für Wärmepumpen kamen ins Schema: das Rollenfeld `domain` als Liste,
`devices` mit den Rollenfeldern `device` und `source`, `states` und `flow_control`. Weitere Wärmepumpen bekommen nur ein eigenes Profil dieser Art.

```yaml
profile: daikin_heat_pump_control/rocon
name: "Rotex HPSU / Daikin Altherma (Daikin Heat Pump Control)"
name_en: "Rotex HPSU / Daikin Altherma (Daikin Heat Pump Control)"
source: {kind: hacs, repo: wrfz/daikin-heat-pump-control}
verified: {measure: simulated}
version: 2
match:
  integration: daikin_heat_pump_control
  # The CAN device; it hangs below its bridge, as does the UART device
  model: "RoCon (CAN)"
  requires: [tv, max_target_flow_temp]

capabilities: [heat_pump]

# Further devices of the same config entry
devices:
  # Values of the water side; their attributes name the chosen sources (flow_source, return_source, tvbh_source)
  water: {model: "Water side (CAN/UART)"}
  uart: {model: "Indoor unit (UART)", optional: true}

roles:
  # Tv, TvBH and Tr from the bus the user chose in the integration (the sensor of the other can be off)
  flow_temperature:
    key: tv
    domain: [sensor]
    unit: "°C"
    source: {device: water, attribute: flow_source, buses: {uart: {device: uart, key: tv}}}
  flow_temperature_bh:
    key: tvbh
    domain: [sensor]
    unit: "°C"
    source: {device: water, attribute: tvbh_source, buses: {uart: {device: uart, key: tv_bh}}}
  return_temperature:
    key: tr
    domain: [sensor]
    unit: "°C"
    source: {device: water, attribute: return_source, buses: {uart: {device: uart, key: tr}}}
  # The setpoint the heat pump currently regulates with
  flow_setpoint: {key: target_supply_temperature, domain: [sensor], unit: "°C"}
  heat_power: {key: thermal_power, device: water, domain: [sensor], unit: kW}
  # Highest flow temperature between two Tv values of the flow source (read every 2 s)
  flow_temperature_max: {key: tv_max, device: water, domain: [sensor], unit: "°C"}
  outside_temperature: {key: temperature_outside, domain: [sensor], unit: "°C"}
  # Sensor of the outdoor unit (TA2); selectable as the outside temperature (house.outside_source)
  outside_temperature_unit: {key: ta2, domain: [sensor], unit: "°C", optional: true}
  compressor: {key: status_kompressor, domain: [binary_sensor]}
  program: {key: operating_mode, domain: [select]}
  activity: {key: mode_of_operating, domain: [sensor]}
  strategy_select: {key: hk_function, domain: [select]}
  bypass_valve: {key: bypass_valve, domain: [sensor], unit: "%"}
  # Room thermostat input: on = heating blocked, off = released
  heating_block: {key: room_therm, domain: [switch]}
  error: {key: error_code, domain: [sensor]}
  # Max T-Vorlauf: the set value of the strategy "fixed"; written, so checked as a number with range and step
  max_flow_setpoint: {key: max_target_flow_temp, domain: [number], unit: "°C"}
  # Slope of the heat pump's own heating curve: start value of Sunflow's curve (heat_pump.md 8); written with
  # the strategy weather (5.1)
  heating_curve_slope: {key: heating_curve, domain: [number], optional: true}
  # Room setpoint of the own curve in the program "heating" (Raumsoll 1); written with the strategy weather
  curve_room_setpoint: {key: target_room1_temperature, domain: [number], unit: "°C", optional: true}
  # Heating limit by day: above it (+1 K) the heat pump switches the heating circuit off; keys in °C or off
  heating_limit: {key: heating_limit_day, domain: [select], optional: true}
  # Heating curve adaptation: while on, the heat pump may set the slope itself
  curve_adaptation: {key: heating_curve_adaptation, domain: [switch], optional: true}
  outdoor_unit: {key: outdoor_unit, domain: [select], optional: true}
  electric_energy: {key: total_electrical_energy, domain: [sensor], unit: kWh, optional: true}
  # Electric power as the integration takes it for its COP: the inverter's primary current at the mains voltage
  # (without fan, pump and controller, a little low); an entity of its own is chosen as a role override
  electric_power: {key: inverter_power, device: uart, domain: [sensor], unit: kW, optional: true}
  # Values of the indoor unit; its Tv is kept with each compressor stop (which Tv the heat pump switches by)
  flow_temperature_uart: {key: tv, device: uart, domain: [sensor], unit: "°C", optional: true}
  compressor_current: {key: inv_prim_current, device: uart, domain: [sensor], unit: A, optional: true}
  compressor_speed: {key: inv_freq, device: uart, domain: [sensor], unit: rpm, optional: true}

states:
  program:
    heating: [heating, lowering, automatic_1, automatic_2]
    summer: [summer]
    standby: [standby]
    cooling: [cooling]
  activity:
    heating: [heating]
    hot_water: [hot_water]
    defrost: [defrosting]
    idle: [standby]
    cooling: [cooling]

flow_control:
  strategies:
    fixed:
      when: {strategy_select: fixed}
      setpoint_kind: direct
      write: {role: max_flow_setpoint, storage: eeprom}
    weather:
      when: {strategy_select: weather_dependent}
      setpoint_kind: curve
      curve:
        slope: {role: heating_curve_slope, storage: eeprom}
        room: {role: curve_room_setpoint, storage: eeprom}
        # The averaged outside temperature the controller reckons with, with or without its own sensor
        outside: outside_temperature
        # Determined from the flow setpoints of several plants (sd 0.25 K)
        factor: 1.8
        exponent: 0.8
        # Only "heating" uses Raumsoll 1 all day; the automatic programs switch between Raumsoll 1-3 and lowering
        programs: [heating]
        # The controller switches the heating circuit off 1 K above the heating limit, on again below it
        heating_limit: {role: heating_limit, off_above_k: 1.0}
        adaptation: curve_adaptation
  adopt_delay: 60s
  # Start values for underfloor heating; the user sets them per heat pump
  limits: {min: 25, max: 40}
  heat_power: {min: 0.6}
  settle_after_bypass: 10min
  # Quoted: YAML 1.1 reads a bare on/off as true/false
  heating_block: {"on": "on", "off": "off", min_duration: 20min}
  # Deadband: Sunflow's default (heat_pump/defaults.py, DEADBAND_K)
  writes: {min_interval: 5min, protect_interval: 2min, per_day: 48, emergency_per_day: 24, per_hour: 6}
  frozen_after: {hot_water: 10min, defrost: 10min}
```

`flow_control`:
- `strategies`: je Strategie die Bedingung `when` (Rolle → Zustand, hier `strategy_select`),
  `setpoint_kind` (`direct`/`curve`), optional `enabled` und entweder `write: {role, storage}` (ein Vorlauf,
  hier Max T-Vorlauf) oder `curve` (die eigene Heizkurve der WP, heat_pump.md 5.1): die geschriebenen Rollen
  `slope` und `room`, die Rolle der Außentemperatur, mit der die WP rechnet, Faktor und Exponent ihrer Formel,
  optional die Programme (`programs`, Schlüssel der Rolle `program`), in denen geregelt wird, die Heizgrenze
  (`heating_limit: {role, off_above_k}`) und die Heizkurvenadaption (`adaptation`). Geschrieben wird über
  **Rollen**, nicht über Schlüssel: Sie müssen in `roles` stehen und werden in der Kompatibilitätsprüfung als
  beschreibbar geprüft (1.3; die Rollen der Kurve nur als `number`, in ihrem eigenen Bereich).
- `limits` (Stellwertbereich, Startwerte), `heat_power` (Startwert der kleinsten Leistung in kW; die höchste
  wird nur gelernt, ein `max` wird nicht verwendet), `adopt_delay`, `settle_after_bypass`, `frozen_after`:
  Parameter für Zustände, Grenzen und Schutz (heat_pump.md, 4, 10, 11, 13).
- `heating_block`: Zustände für gesperrt/frei der Rolle `heating_block` (bei einem `select` die Option,
  bei einem `switch` on/off), Mindestdauer.
- `writes`: Mindestabstände und Budget (heat_pump.md, 12). Die Totzone des Schreibens steht nicht im Profil:
  Sie ist die gemessene Schwankung der Anlage (heat_pump.md, 11, 12). `deadband` (ohne Angabe `DEADBAND_K`,
  0,5 K) ist nur noch die Schwelle für „die WP begrenzt den Vorlauf selbst“ (heat_pump.md, 4).
Beim Laden prüft Sunflow, dass `states` und `flow_control` nur Rollen des Profils nennen.

Fehler (`heat_pump/states.py`): eine Störung ist ein Fehlercode-Schlüssel eines E-Codes (`e9001`),
Warnungen (`w8006`) und `no_error` nicht. Ein Zustand, den die Entity nicht in `options` führt, gilt als
unbekannt (Journal).
