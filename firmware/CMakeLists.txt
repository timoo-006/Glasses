# Projektdatei für ESP-IDF.
# Die folgenden Zeilen müssen genau in dieser Reihenfolge stehen, sonst funktioniert CMake nicht.
cmake_minimum_required(VERSION 3.22)

include($ENV{IDF_PATH}/tools/cmake/project.cmake)
project(smart_glasses)
