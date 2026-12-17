# OsmoCam for macOS 13+

## Try the desktop app

Download the artifact from a successful [Mac build](https://github.com/gildotdev/osmocam/actions/workflows/macos.yml), unzip it, open the DMG and drag **OsmoCam** to Applications. Check the CPU label on the DMG. The hosted build targets Apple Silicon. For Intel Macs, build on an Intel Mac using the steps below.

Preview builds are ad hoc signed for testing and may be blocked by Gatekeeper. Build locally if necessary. The preview includes the camera engine, network setup and picture controls. The full Developer ID build also installs a Core Media I/O camera extension. Both run without an external Python installation.

1. Connect the Mac by Wi-Fi or Ethernet to your own LAN. Use a WPA2 or mixed WPA2/WPA3 network without client isolation. Power on the Osmo and disconnect DJI Mimo.
2. Click **Scan for cameras**, allow Bluetooth, and select the camera. Enter your Wi-Fi name and password. **Remember in Keychain** stores the password after the camera is verified. Leave the password blank with that option selected to reuse a saved password. Unchecking it skips Keychain access. To delete a saved password, remove its `dev.gildot.osmocam` entry in Keychain Access.
3. Check **Network details** if multiple adapters are listed. Choose your Mac’s LAN IPv4 address. Discovery checks TCP 7001 in the local /24 or smaller subnet, then checks the camera identity over UDP 9004. This can interrupt another Osmo session. Enter the camera’s IP from your router to limit discovery to that device or reach the rest of a larger subnet.
4. Click **Connect camera**, approve **OSMO** on the camera and allow Local Network access if prompted. Joining can take a minute or more. Disconnect stops video and releases Bluetooth. The Mac never switches Wi-Fi. The camera may remain in station mode.
5. **Auto** uses display rotation, frame dimensions and Pocket portrait-format replies. A fixed horizontal feed with no rotation signal may need **Portrait**, **Left** or **Right**. Select **Auto** to reset turns. Mirror applies to both preview and output. The canvas stays at 1280×720 with black bars to preserve the whole image. The app changes the displayed video only.
6. In the full build, click **Enable** once, approve the extension in System Settings (Login Items & Extensions → Camera Extensions, or Privacy & Security on older versions), then toggle virtual output on. Select **OsmoCam Virtual Camera** in your calling app. For removal, turn output off, click **Remove**, approve the request and quit before deleting the app.

## Build on a Mac

Install Xcode and its command-line tools, Python 3.12, Node 24 and stable Rust. From the repository root run

```sh
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-desktop.txt
python -m unittest discover -s tests
tools/build-mac.sh
```

The script compiles the Swift extension, freezes the Python engine, builds the React/Tauri app and verifies its signature and engine protocol. Find the DMG and standalone engine in `dist/`. The binary engine speaks private framed IPC and is launched automatically by OsmoCam.

### Full build

Use a Developer ID Application certificate in your login keychain and Developer ID profiles for the host `dev.gildot.osmocam` with System Extension installation enabled and the sandboxed Camera Extension `dev.gildot.osmocam.camera`. Both use the macOS app group `TEAM_ID.dev.gildot.osmocam`. If you use other bundle IDs, change them consistently in the Tauri config, bridge and provisioning script. Keep profiles outside the checkout.

```sh
export SIGN_IDENTITY='Developer ID Application: Your Name (TEAMID)'
export TEAM_ID='TEAMID'
export HOST_PROFILE="$HOME/Profiles/host.provisionprofile"
export CAMERA_PROFILE="$HOME/Profiles/camera.provisionprofile"
export BUILD_NUMBER=1
# For distribution, set NOTARY_PROFILE to a stored notarytool keychain profile.
tools/build-mac.sh
```

Increase BUILD_NUMBER for extension replacements. For external distribution use notarization and verify the stapled DMG before sharing. CI only uploads preview artifacts and has no signing credentials.

## Hardware checks before release

- On a clean Mac without OBS, confirm pairing, live internet access and the same camera identity after a DHCP change. Test incorrect password, Bluetooth denial, camera power cycle and Wi-Fi interruption.
- Turn the Pocket 3 screen in both directions, including portrait lock. Check for double rotation and verify manual controls, mirror and saved preferences after reopening.
- With a full build, test FaceTime, Meet, Zoom, Teams, Discord and OBS while turning the camera. Confirm 30 fps output format, no stretched image, no stale frames after stopping and extension removal after approval. Audio is outside this release.
