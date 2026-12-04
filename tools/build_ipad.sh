#!/bin/zsh
# 本物の iPad 用にビルドして、ケーブルでつないだ iPad に入れて起動する（2026-12-04）
#   使い方：アプリのフォルダで  zsh tools/build_ipad.sh
# 前提：Xcode 26.3 に Apple ID（無料の Personal Team）でサインイン済み、iPad はデベロッパモードがオン
#       初回だけ iPad の 設定 → 一般 → VPN とデバイス管理 で自分の Apple ID を「信頼」する
#       無料のやり方なので、7日たつと開けなくなる → もう一度このスクリプトを動かす
set -e
cd "$(dirname "$0")/.."
export DEVELOPER_DIR=/Applications/Xcode.app/Contents/Developer
export PATH=$HOME/.gem/ruby/2.6.0/bin:$PATH
export LANG=en_US.UTF-8
TEAM=59742SPAQT                 # Xcode → Settings → Apple Accounts の Personal Team
BUNDLE=jp.kowanko.nyutaishitsu
DD=/tmp/nyutaishitsu_ipad_dd

# iPad を探す（つながっている iPad の1台め）
DEV=$(xcrun devicectl list devices 2>/dev/null | awk '/connected/ && /iPad/ {for(i=1;i<=NF;i++) if ($i ~ /^[0-9A-F-]{36}$/) {print $i; exit}}')
[ -z "$DEV" ] && { echo "iPad が見つかりません（ケーブル・信頼・デベロッパモードを確認）"; exit 1; }
UDID=$(xcrun devicectl device info details --device $DEV 2>/dev/null | awk '/ udid:/ {print $NF}')
echo "iPad: $DEV ($UDID)"

# 1. Flet で Python とアプリを用意する（署名なし）
caffeinate -i uv run flet build ipa --yes --ios-team-id $TEAM

# 2. 署名を「自動」にして Xcode でビルド（Flet は署名に配布用の profile を求めるので、ここは Xcode にまかせる）
cd build/flutter/ios
sed -i '' 's/CODE_SIGN_STYLE = Manual;/CODE_SIGN_STYLE = Automatic;/' Runner.xcodeproj/project.pbxproj
caffeinate -i xcodebuild -workspace Runner.xcworkspace -scheme Runner -configuration Release \
  -destination "id=$UDID" -allowProvisioningUpdates -derivedDataPath $DD \
  DEVELOPMENT_TEAM=$TEAM build -quiet
cd -

# 3. iPad に入れて起動（データは消えない）
xcrun devicectl device install app --device $DEV $DD/Build/Products/Release-iphoneos/nyutaishitsu.app
xcrun devicectl device process launch --device $DEV $BUNDLE || echo "起動できないとき：iPad で 設定 → 一般 → VPN とデバイス管理 → 信頼"
