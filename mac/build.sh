#!/bin/bash
# Builds "Sugar Printer.app" into this computer's Applications folder and Desktop.
set -e
cd "$(dirname "$0")"
APP="/Applications/Sugar Printer.app"
mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources"
swiftc -O SugarPrinter.swift -o "$APP/Contents/MacOS/SugarPrinter"
rm -f "$APP/Contents/MacOS/run"
cp Info.plist "$APP/Contents/Info.plist"
codesign -s - --force "$APP"
rm -rf "$HOME/Desktop/Sugar Printer.app"
cp -R "$APP" "$HOME/Desktop/"
