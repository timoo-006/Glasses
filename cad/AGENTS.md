# Hinweise für Agenten: 3D-Modell der Brille

Das Modell ist das Fusion-Clouddokument **Glasses**. `Glasses.f3d` und die
Dateien in `print/` sind Exporte davon und werden nie von Hand bearbeitet.

## Pflicht nach jeder Änderung am Modell

Nach jeder Änderung an der Geometrie werden die Druckteile neu exportiert.
Dafür ist keine Rückfrage nötig.

1. Die Timeline prüfen. Kein Feature darf einen Fehler oder eine Warnung haben.
   Die Körper dürfen sich nicht überschneiden.
2. In Fusion eine neue Version von **Glasses** speichern.
3. `tools/export_parts.py` in Fusion ausführen, entweder über *Scripts and
   Add-Ins* oder über den Fusion-MCP (Aufruf `script`, den Dateiinhalt
   einfügen). Das Skript schreibt:
   - `print/Glasses_<Teil>.stl` für alle 8 Druckteile, binär, hohe Auflösung,
     in mm,
   - `lenses/Plexi_Lens_L.stl` und `lenses/Plexi_Lens_R.stl`,
   - `Glasses.f3d`.

   Über den MCP ist `__file__` nicht gesetzt. Dann gilt `REPO_CAD_FALLBACK`
   oben im Skript, der Pfad muss also auf diesen Ordner zeigen.
4. Haben sich Linsen oder Rahmenbreite geändert, die Schablone neu erzeugen:
   `python3 cad/tools/lens_template.py` (braucht numpy und matplotlib).
5. Mit `git status` prüfen, dass alle erwarteten Dateien neu geschrieben
   wurden. Commit und Push nur auf Wunsch des Nutzers.

Kommt ein neues Druckteil dazu, muss sein Körpername in `PRINT_PARTS` in
`tools/export_parts.py` und in die Teileliste in `README.md`.

## Konventionen im Modell

- Achsen: x = Breite (links negativ), y = nach hinten (Vorderseite bei y < 0),
  z = nach oben. Die Fusion-API rechnet in cm, die Exporte sind in mm.
- Wandstärke mindestens 0,8 mm. Die Außenform soll schlicht und symmetrisch
  bleiben.
- Neue Änderungen kommen ans Ende der Timeline. Einige Features dort sind
  Base Features in Weltkoordinaten. Eine frühere Änderung (etwa am alten
  Skalierungs-Feature `Frame_Width_x1061`) verschiebt die Körper unter diesen
  Features weg. Die aktuelle Breite steuern `Width170_Scale_Middle` und
  `Width170_Move_Left/Right`.
- Nach einer Neuberechnung heißt der Körper `Camera_Cover` manchmal
  `CC_Side`. `export_parts.py` benennt ihn vor dem Export zurück.
- Die Körper `Hinge_*` sind nur Referenzen für die Metallscharniere und werden
  nicht gedruckt.

## Klappen prüfen

Rahmen und Bügel nicht ändern, ohne das Zuklappen zu prüfen. Der linke Bügel
klappt zuerst ein, danach der rechte. Das Ende des linken Bügels streift am
rechten Scharnierzylinder vorbei. Die engste Stelle liegt bei etwa 89°, nicht
bei 90°. Deshalb von 80° bis 90° in Schritten von höchstens 0,5° messen (Stand:
0,14 mm Abstand bei 170,0 mm Rahmenbreite). Jeder zusätzliche Millimeter
Bügellänge braucht etwa 1 mm mehr Rahmenbreite.
