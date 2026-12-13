#!/usr/bin/env python3
"""flutter create ke banaye android project ko patch karo: app id, app naam, INTERNET, notification (T12).

Use: python3 patch_android.py <project_dir> <APP_ID> <APP_NAME> [google-services.json ka path]
Teesra argument na ho to push (Firebase) shamil nahi hoti: app phir bhi banti aur chalti hai.
Workflow (aur local build) yahi chalata hai, taake android/ folder repo mein na rakhna pare.
"""
import json
import os
import re
import shutil
import sys
from pathlib import Path


def fail(msg):
    print("PATCH ERROR:", msg)
    sys.exit(1)


def _app_gradle(root):
    for name in ("build.gradle.kts", "build.gradle"):
        g = root / "android/app" / name
        if g.exists():
            return g
    fail("android/app/build.gradle(.kts) nahi mila")


def patch_gradle_extras(root):
    """flutter_local_notifications ke liye core-library desugaring, aur Firebase ke liye minSdk 23."""
    g = _app_gradle(root)
    kts = g.suffix == ".kts"
    t = g.read_text(encoding="utf-8")
    if "coreLibraryDesugaring(" not in t and "coreLibraryDesugaring '" not in t:
        flag = "isCoreLibraryDesugaringEnabled = true" if kts else "coreLibraryDesugaringEnabled true"
        t, n = re.subn(r"(compileOptions\s*\{)", r"\1\n        " + flag, t, count=1)
        if n != 1:
            fail("gradle mein compileOptions nahi mila (desugaring nahi lag saki)")
        dep = ('\ndependencies {\n    coreLibraryDesugaring("com.android.tools:desugar_jdk_libs:2.1.4")\n}\n' if kts else
               "\ndependencies {\n    coreLibraryDesugaring 'com.android.tools:desugar_jdk_libs:2.1.4'\n}\n")
        t = t.rstrip("\n") + "\n" + dep
    t, n1 = re.subn(r"minSdk\s*=\s*[^\n]+", "minSdk = 23", t, count=1)
    if n1 == 0:
        t, n1 = re.subn(r"minSdkVersion\s+[^\n]+", "minSdkVersion 23", t, count=1)
    if n1 == 0:
        print("WARNING: minSdk nahi mila, jaisa hai waisa chhoda")
    g.write_text(t, encoding="utf-8")


def patch_library_compile_sdk(root, sdk="36"):
    """Purane plugin (jaise app_settings, compileSdk 33) jin ki dependencies naya compileSdk maangti hain:
    root android/build.gradle(.kts) mein sab Android library modules ka compileSdk upar uthao.
    Hook ':app' ke evaluate hone se PEHLE judna chahiye, is liye pehle 'subprojects {' block se pehle daalte hain."""
    sdk = str(sdk or "").strip()
    if not sdk:
        return
    if not re.fullmatch(r"\d{2}", sdk):
        fail(f"LIB_COMPILE_SDK sirf do ankon ka number ho, mila: {sdk!r}")
    for name in ("build.gradle.kts", "build.gradle"):
        g = root / "android" / name
        if g.exists():
            break
    else:
        print("WARNING: android/build.gradle(.kts) nahi mila, library compileSdk patch nahi hua")
        return
    t = g.read_text(encoding="utf-8")
    if "TM_LIB_COMPILE_SDK" in t:
        return
    if g.suffix == ".kts":
        block = (
            "// TM_LIB_COMPILE_SDK: purane plugins ka compileSdk upar uthao\n"
            "subprojects {\n"
            "    afterEvaluate {\n"
            "        if (plugins.hasPlugin(\"com.android.library\")) {\n"
            f"            extensions.findByName(\"android\")?.withGroovyBuilder {{ \"compileSdkVersion\"({sdk}) }}\n"
            "        }\n"
            "    }\n"
            "}\n\n"
        )
    else:
        block = (
            "// TM_LIB_COMPILE_SDK: purane plugins ka compileSdk upar uthao\n"
            "subprojects {\n"
            "    afterEvaluate { p ->\n"
            "        if (p.plugins.hasPlugin('com.android.library')) {\n"
            f"            p.android {{ compileSdkVersion {sdk} }}\n"
            "        }\n"
            "    }\n"
            "}\n\n"
        )
    m = re.search(r"^subprojects\s*\{", t, flags=re.M)
    if m:
        t = t[:m.start()] + block + t[m.start():]
    else:
        t = t.rstrip("\n") + "\n\n" + block
    g.write_text(t, encoding="utf-8")
    print(f"library compileSdk = {sdk} (TM_LIB_COMPILE_SDK) laga diya")


def patch_disable_lint(root):
    """Release build mein lintVital* tasks band karo. AGP ka lint (Kotlin analysis) plugin libraries
    (webview_flutter_android) par 'NoSuchMethodError: List.removeLast()' se crash karta hai; APK par koi asar nahi."""
    for name in ("build.gradle.kts", "build.gradle"):
        g = root / "android" / name
        if g.exists():
            break
    else:
        print("WARNING: android/build.gradle(.kts) nahi mila, lint band nahi hua")
        return
    t = g.read_text(encoding="utf-8")
    if "TM_NO_LINT" in t:
        return
    block = (
        "// TM_NO_LINT: lintVital crash (List.removeLast) se bachne ke liye\n"
        "subprojects {\n"
        "    tasks.configureEach {\n"
        "        if (name.startsWith(\"lintVital\") || name == \"lint\" || name.startsWith(\"lintAnalyze\")) {\n"
        "            enabled = false\n"
        "        }\n"
        "    }\n"
        "}\n\n"
    )
    t = t.rstrip("\n") + "\n\n" + block
    g.write_text(t, encoding="utf-8")
    print("lintVital band kar diya (TM_NO_LINT)")


def set_compile_sdk(root, value):
    """COMPILE_SDK environment set ho (jaise 36 ya 37) to compileSdk ko wahi kar do.
    Kuch libraries naya compileSdk maangti hain (Gradle error: 'Update this project to use a newer compileSdk')."""
    value = (value or "").strip()
    if not value:
        return
    if not re.fullmatch(r"\d{2}", value):
        fail(f"COMPILE_SDK sirf do ankon ka number ho (jaise 36), mila: {value!r}")
    g = _app_gradle(root)
    t = g.read_text(encoding="utf-8")
    t, n = re.subn(r"compileSdk\s*=\s*[^\n]+", f"compileSdk = {value}", t, count=1)
    if n == 0:
        t, n = re.subn(r"compileSdkVersion\s+[^\n]+", f"compileSdkVersion {value}", t, count=1)
    if n == 0:
        print("WARNING: compileSdk wali line nahi mili, COMPILE_SDK lagu nahi hua")
        return
    g.write_text(t, encoding="utf-8")
    print(f"compileSdk = {value} laga diya")


def add_google_services(root, app_id, gs_path):
    """google-services.json (GitHub secret) lagao aur Gradle plugin on karo. App id mel na khaye to build ruk jaye."""
    try:
        data = json.loads(gs_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        fail("GOOGLE_SERVICES_JSON_TEACHER ka JSON theek nahi (poori file ka matn secret mein daalein)")
    names = {c.get("client_info", {}).get("android_client_info", {}).get("package_name")
             for c in data.get("client", []) if isinstance(c, dict)}
    if app_id not in names:
        fail(f"google-services.json mein package '{app_id}' nahi hai (is mein: {sorted(n for n in names if n)}). "
             "Firebase mein Android app usi package naam se banayein ya APP_ID badlein.")
    shutil.copyfile(gs_path, root / "android/app/google-services.json")

    # settings: plugin ka version
    done_settings = False
    for name in ("settings.gradle.kts", "settings.gradle"):
        f = root / "android" / name
        if not f.exists():
            continue
        t = f.read_text(encoding="utf-8")
        if "com.google.gms.google-services" not in t:
            kts = name.endswith(".kts")
            line = ('id("com.google.gms.google-services") version "4.4.2" apply false' if kts else
                    'id "com.google.gms.google-services" version "4.4.2" apply false')
            t, n = re.subn(r"([ \t]*)(id\s*\(?\s*[\"']com\.android\.application[\"']\s*\)?\s*version[^\n]*\n)",
                           lambda m: m.group(1) + m.group(2) + m.group(1) + line + "\n", t, count=1)
            if n != 1:
                fail("settings.gradle mein com.android.application wali plugin line nahi mili")
            f.write_text(t, encoding="utf-8")
        done_settings = True
        break
    if not done_settings:
        fail("android/settings.gradle(.kts) nahi mila")

    # app: plugin on
    g = _app_gradle(root)
    t = g.read_text(encoding="utf-8")
    if "com.google.gms.google-services" not in t:
        kts = g.suffix == ".kts"
        line = 'id("com.google.gms.google-services")' if kts else 'id "com.google.gms.google-services"'
        t, n = re.subn(r"([ \t]*)(id\s*\(?\s*[\"']com\.android\.application[\"']\s*\)?[^\n]*\n)",
                       lambda m: m.group(1) + m.group(2) + m.group(1) + line + "\n", t, count=1)
        if n != 1:
            fail("app gradle mein com.android.application plugin line nahi mili")
        g.write_text(t, encoding="utf-8")


def main():
    if len(sys.argv) not in (4, 5):
        fail("use: patch_android.py <project_dir> <APP_ID> <APP_NAME> [google-services.json]")
    root, app_id, app_name = Path(sys.argv[1]), sys.argv[2], sys.argv[3]
    gs_path = Path(sys.argv[4]) if len(sys.argv) == 5 else None
    if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*(\.[A-Za-z][A-Za-z0-9_]*)+", app_id):
        fail(f"APP_ID theek nahi: {app_id}")
    if '"' in app_name or "<" in app_name or "&" in app_name:
        fail("APP_NAME mein \" < & nahi ho sakte")

    # --- manifest: naam + INTERNET
    manifest = root / "android/app/src/main/AndroidManifest.xml"
    if not manifest.exists():
        fail(f"{manifest} nahi mila")
    m = manifest.read_text(encoding="utf-8")
    m, n = re.subn(r'android:label="[^"]*"', f'android:label="{app_name}"', m, count=1)
    if n != 1:
        fail("manifest mein android:label nahi mila")
    for perm in ("android.permission.INTERNET", "android.permission.POST_NOTIFICATIONS",
                 "android.permission.VIBRATE"):
        if perm not in m:
            m = m.replace("<application", f'<uses-permission android:name="{perm}"/>\n    <application', 1)
    chan = "com.google.firebase.messaging.default_notification_channel_id"
    if chan not in m:                # server ka channel (teacher_push.CHANNEL_ID): background push isi mein aaye
        m = m.replace("</application>", f'<meta-data android:name="{chan}" android:value="kaam_updates"/>\n    </application>', 1)
    manifest.write_text(m, encoding="utf-8")

    # --- gradle: applicationId (namespace jaisa hai waisa rehne do: MainActivity ka package wahi hai)
    done = False
    for name in ("build.gradle.kts", "build.gradle"):
        g = root / "android/app" / name
        if not g.exists():
            continue
        t = g.read_text(encoding="utf-8")
        t2, n = re.subn(r'applicationId\s*=\s*["\'][^"\']*["\']', f'applicationId = "{app_id}"', t, count=1)
        if n == 0:
            t2, n = re.subn(r'applicationId\s+["\'][^"\']*["\']', f'applicationId "{app_id}"', t, count=1)
        if n:
            g.write_text(t2, encoding="utf-8")
            done = True
            break
    if not done:
        fail("gradle mein applicationId nahi mila")
    patch_gradle_extras(root)
    set_compile_sdk(root, os.environ.get("COMPILE_SDK"))
    patch_library_compile_sdk(root, os.environ.get("LIB_COMPILE_SDK", "36"))
    patch_disable_lint(root)
    if gs_path is not None:
        add_google_services(root, app_id, gs_path)
    print(f"OK: id={app_id} naam={app_name} push={'on' if gs_path else 'off'}")


if __name__ == "__main__":
    main()
