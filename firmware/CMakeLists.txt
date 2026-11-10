# Projektdatei für ESP-IDF.
# Die folgenden Zeilen müssen genau in dieser Reihenfolge stehen, sonst funktioniert CMake nicht.
cmake_minimum_required(VERSION 3.22)

set(EXTRA_COMPONENT_DIRS "${CMAKE_CURRENT_LIST_DIR}/../IIP_Brille")
include($ENV{IDF_PATH}/tools/cmake/project.cmake)
project(smart_glasses)
