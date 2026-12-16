# Vorlaufregelung für Wärmepumpen

Stand: 16.12.2026. Verbindliche Beschreibung, wie Sunflow eine Wärmepumpe regelt. Code und Dokument
entsprechen sich; was noch nicht umgesetzt ist, steht in Abschnitt 17. Geräteanbindung (Integration, Profil,
Kompatibilität): `heat_pump_device.md`. Speicherregeln: `datenhaltung.md`. Umgesetztes, das hier noch
fehlt und zu klären ist: `heat_pump_undocumented.md`.

## 1. Ziel

- Raum-Ist folgt dem Raum-Soll (bzw. dem Planziel, 14) möglichst genau; nach einer Soll-Änderung nähert
  es sich in Stunden, ohne Überschwingen.
- Für jedes Haus und jede Wärmepumpe: träge oder flink, klein oder groß, Wärmepumpe passend, zu groß oder zu
  klein. Was sich unterscheidet, wird gelernt, nicht eingestellt.
- Von Anfang an brauchbar (Heizkurve mit Startwerten), nach ein bis zwei Tagen an das Haus angepasst, mit der
  Zeit genauer. Was bei einem Wetter gelernt ist, bleibt, bis es bei diesem Wetter neu gelernt wird.
- Kompressor möglichst ohne ungewollte Abschaltungen, möglichst wenige Schreibvorgänge (EEPROM).
- Einfach und nachvollziehbar: jeder Schritt hat einen Grund, der angezeigt wird.

Erstes Gerät: Rotex HPSU / Daikin Altherma mit RoCon-Regler über die Integration Daikin Heat Pump Control
(Gerät „Daikin CAN“: lesen und schreiben; optional „Daikin UART“: nur lesen). Andere Wärmepumpen bekommen
ein Profil.

## 2. Begriffe

| Begriff | Bedeutung |
|---|---|
| Tv, Tr | Vorlauf, Rücklauf (gemessen); `tv_max` = Spitze von Tv zwischen zwei Meldungen |
| Vorlauf-Soll (wirksam) | Soll, mit dem die WP gerade regelt |
| Stellwert | was Sunflow schreibt: bei der HPSU „Fest“ Max T-Vorlauf |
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

**Modus** (eine Auswahl im UI, im Thermostat „Haus“ Aus/Heizen):

| Modus | zeichnet auf | lernt | schreibt |
|---|---|---|---|
| Aus | nein | nein | nein |
| Nur Lernen (Standard) | ja | ja | nein, zeigt „würde schreiben“ |
| Lernen + Regeln | ja | ja | ja (nur in Sunflow einschaltbar, mit Bestätigung) |

Einschalten von „Lernen + Regeln“ geht nur, wenn die WP kompatibel und erreichbar ist, Messwerte da sind,
HK-Funktion „Fest“ gilt. Beim Einschalten übernimmt Sunflow Max T-Vorlauf und Sperre, wie sie sind; der
langsame Anteil der Korrektur beginnt bei 0 (9), geschrieben wird nach den Regeln in 11 und 12. Ausschalten
stellt nichts zurück.

**Zustände** (über das Profil auf kanonische Werte abgebildet):
- Programm: `heating` (Heizen, Absenken, Automatik), `summer`, `standby`, `cooling`, `unknown`. Nur bei
  `heating` regelt Sunflow.
- Aktivität: `heating`, `hot_water`, `defrost`, `idle`, `cooling`, `unknown`.
- **Gültiger Heizbetrieb** (Voraussetzung für das Schreiben normaler Werte und das Lernen von Schwankung
  und Leistung): Programm und Aktivität `heating`,
  Bypass-Ventil seit 10 min bei 0 %, kein Nachlauf (10 min nach Warmwasser/Abtauen), keine Sperre, keine
  Störung (Fehlercode `E…`), die WP begrenzt den Vorlauf nicht selbst (wirksamer Soll > 5 min mehr als
  0,5 K unter Max T-Vorlauf), Gerät nutzbar. Normale Werte schreibt Sunflow nur dann (12).
- Unbekannte Werte: nichts schreiben, einmal ins Journal.

## 5. Strategie

Sunflow liest die HK-Funktion der WP und ändert sie nie. Nur „Fest“ wird geregelt (Stellwert = Max
T-Vorlauf). Bei „Witterungsgeführt“ lernt Sunflow, schreibt aber nichts.

## 6. Räume und Raum-Soll

- Räume: Temperatursensoren mit Gewicht. Ein Raum zählt nicht, wenn sein Gerät seit 2 h nichts gemeldet
  hat (jüngste Meldung irgendeines Sensors desselben Geräts) oder er nicht verfügbar ist.
- **Schnelle Änderung** (Lüften, Kochen): ändert sich ein Raum um ≥ 0,8 K in 20 min (hoch oder runter),
  zählt er nicht, bis er sich 30 min lang um ≤ 0,5 K bewegt, höchstens 2 h; Werte einstellbar. Danach zählt er
  mit seinem Rest.
- **Raum-Ist der Regelung:** das Mittel des Raum-Ist über 15 min. Wechselt seine Zusammensetzung (ein Raum
  fällt heraus oder kommt zurück), springt es nicht: was allein der Wechsel ändert, klingt mit der
  Zeitkonstante 1 h ab.
- **Raum-Soll**: 18–27 °C, über das Thermostat „Haus“ oder das UI. Eine Änderung wirkt sofort über Heizkurve
  (8) und Korrektur (9).
- **Spielraum**: „Vorheizen bis +x K“ (Start 1,0) und „Absenken bis −y K“ (Start 0), je 0–3 K, für die
  Planung (14).

## 7. Außentemperatur für die Regelung

**Außen = gemessen + (Prognose in h − Prognose jetzt)**, die Änderung begrenzt auf ±5 K.

- Gemessen: Außenfühler der WP oder eigener Sensor (Einstellung), Mittel der letzten 15 min.
- Prognose: stündliche Werte der Wetter-Entity (`weather.get_forecasts`, `hourly`), alle 30 min gelesen,
  zwischen den Stunden linear verbunden; vor ihrer ersten Stunde gilt deren Wert. Durch die Differenz fällt ein
  fester Versatz zwischen Fühler und Prognose heraus.
- Vorausschau h: so lange, wie ein geänderter Vorlauf braucht, bis er im Raum ankommt. Start je
  Heizflächentyp: Fußboden 3 h, gemischt 2 h, Heizkörper 1 h.
- Ohne Prognose (keine Wetter-Entity, Abruf fehlgeschlagen und die letzte älter als 6 h, reicht nicht h
  voraus): nur der gemessene Wert. Der Status zeigt gemessen, Änderung und Vorausschau.
- Gelernt wird die Heizkurve mit der gemessenen Außentemperatur, nicht mit der der Regelung.
- Später (17): je 5 min die verwendete Prognose-Änderung speichern; aus den aufgezeichneten Tagen
  nachrechnen, mit welcher Vorausschau (1–6 h) der Raum am wenigsten vom Soll abgewichen wäre, und ob die
  Prognose-Änderung abgeschwächt werden soll; Sensoren in HA „Außen +1 h“ bis „+6 h“ und „Außen (Regelung)“.

## 8. Heizkurve

**Vorlauf = R + H(R − A) / Anteil**

- R = Raum-Soll (später das Planziel, 14), A = Außen (Regelung).
- H(x) = Vorlauf-Überschuss, der den Raum bei x = Raum − Außen hält: gemessener Vorlauf − Raum-Ist, über die
  Zeit gemittelt; Zeiten, in denen der Heizkreis nicht bedient wird (Warmwasser, Abtauen, Sperre, Kompressor
  aus), zählen mit 0.
- Anteil = Teil der Zeit, in dem der Heizkreis bedient wird: Zeilen mit Aktivität Heizen ÷ alle Zeilen ohne
  Sperre der letzten 24 Stunden mit Zeilen, mindestens 0,5; ohne Zeilen 1. So gilt die Kurve für den Vorlauf
  im Heizbetrieb.
- Physik: Die Heizflächen geben Wärme etwa proportional zu ihrer Temperatur über dem Raum ab, das Haus
  verliert sie proportional zu R − A. Gemessen wird am Vorlauf, der wirklich ankam, nicht am verlangten: das
  bleibt richtig, wenn die WP den Stellwert nicht erreicht oder taktet.

**Lernen (stündlich, aus `heat_pump_samples` ab Beginn des Lernens):**
- **Beginn des Lernens** je WP: der erste Messwert mit dieser Regelung bzw. „Lernen neu beginnen“. Zeilen
  davor zählen nicht.
- Je 5-min-Zeile: Raum (gewichtetes Mittel ohne Räume mit schneller Änderung), Außen (gemessen),
  Vorlauf-Überschuss (Aktivität Heizen: Tv − Raum, sonst 0). Eine Zeile ohne Raum, ohne Außen oder mit
  Heizen ohne Tv fehlt. Stundenmittel über die vorhandenen Zeilen; eine Stunde ohne Zeile ist eine Lücke.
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
- **Anteil des Gelernten** = Gewicht der Beobachtungen ÷ (Gewicht + 24). Angezeigt mit Trägheit und Anteil.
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
nicht zur Geraden hin gedämpft (die Kurve geht durch den Punkt). Je Bereich gilt der neueste Punkt. Wirkt
sofort. „Eigene Punkte entfernen“ nimmt alle zurück; „Lernen neu beginnen“ verwirft Beobachtungen und Punkte
und setzt den langsamen Anteil der Korrektur auf 0.

## 9. Korrektur

**Vorlauf-Ziel = R + (H + Kp · e + I) / Anteil**, e = Raum-Soll − Raum-Ist der Regelung (6).

- **Verstärkung Kp und Nachstellzeit Ti** folgen aus der Trägheit k und der Steilheit S der Heizkurve: Das
  Haus selbst antwortet auf 1 K Raum mit 1 + S (mehr Bedarf, weniger Überschuss), die Korrektur legt Kp dazu;
  der Raum nähert sich dem Soll mit der Zeitkonstante k ÷ (1 + S + Kp). Gewollt ist k ÷ 6, in 6–24 h; daraus
  Kp (1–6 K/K) und Ti = k ÷ (1 + S + Kp) (3–48 h).
- **Langsamer Anteil I:** ΔI = Kp/Ti · e · Δt, nur bei |e| > 0,05 K, begrenzt auf ±6 K; Δt höchstens 30 min.
  Er ruht (und holt nichts nach), wenn Sunflow nicht heizen kann oder soll: Modus Aus, Programm ≠ Heizen,
  Sperre, Störung, WP begrenzt selbst, Gerät nicht nutzbar, Strategie unbekannt, kein Raum zählt – und an einer
  Grenze oder wenn der Schutz den Stellwert hält, in deren Richtung (10, 11). Warmwasser, Abtauen, Nachlauf,
  Bypass und Pausen des Kompressors halten ihn nicht an.
- **Über dem Soll** wird der ganze Bereich des Stellwerts genutzt, bevor die Sperre kommt: Ab 0,2 K über dem
  Soll liegt das Vorlauf-Ziel höchstens auf einer Geraden von dem Wert dort (H + I − Kp · 0,2) bis zur
  Untergrenze des Stellwerts bei 0,5 K über dem Soll.
- Je HK-Funktion ein eigener langsamer Anteil. Bei „Nur Lernen“ wirkt die Korrektur nicht zurück. Beim
  Einschalten von „Lernen + Regeln“ beginnt der langsame Anteil bei 0.

## 10. Grenzen

- Stellwert in [min, max]: Einstellung je WP, sonst Start je Heizflächentyp (Fußboden 25–40 °C, gemischt
  25–50, Heizkörper 30–55), immer im Bereich der Entity (min/max laut Home Assistant). Max ist zugleich der höchste
  Vorlauf für die Heizflächen (Estrich) und darf die WP-eigene Grenze nicht überschreiten.
- Rundung auf die Schrittweite der Entity; Schutzwerte aufwärts.
- An einer Grenze (Vorlauf-Ziel am Rand des Bereichs; Wärme ≥ 95 % der höchsten Leistung der WP: nicht
  weiter hoch) läuft der langsame Anteil der Korrektur nicht weiter in diese Richtung.

## 11. Schutz gegen Abschaltungen

Der Kompressor soll nicht durch einen zu tiefen Stellwert ausgehen; geht er trotzdem aus, holt Sunflow ihn
zurück.

- **Untergrenze** = höchster Tv der letzten 5 min − Abschaltgrenze + Schwankung. Der Stellwert ist
  max(Vorlauf-Ziel, Untergrenze): Liegt das Vorlauf-Ziel tiefer, sinkt er in Stufen, mit dem Vorlauf. Solange
  die Untergrenze den Stellwert über dem Vorlauf-Ziel hält, läuft der langsame Anteil der Korrektur nicht
  weiter nach unten. Steigt Tv über die Untergrenze, führt Sunflow den Stellwert nach (+ Schwankung als Abstand).
- **Nach dem Start** 10 min warten (nur Nachführen), dann wie oben. Startet Sunflow, während der Kompressor
  läuft, zählt die Zeit ab dem Moment, seit dem Home Assistant Kompressor an und Aktivität Heizen zeigt;
  unbekannt zählt als gerade gestartet.
- **Wiederanlauf:** Ist der Kompressor 5 min aus, obwohl Wärme gewollt ist (Programm Heizen, keine Sperre,
  kein Warmwasser/Abtauen, Raum-Ist < Soll + 0,5 K; Raum unbekannt zählt als gewollt), hebt Sunflow den
  Stellwert einmal auf den kälteren Wert von Tv und Tr + Einschaltabstand (Profil, HPSU 3,5 K): Bei stehendem
  Kompressor kann der Vorlauffühler Restwärme im Innengerät zeigen, der Rücklauf zeigt den Heizkreis. Ist der
  Kompressor weitere 5 min später noch aus, wird der Wert neu gebildet. Der Grund des Aus spielt keine Rolle.
- Während Warmwasser und Abtauen wird nichts geschrieben.
- **Gewollt aus** nur über die Raumthermostat-Sperre: Raum-Ist ≥ Soll + 0,5 K, das Vorlauf-Ziel an der
  Untergrenze des Stellwerts (oder es gibt keines) und nichts mehr zu senken – der Kompressor ist aus, oder
  der Stellwert liegt höchstens die Totzone über max(Vorlauf-Ziel in Grenzen, Untergrenze) bei gültigem
  Heizbetrieb nach den 10 min. Aufgehoben bei ≤ Soll + 0,2 K oder unbekanntem Raum; jeder Zustand mindestens
  20 min. Eine Sperre, die Sunflow nicht gesetzt hat, hebt es nie auf; es zeigt sie an und regelt erst danach
  wieder.
- **Abschaltgrenze** (wie weit Tv über dem Soll liegen darf, bevor die WP den Kompressor stoppt): Start ist der
  Profilwert (HPSU 2 K, also Stellwert höchstens 1,5 K unter dem Vorlauf). Gelernt wird von zwei Seiten:
  - **Überstanden** (hebt an): in Zeilen im Dauerlauf ohne Ereignis der Abstand `tv_max` − wirksamer Soll;
    der drittgrößte Wert der letzten 28 Tage gilt als mehrfach überstanden. Liegt er über dem Startwert, ist er
    die Grenze.
  - **Gestoppt** (senkt nur): Jeder Kompressor-Stopp wird mit Tv, `tv_max`, TVBH, Tv des UART-Geräts, wirksamem
    Soll, Stellwert, Aktivität und Sperre aufgezeichnet und eingeordnet: Abtauen/Warmwasser folgt innerhalb
    10 min, Sperre (auch Sunflows eigene, bis 2 min vorher gesetzt), andere Aktivität – sonst „Abschaltregel“.
    Abstand = Tv (Spitze) − geltender Soll (der kleinere von Stellwert und wirksamem Soll, weil der wirksame
    einem Schreibvorgang Sekunden nachläuft), gezählt bei 0,5–8 K, letzte 14 Tage. Ein Stopp bis 2 min nach
    einem Absenken des Stellwerts (von Sunflow oder fremd) zählt sofort: die Grenze ist höchstens der kleinste
    solche Abstand. Die übrigen zählen ab 5 Stopps mit ihrem 10-%-Quantil.
- **Lernphase** (Schalter je WP, Start aus): keine Untergrenze, Sunflow senkt bis aufs Vorlauf-Ziel und
  lässt den Kompressor abschalten; der Wiederanlauf holt ihn zurück. Zum Ausmessen der Abschaltgrenze.

## 12. Schreiben

- Erste Änderung nach einer Ruhepause sofort; danach Mindestabstand 5 min (Wiederanlauf, Nachführen:
  2 min), dazwischen gilt nur der letzte Wert. Normale Werte nur bei Abweichung > 0,5 K und nur bei gültigem
  Heizbetrieb (4); Wiederanlauf und Nachführen auch sonst.
- **Wartegrund:** Weicht der Stellwert vom Vorlauf-Ziel ab, zeigt der Status, warum er wartet (nach dem Start,
  kein gültiger Heizbetrieb mit Gründen, Warmwasser/Abtauen, Kompressor aus, Sperre, Mindestabstand, Budget,
  Totzone) und, wenn bekannt, bis wann (Ende von Nachlauf und Bypass-Wartezeit, Start + 10 min, Mindestabstand).
- Budget (Profil): 48 je Tag, dazu 24 nur für Wiederanlauf/Nachführen, höchstens 6 je Stunde; Tag in der
  Zeitzone von HA. Ist es erschöpft, wartet der Wert (Journal einmal). Die Sperre zählt nicht (kein EEPROM).
- „Jetzt schreiben“ (UI) überspringt den Mindestabstand, nicht das Budget.
- Nicht geschrieben bei Programm ≠ Heizen, Strategie ≠ Fest, Störung, unbekannten Werten, Gerät nicht
  nutzbar.
- **Fremde Schreiber:** Ändert sich Max T-Vorlauf, ohne dass Sunflow geschrieben hat, folgt Sunflow dem
  neuen Wert, wartet den Mindestabstand ab und warnt einmal je Episode im Journal.
- Nach dem Schreiben prüft Sunflow, ob die WP den Wert übernommen hat (Warnung sonst).
- Ende der Steuerung oder Ausfall: nichts wird zurückgestellt.

## 13. Lernen – Übersicht

| Was | wofür | Abschnitt |
|---|---|---|
| Heizkurve (Gerade, Wissen je Bereich), Trägheit, Anteil | Vorlauf-Ziel, Stärke der Korrektur | 8, 9 |
| Abschaltgrenze, Schwankung | Schutz | 11 |
| Leistungsbereich der WP | Grenzen (höchste Leistung), Planung | 10 |
| Hausmodell (Heizfläche + Haus) | Planung, Vorschau der Heizkurve | 14 |
| Vorausschau, Güte der Prognose | Außen (Regelung), später | 7 |

Gelernt wird aus den 5-min-Messwerten (`heat_pump_samples`), stündlich neu; was gelernt ist, ist ein
verwerfbarer Cache (die Beobachtungen der Heizkurve werden nach einem Neustart aus der Tabelle neu gebildet). Bei „Aus“ wird nichts aufgezeichnet und nichts gelernt. Heizkurve und Hausmodell sind
getrennt: die Heizkurve regelt, das Hausmodell beschreibt nur das Haus.

## 14. Hausmodell und Planung (Vorheizen)

### 14.1 Hausmodell

Ein Modell mit zwei Speichern, für die Planung (14.3) und die Vorschau der Heizkurve (16):

- Heizfläche (Estrich bzw. Heizkörper), Temperatur Ts: Cs · dTs/dt = Q − Kf · (Ts − Tr)
- Haus, Temperatur Tr (Raum-Ist): Cb · dTr/dt = Kf · (Ts − Tr) − U · (Tr − A) + G

Q Wärme der WP in die Heizfläche (kW), A außen, U Wärmeverlust (kW/K), Kf Übergang Heizfläche → Raum (kW/K),
Cs, Cb Wärmespeicher (kWh/K), G innere Gewinne (kW, konstant). Ohne Sonne (17).

- **Daten:** nur `heat_pump_samples` der ersten WP, letzte 28 Tage, Halbwertszeit 14 Tage. Gerechnet in
  5-min-Schritten; jede Zeile zählt, keine Stunde wird verworfen.
- **Wärme Q je Zeile:** Aktivität Heizen (auch Nachlauf, ungültiger Heizbetrieb) wie gemessen; Warmwasser,
  Abtauen (Wärme kommt aus dem Warmwasserspeicher), Bereitschaft und alles andere 0. Ohne Wärmemessung
  gibt es kein Hausmodell.
- **Lücken** (fehlende Zeilen, z. B. Modus „Aus“; eine Heiz-Zeile ohne Wärmewert fehlt ebenso): bis 15 min
  gelten die Werte der Zeile davor (ohne Raum-Ist), länger beginnt ein neuer Abschnitt; er startet beim
  gemessenen Raum-Ist, die Heizfläche um einen gemeinsamen gelernten Abstand darüber.
- **Anpassen:** kleinste Quadrate der frei vorausgerechneten Raumtemperatur gegen das Raum-Ist als
  Stundenmittel (mittelt die Stufen der Sensoren heraus), je Stunde gewichtet mit ihrem Anteil an Zeilen und
  ihrem Alter. Zeilen mit schneller Änderung (6) liefern keinen Vergleichswert, ihre Wärme zählt. Gelernt: U,
  Kf, Cs, Cb, G, Startabstand der Heizfläche; je Kennwert die Unsicherheit aus der Anpassung. Grenzen: U
  0,01–2 kW/K, Kf 0,05–20 kW/K, Cs 0,2–200 kWh/K, Cb 1–500 kWh/K, G ±5 kW, Startabstand −5…20 K. Liegt ein
  Kennwert an seiner Grenze, ist das Modell nicht plausibel.
- **Übergang Wasser → Heizfläche** (für die Vorschau): Q = Kw · Anteil · (Tw − Ts), Tw = Mittel aus Tv und Tr
  bei Heizbetrieb, Anteil = Kompressoranteil; Kw nach dem Anpassen aus den Heiz-Zeilen (gemessenes Q, Ts aus
  dem Modell) gelernt.
- **Test:** angepasst ohne die letzten 24 h, dann diese 24 h frei vorausgerechnet (Start beim gemessenen
  Raum-Ist, Heizfläche aus dem Modell); verglichen mit „Temperatur bleibt“ (Raum-Ist am Start).
- **Anzeige von Anfang an:** ab 24 Stunden mit Raum-Ist die Kennwerte mit Unsicherheit, Güte (Abweichung
  über alle Stunden, Test gegen „bleibt“), Datenumfang (Stunden mit Raum-Ist, mit Heizen, Spanne außen) und
  die letzten 7 Tage gemessen und Modell.

### 14.2 Nutzung durch die Planung

- Schalter „Hausmodell in der Planung“: Aus / Automatisch (Standard) / Immer.
- **Nutzbar** bei Automatisch: mindestens 48 h Daten, plausibel und im Test besser als „Temperatur bleibt“.
  Bei Immer: sobald es ein plausibles Modell gibt.
- Nicht nutzbar (oder Aus): kein Vorheizen, Planziel = Raum-Soll. Angezeigt wird der Grund.

### 14.3 Planung

- Die Batterie- und Verbrauchsplanung plant die WP mit, je Viertelstunde mit beiden Speichern des Modells
  (Heizfläche und Haus, ab dem Zustand jetzt): bei PV-Überschuss oder billigem Strom bis „Vorheizen bis“ über
  den Soll, bei teurem Strom bis „Absenken bis“ darunter. Jedes Kelvin Abweichung kostet 0,05 € je Stunde;
  ohne Ersparnis bleibt es beim Soll.
- Start: Raum-Ist jetzt, Heizfläche um den Abstand Heizfläche − Raum am Ende der Daten darüber.
- Strom der WP = Q / COP, COP geschätzt (40 % von Carnot bei 35 °C Vorlauf); Q höchstens die gelernte höchste
  Heizleistung. Bedarf ohne Planung (Soll halten): Q = U · (Soll − A) − G.
- Wärme, die am Ende des Plans in Haus und Heizfläche bleibt, zählt mit dem mittleren Preis und COP: das Haus
  höchstens bis „Vorheizen bis“, die Heizfläche höchstens bis zu der Temperatur, die das Haus dort hält.
- Das Planziel je Viertelstunde ist der Eingang R der Heizkurve (8) und der Sollwert der Korrektur (9).
- Bei „Nur Lernen“ wird der Vorheiz-Plan nur angezeigt.

## 15. Speicherung

- `heat_pump_samples` in `shadow.db`: je WP und 5 min Mittelwerte (Tv, Tr, TVBH, `tv_max`, wirksamer Soll,
  Max T-Vorlauf, geschriebener Wert, Vorlauf-Ziel, Raum-Soll, Wärme, außen, BPV, Kompressoranteil),
  Zustände, Räume, Ereignisse (Schreibvorgänge, Kompressor-Start/-Stopp, fremde Änderungen), Flags
  (gültig, Gründe, Sperre, schnelle Änderung). Ein Jahr.
- `heat_pump_state.json`: langsamer Anteil der Korrektur, Beginn des Lernens, auf den er sich bezieht,
  geschriebener Wert, Sperre, fremde Schreiber, Caches des Gelernten.
- `config.json`: Raum-Soll, Modus, Spielraum, Räume, Heizflächentyp, Außentemperatur-Quelle, je WP
  Grenzen, „Lernen + Regeln“, Lernphase, Startwerte der Heizkurve mit Herkunft, Beginn des Lernens, Punkte
  des Nutzers, Hausmodell in der Planung (Aus/Automatisch/Immer).
- `eeprom_writes.json`: echte Schreibvorgänge (Budget).

## 16. Home Assistant und UI

- Thermostat „Haus“: Raum-Soll, Raum-Ist, Aus/Heizen; Attribute Vorlauf-Ziel, Stellwert, Planziel, Grund.
- Sensoren je WP: Vorlauf-Ziel, Stellwert, Schreibvorgänge heute.
- UI (Einstellungen → Wärmepumpe): Statuszeile, Modus, Raum-Soll; je WP Regelkette (Raum-Ist und Raum-Soll
  → Korrektur, Raum-Soll und Außen → Heizkurve; ein Klick auf einen Block zeigt darunter Einzelheiten, bei
  der Heizkurve die aktuellen Zahlen, den Anteil des Gelernten und die Startwerte zum Einstellen, bei Außen
  gemessen und Prognose-Änderung, beim Schutz Stellwert → Vorlauf-Ziel mit Wartegrund), Verlauf, Anlage,
  Schreiben und Schutz, Gelernt (Heizkurve als Diagramm, Abschaltgrenze, Stopps, Lernphase); Hausmodell;
  Einstellungen. Erklärtexte über „?“.
- **Diagramm der Heizkurve** (Gelernt): Vorlauf im Heizbetrieb über der Außentemperatur beim Raum-Soll – die
  Kurve, die Startkurve, je Beobachtung der Vorlauf, der den Raum gehalten hätte, die Grenzen des Stellwerts,
  „jetzt“. Je Bereich der Außentemperatur ein Griff (mit Messungen, ohne, vom Nutzer gesetzt), nach oben oder
  unten zu ziehen (auch mit den Pfeiltasten, Schritt 0,5 K); gezogene Griffe gelten erst mit „Übernehmen“.
  Dazu beobachtete Stunden seit Beginn, Trägheit, Anteil Heizbetrieb und „Raum zuletzt“ (Drift der letzten
  Beobachtung über 12 h und wie weit der Vorlauf über oder unter dem lag, was den Raum hält), „Eigene Punkte
  entfernen“, „Lernen neu beginnen“ (mit Bestätigung).

### Vorschau der Heizkurve

Zeigt, wie sich der Raum mit einer Heizkurve entwickeln würde, ohne etwas zu ändern (nur Anzeige, keine
Wirkung auf Regelung und Lernen). Simuliert wird nur die Heizkurve, ohne Korrektur, Schutz und Planung.

- **Modell:** das Hausmodell (14.1); ohne Hausmodell keine Vorschau. Die Wärme kommt aus der Vorlauftemperatur
  über den gelernten Übergang Kw.
- **Vorhersage:** ab dem gemessenen Raum-Ist, Heizfläche aus dem Modell. Vorlauf = R + S·(R − A) + P (die
  Gerade der Heizkurve, ohne das Wissen je Bereich) in den Grenzen des Stellwerts (10), Wasser = Vorlauf − mittlerer Abstand wirksamer Soll − Wasser der Daten,
  Kompressoranteil = Mittel der letzten 7 Tage. Außen: stündliche Prognose der Wetter-Entity, danach die
  tägliche (Mittel aus Höchst- und Tiefstwert), ohne Prognose der gemessene Wert.
- **Kurven:** gemessen und Modell der letzten 48 h; Vorhersage 1–7 Tage (wählbar) mit der aktuellen Kurve
  und mit eingegebenen S, P (und Raum-Soll); Raum-Soll als Linie, Zeitpunkt, an dem das Raum-Ist den Soll
  erreicht. Dazu die Heizkurve, die laut Modell das Haus im Gleichgewicht auf dem Soll hält (aus U, G, Kf, Kw,
  mittlerem Kompressoranteil und Abstand Soll − Wasser); „Werte des Modells eintragen“ setzt sie als Eingabe.

## 17. Offene Punkte und Umsetzungsstand

Umgesetzt: 4–13, 15, 16, Hausmodell (14.1, 14.2), Planung bis zur Anzeige (14.3).

Offen, in dieser Reihenfolge:
1. **Ausblick:** der Raum der nächsten Stunden mit der Heizkurve, der Trägheit und der Prognose, im Diagramm
   der Heizkurve auch für gezogene Griffe, bevor sie übernommen werden (16).
2. **Wärmepumpe zu groß:** Kann sie nicht so wenig leisten, wie das Haus braucht, hält die Untergrenze (11) den
   Stellwert oben; der Raum pendelt dann zwischen Sperre (Soll + 0,5 K) und Freigabe (Soll + 0,2 K) über dem
   Soll. Gesucht: wenige lange Laufzeiten mit Pausen, die den Raum um den Soll halten. Dazu Aufzeichnungen
   solcher Anlagen mit Raumtemperatur.
3. **Wärmepumpe zu klein:** erkennen, welchen Vorlauf sie bei welchem Wetter erreicht, und vor einem
   Kälteeinbruch laut Prognose im Spielraum vorheizen.
4. **Planziel an den Regler** (14).
5. Prognose (7): verwendete Änderung speichern, Vorausschau und Gewicht aus den Daten lernen, Sensoren in HA.
6. Abschaltgrenze (11): Startwert, überstandene Abstände und Einschaltabstand an weiteren Anlagen prüfen;
   welcher Tv-Fühler. Die HPSU-Einstellung „Vorlauftemperatur Überhöhung“ taugt nicht als Quelle (gleicher
   Wert bei Anlagen, die verschieden abschalten).
7. Wechselt die Zusammensetzung des Raum-Ist, verfälscht das die Drift einzelner Beobachtungen (8); prüfen,
   ob die Drift je Raum gebildet werden soll.
8. Startwerte Budget nach einigen Wochen prüfen.
9. Später: Sonne im Hausmodell (Einstrahlung und deren Prognose), COP der WP lernen (Strom aufzeichnen)
   statt Carnot-Schätzung (14).
