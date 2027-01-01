# Sunflow-Integration in Home Assistant

**Deutsch** · [English](en/integration.md)

Die Integration verbindet Home Assistant mit der Sunflow-App. Sie bringt die gelernte
PV-Prognose ins Energie-Dashboard, zeigt Plan und Steuerung als Entitäten und lässt
Sunflow aus Automationen bedienen. Gerechnet und gesteuert wird weiter in der App.

Die Integration braucht die Sunflow-App; ohne sie tut sie nichts.

## Installation

Mit HACS: in HACS nach „Sunflow“ suchen, herunterladen und Home Assistant neu starten
(oder direkt [in HACS öffnen](https://my.home-assistant.io/redirect/hacs_repository/?owner=Zwer2k&repository=sunflow&category=integration)). Updates bietet HACS dann mit jeder neuen
Sunflow-Version an.

Ohne HACS: den Ordner `custom_components/sunflow_ems` aus dem Repository nach
`/config/custom_components/` kopieren und Home Assistant neu starten.

## Einrichtung

- **Automatisch:** Die App meldet sich beim Supervisor. Home Assistant zeigt die
  Integration unter „Einstellungen → Geräte & Dienste“ als gefunden an; ein Klick
  verbindet sie. Auch wer die Integration selbst über „Integration hinzufügen“ sucht, muss
  nichts eintragen: Sie holt Adresse und Schlüssel der laufenden App vom Supervisor. Läuft
  keine App, sagt sie das und bittet, die App zu installieren und zu starten.
- **Von Hand** (ohne Supervisor, z. B. Home Assistant Container, oder für eine App auf einem
  anderen Rechner): In Sunflow unter „Integrationen → Sunflow-Integration in Home Assistant →
  Zugangsdaten anzeigen“ stehen Adresse und Schlüssel. Beides beim Hinzufügen der
  Integration eintragen.

## Geräte

| Gerät | Inhalt |
|---|---|
| Sunflow | Plan, Steuerung, Verbraucher, Kalender |
| Sunflow PV-Prognose · Gesamt | Prognose der ganzen PV |
| Sunflow PV-Prognose · *Anlage* | eine je Wechselrichter |
| Sunflow PV-Prognose · *Fläche* | eine je Prognose-Fläche (z. B. Dach Süd-Ost, Carport) |
| Sunflow PV-Strings | Energie und Leistung je PV-String |

Jede Prognose ist ein eigener Eintrag der Integration, weil das Energie-Dashboard
Prognosen nach Eintrag auswählt. Welche Arten es gibt (gesamt, je Wechselrichter, je
Fläche/String), stellst du in Sunflow unter „Integrationen → Sunflow-Integration in Home
Assistant“ ein. Neue Flächen und Anlagen legt die Integration selbst an, abgewählte
entfernt sie wieder; einen in Home Assistant gelöschten Prognose-Eintrag legt sie nicht
erneut an, solange er angeboten bleibt.

## Prognose im Energie-Dashboard

1. Unter „Einstellungen → Dashboards → Energie → Solarmodule“ die Solarquelle bearbeiten.
2. Bei „Prognose der Solarproduktion“ den passenden Sunflow-Eintrag wählen: „Gesamt“ für
   eine einzige Quelle, die Anlage für einen Wechselrichter oder die Fläche für einen String.
3. Für Strings ohne eigenen Energiezähler die Sensoren „*String* Energie“ des Geräts
   „Sunflow PV-Strings“ als Solarquelle nehmen.

Die Prognose ist die der gewählten Quelle (Solcast, Forecast.Solar) mit der gelernten
Korrektur je Fläche, stündlich über die volle Reichweite der Quelle. Zurückliegende
Stunden (auch die vergangenen 31 Tage) kommen aus der Prognose, die Sunflow damals
aufgezeichnet hat.
Je Prognose gibt es zusätzlich die Sensoren „Prognose heute“, „Prognose Rest heute“,
„Prognose morgen“ und „Prognose Leistung jetzt“.

## Entitäten am Gerät „Sunflow“

| Entität | Bedeutung |
|---|---|
| Aktion Speicher | was der Plan gerade mit dem Hausspeicher tut |
| Strompreis jetzt, Günstigstes Fenster, Günstigster Preis | aus dem Tarif des Plans |
| Speicher in einer Stunde | geplanter Ladestand |
| Ersparnis des Plans | gegenüber reinem Eigenverbrauch, über den Planzeitraum |
| PV-Leistung, Hausverbrauch, Netzleistung, Speicherleistung, Ladestand Speicher | aktuelle Messwerte aller Geräte zusammen, wie auf der Seite „Live“, jede Minute. Netz: + Bezug, − Einspeisung; Speicher: + Laden, − Entladen. Ein Sensor erscheint, sobald es seinen Wert gibt (ohne Speicher keine Speichersensoren); fehlt die Messung länger als drei Minuten, steht er auf „unbekannt“ |
| PV heute, Verbrauch heute, Netzbezug heute, Einspeisung heute, Autarkie heute | seit Mitternacht aus den Energiezählern, wie auf der Seite „Live“, alle fünf Minuten; nach einem Neustart der App bis zu fünf Minuten „unbekannt“ |
| Stromkosten heute | Netzbezug minus Einspeisevergütung bis zur letzten vollen Stunde; Stunden ohne bekannten Preis fehlen darin (Attribut `unpriced_hours`) |
| PV-Überschuss (Sensor und Binärsensor) | PV minus Verbrauch; an ab 300 W, für eigene Automationen |
| Laden aus dem Netz, PV begrenzt | was der Plan gerade tut |
| Plan | Problem, wenn der Plan älter als 30 Minuten ist oder fehlschlug |
| Plan aktualisiert, Nächste einmalige Last | Zeitpunkte |
| *Gerät* Aktion | was Sunflow mit einem steuerbaren Gerät tut (Grund, Leistung, Phasen als Attribute) |
| *Verbraucher* nächster Start, geplante Energie, jetzt eingeplant | je Wallbox, Heizstab, eigener Verbraucher |
| *Verbraucher* Strategie, Ziel, Pause | Auswahl (Kostenoptimal, Nur PV, Sofort), Zahl (Ladestand in %, Warmwasser in °C) und Schalter je Wallbox, Heizstab, eigener Verbraucher; ein Ziel haben nur Autos und Warmwasser. Wie auf der Seite „Steuerung“ gilt eine Änderung, bis das Auto abgesteckt wird, ohne Steckererkennung bis Mitternacht (Attribute `changed`, `changed_until`, `until_unplugged`). Eine Strategie zu wählen beendet auch die Pause. Für eine andere Dauer: Aktion `sunflow_ems.set_consumer` |
| *Gerät* Störung | je Gerät, das Sunflow steuert oder das misst: an, wenn das Steuern seit drei Minuten nicht gelingt (`control`), die Messwerte stillstehen (`frozen`) oder Speicher, Netz- oder Verbrauchszähler seit fünf Minuten keine Werte liefern (`no_values`). Attribute: `problem`, `reason` (in Worten), `since` |
| *Gerät* günstigster Start, jetzt günstig starten | je Gerät „Nur messen“ mit „Günstigste Startzeit anzeigen“ oder Fernstart: Zeitpunkt (leer, wenn Warten nichts spart oder es läuft; Kosten, Energie und Dauer als Attribute) und an, solange ein Start jetzt so gut ist wie später |
| *Gerät* günstig starten | Schalter, nur mit gewähltem Fernstart: an fordert einen Lauf zum günstigsten Zeitpunkt an, aus verwirft ihn; geht nach dem Start von selbst aus. Attribute: Start, Ende, Kosten, `problem` |
| Sunflow steuert, *Gerät* steuern | Hauptschalter und Schalter je Gerät |
| Strategie | Ausgewogen, PV aufnehmen, Autarkie, Speichernutzung |
| Neu planen | Taste |
| Plan (Kalender) | Lade-, Heiz-, Netzlade- und Abregelfenster, einmalige Lasten |
| Haus (Thermostat) | Raum-Soll (18–27 °C, Schritt 0,1 °C), Raum-Ist und Modus Heizen/Aus; nur mit Räumen oder Wärmepumpe. Attribute: Planziel, Vorlauf-Ziel, Basis und Korrektur, Stellwert geschrieben/ausstehend (`setpoint_written`, `setpoint_written_at`, `setpoint_pending`, `setpoint_pending_at`, `setpoint_pending_reason`, `setpoint_held`) und `mode` (`shadow`: Modus „Nur Lernen“, berechnet, nicht geschrieben; `active`: „Lernen + Regeln“, Sunflow schreibt); Heizen/Aus entspricht „Aus“ bzw. der zuletzt gewählten Stufe (Nur Lernen oder Lernen + Regeln) |
| *Wärmepumpe* Vorlauf-Ziel | Vorlauf, den Sunflow anstrebt (°C) |
| *Wärmepumpe* Stellwert | zuletzt geschriebener Max T-Vorlauf (°C), bei „Nur Lernen“ der Wert, den Sunflow geschrieben hätte; eine fremde Änderung wird übernommen (Grund `foreign`). Attribute: `pending` (ausstehender Wert), `pending_at` (fällig um), `pending_reason`, `written_at`, `written_reason`, `held` (warum zurückgehalten: `spacing` Mindestabstand, `budget`, `block` Raumthermostat-Sperre, `esp_regulation`) |
| *Wärmepumpe* Schreibvorgänge heute | Schreibvorgänge auf den Stellwert seit Mitternacht (Zeitzone von Home Assistant), bei „Nur Lernen“ gedacht; nur Verlauf, keine Langzeitstatistik |

Die drei Sensoren je Wärmepumpe tragen das Attribut `mode` (`shadow` | `active`) und bei „Nur Lernen“
das Symbol eines Geistes; beim Einschalten von „Lernen + Regeln“ ändern sich nur Attribut und Symbol, nicht Name oder Entity-ID.
Ohne bekannten Wert stehen sie auf „unbekannt“, nie auf 0 – „Schreibvorgänge heute“ nach einem Neustart,
bis Sunflow die bisherigen Schreibvorgänge neu gezählt und die Zeitzone gelesen hat. Wird die Wärmepumpe
in Sunflow entfernt, verschwinden ihre Sensoren. Für Auswertungen über längere Zeit dienen die
Aufzeichnungen in Sunflow, nicht die Statistik von Home Assistant. Das Attribut `shadow` (true/false) am
Thermostat „Haus“ ist veraltet und folgt `mode`; neue Karten und Automationen nutzen `mode`.

Raum-Soll und Modus speichert Sunflow; schnelle Folgeänderungen (z. B. aus einer Automation) werden
zusammengefasst, gespeichert wird der letzte Wert. Werte außerhalb von 18–27 °C lehnt Home Assistant
mit einer Fehlermeldung ab. Nachtabsenkung o. Ä. über Zeitpläne oder Automationen auf diese Entität;
wer nicht heizen will, stellt den Modus auf Aus statt einen niedrigen Soll.

## Aktionen

| Aktion | Wofür |
|---|---|
| `sunflow_ems.set_strategy` | Strategie bis zu einer Uhrzeit; `default` kehrt zur eingestellten zurück |
| `sunflow_ems.set_consumer` | Ziel, Strategie oder Pause eines Verbrauchers für eine Weile; `reset` hebt das auf |
| `sunflow_ems.plan_load` | einmalige Last einplanen; antwortet mit Start, Ende und Kosten |
| `sunflow_ems.cancel_load` | einmalige Last abbrechen |
| `sunflow_ems.replan` | sofort neu planen |
| `sunflow_ems.get_plan` | antwortet mit dem Plan ab jetzt je Viertelstunde (`slots`): `start`, `end`, `price_ct`, `price_estimated`, `feed_in_ct`, `pv_w`, `load_w` (Haus ohne geplante Verbraucher), `consumers` (W je Verbraucher), `grid_w` (+ Bezug), `battery_w` (+ Laden), `soc_pct`, `action` |

## Ereignisse

| Ereignis | Wann |
|---|---|
| `sunflow_ems_plan_updated` | ein neuer Plan liegt vor |
| `sunflow_ems_consumer_start` | ein Verbraucher ist ab jetzt eingeplant |
| `sunflow_ems_load_start` | eine einmalige Last soll jetzt starten |
| `sunflow_ems_plug_in_suggested` | ein Auto ist zu Hause, aber nicht angesteckt, und bekommt bald Energie (PV-Überschuss oder günstiger Strom): Einstecken lohnt sich. Daten: `vehicle`, `wallbox`, `start`, `energy_kwh`, `pv_kwh` |

### Beispiel: Plan als Diagramm

Ein Template-Sensor hält den Plan bereit, eine Diagrammkarte wie ApexCharts zeichnet daraus Ladestand und Preis:

```yaml
template:
  - triggers:
      - trigger: event
        event_type: sunflow_ems_plan_updated
    actions:
      - action: sunflow_ems.get_plan
        response_variable: plan
    sensor:
      - name: Sunflow-Plan
        state: "{{ plan.updated }}"
        attributes:
          slots: "{{ plan.slots }}"
```

Der Plan ist für die Aufzeichnung von Home Assistant zu groß: den Sensor unter `recorder:` ausschließen.

### Beispiel: Erinnerung zum Einstecken

```yaml
- alias: Auto einstecken
  triggers:
    - trigger: event
      event_type: sunflow_ems_plug_in_suggested
  actions:
    - action: notify.mobile_app_handy
      data:
        title: "{{ trigger.event.data.vehicle }} einstecken"
        message: >-
          Ab {{ as_timestamp(trigger.event.data.start) | timestamp_custom('%H:%M') }} sind
          {{ trigger.event.data.energy_kwh }} kWh eingeplant,
          davon {{ trigger.event.data.pv_kwh }} kWh PV-Überschuss.
```

### Beispiel: Nachricht bei einer Störung

```yaml
- alias: Sunflow-Störung melden
  triggers:
    - trigger: state
      entity_id:
        - binary_sensor.sunflow_sofar_storung
        - binary_sensor.sunflow_wallbox_storung
      to: "on"
  actions:
    - action: notify.mobile_app_handy
      data:
        title: "{{ trigger.to_state.name }}"
        message: "{{ trigger.to_state.attributes.reason }}"
```

### Beispiel: Waschmaschine zum günstigsten Zeitpunkt

```yaml
# Beim Einschalten der Bereitschaft einplanen, fertig bis 18 Uhr
- alias: Waschmaschine einplanen
  triggers:
    - trigger: state
      entity_id: input_boolean.waschmaschine_bereit
      to: "on"
  actions:
    - action: sunflow_ems.plan_load
      data:
        name: Waschmaschine
        energy_kwh: 1.2
        power_kw: 2
        finish_by: "{{ today_at('18:00') }}"

# Zum geplanten Start einschalten
- alias: Waschmaschine starten
  triggers:
    - trigger: event
      event_type: sunflow_ems_load_start
      event_data:
        name: Waschmaschine
  actions:
    - action: switch.turn_on
      target:
        entity_id: switch.waschmaschine
```

Sunflow sucht eine zusammenhängende Laufzeit, in der die Energie am wenigsten kostet:
zuerst geplante Einspeisung (dann entgeht nur die Vergütung), sonst der Netzpreis.

## Diagnosedatei für Fehlermeldungen

Unter Einstellungen → Geräte & Dienste → Sunflow → ⋮ → „Diagnose herunterladen“ gibt es eine Datei für
Issues. Sie enthält Version, Zustand von Plan und Steuerung und je Gerät das Profil, die gefundenen Werte und
Störungen. Namen, Adressen, Zugangsdaten, Entitäts-IDs und Seriennummern stehen nicht darin; vor dem
Veröffentlichen bitte trotzdem kurz ansehen.

## Watchdog

Steuert Sunflow Geräte und antwortet die App zehn Minuten lang nicht, gibt die
Integration die Geräte selbst zurück: Speicher auf Eigenverbrauch und in ihren vorherigen Modus,
Wallboxen an ihre eigene Logik mit vorherigem Strom und Phasenmodus, eigene Verbraucher aus,
PV-Begrenzung aufgehoben. Eine Wärmepumpe, die Sunflow ausgeschaltet hat, heizt wieder. Dafür hält
die App die nötigen Home-Assistant-Aufrufe bereit. Was nicht ankommt, wiederholt die Integration, höchstens
stündlich. Geräte, die Sunflow direkt anspricht (Modbus,
HTTP), kann die Integration nicht erreichen; Wallboxen mit Lebenszeichen gehen dann von selbst auf
ihren eigenen Strom. Unter „Reparaturen“ erscheint ein Hinweis, bis die App wieder antwortet; danach
steuert sie wie zuvor weiter.
