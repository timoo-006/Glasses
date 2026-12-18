# PCB

KiCad-Projekt vom Brillen PCB. Die Platine sitzt im linken Bügel und trägt
Mikrocontroller, Kamera-Anschluss, Speicher, Sensorik und Ladeelektronik.

| Eigenschaft | Wert |
| --- | --- |
| Werkzeug | KiCad 10 |
| Abmessungen | 145 × 10,2 mm |
| Lagen | 4 (F.Cu, In1 = GND, In2 = Versorgung, B.Cu) |
| Lagenaufbau | JLCPCB JLC04101H-3313, 1,0 mm (Grundlage für die 50-Ω-Antennenleitung) |
| Layoutstand | 5.12.2026 (V2), Fertigungsdaten noch von 10.10.2026 (V1) |

## Hauptkomponenten

| Ref. | Bauteil | Funktion |
| --- | --- | --- |
| U4 | ESP32-S3FN8 | MCU mit WLAN, 8 MB Flash intern |
| U5 | APS6404L-3SQR | 8 MB Quad-PSRAM |
| J3 | Hirose FH12A-24S-0.5SH(55) | FPC-Anschluss für die OV5640-Kamera |
| U6 | LSM6DSM | IMU (Ruheerkennung, Wecken) |
| U7 | CSNP32GCR01 | 4 GB SD-NAND (SDMMC, 4 Bit) |
| U2 | BQ24075 | Li-Ion-Lader mit Power-Path, 200 mA |
| U3 | TPS63020 | Buck-Boost-Wandler 3,3 V |
| U8 | MCP1702 | LDO 2,8 V für die Kamera |
| U1 | USBLC6-2P6 | ESD-Schutz USB |
| J1 | Tag-Connect TC2030-NL | USB (Flashen, Monitor) und Versorgung |
| J2 | Lötpads | Akku (2 × 150 mAh parallel) |
| J4 | U.FL | Optionale externe Antenne |
| TP1–TP3 | 8 × 6 mm, Unterseite | Kapazitive Touchpads |

Pinbelegung und Ansteuerung aller Komponenten stehen in der Board-Library

## Dateien

| Datei / Ordner | Inhalt |
| --- | --- |
| `Glasses.kicad_pro` | KiCad-Projekt (öffnen mit KiCad 10) |
| `Glasses.kicad_sch` | Schaltplan aktualisiert mit allen Learnings, stand 5.12.2026 (V2) |
| `Glasses.kicad_pcb` | Layout aktualisiert mit allen Learnings, stand 5.12.2026 (V2) |
| `Glasses.kicad_dru` | Zusätzliche Designregeln |
| `Glasses_FP.pretty/`, `fp-lib-table` | Projekteigene Footprints (Touchpads, SD-NAND, RF-0402, Quarz, Akku-Pads) |
| `Fertigung V1/` | Alle Fertigungsdaten, mit welchen Gruppe im HS26 das erste PCB (V1) bestellte |
| `hw/` | Alle Datenblätter zu verbauten Komponenten |
| `schematic/` | Schema V2, Stand 5.12.2026, mit allen Learnings & Änderungen während des Projektes |

Die projekteigene Footprint-Bibliothek wird über `${KIPRJMOD}` relativ
eingebunden. Das Projekt öffnet sich daher ohne weitere Einrichtung.

## Hinweise für die Fertigung

- Die Impedanzen (50-Ω-CPWG für die Antenne, ca. 90 Ω USB) gelten nur mit dem
  oben genannten Lagenaufbau. Bei einem anderen Aufbau neu berechnen.
- Das Antennen-Matching (C32/C33) ist nicht bestückt und muss mit einem
  Netzwerkanalysator bestimmt werden.
- Die Thermal-Vias in den Exposed Pads von U2, U3 und U4 sind offen. Bei der
  Bestellung Via-Plugging wählen oder Pastenöffnungen verkleinern.
- Der Mikrofon-Footprint ist nicht vorhanden. GPIO45/46 enden an Pull-downs.

Gesamte HW wurde von dimensioniert und erstellt durch: Mauro Blatter