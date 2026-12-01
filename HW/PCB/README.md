# Platine (PCB) – Rev A2

KiCad-Projekt der Brillenplatine. Die Platine sitzt im linken Bügel und trägt
Mikrocontroller, Kamera-Anschluss, Speicher, Sensorik und Ladeelektronik.

| Eigenschaft | Wert |
| --- | --- |
| Werkzeug | KiCad 10 |
| Abmessungen | 145 × 10 mm |
| Lagen | 4 (F.Cu, In1 = GND, In2 = Versorgung, B.Cu) |
| Lagenaufbau | JLCPCB JLC04101H-3313, 1,0 mm (Grundlage für die 50-Ω-Antennenleitung) |
| Layoutstand | 10.10.2026, Fertigungsdaten vom selben Tag |

## Hauptkomponenten

| Ref. | Bauteil | Funktion |
| --- | --- | --- |
| U4 | ESP32-S3FN8 | MCU mit WLAN, 8 MB Flash intern |
| U5 | APS6404L-3SQR | 8 MB Quad-PSRAM |
| J3 | Hirose FH12-24S-0.5SH | FPC-Anschluss für die OV5640-Kamera |
| U6 | LSM6DSM | IMU (Ruheerkennung, Wecken) |
| U7 | CSNP32GCR01 | 4 GB SD-NAND (SDMMC, 4 Bit) |
| U2 | BQ24075 | Li-Ion-Lader mit Power-Path, 200 mA |
| U3 | TPS63020 | Buck-Boost-Wandler 3,3 V |
| U8 | MCP1702 | LDO 2,8 V für die Kamera |
| U1 | USBLC6-2P6 | ESD-Schutz USB |
| J1 | Tag-Connect TC2030-NL | USB (Flashen, Monitor) und Versorgung |
| J2 | Lötpads | Akku (2 × 130 mAh parallel) |
| J4 | U.FL | Optionale externe Antenne |
| TP1–TP3 | 8 × 6 mm, Unterseite | Kapazitive Touchpads |

Pinbelegung und Ansteuerung aller Komponenten stehen in der Board-Library
[`IIP_Brille`](../../IIP_Brille/README.md).

## Dateien

| Datei / Ordner | Inhalt |
| --- | --- |
| `Glasses.kicad_pro` | KiCad-Projekt (öffnen mit KiCad 10) |
| `Glasses.kicad_sch` | Schaltplan |
| `Glasses.kicad_pcb` | Layout |
| `Glasses.kicad_dru` | Zusätzliche Designregeln |
| `Glasses_FP.pretty/`, `fp-lib-table` | Projekteigene Footprints (Touchpads, SD-NAND, RF-0402, Quarz, Akku-Pads) |
| `Glasses_Schematic.pdf` | Schaltplan als PDF, aus dem aktuellen Schaltplan exportiert |
| `Fertigung/` | Gerber, Bohrdaten, Gerber-Jobdatei, IPC-D-356-Netzliste, BOM und Bestückungsliste (CPL) im JLCPCB-Format |
| `PCB_offene_Punkte.txt` | Prüfliste vor der Bestellung (Stand 02.10.2026, teilweise erledigt) |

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

Nicht im Repository: KiCad-Backups, lokale Projekteinstellungen
(`*.kicad_prl`), Datenblätter der Hersteller und die Bestellliste.
