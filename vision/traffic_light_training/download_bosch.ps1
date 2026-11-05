param(
    [string]$Destination = (Join-Path $PSScriptRoot "downloads")
)

$ErrorActionPreference = "Stop"
$archive = Join-Path $Destination "dataset_additional_rgb.zip"
$imageDirectory = Join-Path $Destination "bosch_additional"
$labels = Join-Path $Destination "additional_train.yaml"

New-Item -ItemType Directory -Force -Path $Destination | Out-Null

Write-Host "Lade den kleinen zusaetzlichen Bosch-Bildsatz (ca. 277 MB) ..."
curl.exe --location --fail --retry 5 --retry-delay 5 `
    --output $archive `
    "https://zenodo.org/records/12706046/files/dataset_additional_rgb.zip?download=1"

Write-Host "Lade die offiziellen Labels ..."
curl.exe --location --fail --retry 5 --retry-delay 5 `
    --output $labels `
    "https://raw.githubusercontent.com/bosch-ros-pkg/bstld/refs/heads/master/label_files/additional_train.yaml"

Write-Host "Entpacke Bilder ..."
New-Item -ItemType Directory -Force -Path $imageDirectory | Out-Null
Expand-Archive -LiteralPath $archive -DestinationPath $imageDirectory -Force

Write-Host "Fertig. Naechster Schritt: prepare_bosch.py ausfuehren."

