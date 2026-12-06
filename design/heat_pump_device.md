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

Für Sunflow wichtig:
- `unique_id` = `<entry_id>_<bus>_<schlüssel>`; der Schlüssel (`tv`, `max_target_flow_temp`, …) ist stabil
  und unabhängig von Sprache und Namen. Rollen finden ihre Entity deshalb wie bei jeder Integration über
  das Ende der `unique_id` (`bind_roles`).
- Zustände sind sprachneutrale Schlüssel: Auswahlen (`select`) und Text-Sensoren (`sensor` mit
  Geräteklasse `enum`) zeigen Schlüssel (`heating`, `hot_water`, `defrosting`, Fehlercodes `no_error`,
  `e9001`, Warnungen `w8006`), ihre möglichen Werte stehen im Attribut `options`; Ein/Aus-Einstellungen
  sind `switch`, Zustände wie der Kompressor `binary_sensor`.
- Zahlen (`number`) melden `min`, `max`, `step` als Attribute (Max T-Vorlauf 20–90 °C in 0,1 K).
- Schreiben: `number.set_value`, `switch.turn_on/off`, `select.select_option`. Die Integration schreibt
  nur bei echter Änderung, liest sofort zurück und meldet Fehler (z. B. nicht Master an der Bridge); ein
  Budget legt sie nicht fest – das macht Sunflow (`heat_pump.md` 12).

### 1.2 Erkennung und Begleiter

- Profil `daikin_heat_pump_control/rocon` (`profiles/heat_pumps/`): `match` auf die Integration, das
  Modell `RoCon (CAN)` und die Schlüssel `tv`, `max_target_flow_temp`. Übernommen wird das CAN-Gerät.
- Die Bus-Geräte hängen unter ihrer Bridge (`via_device_id`). Ein Untergerät, dessen Modell ein Profil
  nennt, wird als eigenes Gerät erkannt (`discovery.py`, `match_profile(by_model=True)`); die Bridge
  selbst gilt dann nicht als „nicht erkannt“.
- **Begleiter** (Profilfeld `companion`): das eine andere Gerät desselben Config-Entrys, dessen Modell
  `companion.match.model` entspricht (`Indoor unit (UART)`). Seine Rollen sind alle optional
  (Tv des Innengeräts, Kompressorstrom und -drehzahl). Kein oder mehr als ein passendes Gerät: keine
  Begleiter-Rollen. Ob CAN und UART auf einem oder zwei ESPs laufen, spielt keine Rolle.
- Gespeichert wird wie bei allen Geräten nur `ha_device_id` des CAN-Geräts. Wird die Integration
  gelöscht und neu angelegt, ist das Gerät neu zu übernehmen.

### 1.3 Kompatibilität und Erreichbarkeit

Sunflow prüft genau das, was es benutzt, aus dem, was Home Assistant meldet (`heat_pump/entities.py`:
Registry und Zustands-Attribute; `heat_pump/compat.py`: Anforderungen je Rolle aus dem Profil,
`role_requirements`). Je Rolle (Begleiter eingeschlossen, wenn gefunden):
- Entity vorhanden und aktiviert (eine deaktivierte wird genannt; beim Übernehmen schaltet Sunflow die
  nötigen ein);
- Domain passt (Rollenfeld `domain`, bei der beschriebenen Rolle immer `number`);
- Einheit passt (`unit_of_measurement`);
- Zustände: alle Schlüssel, auf die Sunflow reagiert (aus `states`, `flow_control.strategies.*.when`,
  `flow_control.heating_block`), sind in `options` bzw. on/off;
- beschriebene Rolle (`flow_control.strategies.*.write.role`, HPSU `max_flow_setpoint`): `min`/`max`
  decken `flow_control.limits`, Schrittweite höchstens `MAX_SETPOINT_STEP_K` = `DEADBAND_K` (0,5 K).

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

Felder, die Sunflow nicht nutzt, werden nicht geprüft und können sich frei ändern. Ändert sich das Profil,
steigt `version`; die Zusammenfassung weist auf Geräte hin, die mit einer älteren Version übernommen
wurden.

---

## 2. Geräteprofil (umgesetzt, `profiles/heat_pumps/daikin_heat_pump_control/rocon.yaml`)

Sunflow beschreibt Geräte über Profile (`profiles/`, Schema `schema/profile.schema.json`): Erkennung,
Rollen, Steuerung und Grenzen. Für Wärmepumpen kamen ins Schema: das Rollenfeld `domain` als Liste,
`companion`, `states` und `flow_control`. Weitere Wärmepumpen bekommen nur ein eigenes Profil dieser Art.

```yaml
profile: daikin_heat_pump_control/rocon
version: 1
match:
  integration: daikin_heat_pump_control
  model: "RoCon (CAN)"
  requires: [tv, max_target_flow_temp]
capabilities: [heat_pump]

roles:                      # domain: erlaubte Entity-Domains
  flow_temperature:     {key: tv, domain: [sensor], unit: "°C"}
  flow_temperature_bh:  {key: tvbh, domain: [sensor], unit: "°C"}
  return_temperature:   {key: tr, domain: [sensor], unit: "°C"}
  flow_setpoint:        {key: target_supply_temperature, domain: [sensor], unit: "°C"}
  heat_power:           {key: thermal_power, domain: [sensor], unit: kW}
  flow_temperature_max: {key: tv_max, domain: [sensor], unit: "°C"}   # Spitze zwischen zwei tv-Werten
  outside_temperature:  {key: temperature_outside, domain: [sensor], unit: "°C"}
  outside_temperature_unit: {key: ta2, domain: [sensor], unit: "°C", optional: true}   # Fühler Außengerät
  compressor:           {key: status_kompressor, domain: [binary_sensor]}
  program:              {key: operating_mode, domain: [select]}
  activity:             {key: mode_of_operating, domain: [sensor]}
  strategy_select:      {key: hk_function, domain: [select]}
  bypass_valve:         {key: bypass_valve, domain: [sensor], unit: "%"}
  heating_block:        {key: room_therm, domain: [switch]}   # on = gesperrt, off = frei
  error:                {key: error_code, domain: [sensor]}
  max_flow_setpoint:    {key: max_target_flow_temp, domain: [number], unit: "°C"}   # Max T-Vorlauf, beschrieben
  heating_curve_slope:  {key: heating_curve, domain: [number], optional: true}   # Startwert S₀ (heat_pump.md 8)
  outdoor_unit:         {key: outdoor_unit, domain: [select], optional: true}
  electric_energy:      {key: total_electrical_energy, domain: [sensor], unit: kWh, optional: true}

companion:
  profile: daikin_heat_pump_control/indoor_unit
  match: {model: "Indoor unit (UART)"}   # anderes Gerät desselben Config-Entrys
  roles:
    flow_temperature_uart: {key: tv, domain: [sensor], unit: "°C", optional: true}
    compressor_current: {key: inv_prim_current, domain: [sensor], unit: A, optional: true}
    compressor_speed:   {key: inv_freq, domain: [sensor], unit: rpm, optional: true}

states:
  program:  {heating: [heating, lowering, automatic_1, automatic_2], summer: [summer],
             standby: [standby], cooling: [cooling]}
  activity: {heating: [heating], hot_water: [hot_water],
             defrost: [defrosting], idle: [standby], cooling: [cooling]}

flow_control:
  strategies:
    fixed:   {when: {strategy_select: fixed}, setpoint_kind: direct,
              write: {role: max_flow_setpoint, storage: eeprom}}
    weather: {when: {strategy_select: weather_dependent}, setpoint_kind: curve, enabled: false}
  compressor_rules: {start_margin: 3.0, stop_margin: 3.0}
  learned_defaults: {steady_swing: 0.5}
  adopt_delay: 60s
  limits: {min: 25, max: 40}                  # Startwerte Fußboden, Nutzer stellt ein
  heat_power: {min: 0.6, max: 6.0}            # kW, Startwerte; später gelernt
  settle_after_bypass: 10min                  # BPV muss so lange 0 % sein, sonst Übergang
  heating_block: {"on": "on", "off": "off", min_duration: 20min}   # in YAML quoten (sonst true/false)
  writes: {min_interval: 5min, protect_interval: 2min,   # Totzone: DEADBAND_K (0,5 K), im Profil überschreibbar
           per_day: 48, emergency_per_day: 24, per_hour: 6}
  frozen_after: {hot_water: 10min, defrost: 10min}
```

`flow_control`:
- `strategies`: je Strategie die Bedingung `when` (Rolle → Zustand, hier `strategy_select`),
  `setpoint_kind` (`direct`/`curve`), optional `enabled` und `write: {role, storage}`. Geschrieben wird
  über eine **Rolle**, nicht über einen Schlüssel: Die Rolle (`max_flow_setpoint`) muss in `roles`
  stehen und wird in der Kompatibilitätsprüfung als beschreibbar geprüft (1.3).
- `limits` (Stellwertbereich, Startwerte), `heat_power`, `compressor_rules`, `learned_defaults`,
  `adopt_delay`, `settle_after_bypass`, `frozen_after`: Parameter für Zustände, Grenzen und Schutz
  (heat_pump.md, 4, 10, 11).
- `heating_block`: Zustände für gesperrt/frei der Rolle `heating_block` (bei einem `select` die Option,
  bei einem `switch` on/off), Mindestdauer.
- `writes`: Mindestabstände und Budget (heat_pump.md, 12); `deadband` nur, wenn ein Profil von `DEADBAND_K`
  abweicht.
Beim Laden prüft Sunflow, dass `states` und `flow_control` nur Rollen des Profils nennen.

Fehler (`heat_pump/states.py`): eine Störung ist ein Fehlercode-Schlüssel eines E-Codes (`e9001`),
Warnungen (`w8006`) und `no_error` nicht. Ein Zustand, den die Entity nicht in `options` führt, gilt als
unbekannt (Journal).
