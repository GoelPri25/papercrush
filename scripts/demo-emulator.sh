#!/usr/bin/env bash
# Boot the PaperCrush_Demo Android emulator and open the app in Expo Go.
# Usage: scripts/demo-emulator.sh [--fresh]   (--fresh wipes app data so onboarding shows again)
set -euo pipefail

export ANDROID_HOME="${ANDROID_HOME:-/opt/homebrew/share/android-commandlinetools}"
export PATH="$ANDROID_HOME/platform-tools:$ANDROID_HOME/emulator:$PATH"
AVD=PaperCrush_Demo

if ! adb devices | grep -q "emulator-"; then
  echo "Booting $AVD…"
  nohup emulator -avd "$AVD" -no-boot-anim >/dev/null 2>&1 &
  adb wait-for-device
  until [ "$(adb shell getprop sys.boot_completed 2>/dev/null | tr -d '\r')" = "1" ]; do sleep 2; done
fi

if [ "${1:-}" = "--fresh" ]; then
  adb shell pm clear host.exp.exponent >/dev/null 2>&1 || true
fi

cd "$(dirname "$0")/../mobile"
exec npx expo start --android --clear
