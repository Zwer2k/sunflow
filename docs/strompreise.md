# Strompreise

**Deutsch** · [English](en/prices.md)

Sunflow plant mit dem Bezugspreis jeder Viertelstunde. Die Quelle wählst du unter
Einstellungen → Tarif & Prognose; angeboten werden alle Sensoren mit einer Einheit pro kWh.

| Anbieter / Quelle | Integration in Home Assistant | Wie Sunflow die Preise liest | Preis |
|---|---|---|---|
| Tibber | Tibber (Core) | Aktion `tibber.get_prices` für den Haushalt des Preissensors | Endpreis inkl. Steuern |
| Nord Pool | Nord Pool (Core) | Aktion `nordpool.get_prices_for_date` für heute und morgen, Gebiet des Sensors | Börsenpreis netto |
| Nord Pool | nordpool (HACS) | Attribute `raw_today` / `raw_tomorrow` | wie in der Integration eingestellt |
| aWATTar, smartENERGY, Energy-Charts, SMARD, ENTSO-E, Tibber, Energyforecast | EPEX Spot (HACS) | Attribut `data` | Sensor „Total Price“: Endpreis; „Market Price“: Börsenpreis netto |
| ENTSO-E | ENTSO-e (HACS) | Attribut `prices` | wie in der Integration eingestellt |
| Octopus (dynamische Tarife) | Octopus Germany (HACS) | Attribut `rates` (Preis je Viertelstunde, heute und ab Veröffentlichung morgen); fehlt es gerade, der übliche Verlauf der letzten Wochen mit Warnung | Endpreis |
| Octopus (Go, Heat, Intelligent Go, Festpreis) | Octopus Germany (HACS) | Attribut `timeslots`, beim Festpreis der aktuelle Wert | Endpreis |
| Octopus mit variablem Netzentgelt (Modul 3) | Octopus Germany (HACS), Sensor „… with Variable Grid Fee“ | Attribut `price_combinations` (heute) | Endpreis |
| Tibber | Tibber Prices (HACS) | Aktion `tibber_prices.get_price` | Endpreis inkl. Steuern |
| Green Planet Energy | Green Planet Energy (Core) | Aktion `green_planet_energy.get_prices` (höchstens 24 Stunden) | Endpreis |
| Rabot Energy | Rabot Energy (HACS) | Attribut `prices` | Endpreis |
| Ostrom | Ostrom (HACS, oliverwehrens) | Attribut `prices` (je Stunde) | Endpreis |
| 1KOMMA5° | 1KOMMA5° (HACS, BirknerAlex oder mrebbert) | Attribut `forecast` | Endpreis mit Netzentgelt und MwSt. |
| Schweizer Tarife (ElCom) | ElCom Tariffs (HACS) | Attribute `raw_today` / `raw_tomorrow` in CHF | Endpreis |
| Energi Data Service | Energi Data Service (HACS) | Attribute `raw_today` / `raw_tomorrow` | wie in der Integration eingestellt |
| andere | beliebiger Preissensor | nur der aktuelle Wert; schwankt er üblicherweise über den Tag, der Verlauf der letzten Wochen | sonst als konstant angenommen |

Preise in CHF/kWh oder Rp/kWh plant Sunflow wie €/kWh bzw. ct/kWh; die Anzeige bleibt in €.
Trag dann auch Einspeisevergütung und Verschleißkosten in Rappen ein.

Bei einem reinen Börsenpreis (Nord Pool Core, EPEX Spot „Market Price“) fehlen Netzentgelt,
Umlagen, Gebühr des Anbieters und Mehrwertsteuer. Trag dafür einen Aufschlag in ct/kWh und die
Mehrwertsteuer ein; Sunflow rechnet dann (Börsenpreis + Aufschlag) × (1 + MwSt.). Bei EPEX Spot
ist es einfacher, gleich den Sensor „Total Price“ zu wählen und die Aufschläge in der Integration
einzustellen.

Preise, die Sunflow über eine Aktion abfragt, werden 15 Minuten zwischengespeichert. Die Preise
für morgen veröffentlichen die Börsen gegen Mittag; vorher plant Sunflow mit dem, was bekannt ist.

## Zeitvariable Netzentgelte (§ 14a EnWG, Modul 3)

Wer eine steuerbare Verbrauchseinrichtung (Wallbox, Wärmepumpe, Speicher) angemeldet und Modul 3
gewählt hat, zahlt je nach Uhrzeit ein anderes Netzentgelt: Der Netzbetreiber nennt einen
Standard-, einen Hoch- und einen Niedrigtarif und die Zeitfenster dazu, je Quartal. Unter
Einstellungen → Tarif & Prognose → „Zeitvariables Netzentgelt eintragen“ trägst du die drei
Preise aus dem Preisblatt deines Netzbetreibers ein (meist netto, dazu die Mehrwertsteuer; bei
Bruttopreisen 0 %), dazu die Zeitfenster mit Beginn, Ende, Tarif und den Quartalen, in denen sie
gelten. Ein Fenster darf über Mitternacht reichen.

Dein Bezugspreis enthält den Standardtarif. In einem Zeitfenster rechnet Sunflow den Unterschied
dazu: (Hoch- oder Niedrigtarif − Standardtarif) × (1 + MwSt.). Das gilt für feste Preise wie für
dynamische Tarife, in der Planung, im Preisverlauf und in den Kosten. Mit einem festen Preis
entstehen so günstige und teure Stunden, und Sunflow lädt Speicher und Auto im Niedrigtarif, wenn
es sich nach Verlusten und Verschleiß rechnet. „Gilt seit“ nennt den ersten Tag; frühere Tage
rechnet die Kostenübersicht ohne (Stunden, deren Preis Sunflow selbst aufgezeichnet hat, zählen
so, wie sie geplant wurden).

Nicht eintragen, wenn dein Anbieter die Zeitfenster schon in seinen Preis einrechnet, etwa der
Octopus-Sensor „… with Variable Grid Fee“. Die Netzentgelt-Ermäßigung nach Modul 1 ist ein fester
Betrag im Jahr und ändert den Preis je kWh nicht.

## Über die veröffentlichten Preise hinaus

Sunflow plant bis zu 96 Stunden voraus. Dynamische Tarife kennen aber nur heute und – ab etwa
Mittag – morgen. Für die Stunden danach schätzt Sunflow den Preis: je Uhrzeit das Mittel des
Preissensors der letzten zwei Wochen (ab sieben Tagen Verlauf), sonst die letzten 24 bekannten
Stunden noch einmal. Geschätzte Preise sind im Plan gestrichelt und als „geschätzt“ markiert; sie
prägen nur das Ende des Plans und werden ersetzt, sobald die echten Preise da sind. Geschätzt wird
nur so weit, wie alle PV-Prognosen reichen, damit fehlender PV-Ertrag den Plan nicht verzerrt.
Zeittarife und feste Preise sind ohnehin bekannt und reichen über den ganzen Zeitraum.

## Einspeisung nach Börsenpreis

Die Einspeisevergütung stellst du je Wechselrichter unter Einstellungen → Tarif & Prognose ein:

| Modell | Vergütung je Viertelstunde |
|---|---|
| Feste EEG-Vergütung | der eingetragene Satz |
| Solarspitzengesetz | der eingetragene Satz, bei negativem Börsenpreis nichts |
| Direktvermarktung | Börsenpreis plus eingetragener Aufschlag (z. B. Marktprämie minus Entgelt des Direktvermarkters); bei negativem Börsenpreis der Börsenpreis ohne Aufschlag |

Beide Modelle brauchen den reinen Börsenpreis. Ist der Bezugspreis selbst ein Börsenpreis
(Nord Pool Core, EPEX Spot „Market Price“), nimmt Sunflow ihn ohne Aufschläge. Sonst wählst du
im Abschnitt „Börsenpreis“ unter Tarif & Prognose eine Quelle, z. B. den Sensor „Market Price“ von
EPEX Spot. Ohne Börsenpreis erkennt Sunflow negative Preise nur an einem negativen Bezugspreis,
und Direktvermarktung rechnet mit dem Aufschlag als fester Vergütung.

### Preisschätzung nach Wind und Sonne

Viel Wind und Sonne machen Strom billig. Unter Einstellungen → Tarif & Prognose → Börsenpreis erlaubst
du Sunflow mit „Wind- und Sonnenprognose für Deutschland von Open-Meteo nutzen“, die noch nicht
veröffentlichten Preise danach zu schätzen statt nach dem üblichen Preis jeder Stunde. Das gilt für
dynamische Bezugspreise mit Preisvorschau und für den Börsenpreis.

- Das ist eine Anfrage ins Internet, anfangs aus. Sunflow fragt etwa alle 3 Stunden
  [Open-Meteo](https://open-meteo.com/) (CC BY 4.0, kostenlos für private Nutzung) nach elf festen Orten
  in Deutschland. Der Dienst erfährt die Internetadresse deines Anschlusses, nicht deinen Standort.
- Sunflow lernt aus den Preisen der letzten zwei Wochen, wie sie Wind und Sonne folgen, und prüft das an
  den letzten fünf Tagen. War der übliche Verlauf dort besser, bleibt es bei ihm. Beide Abweichungen
  stehen in der Planung unter „Kosten & Preise“.
- Im Rückblick auf 2026 (DE-LU, mit den damals gemachten Prognosen) lag die Schätzung am ersten Tag im
  Mittel um 2,6 statt 3,5 ct/kWh daneben, am dritten um 3,4 statt 4,9 ct/kWh. In Österreich, der Schweiz und den
  Niederlanden ist der Gewinn kleiner, in Frankreich am kleinsten.

### Börsenpreis von Energy-Charts

Ohne Börsenpreis in Home Assistant kann Sunflow ihn selbst bei
[Energy-Charts](https://www.energy-charts.info) (Fraunhofer ISE) abrufen: unter Einstellungen →
Tarif & Prognose → Börsenpreis den Haken „Von Energy-Charts abrufen“ setzen und die Gebotszone
wählen (Deutschland: DE-LU). Das ist eine Anfrage ins Internet; anfangs ist sie aus, und nur du
schaltest sie ein. Der Dienst erfährt die Gebotszone und die Internetadresse deines Anschlusses,
sonst nichts. Sunflow fragt höchstens alle 30 Minuten nach den Day-Ahead-Preisen (Viertelstunden)
der letzten Woche bis morgen; die Woche schätzt die Preise, die noch nicht veröffentlicht sind. Fällt
der Dienst aus, plant Sunflow mit den zuletzt geholten Preisen weiter, solange sie reichen, auch nach
einem Neustart. Die Planung wartet nicht auf einen langsamen Dienst: Fehlen Preise noch, plant sie nach
5 Sekunden ohne sie und rechnet neu, sobald sie da sind.

Eine Börsenpreis-Entität in Home Assistant geht vor. Die Planung nennt die Quelle mit ihrer Lizenz
(für DE-LU: CC BY 4.0, Bundesnetzagentur | SMARD.de).

Veröffentlicht sind die Preise bis zum Ende des Tages, nach etwa 13 Uhr bis zum Ende des nächsten.
Darüber hinaus, bis zum Ende des Plans (96 h), schätzt Sunflow sie aus dem üblichen Verlauf jeder
Stunde. Der Abschnitt „Börsenpreis“ zeigt die Preise als Vorschau und bis wann sie veröffentlicht
sind; nutzt der Plan den Börsenpreis, zeigt ihn die Planansicht in der Grafik „Preise“ mit dem
Bezugspreis. Geschätzte Preise sind gestrichelt.
