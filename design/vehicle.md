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
| `charge_limit` | % | Ladegrenze im Auto. Das Auto hört dort auf, egal was Sunflow will |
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

`limits` sagt, wie vorsichtig Sunflow fragt: `command_interval_min` (kürzester Abstand zweier
Befehle derselben Art), `commands_wake` (jeder Befehl weckt das Auto und kostet ggf.
API-Kontingent) und `charge_limit_min`, `charge_limit_max` und `charge_limit_step` für die
Ladegrenze. Ein Profil mit Befehlen muss das Tempo angeben; eines mit `set_charge_limit` den
Bereich.

## Was andere Projekte zeigen

Gesichtet wurden evcc (MIT), openWB (GPL, nur Fakten), OpenEMS, EV Smart Charging, Predbat und
EMHASS. Daraus folgt für Sunflow:

| Punkt | Warum | Stand |
|---|---|---|
| Ladestand zwischen den Meldungen aus der geladenen Energie schätzen, beim Anstecken neu | Clouds melden während des Ladens nur alle 10–30 min | vorhanden |
| „schläft“ oder „nicht erreichbar“ ist kein Fehler | Autos schlafen meistens | vorhanden |
| Angesteckt und lädt getrennt halten | ein volles Auto steckt weiter | vorhanden |
| Ladegrenze im Auto begrenzt den Plan: Ziel = min(Ziel in Sunflow, Grenze im Auto) | sonst plant Sunflow Energie, die das Auto nicht nimmt, und weckt es umsonst | folgt |
| Fahrzeug erkennen: Karte/ID, dann Zustand (genau ein angestecktes Auto passt), dann Standard, dann Wahl von Hand | mehrere Autos an einer Wallbox | vorhanden |
| Mindestladestand sofort laden, bei unbekanntem Stand als leer annehmen | Sicherheit vor Kosten | folgt |
| Ziel und Abfahrt je Auto und Wallbox | | vorhanden (täglich), Abfahrt zusätzlich gelernt (hat sonst keiner) |
| Wecken: angesteckt, Wallbox gibt frei, nach 30 s keine Ladung und unter der Grenze, dann wenige Versuche abwechselnd Wallbox (CP-Unterbrechung) und Auto, danach Meldung | manche Autos schlafen ein oder hängen nach einer Phasenumschaltung | folgt |
| Befehle sparsam: Abstand, nur wenn nötig (`write: if_differs`) | Kontingente (Kia/Hyundai etwa 200 Anfragen am Tag), Tesla berechnet Befehle | im Profil, Ausführung folgt |
| Ladegrenze nicht selbst im Auto verstellen, außer der Nutzer will es | evcc tut es bewusst nicht; Auto auf 100 % lassen und in Sunflow begrenzen ist robuster | als Wahl je Auto geplant |
| Strom und Phasen: Grenzen aus Auto und Wallbox zusammen (größtes Minimum, kleinstes Maximum), Phasen des Bordladers | Plug-in-Hybride laden oft nur ein- oder zweiphasig | Phasen und Grenzen je Auto folgen |
| Nicht unterbrechen dürfen, Phasenwechsel während einer Ladung sperren | ältere Autos nehmen eine Pause übel | folgt |
| 12-V-Schutz | hat sonst keiner | vorhanden |

## Grenzen

Ein Auto darf nur von einer Stelle gesteuert werden: Hat eine Integration eine eigene
Ladesteuerung (evcc, die Ladeplanung der Hersteller-App), muss sie aus sein, wenn Sunflow Befehle
schickt. Fehlt einer Integration ein Befehl oder kann ein Profil ihn nicht ausdrücken (Aktionen,
die die VIN oder das Gerät erwarten), bleibt das Auto an der Stelle nur lesbar.
