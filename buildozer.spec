[app]
title = Pen Fight
package.name = penfight
package.domain = org.snapster
source.dir = .
source.include_exts = py,json
source.include_patterns = main.py,net.py
version = 1.0
requirements = python3==3.10.12,hostpython3==3.10.12,pygame,pyjnius,six,websockets
android.permissions = VIBRATE,INTERNET
orientation = landscape
fullscreen = 1
android.api = 36
android.minapi = 24
android.ndk = 28c
android.archs = arm64-v8a
p4a.branch = develop
android.release_artifact = aab
android.accept_sdk_license = True

[buildozer]
log_level = 2
warn_on_root = 1
