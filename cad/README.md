# 3D-Modell der Brille

Gehäuse der Brille aus Autodesk Fusion: Rahmen mit Plexiglaslinsen, zwei
Bügel mit Taschen für Platine und Akku, Kamerahalter links. Der Rahmen ist
170,0 mm breit. Die Bügel sind mit Metallscharnieren befestigt (Blätter
8,2 × 6 × 1 mm, bündig eingelassen).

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
| `Glasses_Temple_R.stl` | rechter Bügel mit Akkutasche |
| `Glasses_PCB_Cover.stl` | Deckel der Platinentasche |
| `Glasses_Battery_Cover.stl` | Deckel der Akkutasche |
| `Glasses_Camera_Cover.stl` | Außenwand und Rückwand des Kamerahalters |
| `Glasses_Lens_Template_A4.pdf` | Schablone für zwei Linsen aus 1 mm Plexiglas |

Die Deckel halten mit Stiften (Ø 1,2 mm) in Säulen an den Ecken der Taschen.
Die Platine (10 × 145 mm) passt unter diesen Säulen durch. Ein Kabelkanal
führt vom Rahmen innen in beide Bügel.

Die Schablone mit 100 % („Tatsächliche Größe") drucken und den 100-mm-Balken
nachmessen.
