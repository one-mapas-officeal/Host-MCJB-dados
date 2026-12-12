#!/bin/sh
# Gera ControleTV.apk. Precisa de JDK e Android SDK (platform-34 + build-tools 34.0.0) em $ANDROID_HOME.
set -e
cd "$(dirname "$0")"
SDK=${ANDROID_HOME:-/opt/asdk}; BT=$SDK/build-tools/34.0.0; JAR=$SDK/platforms/android-34/android.jar
mkdir -p app/assets && cp system.py iniciar.sh instalar-termux.sh app/assets/
rm -rf out && mkdir -p out/cls
$BT/aapt2 link -o out/base.apk -I $JAR -A app/assets --manifest app/AndroidManifest.xml --min-sdk-version 21 --target-sdk-version 34
javac -source 8 -target 8 -cp $JAR -d out/cls app/src/com/mcjb/controletv/*.java 2>&1 | grep -v warning || true
$BT/d8 --lib $JAR --output out out/cls/com/mcjb/controletv/*.class
cp out/base.apk out/un.apk && (cd out && zip -q un.apk classes.dex)
$BT/zipalign -f 4 out/un.apk out/al.apk
[ -f debug.keystore ] || keytool -genkeypair -keystore debug.keystore -storepass android -keypass android -alias k -dname CN=ControleTV -keyalg RSA -validity 10000 2>/dev/null
$BT/apksigner sign --ks debug.keystore --ks-pass pass:android --out ControleTV.apk out/al.apk
rm -rf out; echo ControleTV.apk pronto
