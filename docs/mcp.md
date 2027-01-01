# MCP-Server für KI-Assistenten

**Deutsch** · [English](en/mcp.md)

Sunflow hat einen eingebauten MCP-Server ([Model Context Protocol](https://modelcontextprotocol.io)).
Darüber kann ein KI-Assistent wie Claude Code die Daten deiner Sunflow-Installation lesen, etwa
um zu erklären, warum der Plan so aussieht, warum die Wallbox nicht geladen hat oder wo eine
Prognose danebenlag.

**Er liest nur, solange du nichts zum Ändern freigibst.** Kein Werkzeug kann Geräte steuern
oder etwas an Home Assistant schicken. Die SQL-Abfrage öffnet die Aufzeichnung schreibgeschützt
und lässt nur lesende Anweisungen zu. Ändern darf ein Assistent nur, was du unter „Darf ändern“
ausdrücklich freigibst, derzeit das Grundstück (siehe [Grundstück bearbeiten](#grundstück-bearbeiten)).

## Einrichten

1. In Home Assistant unter **Einstellungen → Apps → Sunflow → Konfiguration → Netzwerk** einen
   Port für „MCP server for AI assistants (read only)“ eintragen (z. B. `8099`) und die App neu starten.
   Ohne Port ist der Server von außen nicht erreichbar.
2. In Sunflow unter **Einstellungen → Integrationen**, Abschnitt „MCP-Server für KI-Assistenten“,
   beim Schlüssel auf **Erzeugen** klicken. Schlüssel und fertiger Befehl werden **nur dieses eine Mal**
   angezeigt; Sunflow speichert nur eine Prüfsumme davon.
3. Den Befehl dort ausführen, wo der Assistent läuft, z. B.:

   ```bash
   claude mcp add --transport http sunflow http://homeassistant.local:8099/mcp \
     --header "Authorization: Bearer <Schlüssel>"
   ```

Ohne Schlüssel ist der Server geschlossen. **Zurückziehen** macht den Schlüssel sofort ungültig;
**Neu …** ersetzt ihn (z. B. wenn er verloren ging). Der Schlüssel gilt nur für
`/mcp`, nicht für die übrige Oberfläche von Sunflow, und steht nicht im Datenexport.

Der Port ist im Heimnetz ohne Verschlüsselung (HTTP) erreichbar. Gib ihn nicht ins Internet frei.

## Werkzeuge

| Werkzeug | Inhalt |
|---|---|
| `get_status` | Version, Verbindung zu Home Assistant |
| `get_live` | aktuelle Leistungen |
| `get_plan` | aktueller Plan mit Slots, Preisen, Prognosen, Verbrauchern, Warnungen |
| `get_control`, `get_control_log` | Steuerung und was Sunflow an Geräte geschrieben hat (mit Fehlern) |
| `get_settings_log` | geänderte Einstellungen mit altem und neuem Wert (bis 90 Tage) |
| `get_history` | gemessene Werte aus der Statistik von Home Assistant |
| `get_shadow`, `query_shadow_db` | Aufzeichnung geplant gegen tatsächlich; freie SQL-Abfrage darauf |
| `get_energy`, `get_costs`, `get_efficiency` | Bilanzen, Kosten, Wirkungsgrad |
| `get_data_inventory` | wie weit die HA-Historie und vergangene Solcast-Prognosen zurückreichen |
| `get_plan_timing` | Dauer der letzten Planungen gesamt und je Abschnitt, Median und Maximum |
| `get_learning_sources`, `get_learning_source_quality` | gewählte Lernquellen und wie plausibel ihre Werte sind |
| `get_consumer_stats` | Statistik der Verbraucher wie bei evcc: Ladevorgänge, Sonnenanteil, Preis, Kosten je Monat, Verbraucher und Fahrzeug |
| `get_pv_sun` | PV-Korrektur nach Sonnenstand je Fläche mit Backtest, Verschmutzung in der Historie, Erwartung nach Jahreszeit mit Vergleich, Schnee auf den Modulen jetzt oder voraus (wie die Planung ihn verfolgt) und laut Wetterprognose, Ausrichtung aus Solcast; `horizon`: Vorschlag für den Horizont der Grundstücks-Szene aus den Messwerten; `scene`: wie gut die Verschattung aus der 3D-Szene Sonnenstände ohne Messung trifft, gegen den üblichen Faktor der Fläche (Schattenbetrieb) |
| `get_appliances` | nur gemessene Verbraucher: Verbrauch je Tag, aktive Tage, übliche Stunden |
| `get_config`, `get_vehicles`, `get_batteries`, `get_site` | Konfiguration |
| `get_site_scene`, `check_site_scene` | ein Grundstück als 3D-Szene (bei mehreren mit `id`), Fenster und Räume der Gebäude inbegriffen, mit Schema aller Einstellungen; eine Szene prüfen, ohne sie zu speichern |
| `get_sources`, `get_tariff_series`, `get_forecast_series`, `get_pv_learning` | Preise und PV-Prognose |
| `get_device_parameters`, `get_device_efficiency`, `get_battery_capacity`, `get_direct_status` | einzelne Geräte |
| `get_recommendations`, `get_integration_state` | Empfehlungen, Daten für die Integration |
| `get_log` | Fehler, Warnungen und Hinweise der App seit dem letzten Start, mit Traceback |
| `get_site_shading` | Verschattung der PV-Module aus der 3D-Szene: je PV-Feld der Verlust an direktem Licht je Modul und der besonnte Anteil je Sonnenstand, im Raster von `get_pv_sun` zum Vergleich mit der gelernten Korrektur |
| `set_site_scene`, `undo_site_scene`, `delete_site_scene` | ein Grundstück speichern oder neu anlegen, eine Änderung zurücknehmen, ein Grundstück löschen (nur mit Freigabe „Darf ändern“) |

## Berechtigungen

Unter „Darf lesen“ legst du je Bereich fest, was der Assistent sehen darf: Live, Plan, Preise und
Prognosen · Verlauf, Aufzeichnung und Auswertung (mit SQL) · Konfiguration und Geräte ·
Steuerung und Steuerungsprotokoll · Fehler und Warnungen der App. Version und Verbindung sind
immer lesbar. Unter „Darf ändern“ steht, was er ändern darf; das ist anfangs nichts. Ein abgeschalteter Bereich fehlt in der Werkzeugliste und wird abgewiesen; manche
Assistenten laden die Liste erst beim nächsten Start neu.

Der Plan über 96 Stunden ist groß. Kürzt Claude Code die Antwort, hilft
`MAX_MCP_OUTPUT_TOKENS=50000` als Umgebungsvariable, oder gezielte Abfragen über `query_shadow_db`.

## Grundstück bearbeiten

Die Seite **Grundstück** zeigt Haus, Dächer, PV-Felder, Zäune, Bäume, Wege, Straße und Geräte
als 3D-Szene. Stehen die Geräte auf mehreren Grundstücken (Haus und Gartengrundstück, zweites
Gebäude an anderem Ort), hat jedes seine eigene Szene mit Namen, Nordrichtung und bei Bedarf
eigenem Standort für den Sonnenstand. Das Modell dient auch der späteren Berechnung von Ertrag
und Verschattung nach Sonnenstand; Maße und Ausrichtung sollten daher stimmen. Im Editor sind
die wichtigen Einstellungen als Regler und Schalter da, alle übrigen unter „Erweitert“. Ein
Assistent kann dieselben Szenen über MCP bearbeiten, z. B. „setz eine Gaube auf die Rückseite“,
„verteil String 2 auf Garage und Carport“ oder „leg ein zweites Grundstück für den Garten an“:

1. `get_site_scene` liefert ein Grundstück (`site`; ohne `id` das erste) und die Liste aller
   (`scenes` mit `id` und Name), das **Schema** aller Einstellungen mit Beschreibung und Ebene
   (`basic`: im Editor als Regler, `advanced`: nur „Erweitert“), die Prognoseflächen mit Strings
   und Optimierern (`planes`), die Ausrichtung jedes PV-Felds gegen seine Prognosefläche
   (`orientations`) und je Grundstück, welche Flächen und Geräte dort schon stehen (`placed`).
2. `check_site_scene` prüft eine geänderte Szene, ohne sie zu speichern, und nennt Fehler mit
   ihrem Pfad (`loc`), z. B. `objects.0.building.pv.1.surface`. Unter `hints` steht, was sich
   speichern lässt, aber nicht zusammenpasst (siehe „Räume“).
3. `set_site_scene` speichert sie (immer die ganze Szene) und antwortet mit der gespeicherten
   Szene (`site`) und ihren `hints`. Eine Szene mit neuer `id` legt ein weiteres Grundstück an
   (höchstens 12). Die vorige Fassung bleibt erhalten; `undo_site_scene` holt bis zu 20
   Fassungen zurück, ebenso der Knopf im Editor.
4. `delete_site_scene` löscht ein Grundstück; `undo_site_scene` mit derselben `id` holt es zurück, aber ohne die Fotos seiner Baupläne.

**Räume:** Die Räume eines Geschosses füllen es zusammen aus, auch in den Anbauten. Im Editor
wandern sie mit, wenn das Haus oder ein Anbau größer, kleiner oder verschoben wird. Ändert ein
Assistent diese Maße, muss er auch die Ecken der Räume anpassen. `hints` sagt ihm, was noch nicht
passt und wo: Fläche ohne Raum (`open`) oder in mehreren Räumen (`double`), Räume, die über die
Außenwände ragen (`outside`), Türen, die nicht zwischen zwei Räumen stehen (`door`), und
Grundrisse für ein Geschoss, das es nicht gibt (`no_floor`; sie bleiben erhalten).

Die **Verschattung** rechnet der Browser auf der Seite „Grundstück“ aus der Szene (Knopf in der
Werkzeugleiste): von jedem Modul Strahlen zur Sonne für jeden Stand, den sie im Jahr erreicht,
gegen Gebäude, Gauben, Zäune, Mauern, andere Module, Gelände und Bäume (mit und ohne Laub).
Daraus rechnet er je String, was der Schatten elektrisch kostet: in Reihe bremst das schwächste
Zellfeld alle, bis seine Bypass-Diode es überbrückt; Module mit Optimierer sind davon frei.
`get_site_shading` liefert das Ergebnis; `stale` sagt, ob die Szene seither geändert wurde. Ein
Assistent kann die Szene ändern, die Verschattung aber nicht selbst neu rechnen: das geschieht
beim nächsten Öffnen der Seite durch den Nutzer.

**Planen vor dem Kauf:** Ein PV-Feld mit `planned: true` gibt es noch nicht. Es wird heller
gezeichnet, nimmt nicht an den Live-Werten teil und bekommt mit der Verschattung eine grobe
Ertragsschätzung (`kwp`, `yield_kwh`, ohne Schatten `unshaded_kwh`); die Summen nennt
`get_site_shading` getrennt für Vorhandenes und Geplantes. Modulmaße und Leistung (`module`),
Anzahl, Reihen, Spalten und Lage auf der Fläche (`count`, `rows`, `columns`, `offset`,
`offset_up`) bestimmen die Belegung. Der Bezugswert der Schätzung ist `specific_yield` der Szene
(kWh je kWp einer optimalen Anlage am Ort).

**Klimadaten:** Hat der Nutzer es freigegeben und abgerufen, enthält `get_site_scene` unter
`climate` die Daten des Standorts von PVGIS (Europäische Kommission, Joint Research Centre): den
Ertrag je kWp der optimalen und jeder PV-Fläche und den Horizont. `pvgis` sagt, ob die Abfrage
freigegeben ist. Freigeben und abrufen kann nur der Nutzer selbst in der Oberfläche; ein
Assistent hat dafür kein Werkzeug.

Dafür muss unter **Einstellungen → Integrationen → MCP-Server** bei „Darf ändern“ der Bereich
„Grundstück (3D-Szene) bearbeiten“ angehakt sein, und „Konfiguration und Geräte“ unter
„Darf lesen“. Die Szene ändert nur die Darstellung und die Grundlage künftiger Ertragsrechnung,
keine Geräte, Steuerung oder Planung.

Rahmen der Szene: Maße in Metern; jedes Objekt hat seinen Mittelpunkt (`x` nach rechts, `z` zur
Straße), `rotation` im Uhrzeigersinn; `north` ist die Himmelsrichtung, in die die Rückseite des
Grundstücks zeigt. PV-Felder liegen auf einer Fläche ihres Objekts (`roof_front`, `roof_left`,
`facade_back` …), mehrere je Fläche; ihre Module werden zeilenweise von unten links gezählt und
über `strings` auf Strings verteilt. Mit `tilt` über 0 stehen sie auf Gestellen (erste Reihe bei `offset_up`, weitere im Abstand `row_spacing`) und zeigen in
`facing` (Grad im Uhrzeigersinn von der Vorderseite des Objekts), auf jeder Dachfläche; an
Fassade und Zaun ragen sie dann wie ein Vordach heraus. Die Ecken der Räume zählen von der Mitte
ihres Gebäudes, `[x, z]` mit `z` nach vorn.

Was sich einstellen lässt, steht vollständig im Schema; die wichtigsten Teile:

| Teil | Inhalt |
|---|---|
| Grundstück | `width` × `depth` als Rechteck mit `borders` je Seite, oder `outline` als Ecken in Reihenfolge, jede mit dem Rand bis zur nächsten Ecke; `terrain` (gleichmäßiges Gefälle in Prozent und wohin es fällt, oder freies Gelände über `points`: Stellen mit bekannter Höhe, durch die der Boden weich verläuft, und `lines`: Höhenlinien `{points: [[x, z], …], height}` für Böschungen und Wälle, mit denen er geradlinig verläuft; `form: "linear"` macht ihn auch ohne Linien geradlinig); `ground` (Belag, wo keine Fläche liegt) |
| Standort | `latitude`, `longitude` (GPS in Grad, Nord und Ost positiv) und `altitude` für den Sonnenstand; ohne sie gilt der Standort von Home Assistant. `get_site_scene` nennt den geltenden (`location`), den von Home Assistant (`home`) und dessen Zonen mit Koordinaten (`zones`) |
| `building` | Wände, Geschosse (`floor_height`, `wall_height` bis zur Traufe oder `floor_heights` je Etage), `basement` (Keller mit Höhe und Dicke seiner Außenwände, sein Grundriss ist Geschoss -1), `attic` (Dachgeschoss mit `knee` als Kniestock und `ceiling` als waagerechter Decke, sein Grundriss ist das Geschoss nach dem letzten vollen), `roof` (Sattel-, Walm-, Pult-, Flachdach mit `parapet` als Attika, Eindeckung), `wings` (Anbauten mit eigenem Dach und PV), `roof_parts` (Gauben, Dachfenster, Schornsteine), `openings` (Fenster, Türen; auch an Anbauten; `glass` ist der Glasausschnitt einer Haustür oder eines Tors, `well` der Lichtschacht, Lichthof oder die Außentreppe vor einer Öffnung im Keller, Geschoss -1), `windows` (ob Sunflow die übrigen Fassaden mit Fenstern versieht) und `blank` (Fassaden, die ohne bleiben), `plans` (Grundriss je Geschoss: Räume mit Namen und Ecken, Türen dazwischen, Treppen zum nächsten Geschoss, das seine Öffnung daraus bekommt, eigene Dicke einzelner Innenwände, offene Übergänge ohne Wand), `outer_wall` und `inner_wall` (Dicke der Außen- und Innenwände), `outer_walls` (Dicke einzelner Außenwände, etwa zum Nachbarhaus), `pv` |
| `garage`, `carport`, `fence` | wie Gebäude in klein; ein Zaun trägt als PV-Zaun Module auf seinen Seiten; `stands` sagt beim Carport, ob er schon steht oder wie seine Module geplant ist |
| alle Objekte | `entity`: eine Home-Assistant-Entität, deren Zustand das Schild zeigt; bei einer Markise eine `cover`-Entität, nach deren Stellung sie ausgefahren gezeichnet wird |
| `plans[].rooms[]` | `area` (die `area_id` eines Bereichs aus Home Assistant) und `entities` (weitere Entitäten): was der Blick ins Haus am Raum zeigt, nur Anzeige |
| Ertrag | `inverter.ac_power_kw` (Kappung der PV-Felder seiner Prognoseflächen), `pv[].installed` (Einbaujahr) mit `degradation` (Prozent im Jahr) am Grundstück; das Ergebnis der Verschattung nennt je Feld `clipped_kwh` und `aged_kwh` und je Wechselrichter `inverters` |
| Ansicht | `view`: `azimuth` (wo der Betrachter steht, 180 vor dem Grundstück), `tilt` (0,3 fast waagerecht bis 2,2 fast von oben), `zoom`; ohne: von vorn links |
| `balcony`, `awning` | Balkon an einer Fassade (Hinterkante an der Wand, `depth` nach vorn, `height` des Bodens, `support` auskragend oder auf Stützen, `railing` Stäbe, Glas, Lochblech, Brüstung oder keins); Markise ohne Stützen (an der Wand in `height`, `depth` Ausfall, `tilt`, `extension` 0 eingefahren bis 1 ganz aus), beide werfen Schatten |
| `tree`, `obstacle` | Bäume mit Kronenmaßen und Lichtdurchlass, Nachbarhäuser und andere Schattenwerfer |
| `path` | Weg oder Fläche: `shape` (Rechteck, Oval, Vieleck oder Linie über `points`) und `material` (Rasen, Wiese, Erde, Beet, Rindenmulch, Kies, Sand, Pflaster, Steinplatten, Beton, Asphalt, Holzdeck, Wasser). Mit `height` (über dem Boden ringsum, negativ: Senke), `slope` und `direction` formt sie das Gelände: Geländestufe, Hang, Mulde; `edge` hält sie mit Böschung oder Stützmauer. Was darauf steht, steht auf ihrer Höhe; spätere Flächen liegen auf früheren |
| `street` | Straße mit Gehwegen und Mittellinie |
| `stairs` | im Garten: Treppe oder Rampe (`form`) zwischen zwei Höhen: ohne `rise` vom Boden an ihrem vorderen bis zum Boden an ihrem hinteren Ende |
| `battery`, `inverter`, `wallbox`, `grid`, `consumer` | Geräte, über `device` an ein Sunflow-Gerät gebunden; `route` legt den Weg ihrer Leitung über Punkte `[x, z]` |
