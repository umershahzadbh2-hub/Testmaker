#!/usr/bin/env python3
"""Release signing: build.gradle(.kts) mein 'release' signingConfig lagao.

Use: python3 patch_signing.py <project_dir>
Keystore ka path/passwords gradle ke waqt ENV se aate hain (KEYSTORE_PATH, KEYSTORE_PASSWORD, KEY_ALIAS,
KEY_PASSWORD): koi secret file ya repo mein nahi likhi jati. ENV na hon to build saaf error se ruk jati hai
(debug key se release kabhi nahi banti).
"""
import re
import sys
from pathlib import Path

KTS_BLOCK = '''    signingConfigs {
        create("release") {
            val ks = System.getenv("KEYSTORE_PATH") ?: throw GradleException("KEYSTORE_PATH set nahi hai")
            storeFile = file(ks)
            storePassword = System.getenv("KEYSTORE_PASSWORD") ?: throw GradleException("KEYSTORE_PASSWORD set nahi hai")
            keyAlias = System.getenv("KEY_ALIAS") ?: throw GradleException("KEY_ALIAS set nahi hai")
            keyPassword = System.getenv("KEY_PASSWORD") ?: throw GradleException("KEY_PASSWORD set nahi hai")
        }
    }

'''
GROOVY_BLOCK = '''    signingConfigs {
        release {
            def ks = System.getenv("KEYSTORE_PATH")
            if (ks == null) throw new GradleException("KEYSTORE_PATH set nahi hai")
            storeFile file(ks)
            storePassword System.getenv("KEYSTORE_PASSWORD")
            keyAlias System.getenv("KEY_ALIAS")
            keyPassword System.getenv("KEY_PASSWORD")
        }
    }

'''


def main():
    if len(sys.argv) != 2:
        sys.exit("use: patch_signing.py <project_dir>")
    root = Path(sys.argv[1])
    for name in ("build.gradle.kts", "build.gradle"):
        g = root / "android/app" / name
        if g.exists():
            break
    else:
        sys.exit("android/app/build.gradle(.kts) nahi mila")
    kts = g.suffix == ".kts"
    t = g.read_text(encoding="utf-8")
    if "KEYSTORE_PATH" in t:
        print("signing pehle se lagi hai")
        return
    t, n = re.subn(r"(\n[ \t]*)buildTypes\s*\{", lambda m: "\n" + (KTS_BLOCK if kts else GROOVY_BLOCK).rstrip("\n") + "\n" + m.group(1) + "buildTypes {", t, count=1)
    if n != 1:
        sys.exit("gradle mein buildTypes nahi mila")
    if kts:
        t, n2 = re.subn(r'signingConfig\s*=\s*signingConfigs\.getByName\("debug"\)', 'signingConfig = signingConfigs.getByName("release")', t, count=1)
    else:
        t, n2 = re.subn(r"signingConfig\s+signingConfigs\.debug", "signingConfig signingConfigs.release", t, count=1)
    if n2 != 1:
        sys.exit("release buildType mein debug signingConfig nahi mili (template badal gayi?)")
    # R8/shrink: release chhoti aur tez
    g.write_text(t, encoding="utf-8")
    print("OK: release signing lag gayi (ENV se)")


main()
