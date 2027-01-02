# Vorlaufregelung für Wärmepumpen

Stand: 17.12.2026. Verbindliche Beschreibung, wie Sunflow eine Wärmepumpe regelt. Code und Dokument
entsprechen sich; was noch nicht umgesetzt ist, steht in Abschnitt 17. Geräteanbindung (Integration, Profil,
Kompatibilität): `heat_pump_device.md`. Speicherregeln: `datenhaltung.md`. Umgesetztes, das hier noch
fehlt und zu klären ist: `heat_pump_undocumented.md`.

Zum Lesen: Das Konzept steht in den Abschnitten 1–3 und je Abschnitt im Absatz **Prinzip**. Was darunter
steht, sind die Einzelregeln, an denen der Code gemessen wird.

## 1. Ziel

- Raum-Ist folgt dem Raum-Soll (bzw. dem Planziel, 14) möglichst genau; nach einer Soll-Änderung nähert
  es sich in Stunden, ohne Überschwingen.
- Für jedes Haus und jede Wärmepumpe: träge oder flink, klein oder groß, Wärmepumpe passend, zu groß oder zu
  klein. Was sich unterscheidet, wird gelernt, nicht eingestellt.
- Die Heizkurve ist von Anfang an brauchbar (Startwerte, 8), nach ein bis zwei Tagen an das Haus angepasst und
  wird mit der Zeit genauer. Geschrieben wird, sobald die Anlage etwa eine Stunde Dauerlauf gezeigt hat (11).
  Was bei einem Wetter gelernt ist, bleibt, bis es bei diesem Wetter neu gelernt wird.
- Kompressor möglichst ohne ungewollte Abschaltungen, möglichst wenige Schreibvorgänge (EEPROM).
- Einfach und nachvollziehbar: jeder Schritt hat einen Grund, der angezeigt wird.

**Rangfolge**, wenn Ziele sich widersprechen:
1. Anlage schützen (Grenzen des Stellwerts, Schreibbudget).
2. Nicht pendeln, wenige Takte des Kompressors.
3. Raum am Soll halten (realistisch ±0,3 K; Sonne, Kochen, Lüften und eine zu große WP bei mildem Wetter
   lassen nicht mehr zu).
4. Eine Soll-Änderung so schnell erreichen, wie Haus und WP es können, ohne Überschwingen; ein einmaliges
   kurzes Überschwingen ist erlaubt, wenn die Datengrundlage dünn ist.
5. Effizienz.

**Feste Werte.** Sunflow regelt beliebige Wärmepumpen und Häuser. Deshalb gilt für jede Zahl im Code und im
Profil:
- **Eigenschaften der Anlage** (Abstände zum Abschalten und Einschalten, Schwankung des Vorlaufs, Trägheit,
  Heizkurve, eigene Zeiten der WP) werden gemessen und gelernt.
  - Wo ein falscher Wert den Kompressor abschalten kann (Schutz, 11), gibt es keine Start- oder
    Rückfallwerte: Was noch nicht gemessen ist, ist unbekannt, und die Regel dafür ist die vorsichtige Seite.
  - Wo ein falscher Wert nur den Raum eine Zeit lang vom Soll abbringt (Heizkurve, Trägheit, 8), beginnt
    Sunflow bei einem Startwert (aus der WP oder je Heizflächentyp), den das Lernen ablöst.
- **Schwellen gegen Rauschen** sind Vielfache des gemessenen Rauschens (Schwankung), keine Kelvin-Werte.
- **Verfahren** („mehrfach“ = dreimal, Quantile, Vielfache der Schwankung, Zeiten, die nur Schreibvorgänge
  sparen) sind fest; sie haben keine Einheit der Anlage und gelten für jede WP gleich.
- **Schutz der Hardware** (höchster Vorlauf für die Heizfläche, Schreibbudget) ist fest oder eingestellt;
  ihn zu lernen hieße, den Schaden abzuwarten.
- **Ziele** (Raum-Soll, Spielraum) stellt der Nutzer ein.
- **Wissen veraltet nicht nach dem Kalender**: Eine Beobachtung gilt, bis eine neuere unter gleichen
  Bedingungen sie ersetzt oder widerlegt (Heizkurve: je Bereich der Außentemperatur, 8; Schutz: 11).
Was davon noch abweicht, steht in 17 (Punkt 11).

Erstes Gerät: Rotex HPSU / Daikin Altherma mit RoCon-Regler über die Integration Daikin Heat Pump Control
(Gerät „Daikin CAN“: lesen und schreiben; optional „Daikin UART“: nur lesen). Andere Wärmepumpen bekommen
ein Profil.

## 2. Begriffe

| Begriff | Bedeutung |
|---|---|
| Tv, Tr | Vorlauf, Rücklauf (gemessen); `tv_max` = Spitze von Tv zwischen zwei Meldungen |
| Vorlauf-Soll (wirksam) | Soll, mit dem die WP gerade regelt |
| Stellwert | der Vorlauf, den Sunflow der WP vorgibt: bei „Fest“ als Max T-Vorlauf geschrieben, bei „Witterungsgeführt“ über die Steilheit ihrer Kurve (5.1) |
| Raum-Ist | gewichtetes Mittel der Raumsensoren ohne gerade gestörte Räume (6) |
| Raum-Soll | eingestellt (Thermostat „Haus“), nicht gelernt |
| Planziel | Raumtemperatur je Viertelstunde aus der Planung, im Spielraum um den Raum-Soll (14) |
| Außen (Regelung) | gemessene Außentemperatur plus erwartete Änderung aus der Prognose (7) |
| Vorlauf-Überschuss | gemessener Vorlauf − Raum-Ist, über die Zeit gemittelt; 0, solange der Heizkreis nicht bedient wird |
| Heizkurve | Vorlauf, der den Raum bei einer Außentemperatur beim Raum-Soll hält, gelernt (8) |
| Trägheit | Stunden, die der Raum je Kelvin Vorlauf-Überschuss über der Heizkurve braucht, gelernt (8) |
| Korrektur | Anteil aus Raum-Soll − Raum-Ist: sofort (Verstärkung) und langsam (Nachstellen) (9) |
| Vorlauf-Ziel | Heizkurve + Korrektur |

## 3. Ablauf

```
 Außen gemessen ─┐
 Prognose ───────┴─▶ Außen (Regelung) ─┐
 Raum-Soll / Planziel ─────────────────┼─▶ Heizkurve ──┐
 Raum-Ist ─▶ Korrektur ─────────────────────────────────┴─▶ Vorlauf-Ziel ─▶ Grenzen ─▶ Schutz ─▶ Schreiben ─▶ Max T-Vorlauf
```

Jede Minute wird alles neu berechnet und angezeigt. Geschrieben wird nur, wenn die Regeln in 11 und 12 es
verlangen.

## 4. Modus und Zustände

**Prinzip:** Sunflow hat drei Stufen: Aus, Nur Lernen (beobachtet und zeigt, was es schreiben würde) und
Lernen + Regeln (schreibt). Ob die Wärmepumpe gerade ungestört den Heizkreis bedient, entscheidet eine einzige
Definition, der „gültige Heizbetrieb“; nur dann schreibt Sunflow normale Werte.

**Modus** (eine Auswahl im UI, im Thermostat „Haus“ Aus/Heizen):

| Modus | zeichnet auf | lernt | schreibt |
|---|---|---|---|
| Aus | nein | nein | nein |
| Nur Lernen (Standard) | ja | ja | nein, zeigt „würde schreiben“ |
| Lernen + Regeln | ja | ja | ja (nur in Sunflow einschaltbar, mit Bestätigung) |

Einschalten von „Lernen + Regeln“ geht nur, wenn die WP kompatibel und erreichbar ist, Messwerte da sind und
ihre HK-Funktion geregelt werden kann (5). Beim Einschalten und bei jedem Wechsel der HK-Funktion danach
übernimmt Sunflow die WP: Stellwert in der WP und Sperre, wie sie sind (bei „Witterungsgeführt“ schreibt es
dabei Max T-Vorlauf und den Raumsoll der Kurve, 5.1); der langsame Anteil der Korrektur beginnt bei 0 (9),
geschrieben wird nach den Regeln in 11 und 12 – von selbst erst, sobald die Anlage genug gezeigt hat (11:
Schwankung und überstandener Abstand; bis dahin „lernt noch“). Ausschalten stellt nichts zurück, außer einem
eigenen Aus (11).

Geschrieben wird nur, solange „Sunflow steuert“ (der Hauptschalter der Steuerung) an ist und keine zweite
Sunflow-App läuft; sonst pausiert „Lernen + Regeln“ (Journal beim Pausieren und Weiterlaufen, der Grund steht auf
der Seite der WP), ein eigenes Aus wird zurückgegeben. Ein Import mit Konfiguration schaltet jede WP auf „Nur Lernen“.

**Zustände** (über das Profil auf kanonische Werte abgebildet):
- Programm: `heating` (Heizen, Absenken, Automatik), `summer`, `standby`, `cooling`, `unknown`. Nur bei
  `heating` regelt Sunflow.
- Aktivität: `heating`, `hot_water`, `defrost`, `idle`, `cooling`, `unknown`.
- **Gültiger Heizbetrieb** (Voraussetzung für das Schreiben normaler Werte und das Lernen von Schwankung
  und Leistung): Programm und Aktivität `heating`,
  Bypass-Ventil seit 10 min bei 0 %, kein Nachlauf (10 min nach Warmwasser/Abtauen), keine Sperre, keine
  Störung (Fehlercode `E…`), keine Heizgrenze (5.1), Gerät nutzbar. Normale Werte schreibt Sunflow nur dann (12).
  Was eine WP nicht hat (Programm, Bypass-Ventil, Fehlercode, Sperre: im Profil keine Rolle, oder eine optionale
  ohne Entität), gilt als erfüllt; hat sie es und ist es nicht lesbar, ist der Heizbetrieb nicht gültig.
- **WP begrenzt selbst:** Bleibt ihr wirksamer Soll länger als 5 min mehr als die Totzone unter dem Stellwert in
  der WP (Max T-Vorlauf, bei „Witterungsgeführt“ dem Wert ihrer Kurve, 5.1; z. B. durch T-Vorlauf Tag oder
  Nacht), gilt der wirksame Soll: Sunflow senkt von dort aus (11). Einen höheren Wert schreibt es nicht, er
  hätte keine Wirkung, und der langsame Anteil läuft nicht weiter nach oben (9). Bei Sperre oder ohne
  Anforderung zeigt die WP keinen Vorlauf-Soll (HPSU: 0); dann wird das nicht geprüft, ebenso nach dem
  Schreiben (12).
- Unbekannte Werte: nichts schreiben, einmal ins Journal.

## 5. Strategie

**Prinzip:** Eine Wärmepumpe regelt den Heizkreis auf eine von zwei Arten: auf einen festen Vorlauf („Fest“)
oder nach ihrer eigenen Heizkurve aus der Außentemperatur („Witterungsgeführt“, bei der HPSU der
Auslieferungszustand). Sunflow rechnet in beiden Fällen dasselbe Vorlauf-Ziel und denselben Stellwert (11, 12);
verschieden ist nur, womit es der Wärmepumpe mitgeteilt wird: bei „Fest“ als Max T-Vorlauf, bei
„Witterungsgeführt“ als Steilheit ihrer Heizkurve (5.1). Was die Anlage zeigt und was Sunflow lernt, gilt für
beide.

Sunflow liest die HK-Funktion der WP und ändert sie nie. Welche HK-Funktionen geregelt werden und womit,
steht im Profil (Strategie mit `write` = ein Vorlauf, mit `curve` = die eigene Heizkurve).

### 5.1 Witterungsgeführt: eigene Heizkurve der Wärmepumpe

**Prinzip:** Die WP rechnet ihren Vorlauf-Soll selbst aus ihrer Außentemperatur. Sunflow stellt die Kurve so, dass
dieser Vorlauf-Soll seinem Stellwert entspricht: Der Raumsoll der Kurve ist der Raum-Soll, die Steilheit ist die,
die bei der Außentemperatur der WP den Stellwert ergibt. Zwischen zwei Schreibvorgängen folgt die WP dem Wetter
selbst, auch wenn Sunflow ausfällt.

**Vorlauf-Soll = Raumsoll + Faktor · Steilheit · (Raumsoll − Außen)^Exponent**, bei Außen über dem Raumsoll
gleich dem Raumsoll; begrenzt durch Min. und Max. T-Vorlauf der WP.
- Faktor und Exponent beschreiben den Regler, nicht die Anlage (Profil; RoCon: 1,8 und 0,8, aus den
  Vorlauf-Sollwerten mehrerer Anlagen bestimmt, weil die Handbücher nur ein Diagramm zeigen; sd 0,25 K).
- Außen ist die Außentemperatur, mit der die WP rechnet (Profil; bei der HPSU der Sensor „Außentemperatur“,
  gemittelt, mit oder ohne eigenen Außenfühler; nicht TA2, der bis 3 K abweicht).
- An einer HPSU geprüft: Steilheit 0,50 → 0,30 → 0,32 und Raumsoll 22,5 → 23,0 °C bei Außen 6,3 °C ergaben
  Vorlauf-Soll 27,5 / 27,8 / 28,5 °C (Formel 27,5 / 27,85 / 28,48); die WP übernahm eine neue Steilheit nach
  13–27 s, einen neuen Raumsoll nach 55 s.

**Regeln:**
- **Raumsoll der Kurve** = Raum-Soll (6), auf die Schrittweite der Entity gerundet. Geschrieben bei der Übernahme
  (4), wenn sich der Raum-Soll ändert und wenn der Wert nicht ankam (12), sonst nie.
- **Steilheit** = (Stellwert − Raumsoll) ÷ (Faktor · (Raumsoll − Außen)^Exponent), auf ihre Schrittweite
  gerundet, in ihrem Bereich; 0, wenn der Stellwert nicht über dem Raumsoll liegt oder Außen nicht darunter.
  Geschrieben wird sie, wo bei „Fest“ Max T-Vorlauf geschrieben würde (11, 12).
- **Max T-Vorlauf** steht auf der Obergrenze des Stellwerts (10): geschrieben bei der Übernahme, wenn sich die
  Obergrenze ändert und wenn der Wert nicht ankam (12). Er bleibt die Grenze für den Estrich.
- **Stellwert in der WP** ist der Vorlauf-Soll, den ihre Kurve mit Steilheit, Raumsoll und ihrer Außentemperatur
  ergibt (zeigt sie weniger, begrenzt sie selbst). Er wandert mit ihrer Außentemperatur; schreibt Sunflow für
  echt, folgt es ihm ohne Meldung, sobald die WP den letzten Schreibvorgang übernommen haben kann (Profil
  `adopt_delay`), und schreibt eine neue Steilheit erst, wenn er sich um mehr als die Totzone vom Vorlauf-Ziel
  entfernt (11, 12). Bei „Nur Lernen“ rechnet Sunflow mit dem Raumsoll, den es schreiben würde.
- **Nur in der Betriebsart „Heizen“** (Profil `programs`): Nur dort gilt dauerhaft Raumsoll 1. In Automatik
  (Zeitprogramm mit Raumsoll 1–3 und Absenkung), Absenken und den Programmen Party/Abwesend/Urlaub schreibt
  Sunflow nichts (inaktiv mit Grund `program_<Betriebsart>`).
- **WP begrenzt selbst:** Liegt ihr Vorlauf-Soll mehr als die Totzone unter dem Wert ihrer Kurve (z. B. Max
  T-Vorlauf von außen gesenkt), gilt das wie bei „Fest“ (4). Das kommt auch von selbst vor: Eine Steilheit aus
  milder Zeit ergibt bei Kälte mehr als Max T-Vorlauf.
- **Heizgrenze** (Profil, optional): Liegt die Außentemperatur der WP mehr als den Abstand des Profils über ihrer
  Heizgrenze (RoCon: 1 K), schaltet die WP den Heizkreis ab, bis sie wieder darunter liegt. Sunflow erkennt das (Grund `heating_limit`, kein gültiger
  Heizbetrieb, nichts geschrieben) und ändert die Heizgrenze nicht.
- **Heizkurvenadaption** (Profil, optional): Ist sie an, kann die WP die Steilheit selbst neu bestimmen (nur in
  Automatik mit Raumstation). Sunflow zeigt einen Hinweis und schaltet sie nicht ab; eine Änderung der Steilheit
  durch die WP ist ein fremder Schreiber (12).

## 6. Räume und Raum-Soll

**Prinzip:** Das Raum-Ist ist das gewichtete Mittel der Raumsensoren. Ein Raum, der gerade gelüftet wird oder
in dem gekocht wird, zählt vorübergehend nicht, damit die Heizung nicht darauf reagiert. Den Raum-Soll stellt
der Nutzer ein.

- Räume: Temperatursensoren mit Gewicht. Ein Raum zählt nicht, wenn sein Gerät seit 2 h nichts gemeldet
  hat (jüngste Meldung irgendeines Sensors desselben Geräts) oder er nicht verfügbar ist.
- **Unplausibler Wert:** Ein Raum mit weniger als 5 °C oder mehr als 40 °C zählt nicht, sofort und solange er das
  zeigt (defekter Sensor, Ersatzwert wie 0 oder 85 °C). Die Grenzen schließen Unsinn aus, sie beschreiben
  keine Anlage.
- **Zurück nach einem Ausfall:** Kommt ein Raum aus „nicht verfügbar“ mit dem Wert zurück, den er davor hatte,
  zählt er erst ab der ersten echten neuen Meldung: eine Meldung seines Geräts mehr als 5 min nach der
  Rückkehr oder ein anderer Wert. Mit einem anderen Wert zählt er sofort.
  Was beim Neustart einer Integration (z. B. Zigbee2MQTT) sofort kommt, ist oft nur der zuletzt gespeicherte
  Wert, nicht gemessen.
- **Dieselbe Regel überall:** Jede 5-min-Zeile hält fest, welche Räume die Regelung wegen schneller Änderung
  und welche als veraltet (2 h ohne Meldung, zurück ohne echte Meldung, unplausibler Wert) nicht gezählt hat. Heizkurve,
  Hausmodell und Verlauf lassen sie genauso weg. Zeilen von vor dieser Regel wurden einmal nachträglich
  geprüft: Ein Raum, der nach Zeilen ohne ihn mit seinem Wert von davor zurückkommt, gilt dort als veraltet,
  bis sich dieser Wert ändert.
- **Schnelle Änderung** (Lüften, Kochen): ändert sich ein Raum um ≥ 0,8 K in 20 min (hoch oder runter),
  zählt er nicht, bis er sich 30 min lang um ≤ 0,5 K bewegt, höchstens 2 h; Werte einstellbar. Danach zählt er
  mit seinem Rest.
- **Raum-Ist der Regelung:** das Mittel des Raum-Ist über 15 min. Wechselt seine Zusammensetzung (ein Raum
  fällt heraus oder kommt zurück), springt es nicht: was allein der Wechsel ändert, klingt mit der
  Zeitkonstante 1 h ab.
- **Raum-Soll**: 18–27 °C in Schritten von 0,1 K, über das Thermostat „Haus“ oder das UI. Eine Änderung wirkt sofort über Heizkurve
  (8) und Korrektur (9).
- **Spielraum**: „Vorheizen bis +x K“ (Start 1,0) und „Absenken bis −y K“ (Start 0), je 0–3 K, für die
  Planung (14).

### 6.1 Wärme, die nicht von der Heizung kommt (nur aufgezeichnet)

**Prinzip:** Personen, Kochen, Baden und Sonne durch die Fenster wärmen das Haus mit; an einem Tag mit Besuch
leicht ein Viertel der Heizwärme. Die Regelung sieht das nur als Abweichung im Raum, und die Heizkurve lernt
es als „das Haus braucht weniger“. Sunflow zeichnet deshalb auf, was davon messbar ist; ob und wie es in Lernen
oder Regeln eingeht, wird nach einigen Wochen Daten entschieden (17).

- **Personen:** die gewählten `person.*`-Entities, die `home` zeigen (welche Geräte eine Person anwesend
  machen, legt Home Assistant je Person fest); ohne Auswahl alle. Dazu optional eine Entity mit der Zahl der
  Gäste (z. B. ein Zahl-Helfer), die Home Assistant nicht kennt. Je Zeile die mittlere Zahl der Anwesenden und
  der Gäste.
- **Sonne:** die DC-Leistung jedes PV-Strings aller Anlagen (`<Gerät>:<String>`, wie die PV-Aufzeichnung
  sie zählt), je Zeile gemittelt. Je String, nicht je Prognosefläche: Die Zuordnung der Strings zu den Flächen
  kann sich noch ändern, die Messung nicht. Wie viel davon als Wärme durch die Fenster kommt, wird später
  gelernt (Faktor je Richtung); Fenster und Flächen der Grundstücks-Szene können es später stützen.

## 7. Außentemperatur für die Regelung

**Prinzip:** Ein geänderter Vorlauf kommt erst nach Stunden im Raum an. Die Regelung rechnet deshalb nicht mit
der Außentemperatur von jetzt, sondern mit der, die dann erwartet wird: gemessener Wert plus die Änderung laut
Wetterprognose.

**Außen = gemessen + (Prognose in h − Prognose jetzt)**, die Änderung begrenzt auf ±5 K.

- Gemessen: Außenfühler der WP oder eigener Sensor (Einstellung), Mittel der letzten 15 min.
- Prognose: stündliche Werte der Wetter-Entity (`weather.get_forecasts`, `hourly`), alle 30 min gelesen,
  zwischen den Stunden linear verbunden; vor ihrer ersten Stunde gilt deren Wert. Durch die Differenz fällt ein
  fester Versatz zwischen Fühler und Prognose heraus.
- Vorausschau h: so lange, wie ein geänderter Vorlauf braucht, bis er im Raum ankommt. Start je
  Heizflächentyp: Fußboden 3 h, gemischt 2 h, Heizkörper 1 h.
- Ohne Prognose (keine Wetter-Entity, Abruf fehlgeschlagen und die letzte älter als 6 h, reicht nicht h
  voraus): nur der gemessene Wert. Der Status zeigt gemessen, Änderung und Vorausschau.
- **Ohne gemessene Außentemperatur** (seit 15 min keinen Wert) gibt es kein Vorlauf-Ziel: Der Stellwert bleibt
  stehen, nur Ausschalten über den Raum bleibt möglich. Der Status sagt es, das Journal hält Beginn und Ende
  fest (mit dem Sensor, der fehlt).
- Gelernt wird die Heizkurve mit der gemessenen Außentemperatur, nicht mit der der Regelung.
- Später (17): je 5 min die verwendete Prognose-Änderung speichern; aus den aufgezeichneten Tagen
  nachrechnen, mit welcher Vorausschau (1–6 h) der Raum am wenigsten vom Soll abgewichen wäre, und ob die
  Prognose-Änderung abgeschwächt werden soll; Sensoren in HA „Außen +1 h“ bis „+6 h“ und „Außen (Regelung)“.

## 8. Heizkurve

**Prinzip:** Die Heizkurve sagt, welchen Vorlauf das Haus bei welcher Außentemperatur braucht, damit der Raum
beim Soll bleibt. Sunflow lernt sie aus dem, was gemessen wurde: dem Vorlauf, der wirklich ankam, und ob der
Raum dabei wärmer oder kälter wurde. Das Wissen wird je Bereich der Außentemperatur gehalten, damit eine
Frostwoche nicht überschreibt, was milde Wochen gezeigt haben. Der Nutzer kann die Kurve im Diagramm an
einzelnen Stellen verschieben.

**Vorlauf = R + H(R − A) / Anteil**

- R = Raum-Soll (später das Planziel, 14), A = Außen (Regelung).
- H(x) = Vorlauf-Überschuss, der den Raum bei x = Raum − Außen hält: gemessener Vorlauf − Raum-Ist, über die
  Zeit gemittelt; Zeiten, in denen der Heizkreis nicht bedient wird (Warmwasser, Abtauen, Sperre, Kompressor
  aus), zählen mit 0.
- Anteil = Teil der Zeit, in dem der Heizkreis bedient wird: Zeilen mit Aktivität Heizen ÷ alle Zeilen mit
  bekannter Aktivität und ohne Sperre der letzten 24 Stunden mit solchen Zeilen, mindestens 0,5; ohne Zeilen 1.
  So gilt die Kurve für den Vorlauf im Heizbetrieb.
- Physik: Die Heizflächen geben Wärme etwa proportional zu ihrer Temperatur über dem Raum ab, das Haus
  verliert sie proportional zu R − A. Gemessen wird am Vorlauf, der wirklich ankam, nicht am verlangten: das
  bleibt richtig, wenn die WP den Stellwert nicht erreicht oder taktet.

**Lernen (stündlich, aus `heat_pump_samples` ab Beginn des Lernens):**
- **Beginn des Lernens** je WP: der erste Messwert mit dieser Regelung bzw. „Lernen neu beginnen“. Zeilen
  davor zählen nicht.
- Je 5-min-Zeile: Raum (gewichtetes Mittel ohne Räume mit schneller Änderung), Außen (gemessen),
  Vorlauf-Überschuss (Aktivität Heizen: Tv − Raum, sonst 0). Eine Zeile ohne Raum, ohne Außen, mit
  unbekannter Aktivität (die WP lieferte keine Werte, Raum und Außen schon) oder mit Heizen ohne Tv fehlt.
  Stundenmittel über die vorhandenen Zeilen; eine Stunde ohne Zeile ist eine Lücke.
- **Beobachtung** je Stunde über die letzten 12 Stunden ohne Lücke (ab 6): x = Mittel von Raum − Außen, y =
  Mittel des Vorlauf-Überschusses, Drift = (Mittel des Raums der letzten 3 Stunden − Mittel der ersten 3) ÷
  (Stunden − 3) in K/h (unter 9 Stunden: je 2). Gewicht = Stunden ÷ 12 × Anteil vorhandener Zeilen.
- Ein Raum, der driftet, bekam zu viel oder zu wenig: gehalten hätte ihn y − Trägheit · Drift.
- **Wissen je Bereich** von x (3 K breit, höchstens 300 Beobachtungen): Eine Beobachtung zählt halb, sobald
  72 neuere aus ihrem Bereich da sind. Zeit allein verdrängt nichts.
- **Anpassen:** eine Gerade H = S · x + P und die Trägheit durch alle Beobachtungen, **zu den Startwerten hin
  gezogen**: die Startkurve zählt wie 24 Stunden auf ihr (bei x = 5, 15, 25 K), der Startwert der Trägheit je
  Heizflächentyp (Fußboden 100, gemischt 60, Heizkörper 30 h/K). Trägheit: geometrisches Mittel aus beiden
  Richtungen der Anpassung (Drift erklärt durch den Überschuss; Überschuss erklärt durch die Drift), 10–500 h/K.
  Für die Gerade zählt eine Beobachtung mit großer Drift weniger (÷ 1 + (Trägheit · Drift)²). S bleibt im
  Bereich der Steilheits-Entity der WP (HPSU 0–2,55; ohne sie 0–3), P in ±10 K.
- Je Bereich kommt dazu, was seine Beobachtungen über die Gerade hinaus wissen (gewichtetes Mittel, gedämpft
  wie 12 Stunden auf der Geraden). Zwischen den Bereichsmitten linear, außerhalb der Wert des nächsten.
- **Anteil des Gelernten** = Gewicht der Beobachtungen ÷ (Gewicht + 24) (Status). Angezeigt wird, aus wie
  vielen Stunden und bei welchen Außentemperaturen gelernt ist (16).
- Lernt die Kurve dort, wo das Haus gerade ist, etwas in die Richtung, in die der langsame Anteil der
  Korrektur schon gegangen war, wandert so viel von dort in die Kurve (das Vorlauf-Ziel springt nicht); der
  Rest wirkt sofort.

**Startwerte S₀, P₀ je WP**, einstellbar: Solange keine gesetzt sind, liest Sunflow S₀ einmal aus der WP, wenn
das Profil eine Rolle dafür hat (HPSU „Heizkurve“), und speichert ihn; P₀ = 0. Ohne Wert der WP gilt S₀ je
Heizflächentyp (Fußboden 0,6, gemischt 1,0, Heizkörper 1,4), nicht gespeichert. Ändern: eingeben, „aus der WP
neu einlesen“ oder „Gelerntes übernehmen“ (S, P der gelernten Geraden). Wirkt sofort; die Beobachtungen
bleiben und werden zu den neuen Startwerten hin neu angepasst.

**Punkte des Nutzers:** Im Diagramm (16) setzt der Nutzer je Bereich der Außentemperatur einen Punkt (Vorlauf
im Heizbetrieb beim Raum-Soll). Er ersetzt, was sein Bereich wusste, zählt wie 24 Stunden ohne Drift an
dieser Stelle und wird wie jede Beobachtung von neueren seines Bereichs verdrängt; in seinem Bereich wird
nicht zur Geraden hin gedämpft (die Kurve geht durch den Punkt). Je Bereich gilt der neueste Punkt. Der
gesetzte Vorlauf bleibt, auch wenn sich der Anteil ändert: Der Punkt merkt sich den Anteil, bei dem er gesetzt
wurde, und wird auf den heutigen umgerechnet (gesetzt im Herbst bei halber Heizzeit, gilt er bei Frost und
Dauerlauf unverändert). Wirkt sofort. „Eigene Punkte entfernen“ nimmt alle zurück; „Lernen neu beginnen“ verwirft Beobachtungen und Punkte
und setzt den langsamen Anteil der Korrektur auf 0.

## 9. Korrektur

**Prinzip:** Die Heizkurve allein trifft den Soll nie genau (Sonne, Gäste, Wind). Die Korrektur hebt oder senkt
den Vorlauf nach der Abweichung Raum-Soll − Raum-Ist: Ein Teil wirkt sofort, ein Teil baut sich langsam auf und
beseitigt, was dauerhaft bleibt. Wie stark, folgt aus der gelernten Trägheit des Hauses, nicht aus festen
Einstellungen.

**Vorlauf-Ziel = R + (H + Kp · e + I) / Anteil**, e = Raum-Soll − Raum-Ist der Regelung (6).

- **Verstärkung Kp und Nachstellzeit Ti** folgen aus der Trägheit k und der Steilheit S der Heizkurve: Das
  Haus selbst antwortet auf 1 K Raum mit 1 + S (mehr Bedarf, weniger Überschuss), die Korrektur legt Kp dazu;
  der Raum nähert sich dem Soll mit der Zeitkonstante k ÷ (1 + S + Kp). Gewollt ist k ÷ 6, in 6–24 h; daraus
  Kp (1–6 K/K) und Ti = k ÷ (1 + S + Kp) (3–48 h).
- **Langsamer Anteil I:** ΔI = Kp/Ti · e · Δt, nur bei |e| > 0,05 K, begrenzt auf ±6 K; Δt höchstens 30 min.
  Er ruht (und holt nichts nach), wenn Sunflow nicht heizen kann oder soll: Modus Aus, Programm ≠ Heizen,
  Sperre, Störung, Gerät nicht nutzbar, Strategie unbekannt, kein Raum zählt – und an einer Grenze, auch der
  eigenen der WP (4), oder wenn der Schutz den Stellwert hält, in deren Richtung (10, 11). Warmwasser, Abtauen, Nachlauf,
  Bypass und Pausen des Kompressors halten ihn nicht an. Schreibt Sunflow im Programm der WP nichts (5.1), ruht er auch.
- **Geplante Annäherung:** Ein neuer Raum-Soll braucht Stunden. Was der Raum dabei noch nicht erreicht haben kann
  (Änderung des Solls · e^(−t/Ti)), zählt nicht für I; sonst sammelt er sich an und trägt den Raum über den Soll. Ruht
  I oder begrenzt die Obergrenze, ist danach alles geplant, was dem Raum bis dahin fehlt. Der Soll wird dafür etwas
  später erreicht.
- **Über dem Soll** wird der ganze Bereich des Stellwerts genutzt, bevor die Sperre kommt: Ab 0,2 K über dem
  Soll liegt das Vorlauf-Ziel höchstens auf einer Geraden von dem Wert dort (H + I − Kp · 0,2) bis zur
  Untergrenze des Stellwerts bei 0,5 K über dem Soll.
- Ein langsamer Anteil für alle HK-Funktionen: Er beschreibt das Haus, nicht, wie der Stellwert übermittelt
  wird (5). Bei „Nur Lernen“ wirkt die Korrektur nicht zurück. Bei der Übernahme (4) beginnt er bei 0.

## 10. Grenzen

**Prinzip:** Der Stellwert bleibt immer in einem Bereich, der die Heizflächen schützt (bei Fußbodenheizung zu
Beginn 25–40 °C). Der Bereich ist je Wärmepumpe einstellbar.

- Stellwert in [min, max]: Einstellung je WP, sonst Start je Heizflächentyp (Fußboden 25–40 °C, gemischt
  25–50, Heizkörper 30–55), immer im Bereich der Entity (min/max laut Home Assistant). Max ist zugleich der höchste
  Vorlauf für die Heizflächen (Estrich) und darf die WP-eigene Grenze nicht überschreiten.
- Bei „Witterungsgeführt“ endet der Bereich auch dort, wo die Kurve der WP endet: beim Vorlauf-Soll ihrer kleinsten
  und größten Steilheit bei der jetzigen Außentemperatur (nahe dem Raumsoll der Kurve gibt auch die steilste kaum
  mehr als diesen).
- Liegt der Stellwert außerhalb des Bereichs (z. B. nach dem Senken der Obergrenze), holt Sunflow ihn auch dann
  zurück, wenn weniger als die Totzone (12) fehlt.
- Rundung auf die Schrittweite der Entity; Schutzwerte aufwärts.
- An einer Grenze (Vorlauf-Ziel am Rand des Bereichs oder nicht unter dem Soll, auf den die WP selbst begrenzt, 4)
  läuft der langsame Anteil der Korrektur nicht weiter in diese Richtung. Die Leistung der WP ist keine Grenze: Was sie leisten kann, hängt von Außen- und
  Vorlauftemperatur und vom Abtauen ab und ist nicht bekannt; eine gelernte Zahl zeigt nur, was sie bisher
  geliefert hat. Läuft die WP am Anschlag, steigt der langsame Anteil weiter, begrenzt auf ±6 K (9) und den
  Bereich des Stellwerts (17).

## 11. Schutz gegen Abschaltungen

**Prinzip:** Eine Wärmepumpe schaltet den Kompressor ab, wenn der Vorlauf zu weit über dem Soll liegt. Senkt
Sunflow den Stellwert zu weit, löst es das selbst aus. Deshalb misst Sunflow an der Anlage, welchen Abstand
zwischen Vorlauf und Stellwert der Kompressor schon ausgehalten hat, und senkt nur in Stufen innerhalb dieses
Abstands. Ist der Raum warm genug, tastet es sich etwas weiter vor, um die Grenze kennenzulernen. Geht der
Kompressor aus, obwohl Wärme gebraucht wird, hebt Sunflow den Stellwert an, bis er wieder läuft. Alle Abstände
sind gemessen, und jede Vorsicht ist ein Vielfaches der eigenen Schwankung der Anlage: Im Code und im Profil
steht kein Kelvin-Wert einer Anlage (1).

**Begriffe**
- **Spitze:** höchster Tv der letzten 20 min bei laufendem Kompressor im Heizkreis, seit dem letzten Start (länger als
  eine langsame Schwankung, sonst folgt der Stellwert ihr). Im Nachlauf von Warmwasser
  und Abtauen zählt Tv nicht (Restwärme; die WP folgt dann eigenen Regeln).
- **Abstand:** Spitze − Stellwert. Begrenzt die WP selbst (4), steht in allen Regeln ihr wirksamer Soll für den
  Stellwert.
- **Dauerlauf:** Kompressor seit 10 min an (zur Laufzeit; startet Sunflow, während er läuft: seit Home
  Assistant Kompressor an und Aktivität Heizen zeigt, unbekannt zählt als gerade gestartet) bzw. die Zeile und
  die drei davor durchgehend an, ohne Start, gültiger Heizbetrieb (in der Aufzeichnung).

**Gemessen** (aus `heat_pump_samples`, so weit die Aufzeichnung reicht, stündlich neu; nichts veraltet nach dem
Kalender). Stellwert heißt hier der in der WP zur Zeit des Starts oder Stopps: Max T-Vorlauf, bei
„Witterungsgeführt“ der Vorlauf-Soll ihrer Kurve aus der Minute davor (5.1).
- **Schwankung s:** 95-%-Quantil von `tv_max` − Tv in Dauerlauf-Zeilen, ab 12 Zeilen (1 h).
- **Überstanden Ü:** der drittgrößte Abstand `tv_max` − wirksamer Soll in Dauerlauf-Zeilen ohne Ereignis
  (mehrfach überstanden), ab 12 Zeilen. Er kann negativ sein (Tv bleibt immer unter dem Soll).
- **Gestoppt S:** Jeder Kompressor-Stopp wird mit Tv, `tv_max`, Tr, TVBH, Tv des UART-Geräts, wirksamem Soll,
  Stellwert, Aktivität und Sperre aufgezeichnet und eingeordnet: Sperre (auch Sunflows eigene, bis 2 min
  vorher gesetzt); Abtauen/Warmwasser folgt innerhalb 10 min; andere Aktivität; eigener Soll der WP (wirksamer
  Soll mehr als s über dem Stellwert, kein Absenken in den 2 min davor) – sonst ungeklärt. Ein ungeklärter Stopp
  mit Abstand > s ist die **Abschaltregel** der WP; Abstand = Tv (Spitze) − geltender Soll (der kleinere von
  Stellwert und wirksamem Soll, weil der wirksame einem Schreibvorgang Sekunden nachläuft). Er zählt sofort,
  wenn der Stellwert bis 2 min vorher gesenkt wurde (von Sunflow oder fremd) oder sein Abstand über Ü liegt;
  die übrigen (innerhalb dessen, was schon überstanden wurde) zählen ab drei, mit dem drittkleinsten. S ist der
  kleinste dieser Abstände. Ein Stopp ist widerlegt, sobald der Kompressor danach dreimal einen mindestens so
  großen Abstand überstanden hat.
- **Einschaltabstand E:** bei jedem Start im Heizen nach einer Pause (Kompressor die ganze Zeile davor aus,
  keine Sperre, wirksamer Soll höchstens s vom Stellwert entfernt, nicht nach einem Abtauen – das beendet die
  WP selbst, gleich bei welchem Abstand): Stellwert − kälterer Wert von Tv und Tr. E ist der drittkleinste
  dieser Abstände (mehrfach hat er gereicht), bei weniger als drei Starts der kleinste.
- **Wartezeit vor dem Wiederanlauf W:** Pausen, die die WP selbst beendet (Stopp im Heizen, auf den Abtauen
  oder Warmwasser folgt oder nach dem sie einem eigenen Soll folgt): das Doppelte ihres 95-%-Quantils, ab drei
  solchen Pausen, höchstens 5 min; bis dahin 5 min.

Zeilen, in denen Warmwasser beginnt, zählen nicht als Heizbetrieb, und ein Start für Warmwasser nicht für E.

Solange s und Ü nicht gemessen sind, schreibt Sunflow keinen Stellwert („lernt noch“, 4). Die Raumthermostat-Sperre
folgt schon dann dem Raum: Eine für das Wetter zu große WP taktet und käme sonst nie zum Dauerlauf.

**Regeln**
- **Erlaubter Abstand A** = Ü; beim **Tasten** Ü + 3 s; mit bekanntem S immer höchstens S − s.
- **Untergrenze** = Spitze − A + s: Der Stellwert landet eine Schwankung vor dem erlaubten Abstand.
- **Absenken:** nur im Dauerlauf und bei gültigem Heizbetrieb. Der Stellwert ist max(Vorlauf-Ziel,
  Untergrenze); fällt der Vorlauf, folgt nach dem Mindestabstand die nächste Stufe. Hält die Untergrenze den
  Stellwert über dem Vorlauf-Ziel, läuft der langsame Anteil der Korrektur nicht weiter nach unten.
- **Tasten** (so lernt Sunflow die Grenze): im Dauerlauf, wenn das Vorlauf-Ziel unter dem Stellwert liegt und
  der Raum nicht unter seinem Soll ist – ein Stopp schadet dann nicht (Raum unbekannt: kein Tasten). Der
  Stellwert landet zwei Schwankungen
  jenseits des Überstandenen (ein Schritt, der größer ist als die Totzone, 12). Hält der Kompressor durch,
  wächst Ü, und es geht weiter. Stoppt er, ist S bekannt, und mehr als S − s wird nicht mehr versucht. Endet
  das Tasten (der Raum fällt unter den Soll), bleibt der Stellwert, wo er ist: Der Abstand, mit dem zuletzt
  gesenkt wurde, bleibt bis zum nächsten Stopp erlaubt.
- **Nachführen:** Wird der Abstand größer als erlaubt, hebt Sunflow den Stellwert auf die Untergrenze (nicht, wenn
  die WP selbst begrenzt: Anheben hätte keine Wirkung). Zwischen Landen und Nachführen liegt immer eine
  Schwankung: Der Stellwert pendelt nicht.
- **Wiederanlauf:** Ist der Kompressor aus, obwohl Wärme gewollt ist (Programm Heizen, keine Sperre, kein
  Warmwasser/Abtauen, Raum-Ist < Soll + 0,5 K; Raum unbekannt zählt als gewollt), und zwar länger als W seit
  dem Aus (bzw. dem Ende von Warmwasser, Abtauen oder Sperre) – sofort, wenn Sunflow selbst den Stellwert bis
  2 min vor dem Stopp gesenkt hat –, hebt Sunflow den Stellwert einmal auf den kälteren Wert von Tv und Tr + E
  (E unbekannt: 2 s). Bei stehendem Kompressor kann der Vorlauffühler Restwärme im Innengerät zeigen, der
  Rücklauf zeigt den Heizkreis. Ist der Kompressor 5 min, nachdem der Wert gilt, noch aus, wird er neu
  gebildet, jedes Mal mit 2 s mehr Abstand. Der Grund des Aus spielt keine Rolle. Zeigt die WP einen eigenen Soll
  unter dem Stellwert (4), schreibt Sunflow nichts: Ein höherer Wert startet sie nicht.
- Während Warmwasser und Abtauen wird nichts geschrieben.
- **Gewollt aus:** Raum-Ist ≥ Soll + 0,5 K, das Vorlauf-Ziel an der unteren Grenze des Stellwerts (oder es
  gibt keines) und nichts mehr zu senken – der Kompressor ist aus, oder der Stellwert liegt im Dauerlauf
  höchstens die Totzone über max(Vorlauf-Ziel in Grenzen, Untergrenze mit der Spitze der letzten 5 min). Über die Raumthermostat-Sperre, wenn
  das Profil eine hat; sonst (fester Vorlauf) über den kleinsten Stellwert der Entity, aber nur, wenn dieser
  nicht über dem Raum liegt (der Heizkreis kühlt nicht unter den Raum, und ein Start braucht einen Stellwert über dem
  Wasser: die WP bleibt also aus) und der Wert zum Wiedereinschalten bekannt ist; sonst gar nicht. Aufgehoben bei ≤ Soll + 0,2 K oder unbekanntem Raum – über den Stellwert
  mit dem Wert des Wiederanlaufs; jeder Zustand mindestens 20 min. Eine Sperre, die Sunflow nicht gesetzt hat,
  hebt es nie auf; es zeigt sie an und regelt erst danach wieder.
- **Rückgabe:** Ein eigenes Aus (gemerkt, bevor der Befehl hinausgeht; übersteht Neustarts) gibt Sunflow zurück,
  sobald es nicht mehr regelt: Modus Aus, „Nur Lernen“, Hauptschalter aus oder pausiert, inaktiv (z. B. Störung),
  Herunterfahren der App (auch neben der anderen Sunflow-App), WP aus der Konfiguration entfernt. Antwortet die App
  nicht mehr, gibt es der Watchdog der Integration nach 10 min zurück und wiederholt, was nicht ankommt. Die Sperre wird gelöst, beim Aus über den
  Stellwert das Vorlauf-Ziel geschrieben (sonst der Stellwert vor dem Aus). Ob das Aus Sunflows ist, entscheidet allein dieser Merker, nicht
  der Zustand, den „Nur Lernen“ rechnet; zurückgegeben wird vor dieser Rechnung. Was die Rückgabe braucht
  (Entities, Vorlauf-Ziel), steht mit im Zustand: Sie gelingt auch nach einem Neustart und für eine entfernte WP,
  deren Zustand bis dahin bleibt. Gelingt sie nicht, versucht es Sunflow mit dem Abstand nach Fehlschlägen erneut
  (12), beim Herunterfahren sofort.
- **Aufheben bestätigen:** Home Assistant nimmt einen Befehl auch für eine nicht verfügbare Entity ohne Fehler an.
  Eine aufgehobene Sperre gilt deshalb erst als aufgehoben, wenn die WP „nicht gesperrt“ zeigt; der Merker übersteht
  Neustarts. Zeigt sie nach der Bestätigungszeit (10 min) noch „gesperrt“, ist die Sperre wieder Sunflows eigene und
  wird erneut aufgehoben, mit wachsendem Abstand bis 1 h; ein unbekannter Zustand entscheidet nichts, auch beim
  Übernehmen nicht: Sunflows eigene Sperre bleibt seine, der Stellwert gilt ab dem ersten gezeigten Wert. Bei einer
  entfernten WP zeigt es die Entity der Sperre. Fehlt diese Entity gerade, bleibt die zuletzt bekannte gemerkt.
  Solange die WP die aufgehobene Sperre noch zeigt, gibt es keinen Wiederanlauf; beim Beenden der App und im Watchdog
  geht das Aufheben noch einmal hinaus. Dasselbe gilt beim Aus über den kleinsten Stellwert.
- **Aus ohne Bestätigung:** Schlägt das Ausschalten fehl (keine Antwort, Verbindung verloren, Fehler auf dem
  Rückweg), gilt das Aus als Sunflows, bis die WP zeigt, dass es nicht angekommen ist (nach 16 min nicht gesperrt:
  länger, als Zustände von vor einem Ausfall stehen bleiben). Zeigt sie den kleinsten Stellwert nicht, schaltet Sunflow
  erneut aus; zurückgegeben wird er in jedem Fall. Wieder einschalten über den Stellwert darf das Tagesbudget überziehen.

**Fest** (1, Verfahren) sind nur Zeiten, die Schreibvorgänge sparen: 10 min bis zum Dauerlauf, 5 min als
längste Wartezeit und zwischen zwei Versuchen des Wiederanlaufs, 20 min für die Spitze, 2 min als „kurz
vorher“.

## 12. Schreiben

**Prinzip:** Jeder Schreibvorgang belastet den Speicher (EEPROM) der Wärmepumpe. Sunflow schreibt deshalb
selten: nur wenn sich der Wert merklich ändert, mit Mindestabstand und innerhalb eines Budgets je Tag und
Stunde. Warum ein Wert gerade wartet, wird angezeigt.

- Erste Änderung nach einer Ruhepause sofort; danach Mindestabstand 5 min (Wiederanlauf, Nachführen:
  2 min), dazwischen gilt nur der letzte Wert. Normale Werte nur bei einer Abweichung über der **Totzone** und
  nur bei gültigem Heizbetrieb (4); Wiederanlauf und Nachführen auch sonst. Die Totzone ist die gemessene
  Schwankung (11), mindestens die Schrittweite: Eine kleinere Änderung zeigt sich im Vorlauf der Anlage nicht.
  Je Wärmepumpe kann der Nutzer eine größere Totzone einstellen (höchstens 5 K): weniger Schreibvorgänge, der
  Stellwert liegt dafür weiter neben dem Vorlauf-Ziel. Die Einstellung gilt überall, wo die Totzone gilt; sie
  senkt die Totzone nie unter die Schwankung. Zur Wahl zeigt Sunflow je Wert, was er in den letzten 14 Tagen
  bewirkt hätte: Schreibvorgänge je Tag (Mittel und höchstens) und wie weit der Stellwert höchstens neben dem
  Vorlauf-Ziel lag – nachgerechnet aus dem aufgezeichneten Vorlauf-Ziel: geschrieben wird in einer Zeile mit
  gültigem Heizbetrieb, wenn es mehr als die Totzone vom zuletzt geschriebenen Wert abweicht und der
  Mindestabstand vorbei ist (Schutzschritte, Rundung und bei „Witterungsgeführt“ das Nachziehen der Kurve der WP
  rechnet sie nicht). Dazu, wie weit der Raum etwa vom Soll abweicht, bevor geschrieben wird: Totzone ·
  Anteil ÷ Kp (9).
- **Wartegrund:** Weicht der Stellwert vom Vorlauf-Ziel ab, zeigt der Status, warum er wartet (lernt noch,
  nach dem Start, kein gültiger Heizbetrieb mit Gründen, WP begrenzt selbst, Warmwasser/Abtauen, Kompressor aus,
  Sperre, Mindestabstand, Budget, Totzone, Schreiben fehlgeschlagen) und, wenn bekannt, bis wann (Ende von
  Nachlauf und Bypass-Wartezeit, Start + 10 min, Mindestabstand, nächster Versuch). Kommt nicht an, was Sunflow
  schreibt, steht das als Warnung im Status, bis wieder ein Wert ankommt.
- Budget (Profil): 48 je Tag, dazu 24 nur für Wiederanlauf/Nachführen, höchstens 6 je Stunde; Tag in der
  Zeitzone von HA. Ist es erschöpft, wartet der Wert (Journal einmal). Die Sperre zählt nicht (kein EEPROM).
  Bei „Witterungsgeführt“ zählen Steilheit, Raumsoll der Kurve und Max T-Vorlauf in dasselbe Budget; auch
  Raumsoll und Max T-Vorlauf schreibt Sunflow nur mit Mindestabstand, im Budget und nur, solange es regelt
  (nicht bei Modus Aus, Störung, fehlenden Werten).
- **Fehlschlag:** Geht ein Schreibvorgang nicht durch, wird er zurückgenommen und einmal ins Journal
  geschrieben; der nächste Versuch für dieselbe Entity folgt nach dem Mindestabstand, mit jedem weiteren
  Fehlschlag doppelt so spät (höchstens 1 h). Kommt keine Antwort in der Zeit (der Wert kann gespeichert
  sein), zählt der Versuch im EEPROM-Zähler. Zeigt die WP den Wert danach doch, war es Sunflows Schreibvorgang mit
  seiner Zeit und seinem Grund, kein fremder.
- Unmittelbar vor dem Schreiben fragt Sunflow die Entity ab: Ist sie nicht verfügbar, ist das ein Fehlschlag (Home
  Assistant nähme den Befehl ohne Fehler an); hat sie den Wert schon, wird nichts geschrieben.
- „Jetzt schreiben“ (UI) überspringt den Mindestabstand, auch den nach einem Fehlschlag, nicht das Budget.
- Nicht geschrieben bei Programm ≠ Heizen (bei „Witterungsgeführt“ Betriebsart ≠ „Heizen“, 5.1), einer
  HK-Funktion, die nicht geregelt werden kann, Störung, unbekannten Werten, Gerät nicht nutzbar.
- **Fremde Schreiber:** Ändert sich der geschriebene Wert (Max T-Vorlauf; bei „Witterungsgeführt“ Steilheit
  oder Raumsoll der Kurve), ohne dass Sunflow geschrieben hat, folgt Sunflow dem neuen Stellwert, wartet den
  Mindestabstand ab und warnt einmal je Episode im Journal. Bei „Witterungsgeführt“ folgt Sunflow auch einem
  fremd geänderten Max T-Vorlauf und schreibt ihn erst wieder, wenn sich die Obergrenze ändert.
- Nach dem Schreiben prüft Sunflow, ob die WP den Wert übernommen hat (Warnung sonst): den geschriebenen
  Parameter und, im Heizbetrieb, ob ihr Vorlauf-Soll nicht unter dem geschriebenen Wert bzw. dem Wert ihrer
  Kurve bleibt. Raumsoll der Kurve und Max T-Vorlauf als Obergrenze (5.1) sind nicht angekommen, wenn die WP sie nach
  der Bestätigungszeit (10 min) nicht zeigt: Sunflow rechnet mit dem, was sie zeigt, und schreibt denselben Wert
  höchstens dreimal.
- Ende der Steuerung oder Ausfall: nichts wird zurückgestellt, außer einem eigenen Aus (Rückgabe, 11).

## 13. Lernen – Übersicht

| Was | wofür | Abschnitt |
|---|---|---|
| Heizkurve (Gerade, Wissen je Bereich), Trägheit, Anteil | Vorlauf-Ziel, Stärke der Korrektur | 8, 9 |
| Schwankung, überstandener und gestoppter Abstand, Einschaltabstand, Wartezeit | Schutz, Totzone | 11, 12 |
| Leistung der WP (kleinste, bisher höchste) | Anzeige, Planung (bisher höchste) | 13, 14.3 |
| Übergang Wasser → Haus | Hausmodell (aus Heizkurve und Trägheit) | 14 |
| Vorausschau, Güte der Prognose | Außen (Regelung), später | 7 |

Gelernt wird aus den 5-min-Messwerten (`heat_pump_samples`), stündlich neu; was gelernt ist, ist ein
verwerfbarer Cache (die Beobachtungen der Heizkurve werden nach einem Neustart aus der Tabelle neu gebildet). Bei „Aus“ wird nichts aufgezeichnet und nichts gelernt. Das Hausmodell wird nicht
eigens angepasst: Es ist die Heizkurve mit ihrer Trägheit, in Kennwerte des Hauses umgerechnet (14).

**Leistung der WP:** aus der Wärme in Dauerlauf-Zeilen (11).
- Die kleinste: 5-%-Quantil der letzten 28 Tage, ab 288 Zeilen (bis dahin der Startwert des Profils); nur
  angezeigt.
- Die bisher höchste: je Bereich der Außentemperatur (3 K breit) das 99-%-Quantil der neuesten 288 Zeilen
  dieses Bereichs, ab 72 Zeilen (6 h), aus den Zeilen des letzten Jahres. Wie bei der Heizkurve (8) verdrängen
  neue Zeilen nur ältere ihres Bereichs, Zeit allein verdrängt nichts: Milde Wochen löschen nicht, was ein
  Kälteeinbruch gezeigt hat, und nach dem Sommer ist es noch da. Ohne einen Bereich unbekannt.
- Die bisher höchste ist, was die WP geliefert hat, nicht was sie kann – eine überdimensionierte WP zeigt ihre
  Grenze nie. Deshalb begrenzt sie nur die Planung (14.3), nicht die Regelung (10). Bei einer Außentemperatur
  ohne eigenen Bereich gilt der nächste bekannte (von zwei gleich nahen der kältere).

## 14. Hausmodell und Planung (Vorheizen)

**Prinzip:** Das Hausmodell sagt voraus, wie sich der Raum mit einer geplanten Heizung entwickelt. Es ist kein
eigenes, getrennt angepasstes Modell, sondern dieselbe Physik, aus der die Heizkurve lernt (8), in Kennwerten
des Hauses ausgedrückt: ein Speicher (das Haus samt Estrich), sein Verlust nach außen und die Wärme, die die
Heizung hineinbringt. Heizkurve und Hausmodell können sich damit nicht widersprechen, und jeder Kennwert ist
nachvollziehbar: Er kommt aus der Heizkurve oder aus einer direkten Messung. Die Planung nutzt es, um bei
PV-Überschuss oder billigem Strom im eingestellten Spielraum vorzuheizen – und nur, wenn es sich an den
Messwerten bewährt hat.

### 14.1 Hausmodell

**C · dR/dt = Q − U · (R − A) + G**, R Raum-Ist, A außen, Q Wärme der Heizung ins Haus (kW).

Die Heizkurve lernt dieselbe Gleichung, geteilt durch Kf: Sie hält den Raum mit dem Vorlauf-Überschuss H(x),
und ein Überschuss darüber lässt ihn mit (Überschuss − H) / Trägheit steigen (8). Daraus:

| Kennwert | woher | Einheit |
|---|---|---|
| Übergang **Kf** Wasser → Haus | gemessen: Wärme gegen Vorlauf − Raum in den Zeilen mit Heizbetrieb | kW/K |
| Wärme **Q** | Kf · Vorlauf-Überschuss (Zeitmittel, 0 ohne Heizbetrieb) | kW |
| Verlust **U** | Kf · S (Steigung der Heizkurve) | kW/K |
| Gewinne **G** | −Kf · P (Verschiebung der Heizkurve): was das Haus ohne Heizung an Wärme hat | kW |
| Speicher **C** | Kf · Trägheit | kWh/K |
| Zeitkonstante | C / U | h |

- **Kf:** kleinste Quadrate der gemessenen Wärme gegen Tv − Raum (Zeilen mit Heizbetrieb, Kompressor an,
  ohne Sperre, jeder Raum gezählt, 6), aus den Zeilen seit Beginn des Lernens der Heizkurve,
  mit Unsicherheit und Bestimmtheit (R²). Ohne Wärmemessung gibt es kein Hausmodell.
- **Wissen je Bereich:** Wo die Heizkurve über die Gerade hinaus weiß (8), hält das Modell mit Kf · H(x) statt
  U · x − G; Verlust und Gewinne gelten dort, wo gelernt wurde.
- **Plausibel**, wenn Kf bestimmt ist (R² ≥ 0,5, mindestens 24 h Heizbetrieb) und die Kennwerte in den
  physikalisch möglichen Bereichen liegen: U 0,02–2 kW/K, C 2–500 kWh/K, Zeitkonstante 5–1000 h, G ±3 kW.
  Diese Bereiche schließen Unsinn aus, sie beschreiben keine Anlage.
- **Rechnung:** in 5-min-Schritten R' = R + (Q − Kf · H(R − A)) / C · Δt, Q die gemessene Wärme (0 ohne
  Heizbetrieb, auch bei Warmwasser und Abtauen), ab dem gemessenen Raum-Ist; nach einer Lücke über 15 min
  wieder ab dem gemessenen. Gemessen ist der Raum nur in Zeilen, in denen jeder Raum zählt: Fehlt einer (6), liegt
  das Mittel der übrigen leicht ein Kelvin daneben (die Räume sind verschieden warm), ohne dass sich das Haus
  ändert. Das gilt auch für Kf.
- **Nach dem Start** von Sunflow sind die Beobachtungen der Heizkurve noch nicht gelesen und der Test fehlt; das
  Modell wird dann neu gerechnet, sobald sie gelesen sind, sonst stündlich.
- **Test:** die letzten 24 h frei vorausgerechnet mit den Kennwerten, wie sie vor 24 h galten (Heizkurve aus
  den Beobachtungen bis dahin, Kf aus den Zeilen bis dahin); verglichen mit „Temperatur bleibt“.
- **Daten:** die Zeilen seit Beginn des Lernens der Heizkurve, höchstens ein Jahr.
- **In Sätzen** (Gelernt, für jeden verständlich): ohne Heizung bei 0 °C außen in 12 h um so viel K kälter;
  1 K wärmer bei 5 °C außen mit der bisher höchsten Leistung der WP bei 5 °C (13) in so vielen Stunden (über
  72 h: „nicht in drei Tagen“; ohne gelernte Leistung entfällt der Satz); die mittleren Gewinne. Dazu als Bild
  der Raum der nächsten 24 h ab dem Raum-Ist ohne Heizung und mit der bisher höchsten Leistung bei der
  Außentemperatur jetzt, außen wie jetzt. Die
  Bedingungen (0 °C, 5 °C, 12 h) sind feste Bezugspunkte der Anzeige, keine Werte einer Anlage.
- **Anzeige** (Analyse, Einzelheiten der Regelung): die Kennwerte in Einheiten mit ihrer Herkunft („aus der Heizkurve, n Stunden“, „gemessen, R²“),
  Güte des Tests, Datenumfang (Stunden, Spanne außen), die letzten 7 Tage gemessen und Modell (alle 24 h ab
  dem gemessenen Raum-Ist neu gestartet).
- **Verzögerung (zweiter Schritt, 17):** Bei Fußbodenheizung erreicht eine Änderung des Vorlaufs den Raum erst
  nach Stunden (der Estrich nimmt die Wärme zuerst auf), und nach dem Absenken wärmt er nach. Ein Speicher
  bildet das nicht ab: Für Halten und Regeln ist das gleich, für das Vorheizen auf einen Zeitpunkt plant das
  Modell sonst zu spät. Zeigt der Test nach Vorlaufänderungen eine systematisch zu frühe Antwort, kommt eine
  einzige gelernte Verzögerung „Wärme → Raum“ (Stunden) hinzu, kein zweiter Speicher.

### 14.2 Nutzung durch die Planung

- Schalter „Hausmodell in der Planung“: Aus / Automatisch (Standard) / Immer.
- **Nutzbar** bei Automatisch: plausibel und im Test besser als „Temperatur bleibt“. Bei Immer: sobald es
  plausibel ist.
- Nicht nutzbar (oder Aus): kein Vorheizen, Planziel = Raum-Soll. Angezeigt wird der Grund.

### 14.3 Planung

- **Vorerst nur angezeigt**, auch bei „Lernen + Regeln“: Der Regler folgt dem Raum-Soll, nicht dem Planziel
  (17). Ein Batterieplan mit einem Vorheizen, das die WP nicht macht, hielte die falsche Reserve. Die
  Beschreibung unten gilt für die Anzeige und, sobald der Regler das Planziel übernimmt, für den Plan.
- Die Batterie- und Verbrauchsplanung plant die WP mit, je Viertelstunde mit dem Modell ab dem Raum-Ist jetzt
  (für den linearen Optimierer U und G als Gerade durch Kf · H am mittleren Raum − Außen des Plans):
  bei PV-Überschuss oder billigem Strom bis „Vorheizen bis“ über den Soll, bei teurem Strom bis „Absenken bis“
  darunter. Jedes Kelvin Abweichung kostet 0,05 € je Stunde; ohne Ersparnis bleibt es beim Soll.
- Strom der WP = Q / COP, COP geschätzt (40 % von Carnot bei 35 °C Vorlauf); Q höchstens die bisher höchste
  Leistung bei der Außentemperatur der Viertelstunde (13): Die Planung nimmt nie mehr an, als die WP bei diesem
  Wetter gezeigt hat. Ohne gelernte Leistung wird die WP nicht eingeplant. Bedarf ohne Planung (Soll halten): Q = Kf · H(Soll − A).
- Wärme, die am Ende des Plans im Haus bleibt (höchstens bis „Vorheizen bis“), zählt mit dem mittleren Preis
  und COP.
- Das Planziel je Viertelstunde ist der Eingang R der Heizkurve (8) und der Sollwert der Korrektur (9).


## 15. Speicherung

- `heat_pump_samples` in `shadow.db`: je WP und 5 min Mittelwerte (Tv, Tr, TVBH, `tv_max`, wirksamer Soll,
  Max T-Vorlauf, geschriebener Wert, Vorlauf-Ziel, Raum-Soll, Wärme, außen, BPV, Kompressoranteil),
  Zustände, Räume, Ereignisse (Schreibvorgänge, bei „Witterungsgeführt“ mit Steilheit, Raumsoll und
  Außentemperatur der WP; Kompressor-Start/-Stopp, fremde Änderungen), Flags
  (gültig, Gründe, Sperre, schnelle Änderung), Anwesende und Gäste, PV-Leistung je String (6.1). Ein Jahr.
- `heat_pump_state.json`: langsamer Anteil der Korrektur, Beginn des Lernens, auf den er sich bezieht,
  geschriebener Wert, Sperre, fremde Schreiber, Caches des Gelernten.
- `config.json`: Raum-Soll, Modus, Spielraum, Räume, Heizflächentyp, Außentemperatur-Quelle, Personen und
  Gäste-Entity (6.1), je WP
  Grenzen, „Lernen + Regeln“, Startwerte der Heizkurve mit Herkunft, Beginn des Lernens, Punkte
  des Nutzers, Hausmodell in der Planung (Aus/Automatisch/Immer).
- `eeprom_writes.json`: echte Schreibvorgänge (Budget).

## 16. Home Assistant und UI

**Prinzip:** Was Sunflow rechnet, ist sichtbar: als Thermostat und Sensoren in Home Assistant und im UI. Die
Wärmepumpe steht dort, wo Sunflow auch die anderen Geräte zeigt: bedient unter Steuerung, geplant unter
Planung, was gelernt ist unter Analyse, was sie verbraucht hat unter Statistik, eingerichtet unter
Einstellungen. Was gelernt ist, steht in Sätzen und Bildern statt Kennwerten; jede Zahl der Regelung nur auf
Wunsch (zugeklappt).

- Thermostat „Haus“: Raum-Soll, Raum-Ist, Aus/Heizen; Attribute Vorlauf-Ziel, Stellwert, Planziel, Grund.
- Sensoren je WP: Vorlauf-Ziel, Stellwert, Schreibvorgänge heute.
- UI, Erklärtexte über „?“ (eine Komponente `sf-heat-pump`, deren Teil das Attribut `part` wählt):
  - **Steuerung → Wärmepumpe:** ein Satz, was gerade passiert, was geschrieben ist und worauf der Stellwert
    wartet; Modus, Raum-Soll, Raum-Ist, Außen, Vorlauf. Als Hinweis nur, was Aufmerksamkeit braucht (eine
    Grenze erreicht, „lernt noch“). Je WP der **Verlauf** (offen): oben Raum-Ist, einzelne Räume und Raum-Soll
    (Skala nach Raum-Ist und Soll, ein Raum weit daneben wird abgeschnitten); unten Vorlauf, Rücklauf,
    Vorlauf-Ziel, Stellwert in der WP (Max T-Vorlauf, bei „Witterungsgeführt“ ihr Vorlauf-Soll, 5.1) mit
    Schreibvorgängen (Skala nach dem Heizkreis: Warmwasser und Abtauen gehen darüber hinaus); Bänder für
    Warmwasser, Abtauen, Sperre, schnelle Änderung, Kompressor. Darunter die Schreibvorgänge heute im Budget.
    Jeder Schreibvorgang steht im Protokoll der Steuerung (Aktion „Wärmepumpe“, Gerätefilter auch für Geräte,
    die Sunflow nicht übernommen hat).
  - **Planung → Raumheizung:** Spielraum (Vorheizen bis, Absenken bis), Schalter „Hausmodell in der Planung“
    und ob die Planung es nutzt; auch, wenn kein Plan möglich ist.
  - **Analyse → Wärmepumpe** (bei den anderen gelernten Größen):
    - **Gelernt** (je WP, offen): Heizkurve als Diagramm (unten), zugeklappt darunter Startwerte und
      Einzelheiten (Trägheit, Anteil Heizbetrieb, „Raum zuletzt“ = Drift der letzten Beobachtung über 12 h und
      wie weit der Vorlauf über oder unter dem lag, was den Raum hält; Startwerte mit Herkunft, darunter die
      Vorschau, sobald das Hausmodell nutzbar ist); bei der ersten WP „Dein Haus“: das Hausmodell in Sätzen mit
      dem Bild der nächsten 24 h (14.1) und ob die Planung es nutzt.
    - **Einzelheiten der Regelung** (je WP, zu): „Wie weit Sunflow absenkt“ – die gelernten Abstände (11) als
      Maßstab über dem Stellwert (Schwankung, erlaubter Abstand, Überstanden, Gestoppt, Vorlauf jetzt), der
      Satz zum Wiederanlauf und die Tabelle mit Grundlage; Regelkette (Raum-Ist und Raum-Soll → Korrektur,
      Raum-Soll und Außen → Heizkurve; ein Klick auf einen Block zeigt darunter Einzelheiten, bei Außen
      gemessen und Prognose-Änderung, beim Schutz Stellwert → Vorlauf-Ziel mit Wartegrund, bei der Wärmepumpe
      „Witterungsgeführt“ ihre Heizkurve, Raumsoll 1, ihre Außentemperatur, den Vorlauf-Soll ihrer Kurve und
      Max T-Vorlauf als Obergrenze), Anlage, Schreiben und Schutz, Abschaltungen des Kompressors (zugeklappt
      mit der Zahl von heute und ob unter den letzten eine durch die Abschaltregel kam); bei der ersten WP
      „Kennwerte des Hauses“ (14.1).
  - **Statistik → Heizen:** siehe unten.
  - **Einstellungen → Wärmepumpe:** Räume, schnelle Änderung, Haus (mit Personen und Gästen, 6.1), Grenzen
    des Stellwerts; dazu ein Satz, wo der Rest steht.
- **Diagramm der Heizkurve** (Gelernt): Vorlauf im Heizbetrieb über der Außentemperatur beim Raum-Soll – die
  Kurve, die Startkurve, je Beobachtung der Vorlauf, der den Raum gehalten hätte, die Grenzen des Stellwerts,
  „jetzt“. Je Bereich der Außentemperatur ein Griff (mit Messungen, ohne, vom Nutzer gesetzt), nach oben oder
  unten zu ziehen (auch mit den Pfeiltasten, Schritt 0,5 K); gezogene Griffe gelten erst mit „Übernehmen“.
  Dazu der Satz, aus wie vielen Stunden und bei welchen Außentemperaturen gelernt ist (Bereiche mit
  Messungen; sonst gilt die Startkurve) und seit wann, „Eigene Punkte
  entfernen“, „Lernen neu beginnen“ (mit Bestätigung).

### Statistik „Heizen“

Je WP und Zeitraum der Statistik-Seite (30 Tage, 12 Monate, dieses/letztes Jahr, gesamt), je Tag und Monat,
aus `heat_pump_samples` (`GET /api/v1/heat_pump/<id>/stats?period=`):

- **Wärme** je Tätigkeit (Raumheizung, Warmwasser, Abtauen – beim Abtauen negativ –, sonst „other“) aus der
  Wärme der Zeile (13).
- **Strom:** die Rolle `electric_power` des Profils, wie die Integration ihn für ihre Arbeitszahl nimmt: eine
  eigene Entity, die der Nutzer in der Einrichtung der WP unter „Erweitert“ wählt (Rollen-Override), sonst die
  Inverter-Leistung des UART-Geräts (Primärstrom × Netzspannung; ohne Lüfter, Pumpe und Regelung, etwas zu
  niedrig; als „geschätzt“ angezeigt). Aufgezeichnet je Zeile als Mittel `electric_w`; Zeilen davor haben
  keinen Strom (keine nachträgliche Rechnung).
- **Arbeitszahl** = Wärme ÷ Strom über die Zeilen mit Strom und Wärme, Abtauen und Starts eingeschlossen; dazu je
  Raumheizung und Warmwasser.
- **Herkunft und Kosten** je 15-min-Slot der Aufzeichnung wie bei den Ladevorgängen (`consumer_stats`): die WP
  ist ein Verbraucher neben denen des Slots und bekommt ihren Anteil am PV- und Speicherüberschuss nach ihrer
  Leistung; Netz zum Preis des Slots, eigene Energie zur entgangenen Einspeisung; „gespart“ gegenüber allem
  aus dem Netz. Ein Slot ohne Aufzeichnung zählt als Netz ohne Preis.
- **Kompressorstarts** (Ereignisse `start`), **Schreibvorgänge** (echte `write`, ohne „Nur Lernen“),
  Kompressor-Stunden, mittlere Außentemperatur.
- Tage nach der Zeitzone von Home Assistant; neu gerechnet höchstens alle 5 min.

### Vorschau der Heizkurve

Zeigt, wie sich der Raum mit einer Heizkurve entwickeln würde, ohne etwas zu ändern (nur Anzeige, keine
Wirkung auf Regelung und Lernen). Simuliert wird nur die Heizkurve, ohne Korrektur, Schutz und Planung.

- **Modell:** das Hausmodell (14.1); ohne nutzbares Hausmodell keine Vorschau. Wärme Q = Kf · Anteil ·
  (Vorlauf − Raum), Vorlauf = R + (S·(R − A) + P) / Anteil (die Gerade der eingegebenen Werte, 8) in den
  Grenzen des Stellwerts (10), Anteil wie in der Heizkurve.
- **Außen:** stündliche Prognose der Wetter-Entity, danach die tägliche (Mittel aus Höchst- und Tiefstwert),
  ohne Prognose der gemessene Wert.
- **Kurven:** gemessen und Modell der letzten 48 h; Vorhersage 1–7 Tage (wählbar) mit der aktuellen Kurve
  und mit eingegebenen S, P (und Raum-Soll); Raum-Soll als Linie, Zeitpunkt, an dem das Raum-Ist den Soll
  erreicht.

## 17. Offene Punkte und Umsetzungsstand

Umgesetzt: 4–13 (5.1 ohne Erprobung, Punkt 6), 15, 16 (ohne Vorschau), Planung bis zur Anzeige (14.3) mit dem
früheren Hausmodell.

Offen, in dieser Reihenfolge:
1. **Hausmodell aus der Heizkurve** (14.1, 14.2, Vorschau 16) umsetzen; das frühere Modell mit zwei Speichern
   (Heizfläche und Haus, eigens angepasst) und seine Kennwerte fallen weg. Danach anhand des Tests prüfen, ob die
   Verzögerung „Wärme → Raum“ (14.1) nötig ist; Daten dafür sind Vorlaufänderungen wie der Versuch vom 21.12.
2. **Ausblick:** der Raum der nächsten Stunden mit der Heizkurve, der Trägheit und der Prognose, im Diagramm
   der Heizkurve auch für gezogene Griffe, bevor sie übernommen werden (16).
3. **Wärmepumpe zu groß:** Kann sie nicht so wenig leisten, wie das Haus braucht, hält die Untergrenze (11) den
   Stellwert oben; der Raum pendelt dann zwischen Sperre (Soll + 0,5 K) und Freigabe (Soll + 0,2 K) über dem
   Soll. Gesucht: wenige lange Laufzeiten mit Pausen, die den Raum um den Soll halten. Dazu Aufzeichnungen
   solcher Anlagen mit Raumtemperatur.
4. **Wärmepumpe zu klein:** erkennen, welchen Vorlauf sie bei welchem Wetter erreicht, und vor einem
   Kälteeinbruch laut Prognose im Spielraum vorheizen.
5. **Planziel an den Regler** (14).
6. **„Witterungsgeführt“ (5.1) an Anlagen erproben:** Schutz und Drift des Stellwerts mit der gemittelten
   Außentemperatur der WP. Noch nicht berücksichtigt: Automatik (Zeitprogramm mit Raumsoll 1–3 und Absenkung;
   später über Sunflows eigenen Raum-Soll), der Raumeinfluss einer Raumstation (verschiebt die Kurve, von der
   Integration nicht gelesen), ob die Heizgrenze auch bei „Fest“ gilt.
7. Prognose (7): verwendete Änderung speichern, Vorausschau und Gewicht aus den Daten lernen, Sensoren in HA.
8. Schutz (11) an weiteren Anlagen prüfen: Tasten und überstandener Abstand, ob der Einschaltabstand eine
   Schwelle oder eine Wartezeit der WP ist, welcher Tv-Fühler. Die HPSU-Einstellung „Vorlauftemperatur
   Überhöhung“ taugt nicht als Quelle (gleicher Wert bei Anlagen, die verschieden abschalten). Die Abstände
   gelten für die ganze Anlage; die Außentemperatur steht bei jedem Stopp in der Aufzeichnung – je Bereich
   getrennt wird erst, wenn die Daten es verlangen.
9. Wechselt die Zusammensetzung des Raum-Ist, verfälscht das die Drift einzelner Beobachtungen (8); prüfen,
   ob die Drift je Raum gebildet werden soll.
10. Startwerte Budget nach einigen Wochen prüfen.
11. Abweichungen von den Grundsätzen „Feste Werte“ in 1, noch zu lernen oder abzuleiten:
   - Feste Kelvin-Schwellen: Sperre bei Soll + 0,5 K, Freigabe bei + 0,2 K und „Wärme gewollt“ unter
     Soll + 0,5 K (9, 11; künftig aus dem Rauschen des Raum-Ist), „die WP begrenzt selbst“ ab 0,5 K (4),
     schnelle Änderung 0,8 / 0,5 K (6, einstellbar), Unempfindlichkeit 0,05 K und Grenze ±6 K des langsamen
     Anteils (9), Prognose-Änderung höchstens ±5 K (7).
   - Startwerte, die nicht gelernt werden: Vorausschau je Heizflächentyp (7). Noch im Profil: Startwert der
     kleinsten Leistung (13).
   - Nach dem Kalender begrenzt: kleinste Leistung der WP (28 Tage, 13; nur angezeigt).
   - Die festen Zeiten des Schutzes (11).
12. Kennzahlen im UI: Anteil der Zeit im Zielbereich, Takte und Schreibvorgänge je Tag, Zeit bis zum Soll
    nach einer Änderung – und die erwartete Zeit vorab (braucht den Ausblick, Punkt 2).
13. Regelt Sunflow nicht mehr (ausgeschaltet, App steht), bleibt der letzte Stellwert stehen, auch ein gerade
    abgesenkter: Regel dafür festlegen. Bei „Witterungsgeführt“ (Punkt 6) folgt die WP dann ihrer eigenen Kurve.
14. Wärme, die nicht von der Heizung kommt (6.1): nach einigen Wochen Aufzeichnung prüfen, ob Personen und
   PV-Leistung je String Heizkurve und Hausmodell genauer machen (Hausmodell auch mit der Prognose der Sonne);
   erst dann ins Lernen oder Regeln.
15. Später: COP der WP lernen (Strom aufzeichnen) statt Carnot-Schätzung (14).
16. Läuft die WP am Anschlag (Wärme steigt nicht mehr, Raum bleibt unter dem Soll), steigt der langsame Anteil
    der Korrektur, ohne dass das Wärme bringt; wird es milder, steht das Ziel zu hoch, bis er zurückläuft (10).
    Beobachten; wenn es stört, den langsamen Anteil nicht weiter anheben, solange eine Anhebung nicht wirkt
    (weder Vorlauf noch Wärme steigen danach). Eine Leistungsgrenze oder „Vorlauf unter dem Soll“ taugen dafür
    nicht: Die Leistung hängt vom Wetter ab, und manche WP halten den Vorlauf auch mit wenig Last unter dem Soll.
