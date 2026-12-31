# Fahrzeug-Standard

Stand: 28.11.2026

Sunflow kennt keine Automarken. Ein Auto ist für Sunflow eine Menge von Werten mit festen Namen
und ein paar Befehlen. Ein Fahrzeugprofil beschreibt, wo eine Integration diese Werte zeigt.
Ein neues Auto braucht deshalb nur ein Profil, keinen Code. `tests/test_vehicle_standard.py`
prüft jedes Fahrzeugprofil gegen die Pflichtteile.

## Anbindung

| Weg | Profil | Stand |
|---|---|---|
| Von Hand | keins: Ladestand-, Angesteckt- und 12-V-Entität werden gewählt | vorhanden |
| Home-Assistant-Integration | `profiles/vehicles/<integration>/<name>.yaml`, Werte über das Ende der `unique_id` | vorhanden |
| Hersteller-API direkt | wie oben, mit eigener Verbindung (offizielle APIs zuerst: Tesla Fleet, BMW CarData, Polestar, Data-Act-Portale) | geplant |

Wie bei Wallboxen ist eine gute HA-Integration der erste Weg. Bei einem Auto aus einer
Integration gilt: Eine von Hand gewählte Entität gewinnt immer gegen die des Profils, z. B. ein
OBD-Dongle, der den Ladestand genauer liefert als die Cloud.

`bind_vehicle` schreibt die gefundenen Entitäten in die Felder `soc_entity`, `plugged_entity`
und `aux_battery.voltage_entity`. Alles, was diese Felder liest (Planung, Erkennung an der
Wallbox, 12-V-Schutz, Abfahrt lernen), funktioniert so für beide Wege gleich.

## Werte

Alle Werte sind optional; die Oberfläche zeigt nur, was da ist.

| Wert | Einheit | Bedeutung |
|---|---|---|
| `soc` | % | Ladestand (Pflicht im Profil) |
| `range` | km | elektrische Reichweite (Meilen werden umgerechnet) |
| `plugged` | ja/nein | Ladekabel steckt. Getrennt von `charging`: ein volles Auto steckt weiter |
| `charging` | ja/nein | lädt gerade |
| `at_home` | ja/nein | zu Hause, ersatzweise für die Erkennung, wenn `plugged` fehlt |
| `charge_limit` | % | Ladegrenze im Auto. Das Auto hört dort auf, egal was Sunflow will; begrenzt das Ziel im Plan |
| `charge_power` | W | Ladeleistung, die das Auto meldet |
| `aux_voltage` | V | Spannung der 12-V-Batterie |
| `odometer` | km | Kilometerstand |
| `capacity` | Wh | nutzbare Kapazität, wenn die Integration sie kennt |
| `max_current` | A | höchster Ladestrom, den das Auto annimmt |

Textzustände werden mit `on_states` (diese heißen ja) oder `off_states` (diese heißen nein)
gelesen, ohne Rücksicht auf Groß- und Kleinschreibung.

Schlüssel: Viele Integrationen haben kurze Schlüssel, die auch das Ende längerer sind (`soc` und
`target_soc`, `range` und `gas_range`). Unter mehreren Treffern gewinnt die kürzeste
`unique_id`. Gibt es denselben Schlüssel als Sensor und als Nummer oder Schalter (Tesla:
`charge_state_charge_limit_soc`), nennt der Wert seine Domäne.

## Befehle

`control` beschreibt die Schritte; die Schrittarten sind dieselben wie bei Wallboxen.

| Befehl | Laufzeitwert | Zweck |
|---|---|---|
| `set_charge_limit` | `{{ limit_pct }}` | Ladegrenze im Auto setzen |
| `start_charging`, `stop_charging` | | Laden im Auto starten oder anhalten (für Autos ohne steuerbare Wallbox, z. B. am Notladekabel) |
| `set_charge_current` | `{{ current_a }}` | Ladestrom im Auto begrenzen |
| `wake` | | Auto wecken oder Daten anfordern |

Jeder Befehl bekommt außerdem `{{ device_id }}`, das Home-Assistant-Gerät des Autos: Viele
Integrationen steuern über Aktionen, die das Auto so benennen (`uconnect.charge_now`,
`audiconnect.execute_vehicle_action`).

`limits` sagt, wie vorsichtig Sunflow fragt: `command_interval_min` (kürzester Abstand zweier
Befehle derselben Art), `commands_wake` (jeder Befehl weckt das Auto und kostet ggf.
API-Kontingent) und `charge_limit_min`, `charge_limit_max` und `charge_limit_step` für die
Ladegrenze. Ein Profil mit Befehlen muss das Tempo angeben; eines mit `set_charge_limit` den
Bereich.

Sunflow schickt Befehle nur, wenn der Besitzer sie für das Auto erlaubt hat (`commands`, aus als
Vorgabe), und dieselbe Art höchstens alle `command_interval_min` Minuten, auch über einen Neustart
hinweg (`control/vehicle_commands.py`). Genutzt werden heute:

| Befehl | Wann |
|---|---|
| `set_charge_limit` | nur mit `sync_charge_limit`: das Ziel (auf Schritt und Bereich des Autos gerundet) als Grenze ins Auto, solange es angesteckt ist; nicht für den Mindestladestand. Die Grenze von vorher kommt zurück, wenn das Auto abgesteckt oder die Wallbox nicht mehr gesteuert ist, außer jemand hat sie geändert |
| `wake`, `start_charging` | beim Wecken (siehe unten) |
| `stop_charging`, `set_charge_current` | noch nicht: erst wenn das Auto selbst der Lader ist (Notladekabel) |

## Je Auto

| Einstellung | Wirkung |
|---|---|
| `min_soc_pct` | darunter lädt das Auto sofort bis dahin, auch aus Netz oder Hausspeicher; danach gilt die Strategie |
| `phases` | Phasen des Bordladers, leer: gemessen (30 min nahe einer ganzen Zahl unter 70 %); begrenzt Leistung im Plan und den Strom an der Wallbox |
| `min_current_a` | kleinster Strom des Autos; zusammen mit der Wallbox gilt das größere Minimum und das kleinere Maximum |
| `commands` | Befehle an das Auto erlauben |
| `sync_charge_limit` | Ziel als Ladegrenze ins Auto schreiben. Ohne (empfohlen) bleibt die Grenze im Auto, wie sie ist, und begrenzt das Ziel |
| `wake` | Wecken, wenn das Auto trotz Freigabe nicht lädt |

## Unbekannter Ladestand

Jedes erkannte, angesteckte Auto ohne Wert zählt ab dem Anstecken von leer, was es geladen hat
(`SocEstimator.assumed`), auch über einen Neustart. Voll ist es, wenn es trotz Freigabe nichts mehr nimmt:
10 min nach dem Laden, 12 min ohne Start (nach den Weckversuchen). Ohne Kapazität, oder ohne Auto und ohne
Wert, regelt die Wallbox selbst, außer in einer Pause. Kommt derselbe Wert nach einem Neustart mit neuer
Zeit, ist es die alte Meldung: was seitdem geladen wurde, zählt weiter.

## Bis wann

„Fertig bis“, sonst die gelernte Abfahrt, sonst zwei Tage ab dem ersten Plan mit dem angesteckten Auto
(`FlexInfo.promised`). Die nächsten Pläne halten diesen Zeitpunkt ein, sonst schöbe jeder das Laden
wieder zwei Tage hinaus; er endet mit dem Bedarf oder einem anderen Auto. Eine Fahrt aus dem Kalender
geht vor. „Nur PV“ hat keinen solchen Zeitpunkt. Wo keine Uhrzeit gilt, kostet Warten im Plan 0,4 ct/kWh
je Tag (`WAIT_URGENCY`), damit bei gleichem Preis früher geladen wird.

Steht ein Auto zur Uhrzeit (gesetzt, gelernt oder aus dem Kalender) unfertig da, lädt es bis zu 2 h so
schnell wie möglich weiter (`FlexInfo.late`), wenn der Plan es mindestens 2 h vorher kannte.

## Wecken

Gibt die Wallbox frei, lädt das Auto nach 30 s aber nicht (unter 200 W) und liegt es unter
min(Ziel, Grenze im Auto), versucht Sunflow es bis zu sechsmal im Abstand von 2 min, abwechselnd
über die Wallbox (Aktion `wake` im Wallbox-Profil, z. B. eine CP-Unterbrechung) und mit `wake`
und `start_charging` an das Auto. Danach steht eine Warnung im Log und in der Steuerung, bis das
Auto lädt, abgesteckt wird oder die Wallbox nicht mehr freigibt. Ohne einen Weg zum Wecken (oder mit
abgeschaltetem Wecken) kommt die Warnung nach derselben Zeit. Nach einer Phasenumschaltung
bekommt das Auto seine 30 s wieder (`control/wake.py`).

## Was andere Projekte zeigen

Gesichtet wurden evcc (MIT), openWB (GPL, nur Fakten), OpenEMS, EV Smart Charging, Predbat und
EMHASS. Daraus folgt für Sunflow:

| Punkt | Warum | Stand |
|---|---|---|
| Ladestand zwischen den Meldungen aus der geladenen Energie schätzen, beim Anstecken neu | Clouds melden während des Ladens nur alle 10–30 min | vorhanden |
| „schläft“ oder „nicht erreichbar“ ist kein Fehler | Autos schlafen meistens | vorhanden |
| Angesteckt und lädt getrennt halten | ein volles Auto steckt weiter | vorhanden |
| Ladegrenze im Auto begrenzt den Plan: Ziel = min(Ziel in Sunflow, Grenze im Auto) | sonst plant Sunflow Energie, die das Auto nicht nimmt, und weckt es umsonst | vorhanden |
| Fahrzeug erkennen: Karte/ID, dann Zustand (genau ein angestecktes Auto passt), dann Standard, dann Wahl von Hand | mehrere Autos an einer Wallbox | vorhanden |
| Mindestladestand sofort laden; unbekannter Stand gilt als leer plus Geladenes | Sicherheit vor Kosten | vorhanden |
| Ziel und Abfahrt je Auto und Wallbox | | vorhanden (täglich), Abfahrt zusätzlich gelernt (hat sonst keiner) |
| Wecken: angesteckt, Wallbox gibt frei, nach 30 s keine Ladung und unter der Grenze, dann wenige Versuche abwechselnd Wallbox (CP-Unterbrechung) und Auto, danach Meldung | manche Autos schlafen ein oder hängen nach einer Phasenumschaltung | vorhanden; noch kein Wallbox-Profil mit `wake` |
| Befehle sparsam: Abstand, nur wenn nötig (`write: if_differs`) | Kontingente (Kia/Hyundai etwa 200 Anfragen am Tag), Tesla berechnet Befehle | vorhanden |
| Ladegrenze nicht selbst im Auto verstellen, außer der Nutzer will es | evcc tut es bewusst nicht; Auto auf 100 % lassen und in Sunflow begrenzen ist robuster | vorhanden als Wahl je Auto, aus als Vorgabe |
| Strom und Phasen: Grenzen aus Auto und Wallbox zusammen (größtes Minimum, kleinstes Maximum), Phasen des Bordladers | Plug-in-Hybride laden oft nur ein- oder zweiphasig | vorhanden |
| Nicht unterbrechen dürfen, Phasenwechsel während einer Ladung sperren | ältere Autos nehmen eine Pause übel | folgt |
| 12-V-Schutz | hat sonst keiner | vorhanden |

## Grenzen

Ein Auto darf nur von einer Stelle gesteuert werden: Hat eine Integration eine eigene
Ladesteuerung (evcc, die Ladeplanung der Hersteller-App), muss sie aus sein, wenn Sunflow Befehle
schickt. Fehlt einer Integration ein Befehl oder kann ein Profil ihn nicht ausdrücken (Aktionen,
die die VIN oder das Gerät erwarten), bleibt das Auto an der Stelle nur lesbar.
