#!/bin/zsh
# iPad シミュレーター用にビルドして、「入退室 iPad」シミュレーターに入れて起動する（2026-12-04）
#   使い方：アプリのフォルダで  zsh tools/build_ios_sim.sh
#   初回は Xcode のビルドだけで 25分ほど（Intel・8GB の Mac）。
# 前提：/Applications/Xcode.app（26.3）、iOS 26.3 シミュレーター、
#       CocoaPods 1.15.2（~/.gem/ruby/2.6.0/bin。Mac の古い Ruby 2.6 に合わせて入れた）
set -e
cd "$(dirname "$0")/.."
export DEVELOPER_DIR=/Applications/Xcode.app/Contents/Developer
export PATH=$HOME/.gem/ruby/2.6.0/bin:$PATH
export LANG=en_US.UTF-8
SIM="入退室 iPad"

caffeinate -i uv run flet build ios-simulator --yes

# 1回目は simctl install が止まった（原因ははっきりしない）。念のため英字の場所に写してから入れる
TMPAPP=/tmp/nyutaishitsu_sim/nyutaishitsu.app
rm -rf /tmp/nyutaishitsu_sim && mkdir -p /tmp/nyutaishitsu_sim
cp -R build/ios-simulator/nyutaishitsu.app "$TMPAPP"

xcrun simctl boot "$SIM" 2>/dev/null || true
open -a Simulator
xcrun simctl install "$SIM" "$TMPAPP"
xcrun simctl launch "$SIM" jp.kowanko.nyutaishitsu
echo "起動しました（最初の起動は 1分ほど白い画面のまま）"
