# 3D-Modell der Brille

Gehäuse der Brille aus Autodesk Fusion: Rahmen mit Plexiglaslinsen, zwei
Bügel mit Taschen für Platine und Akku, Kamerahalter links. Der Rahmen ist
170,0 mm breit. Die Bügel sind mit Metallscharnieren befestigt (Blätter
8,2 × 6 × 1 mm, bündig eingelassen). Die Aussparungen dafür sind 1 mm tief und
8,4 mm hoch (z 47,8–56,2), reichen also 2 mm unter das Scharnierblatt. In den
Bügeln sind sie zusätzlich 1 mm länger nach hinten (rechts bis 20,2 mm, links
bis 10,9 mm). Am linken Rahmenende ist die untere innere Ecke der Aussparung
schräg abgeschnitten, damit zur Rahmenkante 0,8 mm Rand bleiben. Hinter den Aussparungen in den Bügeln ist die Innenwand auf 0,85 mm
Restwand verstärkt.

| Datei | Inhalt |
| --- | --- |
| `Glasses.f3d` | Export des Fusion-Dokuments **Glasses** |
| `print/` | STL-Dateien für den Druck und die Linsenschablone |
| `lenses/` | Linsenkörper als STL, Grundlage für die Schablone |
| `tools/export_parts.py` | Fusion-Skript, exportiert alle Teile in diesen Ordner |
| `tools/lens_template.py` | erzeugt die Linsenschablone (A4, Maßstab 1:1) |
| [AGENTS.md](AGENTS.md) | Ablauf nach Änderungen am Modell |

## Druckteile

| Datei | Teil |
| --- | --- |
| `Glasses_Frame_Front.stl` | vordere Rahmenhälfte, mit drei Stiften |
| `Glasses_Frame_Back.stl` | hintere Rahmenhälfte, mit Löchern für die Stifte |
| `Glasses_Frame_Ext_R.stl` | Scharnierblock rechts, wird an den Rahmen geklebt |
| `Glasses_Temple_L.stl` | linker Bügel mit Kamerahalter und Platinentasche |
| `Glasses_Temple_L_Tail.stl` | Endkappe des linken Bügels, seitlich auf Schienen eingeschoben |
| `Glasses_Temple_R.stl` | rechter Bügel mit Akkutasche |
| `Glasses_PCB_Cover.stl` | Deckel der Platinentasche |
| `Glasses_Battery_Cover.stl` | Deckel der Akkutasche |
| `Glasses_Camera_Cover.stl` | Außenwand und Rückwand des Kamerahalters |
| `Glasses_Lens_Template_A4.pdf` | Schablone für zwei Linsen aus 1 mm Plexiglas |

Die beiden Rahmenhälften werden mit drei Stiften der vorderen Hälfte
zusammengesteckt. Alle drei haben Ø 3,0 mm und sind 2,3 mm lang, mit
abgerundeter oder angefaster Spitze. Die Löcher in der hinteren Hälfte haben
Ø 3,2 mm und sind 2,5 mm tief. An der Nase ist der Rahmen um den Stift herum
5 mm breit gefüllt. Der Kabelkanal läuft dort 2,4 mm hoch über den Stift.

Die Deckel halten mit Stiften (Ø 1,4 mm, 1,4 mm lang, 0,2 mm Fase) in Löchern
(Ø 1,6 mm) in runden Säulen (Ø 3,2 mm) an den Ecken der Taschen. Wo eine Säule
an eine Außenwand stößt, ist sie nur in den freien Raum gewachsen. Die Wand um
das Loch ist überall mindestens 0,7 mm dick. Die beiden hinteren Stifte des
Platinendeckels sitzen in der Endkappe auf 47,9 und 55,1 mm Höhe, je 0,7 mm
weiter innen als früher, damit die Wand um die Löcher 0,8 mm dick bleibt.
Die Platine (10 × 145 mm) passt unter diesen Säulen durch. Über den
Touch-Flächen der Platine (65–98 mm ab dem kameraseitigen Ende) hat der
Platinendeckel eine Öffnung von 32 × 7 mm mit 2 mm Eckradius. Sie reicht von
65,5 bis 97,5 mm und liegt oben und unten 1,5 mm innerhalb der Platinenkante. Ein
Kabelkanal führt vom Rahmen innen in beide Bügel. Im Rahmen ist er so groß wie
möglich (0,8 mm Wand): 5,2 mm breit, über den Gläsern 2–2,3 mm hoch, an der
Nase und zu den Bügeln hin bis 8 mm hoch. Links beim Scharnier ist er 4,3 mm
breit. Die Durchgänge in die Bügel sind auf beiden Seiten 3 × 2 mm groß: links
durch Rahmenende und Bügelinnenwand in den Kameraraum, rechts durch Rahmenende
und Scharnierblock in die Akkutasche.

Die hintere Abschlusswand des linken Bügels ist ein eigenes Teil
(`Temple_L_Tail`). Die Platinentasche bleibt ganz im Bügel und ist hinten
offen, damit die Platine von hinten eingeschoben werden kann. Die Endkappe hat
einen Zapfen, der 2,6 mm in die Tasche reicht. Zwei Schienen oben und unten an
diesem Zapfen werden von der Außenseite in Nuten in Decke und Boden der Tasche
geschoben (0,1 mm Spiel). Danach den Platinendeckel aufsetzen: Er sperrt die
Kappe gegen Herausrutschen, seine hinteren Stifte sitzen in Löchern im Zapfen.
Die Tasche ist innen 147,4 mm lang.

Der Kameradeckel (`Camera_Cover`) hat an der Ober- und Unterkante seiner
Rückwand je eine Schiene (0,6 × 0,6 mm). Er wird von außen in Nuten im
Kamerahalter geschoben (0,1 mm Spiel). Nach außen hält er nur durch Reibung,
bei Bedarf mit einem Tropfen Kleber sichern.

Für den Tag-Connect TC2030 am Platinenende hat die Innenwand des Bügels eine
Öffnung (8,2 × 4,8 mm) für die Spitze des Steckers (7,24 × 3,81 mm). Der
Stecker wird also von der Kopfseite angesetzt. Die drei Führungsstifte ragen
3,175 mm über die Platinenoberseite hinaus, also durch die Platine hindurch.
Darum hat der Platinendeckel drei Löcher (Ø 1,4 mm). Die Lage gilt für eine
Platine, die mit der Bestückungsseite zur Innenwand zeigt, mit der Rückseite
unter den Deckelsäulen liegt, hinten an der Endkappe anliegt und in der Höhe
mittig sitzt.

Die Schablone mit 100 % („Tatsächliche Größe") drucken und den 100-mm-Balken
nachmessen.
