# Sunflow

[English](README.md) · **Deutsch**

**Dein Haus, vier Tage vorausgeplant.** Sunflow schaut auf die Sonne von morgen, die Strompreise
von heute und darauf, wie dein Haushalt wirklich Energie braucht – und entscheidet Viertelstunde
für Viertelstunde, wann der Speicher lädt, wann das Auto lädt, wann das Wasser warm wird und wann
die Wärmepumpe läuft. Auf Wunsch setzt es den Plan selbst um, mit den Integrationen, die du in
Home Assistant schon hast.

![Dein Grundstück in 3D mit Live-Werten](docs/images/property.png)

## Was Sunflow für dich tut

<picture>
  <source media="(prefers-color-scheme: dark) and (max-width: 640px)" srcset="docs/images/day-narrow-dark.svg">
  <source media="(max-width: 640px)" srcset="docs/images/day-narrow.svg">
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/day-dark.svg">
  <img alt="Ein Tag mit Sunflow: oben Sonne, Strompreis und Haushalt, darunter, wann Speicher, Auto, Warmwasser und Waschmaschine laufen; ab 6 Uhr kommt nichts mehr aus dem Netz" src="docs/images/day.svg">
</picture>

- ☀️ **Morgen scheint die Sonne?** Der Speicher lässt Platz für die PV, statt sich nachts aus dem
  Netz zu füllen – und hält trotzdem eine Reserve, falls die Prognose zu optimistisch war.
- 🌧️ **Eine trübe Woche kommt?** Er lädt in den günstigen Nachtstunden, aber nur so viel, wie das
  Haus braucht, und innerhalb deiner Ladegrenze.
- 🚗 **Auto angesteckt?** Sunflow erkennt es an der RFID-Karte, weiß, wann du meist losfährst,
  und lädt zuerst mit PV-Überschuss, mit Umschaltung zwischen einer und drei Phasen.
- 💶 **Dynamischer Tarif?** Verbraucher wandern in die günstigsten Viertelstunden; ohne einen
  folgt Sunflow dem Börsenpreis dort, wo es dich nichts kostet.
- 🔥 **Warmwasser** wird warm, wenn Strom kostenlos oder günstig ist; die **Wärmepumpe** hält die
  Räume am Soll, mit einer Vorlaufregelung, die das Haus lernt (Test).
- 📈 **Es lernt:** den Ertrag jeder Dachfläche, die Verschattung nach Sonnenstand, ein
  verschmutztes Modul, deinen Verbrauch, dein Auto und dein Warmwasser.
- 🛡️ **Erst Schattenbetrieb:** So lange du willst, schreibt Sunflow nur auf, was es tun würde.
  So vergleichst du seinen Plan mit der Wirklichkeit, bevor du ihm die Steuerung gibst.

| Live | Planung | Steuerung | Analyse |
|---|---|---|---|
| ![Live](docs/images/live.png) | ![Planung](docs/images/plan.png) | ![Steuerung](docs/images/control.png) | ![Analyse](docs/images/analysis.png) |

## Funktionen

- **Plant 96 Stunden voraus** in Viertelstunden mit einem gemischt-ganzzahligen Optimierer:
  Preise, Einspeisevergütung, PV- und Lastprognose, Speicherverluste, Verschleiß und kalendarische
  Alterung.
- **Vier Speicherstrategien**: ausgewogen (geringste Kosten), möglichst viel PV aufnehmen,
  möglichst autark oder Speichernutzung (Puffer für einen Tag über der Prognose); Notstromreserve,
  Ladegrenze und regelmäßige Vollladungen.
- **Mehrere Speicher** gemeinsam geplant, z. B. ein Hybrid-Wechselrichter und ein Steckerspeicher.
- **Auto laden**: Fahrzeugerkennung per RFID-Karte oder Auswahl, Ziele und Fristen,
  PV-Überschussladen mit Umschaltung 1 ↔ 3 Phasen (go-e), gelernte Ankunft und gelernter Verbrauch,
  Schutz der 12-V-Batterie, Hinweis „Anstecken lohnt sich“, mehrere RFID-Karten je Fahrzeug mit
  eigenen Zielen.
- **Statistik der Verbraucher** wie bei evcc (geladene Energie, Solaranteil, Preis, Kosten je
  Monat, Verbraucher und Fahrzeug), mit einmaligem Import der Ladevorgänge aus evcc.
- **Wärmepumpe** (Test, Rotex HPSU / Daikin Altherma / ECH₂O mit RoCon über Daikin Heat Pump Control):
  Vorlaufregelung aus den Raumtemperaturen, bei HK-Funktion „Fest“ oder „Witterungsgeführt“.
  Lernt die Heizkurve, die Trägheit des Hauses und wann der Kompressor abschaltet; schreibt
  sparsam in einem Budget, zuerst nur lernend.
- **Warmwasser und eigene Verbraucher**: Heizstäbe, Schalter, Leistungsstufen und Sollströme;
  gelernter Warmwasserbedarf; einmalige Verbraucher wie die Waschmaschine zur günstigsten Zeit.
- **Grundstück in 3D**: Haus, Dächer, PV-Felder, Bäume und Geräte mit ihren Live-Werten;
  Verschattung jedes Moduls übers Jahr und eine Ertragsschätzung für PV, die du erst planst;
  Räume im Grundriss und wie hell sie sind, mit und ohne die geplanten Module.
- **Lernt** die PV-Prognose je Dachfläche, Bewölkung und Sonnenstand (Verschattung), erkennt eine
  verschmutzte Fläche (Schnee, Laub) im Vergleich zu den anderen, den Hausverbrauch, Auto und
  Warmwasser, und schätzt den Ladestand eines Autos zwischen seinen Meldungen.
- **Strompreise**: Tibber, Nord Pool, EPEX Spot (aWATTar, smartENERGY …), ENTSO-E, Octopus oder
  der eingebaute Börsenpreis von Energy-Charts ganz ohne Konto; Preisschätzung über die
  veröffentlichten Preise hinaus; zeitvariable Netzentgelte (§ 14a EnWG, Modul 3).
- **Einspeisegrenze** (z. B. 60 %): Der Plan hält im Speicher Platz für die Mittagsspitze.
- **Erklärt sich selbst**: warum der Plan aus dem Netz lädt oder den Speicher hält, was jeder Tag ohne
  PV oder ohne Speicher gekostet hätte, die gemessene Speicherkapazität und Hinweise auf Sensoren mit
  Lücken.
- **Steuerung mit Sicherungen**: Wechselrichter, Wallboxen und Verbraucher, mit Watchdog,
  Rückfall auf Eigenverbrauch, einem Steuerprotokoll und einem Protokoll aller geänderten
  Einstellungen.
- **Home-Assistant-Integration**: gelernte PV-Prognose für das Energie-Dashboard, Entitäten,
  Aktionen und Ereignisse für deine Automationen.
- **MCP-Server**, damit KI-Assistenten wie Claude Code Plan, Verlauf und Fehler erklären können.
  Er liest nur, außer du erlaubst Änderungen am 3D-Grundstück; Geräte steuert er nie.

## Unterstützte Geräte (Überblick)

Wechselrichter und Speicher: Sofar HYD-KTL, SolaX Gen4/5, Growatt SPH/MOD, Huawei SUN2000
(mit und ohne LUNA2000), SolarEdge StorEdge, Fronius GEN24 Plus, GoodWe ET/EH/BT, Kostal
Plenticore, Victron ESS (Modbus TCP), E3/DC (nur messen), Deye-Mikrowechselrichter. Stecker- und Heimspeicher:
Indevolt, Homevolt, Marstek Venus, Zendure. Zähler: Tibber Pulse, IR-Leseköpfe (EDL21/SML),
HomeWizard P1, powerfox, inexogy oder beliebige Sensoren. Wallboxen: evcc-Ladepunkte, go-e Charger
(API v1 und v2), jede Wallbox mit OCPP 1.6 oder EEBUS und Modelle von
ABB Terra AC, Alfen, Amperfied, Wallboxen mit Bender-Controller, cFos, Compleo, Easee, Fronius Wattpilot,
Heidelberg, KEBA, Lektrico, Mennekes, NRGkick, OpenEVSE, Peblar, Phoenix Contact, SMA, V2C Trydan,
Vestel, Wallbox Pulsar und Webasto.
Autos: Audi, BYD, Cupra / SEAT, Fiat / Jeep / Alfa Romeo, Ford, Kia / Hyundai, Mercedes-Benz,
Polestar, Renault / Dacia, Škoda, smart, Stellantis, Tesla, Volkswagen, Volvo, Zeekr. Wärmepumpen:
Rotex HPSU / Daikin Altherma / ECH₂O mit RoCon, Elco AEROTOP SPLIT (Entwurf). Optimierer: Huawei,
SolarEdge, Tigo. Dazu allgemeine Schalter, Leistungsstufen und Sollströme. Noch nicht jedes Profil
wurde an einem echten Gerät erprobt: Den Teststand nennt [Unterstützte Geräte](docs/geraete.md).

## Dokumentation

| | Deutsch | English |
|---|---|---|
| Überblick | [Dokumentation](docs/README.md) | [Documentation](docs/en/README.md) |
| Installation und Einrichtung | [Installation und Einrichtung](docs/installation.md) | [Installation and setup](docs/en/installation.md) |
| Bedienung | [Bedienung](docs/bedienung.md) | [User interface](docs/en/user-interface.md) |
| Steuerung übernehmen | [Steuerung übernehmen](docs/steuerung.md) | [Handing over control](docs/en/control.md) |
| Einstellungen | [Einstellungen](docs/einstellungen.md) | [Settings](docs/en/settings.md) |
| So plant Sunflow | [So plant Sunflow](docs/planung.md) | [How Sunflow plans](docs/en/planning.md) |
| Unterstützte Geräte | [Unterstützte Geräte](docs/geraete.md) | [Supported devices](docs/en/devices.md) |
| Strompreise | [Strompreise](docs/strompreise.md) | [Electricity prices](docs/en/prices.md) |
| Optimierer | [Optimierer](docs/optimierer.md) | [Optimizers](docs/en/optimizers.md) |
| Grundstück | [Grundstück](docs/grundstueck.md) | [Property](docs/en/property.md) |
| Home-Assistant-Integration | [Sunflow-Integration](docs/integration.md) | [Sunflow integration](docs/en/integration.md) |
| MCP-Server | [MCP-Server](docs/mcp.md) | [MCP server](docs/en/mcp.md) |
| Fehlersuche | [Fehlersuche](docs/fehlersuche.md) | [Troubleshooting](docs/en/troubleshooting.md) |

Die Oberfläche gibt es auf Deutsch und Englisch; sie folgt der Sprache von Home Assistant.

## Vor der Installation

> [!WARNING]
> **Privat entwickelt, Nutzung auf eigenes Risiko.** Sunflow wird privat in der Freizeit
> entwickelt und steht in keiner Verbindung zu Home Assistant oder den Geräteherstellern.
> Es schreibt an Wechselrichter, Speicher und Wallboxen; Fehler in Sunflow oder in den
> Einstellungen können Geräte beschädigen. Gewährleistung und Haftung sind nach der
> [Lizenz](LICENSE) ausgeschlossen.

## Installation als Home-Assistant-App

1. Einstellungen → Apps → App-Store → ⋮ → Repositories → `https://github.com/Zwer2k/sunflow` hinzufügen
2. „Sunflow“ installieren
3. Starten und das Sunflow-Panel öffnen; die Geräte im Assistenten einrichten

Die Home-Assistant-Integration (optional: Prognose im Energie-Dashboard, Entitäten, Aktionen)
wird mit HACS installiert: in HACS nach „Sunflow“ suchen → herunterladen → Home Assistant neu
starten. Sie braucht die App: allein tut sie nichts.

[![In HACS öffnen](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=Zwer2k&repository=sunflow&category=integration)

Schritt für Schritt: [Installation und Einrichtung](docs/installation.md).

Das Repository bietet zwei Apps. Betreibe nur eine davon; solange beide gestartet sind, hält
sich die andere heraus (keine Steuerung, keine Anmeldung bei der Integration).

| App | Ordner | Updates | Image |
|---|---|---|---|
| Sunflow | `sunflow_app/` | GitHub-Releases | fertig gebaut auf ghcr.io durch `.github/workflows/release.yml` |
| Sunflow Edge | `sunflow_app_edge/` | jeder gemergte Pull Request „Edge X.Y.Z“ | auf dem Gerät aus `main` gebaut |

Wechsel zwischen beiden: „Daten exportieren“ in der alten App, „Export importieren“ mit
„Mit Konfiguration“ in der neuen (Analyse → Schattenbetrieb). Die Steuerung bleibt nach dem
Wechsel aus, bis sie wieder eingeschaltet wird.

## Mitarbeit und Entwicklung

Wie Releases entstehen, der Aufbau des Repositorys und die Entwicklungsumgebung stehen in der
[englischen README](README.md#releasing). Regeln für die Mitarbeit (Branches, Pull Requests,
Prüfungen, wer was mergt): [CONTRIBUTING.de.md](CONTRIBUTING.de.md).

## Lizenz

Copyright 2026 Zwer2k. Lizenziert unter der [Apache License 2.0](LICENSE).
Die mitgelieferte Lit-Bibliothek (`frontend/vendor/`) ist © Google LLC unter der
BSD-3-Clause-Lizenz. Lizenzen fremder Werke und die Quellen von Gerätefakten:
[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

## Danke

Sunflow wird besser durch die Menschen, die mitmachen. Vielen Dank an

- [wrfz](https://github.com/wrfz) für die Wärmepumpen-Regelung, vom Entwurf bis zum Code, und für die
  Integration [Daikin Heat Pump Control](https://github.com/wrfz/daikin-heat-pump-control)
- [gorbi87](https://github.com/gorbi87) für gründliche Meldungen zu SolarEdge, Octopus Germany und
  PV-Feldern auf Flachdächern
- [odin8822](https://github.com/odin8822) für die Profile zu Growatt und Deye, erprobt an der eigenen Anlage

und an die Autoren der Home-Assistant-Integrationen, auf denen Sunflow aufbaut. Du möchtest auch
helfen? Erfahrungen mit Geräten sind so willkommen wie Code: [CONTRIBUTING.de.md](CONTRIBUTING.de.md).
