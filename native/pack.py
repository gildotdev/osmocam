"""Prepare the nested macOS system extension and its signing entitlements."""
import os
import plistlib
import sys
from pathlib import Path

app, extension, version = sys.argv[1:]
team = os.environ["TEAM_ID"]
identifier = "dev.gildot.osmocam"
camera = identifier + ".camera"


def write(path, data):
    Path(path).write_bytes(plistlib.dumps(data))


write(Path(extension) / "Contents/Info.plist", {
    "CFBundleIdentifier": camera,
    "CFBundleExecutable": "OsmoCamCamera",
    "CFBundleName": "OsmoCam Camera",
    "CFBundlePackageType": "SYSX",
    "CFBundleVersion": os.environ.get("BUILD_NUMBER", version),
    "CFBundleShortVersionString": version,
    "CFBundleInfoDictionaryVersion": "6.0",
    "LSMinimumSystemVersion": "13.0",
    "NSSystemExtensionUsageDescription": "Make your Osmo available as a webcam.",
    "CMIOExtension": {"CMIOExtensionMachServiceName": f"{team}.{camera}"},
})

for name, bundle in [("host", identifier), ("camera", camera)]:
    entitlements = {
        "com.apple.application-identifier": f"{team}.{bundle}",
        "com.apple.developer.team-identifier": team,
        "com.apple.security.application-groups": [f"{team}.{identifier}"],
    }
    if name == "host":
        entitlements["com.apple.developer.system-extension.install"] = True
    else:
        entitlements["com.apple.security.app-sandbox"] = True
    write(f"build/{name}.plist", entitlements)
