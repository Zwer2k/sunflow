# So plant Sunflow

**Deutsch** · [English](en/planning.md)

## Der Plan

Sunflow rechnet für jede Viertelstunde der nächsten bis zu 96 Stunden aus, was Hausspeicher und
steuerbare Verbraucher tun sollen. Dafür löst es ein lineares Optimierungsproblem (gemischt
ganzzahlig): Es sucht den Plan mit den geringsten Kosten, der alle Bedingungen erfüllt.

**Eingänge**

- Bezugspreis je Viertelstunde (siehe [Strompreise](strompreise.md)), Einspeisevergütung je Anlage.
- PV-Prognose je Fläche mit der gelernten Korrektur.
- Lastprognose für den Hausverbrauch ohne steuerbare Verbraucher.
- Ladestand, Kapazität, Leistungsgrenzen und Wirkungsgrade der Speicher.
- Ziele und Zeiten der Verbraucher: Auto bis 7 Uhr auf 80 %, Warmwasser bis zum Abend auf 55 °C usw.

**Kosten im Plan**

- Netzbezug zum Preis der Viertelstunde, abzüglich Einspeisevergütung.
- Verluste beim Laden und Entladen (Wirkungsgrad des Speichers und des Wechselrichters).
- Verschleiß je entladener kWh, je Speicher (Einstellungen → Geräte → Speicher → Verschleißkosten).
- Optional die Alterung bei hohem Ladestand.
- Aufschläge der Strategie und weiche Ziele wie „Netzdienlich“. Sie lenken den Plan, erscheinen
  aber nicht in den angezeigten Kosten.

Sunflow plant neu, sobald neue Preise oder Prognosen vorliegen, jede Viertelstunde, und nach jeder
Änderung in Steuerung oder Einstellungen.

## Strategien des Hausspeichers

| | Ausgewogen | Möglichst viel PV aufnehmen | Möglichst autark | Speichernutzung |
|---|---|---|---|---|
| Ziel | geringste Stromkosten | wie Ausgewogen, Platz für PV | so wenig Netzbezug wie möglich | wie Ausgewogen, Speicher reicht auch an starken Tagen |
| Laden aus dem Netz | wenn der Preisunterschied Verluste und Verschleiß übersteigt | kaum vor sonnigen Tagen | nie (außer überfällige Vollladung) | wie Ausgewogen, mit größerem Puffer |
| Im Plan | Kosten, Puffer für 4 von 5 Tagen | jede eingespeiste kWh zählt 5 ct weniger | jede kWh aus dem Netz zählt 1 € extra | Netzbezug in teuren Phasen zählt 10 ct extra, Puffer für 19 von 20 Tagen |
| Passt zu | dynamischen Tarifen und Zeittarifen | viel PV, wenig Speicher | festem Preis, Unabhängigkeit | Zeittarifen, schwankendem Verbrauch |

- **Ausgewogen** hält Energie für teure Stunden zurück und entlädt dort. Bei gleichem Preis deckt der
  Speicher den Bedarf sofort, statt ihn für später aufzuheben.
- **PV aufnehmen** unterscheidet sich von „Ausgewogen“ nur, wenn eingespeist würde, im Winter
  also kaum. Eine Einspeisebegrenzung kennt sie nicht; dafür gibt es „Netzdienlich“.
- **Autark** deckt jeden Bedarf sofort aus dem Speicher und gibt Verbrauchern bevorzugt
  PV-Überschuss. Bei Zeittarifen kostet sie mehr, weil günstiger Nachtstrom nicht gespeichert wird.
- **Speichernutzung** lädt in günstigen Stunden so weit nach, dass der Speicher auch an einem Tag
  mit deutlich mehr Verbrauch oder weniger Sonne bis zur nächsten günstigen Ladung reicht. Die
  Kosten sind dabei zweitrangig: Netzstrom in teuren Phasen zählt 10 ct extra, so lädt Sunflow
  auch dann nachts und deckt den Tag aus dem Speicher, wenn Verluste und Verschleiß den
  Preisvorteil auffressen.

### Puffer gegen einen Tag über der Prognose

Verbrauch und PV-Prognose stimmen nie genau. Würde Sunflow nachts nur für den erwarteten Tag laden,
wäre der Speicher an jedem Tag mit etwas mehr Verbrauch am Abend leer, und der Rest käme teuer
aus dem Netz. Eine zu viel geladene kWh kostet dagegen fast nichts: Sie bleibt im Speicher und
ersetzt einen Teil der nächsten günstigen Ladung.

Darum soll der Speicher bei „Ausgewogen“, „PV aufnehmen“ und „Speichernutzung“ am Ende jeder
teuren Phase (vor der nächsten günstigen) noch einen Puffer über der Entladegrenze haben:

- **Größe**: aus den Schwankungen deines Tagesverbrauchs (je Werktag/Wochenende, gelernt aus
  dem Verlauf; ohne Verlauf 15 %) und der Spanne der PV-Prognose bis p10, soweit diese PV den
  Hausverbrauch decken würde. „Ausgewogen“ reicht damit an etwa 4 von 5 Tagen,
  „Speichernutzung“ an etwa 19 von 20. Höchstens die Hälfte der nutzbaren Kapazität. Der Puffer
  liegt über der Notstromreserve, nicht in ihr.
- **Weich**: Ein fehlender Puffer zählt im Plan halb so viel, wie günstiges Laden je kWh spart.
  Läuft ein Tag über der Prognose, nutzt der Speicher den Puffer also, statt teuer nachzukaufen.
  Und Sunflow kauft für den Puffer nie zum teuren Preis.
- **Nur mit Zeittarif oder dynamischem Tarif** und erlaubtem Laden aus dem Netz. Bei festem Preis
  oder zu kleinem Preisunterschied gibt es keinen Puffer.

Im Plan steht unter „Ladestand“, wie viel zu welcher Zeit übrig bleiben soll.

### Platz für mehr Sonne als geplant

Geplant wird mit der mittleren PV-Prognose, je nach „PV-Risiko“ ein Stück in Richtung der
vorsichtigen (p10). Kommt mehr Sonne, wäre ein schon voller Speicher das Problem: Der Überschuss
ginge für die Einspeisevergütung ins Netz und müsste später zum günstigen Preis wieder gekauft
werden. Gibt es jede Nacht günstigen Strom, bringt es wenig, den Speicher nachts zu halten und
das Haus aus dem Netz zu versorgen, wenn er am nächsten Tag ohnehin voll würde.

Darum hält der Plan am Ende jedes sonnigen Abschnitts Platz frei für einen Teil der zusätzlichen
PV bis zur optimistischen Prognose (p90):

- **Anteil**: derselbe wie das „PV-Risiko“ in die andere Richtung (erwartet 0 %, ausgewogen 30 %,
  vorsichtig 70 %); bei „PV aufnehmen“ und „Speichernutzung“ mindestens 70 %. „Speichernutzung“
  lädt für einen deutlich schlechteren Tag nach; ohne ebenso viel Platz in die andere Richtung
  wäre der Speicher an jedem sonnigeren Tag schon mittags voll.
- **Weich**: Jede kWh, die dann zu viel im Speicher wäre, zählt so viel, wie diese PV ersetzen
  würde (günstigster Preis danach minus Einspeisevergütung, bei „PV aufnehmen“ plus 5 ct). Der
  Speicher deckt dafür eher nachts das Haus, statt zu halten.

Im Plan steht unter „Ladestand“, wie viel der Speicher dann höchstens halten soll.

### Aus den eigenen Tagen gelernt

Sunflow hebt jeden Abend den Plan für den nächsten Tag auf. Mit „PV-Prognose: an die Anlage anpassen“ vergleicht
es ihn mit der gemessenen PV ganzer Tage (die letzten 60 Tage). Ab 14 Tagen ersetzt das die
Spanne von Solcast, die die gelernten Korrekturen nicht kennt und oft unten zu weit und oben zu
eng ist:

- **Puffer**: Statt p10 zählt der schlechte Tag aus den eigenen Tagen (der zehntschlechteste von
  100). Lag die PV kaum je weit unter dem Plan, wird der Puffer kleiner und nachts weniger geladen.
- **Platz für mehr Sonne**: Platz für so viel mehr PV, wie es sich lohnt. Eine kWh zu wenig Platz
  kostet, was die eingespeiste PV ersetzen würde; eine kWh Platz, die leer bleibt, fehlt im Puffer
  (so viel, wie der Puffer sie bewertet, nach Ladeverlusten und Verschleiß). Je billiger leerer Platz
  ist, desto sonnigere Tage passen hinein. Spart das Laden in der Nacht nach dem Tarif nichts, etwa
  wenn nur das Netzsignal es auslöst, bleibt Platz für den sonnigsten der gelernten Tage. Lag die PV meist unter dem Plan, bleibt kaum Platz frei, dafür ist der Puffer klein.

Unter „Ladestand“ steht dann, aus wie vielen Tagen gelernt wurde und wo die PV meist lag.

Die Strategie stellst du unter Einstellungen → Planung ein, vorübergehend unter Steuerung oder
mit der Aktion `sunflow_ems.set_strategy`.

## Lohnt sich Laden aus dem Netz?

Netzladen lohnt sich nur, wenn der spätere Preis den heutigen um mehr als Verluste und
Verschleiß übersteigt. Bei 72 % Wirkungsgrad im Zyklus und 6 ct Verschleiß je kWh muss Strom für
22 ct später mehr als etwa 36,5 ct kosten (22 / 0,72 + 6). Darum lädt Sunflow bei kleinen
Preisunterschieden nicht aus dem Netz. Das ist Absicht und kein Fehler.

## Speicher schonen

- **Ladegrenze im Alltag**: Höher als die Grenze lädt Sunflow nur für eine fällige Vollladung. Manche
  Speicher können das Laden nicht begrenzen: Dort gilt die Grenze nur für das Laden aus dem Netz, PV
  füllt sie weiter. Der Plan rechnet so und sagt es.
- **Voll laden alle … Tage**: zum Ausgleichen der Zellen, bevorzugt mit PV. Reicht die PV nicht,
  wartet die Vollladung auf den nächsten günstigen Tarif (z. B. Nachtstrom), nach dem am Folgetag
  nichts eingespeist würde. Zum normalen Preis lädt Sunflow dafür nie aus dem Netz.
- **Spätestens nach … aus dem Netz**: Hat PV den Speicher so lange nicht gefüllt, lädt Sunflow
  ihn zur günstigsten Zeit aus dem Netz voll.
- **Alterung bei hohem Ladestand** (kalendarische Alterung): Zellen altern schneller, je länger
  sie voll stehen. Jede kWh über der Schwelle kostet je Stunde einen kleinen Betrag. Sunflow lädt
  dann möglichst kurz vor dem Bedarf, z. B. am Ende des günstigen Nachtfensters statt ab
  Mitternacht. Beispiel: 4 kWh über 80 % für 10 Stunden kosten bei 0,1 ct rund 4 ct.
- **Notstrom-Reserve**: In jeder Strategie bleibt dieser Ladestand für Stromausfälle frei. Liegt
  der Speicher darunter, lädt Sunflow ihn vorrangig wieder auf, aus dem Netz, wenn erlaubt.
  Ausnahme: Rutscht er nur um einen Prozentpunkt darunter, etwa durch den Eigenverbrauch im
  Haltemodus, wartet Sunflow auf günstigere Stunden. Den **Eigenverbrauch** des Speichers lernt
  Sunflow aus den Energiezählern (oder du trägst ihn in den Kenndaten ein); der Plan rechnet ihn
  ein und lädt ihn schon vorher günstig nach.
  Mit **„Bei sicherer Prognose unterschreiten“** darf der Plan tagsüber in der PV-Phase unter die
  Reserve gehen, bis zu einem tiefsten Stand (Standard 10 %). Gedacht für Morgen, an denen der
  Speicher an der Reserve steht und große Verbraucher laufen: kein sofortiger Netzbezug. Erlaubt ist
  nur so viel, wie die pessimistische PV-Prognose (P10) bei 25 % mehr Verbrauch als erwartet am
  selben Tag sicher wieder in den Speicher bringt. Wo die PV das Haus nicht deckt, hält der Plan den
  Speicher, damit der Überschuss reicht. Abends, nachts und ohne P10-Prognose bleibt die Reserve
  fest. Der Plan zeigt einen Hinweis, solange er einen Teil der Reserve nutzt.
- **Fester Ladeverlust**: Solange ein Speicher lädt, verbrauchen seine Wandler etwas, egal wie stark
  er lädt. Bei 70 W geht von 300 W Überschuss fast ein Viertel verloren, von 3 kW nur gut 2 %.
  Sunflow lernt ihn aus den Aufzeichnungen (nach einigen Wochen) oder nimmt den Wert aus den
  Kenndaten. Der Plan lädt dann nachts gebündelt statt stundenlang mit kleiner Leistung, möglichst
  mit höchstens einem Viertel der Kapazität je Stunde (bei 20 kWh: 5 kW), und bewertet kleinen
  PV-Überschuss entsprechend geringer.

## Mehrere Speicher

Hast du mehrere steuerbare Speicher, etwa einen Hybrid-Wechselrichter und einen Steckerspeicher,
plant Sunflow sie gemeinsam. Jeder Speicher hat seinen eigenen Ladestand, seine Leistungsgrenzen,
Wirkungsgrade und Verschleißkosten.

- Den Bedarf deckt zuerst der Speicher, bei dem eine entladene kWh am wenigsten kostet. Ist für
  einen Speicher „In der Planung berücksichtigen“ aus, zählen seine Zyklen als kostenlos.
- Energie wird nicht von einem Speicher in den anderen geschoben; das brächte nur Verluste.
- Jeder Speicher bekommt seine eigene Aktion. Soll nur einer den Bedarf decken, hält der andere,
  damit sich die beiden nicht gegenseitig in die Quere kommen.
- Ladegrenze im Alltag und Alterung bei hohem Ladestand gelten für alle Speicher. Vollladung und
  Notstrom-Reserve gelten für den ersten (in der Regel der Speicher am Notstromausgang).
- Ein Steckerspeicher am Hausnetz (AC-gekoppelt) wandelt auch PV-Strom zweimal um und verliert
  dabei mehr als ein Speicher am Hybrid-Wechselrichter. Das Profil kennt die Kopplung.

Der Plan zeigt den Ladestand aller Speicher zusammen und jeden einzeln; die Live-Ansicht zeigt je
Speicher Ladestand, Leistung und die gerade geplante Aktion.

## Verbraucher

Wallboxen, Warmwasser und eigene Verbraucher plant Sunflow im selben Rechenschritt wie den
Speicher. Je Verbraucher gilt eine Betriebsart:

- **Kostenoptimal**: PV-Überschuss oder günstige Zeiten, sodass das Ziel rechtzeitig erreicht wird.
  Ohne Uhrzeit („Fertig bis“ leer und keine Abfahrt oder Nutzung gelernt) heißt das: ein Auto
  spätestens zwei Tage nach dem Anstecken, Warmwasser und Akkus innerhalb von 24 Stunden, und bei fast
  gleichem Preis lieber früher als später.
- **Nur PV-Überschuss**: nie aus dem Netz oder dem Hausspeicher.
- **Schnellstmöglich** (in der Steuerung „Sofort“): sofort mit voller Leistung, bis das Ziel erreicht
  ist, auch wenn später ein günstigerer Tarif kommt. Nur Grenzen wie die Netzleistung bremsen.
- **Pause** (nur in der Steuerung): gar nicht.

Die **Priorität** (Steuerung → Priorität) regelt, wer bei knappem Überschuss zuerst bekommt.
**Grenzen** lassen einen Verbraucher warten, bis höher stehende Speicher einen Stand erreicht haben.

**Autos**: Sunflow lernt Verbrauch, Ankunft und Abfahrt. Weil die Abfahrt schwankt, plant es nicht
mit der mittleren Zeit, sondern so, dass das Auto an vier von fünf Tagen erst nach dem Laden wegfährt;
an freien Tagen (siehe „Besondere Tage“) gilt die Abfahrt des Wochenendes. Ein Termin aus dem
Kalender des Autos (Einstellungen → Fahrzeuge → „Fahrten aus dem Kalender“) zieht die Abfahrt vor
und hebt das Ziel, wenn die Strecke es braucht: Strecke × Verbrauch + 15 % Reserve. Er zählt für die
letzte Ladung davor. Nimmt das Auto kurz vor voll weniger Leistung, als die von Sunflow gesteuerte
Wallbox ihm gibt, lernt Sunflow das je 5 % ab 70 % und plant das Ende entsprechend früher. Ist das einzige Auto einer Wallbox
unterwegs, plant es mit gelerntem Verbrauch und Ankunft schon ein, aber nur mit PV-Überschuss
oder günstigem Strom und ohne Pflicht. Ist das Auto zu Hause, aber nicht angesteckt, und bekommt
es bald Energie, erscheint der Hinweis „Einstecken lohnt sich“ (in Home Assistant als Ereignis
`sunflow_ems_plug_in_suggested`).

**Einmalige Lasten** wie Waschmaschine oder Trockner plant die Aktion `sunflow_ems.plan_load`
zum günstigsten Zeitpunkt ein (siehe [Sunflow-Integration](integration.md)).

## Raumheizung

Mit einer Wärmepumpe und gelerntem Hausmodell wird das Haus selbst zum Wärmespeicher: Bei PV-Überschuss
oder günstigem Strom heizt Sunflow vor, bei teurem lässt es das Haus etwas auskühlen – innerhalb des
**Spielraums** um den Raum-Soll (einstellbar hier unter Raumheizung, Start: bis +1 K vorheizen, nicht absenken).

- Je 15 Minuten rechnet Sunflow mit dem Hausmodell (Heizfläche und Haus als zwei Wärmespeicher,
  Wärmeverlust nach außen, innere Gewinne, Wärme der Wärmepumpe) die Raumtemperatur voraus; Wärme, die in den
  Estrich geht, kommt so erst Stunden später im Raum an; die Wärmepumpenleistung ist eine Größe des Plans, der COP ist aus
  der Außentemperatur geschätzt (Carnot), die höchste Leistung ist die bisher höchste, die die Wärmepumpe
  bei dieser Außentemperatur geliefert hat (gelernt je 3 K nach einigen Stunden gleichmäßigen Heizens, gemerkt
  bis zu einem Jahr; bis dahin plant Sunflow die Wärmepumpe nicht ein). Die Außentemperatur kommt aus der Wetterprognose; ohne Prognose bleibt
  die gemessene gleich. Die Sonne bleibt außen vor – an sonnigen Tagen plant Sunflow etwas zu viel Wärme,
  die Raum-Korrektur fängt das auf.
- Jedes Kelvin über oder unter dem Raum-Soll kostet 0,05 € je Stunde: ohne Ersparnis bleibt das Planziel
  auf dem Soll. Unter dem Spielraum ist es sehr teuer (praktisch ausgeschlossen), darüber teuer, aber
  möglich (die Sonne kann das Haus darüber treiben).
- Was die Wärmepumpe braucht, um den Raum-Soll zu halten (Wärmeverlust beim Soll minus innere Gewinne, durch
  den COP), nimmt Sunflow aus der
  Lastprognose (die es mitgelernt hat), je Viertelstunde höchstens 70 % davon, und plant es neu; im
  Vergleich ohne Sunflow zählt es wieder mit.
- Vorerst, bei **Nur Lernen** wie bei **Lernen + Regeln**: Der Plan bleibt wie ohne Raumheizung (die
  Wärmepumpe steckt in der Lastprognose); eine zweite Rechnung zeigt nur, wie Sunflow vorheizen würde – der
  Regler folgt noch dem Raum-Soll, nicht dem Planziel. **Aus**: kein Vorheiz-Plan.
- Geplant wird nur mit der ersten Wärmepumpe, nur im Programm Heizen, mit einem Hausmodell, das die
  Einstellung „Hausmodell in der Planung“ zulässt (Automatisch: mindestens 48 Stunden Daten, plausibel, im
  Test besser als „Temperatur bleibt“; siehe Analyse → Wärmepumpe), mit Raumtemperatur und einem aktuellen Messwert der
  Wärmepumpe – sonst ist das Planziel der Raum-Soll, der Grund steht im Plan. Ohne steuerbaren Speicher
  rechnet Sunflow keinen Plan und damit auch keinen Vorheiz-Plan.
- Eine Änderung von Raum-Soll, Spielraum, Modus, „Hausmodell in der Planung“ oder „Lernen + Regeln“ plant
  sofort neu.
- Angezeigt im Plan unter **Raumheizung**: Planziel der Raumtemperatur im Spielraum und die
  Stromaufnahme der Wärmepumpe, geplant und ohne Planung; darunter Spielraum und „Hausmodell in der Planung“
  zum Einstellen (auch, wenn kein Plan möglich ist). Der Vorlauf-Regler arbeitet noch gegen den
  Raum-Soll; das Planziel übernimmt er in einer der nächsten Versionen.

## Lernen

- **PV-Prognose**: Sunflow vergleicht Prognose und Messung je Stunde und Bewölkung und lernt
  einen Korrekturfaktor, je Dachfläche, wenn ihr Strings zugeordnet sind. Neuere Tage zählen
  mehr (Halbwertszeit 30 Tage). „Neu lernen ab heute“ verwirft alte Werte einer Fläche.
  Das geht auch ohne Batterie: Sunflow erstellt dann keinen Plan, zeichnet aber Prognose, Wetter
  und Strompreis je Viertelstunde neben den Messwerten auf.
  Solange die PV an einer Grenze steht (von Sunflow abgeregelt oder an der festen Einspeisegrenze), sagt
  ihre Leistung nichts über die Sonne: Sunflow plant dann mit der Prognose weiter und lernt aus diesen
  Viertelstunden nichts. Liefert sie weniger als die Grenze, zählt die Messung wieder.
- **Schnee auf den Modulen**: Schnee ist keine Verschmutzung: Er kommt mit einem Schneefall und ist
  nach Stunden wieder weg. Sunflow verfolgt ihn je Fläche Stunde für Stunde, rückblickend
  (36 Stunden) und über die Wetterprognose voraus:
  - **Er fällt**, wenn die Wetter-Entität bei Frost (bis 1 °C) Schnee meldet: im Verlauf ab zwei
    Stunden „snowy“, in der Prognose ab 0,5 mm Niederschlag. Oder gemessen: Mindestens zwei
    Flächen mit genug Prognose (ab 80 W) liefern zwei Stunden lang bei Frost weniger als 10 % davon.
  - **Er geht** für alle Flächen bei Tauwetter (drei Stunden ab 3 °C oder zwei Stunden Regen über
    1 °C) und für eine Fläche, sobald sie wieder mindestens 20 % ihrer Prognose liefert (an grauen
    Wintertagen ohne Schnee sind es 20 bis 40 %).

  Solange eine Fläche bedeckt ist, plant Sunflow mit 5 % ihrer PV, bis zum erwarteten Tauwetter.
  Die Korrektur des laufenden Tages aus der Messung der letzten Stunden pausiert dann, sonst würde
  der Schnee doppelt zählen. Planung und Analyse zeigen „Schnee auf … seit …“ bzw. „Schneefall
  erwartet ab …“, und das Log von Sunflow vermerkt Beginn und Ende. Tage mit Frost bei Tageslicht
  zählen nicht in den Stand der Flächen (Korrektur nach Sonnenstand): Sonst plante Sunflow nach ein
  paar verschneiten oder bereiften Tagen auch die sonnigen danach zu niedrig.
- **Schnee, Laub und Säubern**: Bei zwei oder mehr Flächen vergleicht Sunflow jeden Tag, wie viel
  ihrer Prognose jede Fläche gegenüber den anderen liefert; Wetter und Prognosefehler heben sich
  dabei auf. Als verschmutzt gilt eine Fläche,
  - wenn sie an mindestens zwei Tagen um mehr als 30 % gegenüber den Tagen davor zurückfällt
    (z. B. Schnee), oder
  - wenn sie nach dem letzten Säubern über drei Tage unter 80 % dessen liefert, was sie in der
    ersten Woche danach lieferte (Laub, das sich nach und nach sammelt).

  Diese Tage lernt sie nicht mit, und Sunflow plant sie mit dem geringeren Anteil, bis sie wieder
  so viel liefert: Ein Einbruch endet auch ohne Sprung, sobald die Fläche drei Tage lang wieder
  mindestens 80 % des sauberen Anteils bringt (Schnee taut, Regen wäscht ab). Steigt sie sprunghaft (Laub geräumt, Schnee getaut), fallen die Tage davor aus
  dem Lernen. So bleibt das Gelernte für die saubere Fläche erhalten, auch wenn im Herbst immer
  wieder Laub fällt. Ein langsames Nachlassen ohne erkanntes Säubern davor erkennt nur das Modell
  nach Sonnenstand. Gibt es nur eine andere Fläche zum Vergleich (immer oder in diesem Zeitraum,
  z. B. bevor eine dritte dazukam), gilt die als verändert, deren eigener Anteil an der Prognose
  sich stärker bewegt hat. Bei drei oder mehr Flächen muss sich die Änderung an jedem der Tage
  auch gegen jede andere Fläche einzeln zeigen: Ein geräumtes Carport hebt die Summe der anderen
  und soll kein Dach verschmutzt aussehen lassen. Flächen, für die die Korrektur nach Sonnenstand
  aus mindestens 60 Tagen gelernt hat, gehen mit ihrem gelernten Ertrag in den Vergleich statt mit
  der Rohprognose: Sonst hebt eine klare Woche im Herbst ein Süddach, aber kein Norddach, und das
  Norddach sähe verschmutzt aus. Verglichen wird immer nur mit den Flächen, die an allen
  betrachteten Tagen gemessen wurden: Eine Fläche, die später dazukommt, ist kein Sprung der anderen.
- **Der Tag bisher**: Die gemessene PV der letzten zehn Minuten setzt sich in die nächsten Stunden
  fort, nach einer halben Stunde noch halb, bei klarem Himmel nach einer Stunde: Eine Wolke bei
  durchbrochenem Himmel ist meist schnell vorbei. Wie die
  letzten drei Stunden gegenüber dem ausfielen, was Sunflow für genau diese Stunden erwartet hat,
  trägt den Rest des Tages, nach drei Stunden noch halb: Ein klarer Tag, der über dem Gelernten
  liegt, hebt auch den Nachmittag, ein trüber senkt ihn. Ein Dach, das morgens wie gelernt im
  Schatten lag, senkt den Nachmittag nicht. Diese Stunden plant Sunflow dann auch weniger vorsichtig. Ab morgen gilt wieder
  das Gelernte.
- **Unsichere Prognose**: Mit „Vorsichtig“ plant Sunflow mehr mit dem schlechten Fall (Solcast
  p10), sodass es eher nachts günstig nachlädt, als bei wenig Sonne teuer nachzukaufen.
- **Hausverbrauch**: Bis genug Verlauf vorliegt, rechnet Sunflow mit Stundenmitteln, danach
  (ab 14 Tagen) mit einem Modell aus Uhrzeit, Wochentag und Temperatur. Steuerbare Verbraucher
  sind herausgerechnet, seltene Spitzen ab der eingestellten Grenze ausgeklammert. Weicht der Verbrauch gerade
  ab, folgt der Plan ihm für die nächsten Stunden: wie lange, lernt Sunflow aus deiner Aufzeichnung (jetzt und
  Mittel der letzten drei Stunden), sobald das besser trifft als die feste Regel (halb nach 30 Minuten).
- **Besondere Tage** (Einstellungen → Planung → „Besondere Tage“): Aus Kalendern in Home Assistant
  und der Anwesenheit weiß Sunflow, welche Tage anders verlaufen. Ein freier Tag zählt wie ein
  Wochenende, Homeoffice bekommt einen eigenen gelernten Verbrauch zwischen 8 und 20 Uhr. Kalender
  kennen auch vergangene Termine, das Lernen berücksichtigt sie also sofort rückwirkend. Ist
  niemand zu Hause, plant Sunflow höchstens mit dem Verbrauch des leeren Hauses: dem Mittel aus
  früheren Abwesenheiten (ab 72 Stunden), sonst dem der Nächte von 1 bis 5 Uhr. Solche Zeiten
  lernt Sunflow nicht als gewohnten Alltag.
- **Autos und Warmwasser**: Verbrauch je Stunde, Werktag und Wochenende getrennt.

## Preise jenseits der veröffentlichten

Dynamische Tarife kennen nur heute und ab Mittag morgen. Für die Stunden danach schätzt Sunflow den
Preis aus dem Verlauf der letzten zwei Wochen. Diese Werte prägen nur das Planende und werden
ersetzt, sobald die echten Preise da sind (siehe [Strompreise](strompreise.md)).

## Netzdienlich

Mit **Netzdienlich** versucht Sunflow, Einspeise- und Bezugsspitzen über eingestellten Grenzen zu
vermeiden. Dazu verschiebt es das Laden des Speichers und der Verbraucher. Jede kWh über der
Grenze zählt im Plan wie 20 ct Mehrkosten. Lässt sich eine Spitze nicht vermeiden, wird sie
zugelassen. Das ist ein weiches Ziel und kein Ersatz für eine Begrenzung im Wechselrichter.

### Nach dem Börsenpreis

Mit **Nach dem Börsenpreis laden und entladen** folgt der Plan zusätzlich dem Börsenpreis, auch mit
festem Tarif. Ein niedriger Börsenpreis heißt viel Wind- und Sonnenstrom im Netz, ein hoher
Knappheit. Kosten und Verschleiß gehen dabei vor: Sunflow rechnet zuerst den günstigsten Plan ohne
Börsenpreis. Unter den Plänen, die nicht mehr kosten, wählt es dann den, der am besten zum
Börsenpreis passt. Daraus folgt:

- Der Speicher lädt nur aus dem Netz, wo es sich auch nach dem Tarif lohnt; Netzdienlich wählt
  dann die Viertelstunden mit dem niedrigsten Börsenpreis.
- Wo der Börsenpreis hoch ist, versorgt der Speicher eher das Haus, wenn das nichts kostet.
- Wallbox und Heizstab mit „Kostenoptimal“ laufen bei gleichem Tarif eher bei niedrigem Börsenpreis.
- PV wird bei gleicher Vergütung eher gespeichert, wenn der Börsenpreis niedrig ist.

Mit festem Tarif wirkt Netzdienlich so vor allem auf den Zeitpunkt; es lädt nie aus dem Netz, nur
weil der Börsenpreis niedrig ist. Den reinen Börsenpreis wählst du unter Einstellungen → Tarif &
Prognose (siehe [Strompreise](strompreise.md#börsenpreis-von-energy-charts)).
Die Planansicht zeigt in der Grafik „Preise“ den Bezugspreis und den Börsenpreis, auch für die
vergangenen Stunden; geschätzte Preise sind gestrichelt. Die
Schätzung beginnt auf dem Niveau der letzten veröffentlichten Preise und nähert sich über etwa zwei
Tage dem üblichen Preis der jeweiligen Stunde (Mittel der letzten 14 Tage). Den vergangenen Börsenpreis liest Sunflow
aus derselben Quelle wie die Planung: bei einer Entität aus ihren Stundenwerten in Home Assistant,
bei Energy-Charts aus den schon geladenen Preisen der letzten 14 Tage. Die Erklärung einer
Netzladung nennt den Aufschlag.
