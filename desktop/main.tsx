import { useEffect, useState } from "react"
import { createRoot } from "react-dom/client"
import { invoke } from "@tauri-apps/api/core"
import { listen } from "@tauri-apps/api/event"
import {
  Aperture,
  Bluetooth,
  Camera,
  FlipHorizontal2,
  RotateCcw,
  RotateCw,
  ScanLine,
  Video,
  Wifi,
} from "lucide-react"
import "./style.css"

type CameraInfo = { address: string; name: string; model: string }
const previewBuild = import.meta.env.VITE_PREVIEW === "true"
const defaults = { mode: "auto", turns: 0, mirror: false }
type Update = {
  interfaces?: string[]
  ssid?: string
  cameras?: CameraInfo[]
  status?: string
  busy?: boolean
  error?: string
  warning?: string
  camera?: string
  preview?: string
  shape?: string
  selected?: { picture?: typeof defaults; ssid?: string; remember?: boolean }
}

function App() {
  const [cams, cameras] = useState<CameraInfo[]>([])
  const [address, select] = useState("")
  const [nets, networks] = useState<string[]>([])
  const [nic, adapter] = useState("")
  const [ssid, network] = useState("")
  const [password, secret] = useState("")
  const [remember, save] = useState(false)
  const [host, ip] = useState("")
  const [busy, running] = useState(false)
  const [status, message] = useState("Ready to pair")
  const [error, warn] = useState("")
  const [preview, frame] = useState("")
  const [shape, orientation] = useState("")
  const [picture, settings] = useState(defaults)
  const [virtual, enable] = useState(false)
  const [camera, notice] = useState("Enable once in System Settings.")

  function send(action: string, args: object = {}) {
    return invoke("command", { data: { action, ...args } }).catch((e) => warn(String(e)))
  }
  function choose(id: string) {
    select(id)
    secret("")
    ip("")
    save(false)
    void send("select", { address: id })
  }
  useEffect(() => {
    const listener = listen<Update>("engine", ({ payload: u }) => {
      if (u.interfaces) {
        networks(u.interfaces)
        adapter((current) => (u.interfaces?.includes(current) ? current : u.interfaces?.[0] || ""))
      }
      if (u.ssid) network((current) => current || u.ssid || "")
      if (u.cameras) {
        cameras(u.cameras)
        choose(u.cameras[0]?.address || "")
      }
      if (u.selected) {
        settings({ ...defaults, ...u.selected.picture })
        if (u.selected.ssid) network(u.selected.ssid)
        save(!!u.selected.remember)
      }
      if (u.busy !== undefined) {
        running(u.busy)
        if (!u.busy) {
          frame("")
          notice((value) => value === "Virtual camera live" ? "Waiting for video" : value)
        }
      }
      if (u.status) {
        message(u.status)
        if (!u.status.startsWith("Streaming")) frame("")
      }
      if (u.error) {
        warn(u.error)
        message("Disconnected")
      }
      if (u.warning) warn(u.warning)
      if (u.preview) {
        frame(u.preview)
        orientation(u.shape || "")
      }
      if (u.camera) notice(u.camera)
    })
    listener.then(() => send("init")).catch((e) => warn(String(e)))
    return () => {
      void listener.then((off) => off())
    }
  }, [])
  function adjust(change: Partial<typeof defaults>) {
    const next = { ...picture, ...change }
    settings(next)
    void send("picture", { picture: next })
  }
  function toggle(on: boolean) {
    enable(on)
    notice(on ? "Waiting for video" : "Output off")
    void send("virtual", { enabled: on })
  }
  function extension(install: boolean) {
    if (!install) toggle(false)
    void invoke("extension", { install }).catch((e) => warn(String(e)))
  }

  return (
    <main>
      <header>
        <Aperture size={26} />
        <strong>OsmoCam</strong>
        <span role="status" className={preview ? "live" : ""}>
          {status}
        </span>
      </header>
      <div className="layout">
        <article>
          <div className="screen">
            {preview ? (
              <img alt="Camera preview" src={"data:image/jpeg;base64," + preview} />
            ) : (
              <>
                <ScanLine size={54} strokeWidth={1.2} />
                <h2>{busy ? "Connecting…" : "Live preview"}</h2>
                <small>{busy ? status : "Connect your Osmo to see its live feed."}</small>
              </>
            )}
          </div>
          <div className="caption">
            <Video size={16} /> {preview ? shape : "Preview"} <small>1280 × 720</small>
          </div>
          <section>
            <h2>Orientation</h2>
            <div className="row">
              {["auto", "landscape", "portrait"].map((mode) => (
                <button
                  key={mode}
                  aria-pressed={picture.mode === mode && picture.turns % 4 === 0}
                  onClick={() => adjust({ mode, turns: 0 })}
                >
                  {mode}
                </button>
              ))}
            </div>
            <div className="row">
              <button onClick={() => adjust({ turns: picture.turns - 1 })}>
                <RotateCcw />
                Left
              </button>
              <button onClick={() => adjust({ turns: picture.turns + 1 })}>
                <RotateCw />
                Right
              </button>
              <button aria-pressed={picture.mirror} onClick={() => adjust({ mirror: !picture.mirror })}>
                <FlipHorizontal2 />
                Mirror
              </button>
            </div>
          </section>
        </article>
        <aside>
          <section>
            <h2>
              <Wifi />
              Local network
            </h2>
            <fieldset disabled={busy}>
              <button
                onClick={() => {
                  warn("")
                  void send("refresh")
                  void send("scan")
                }}
              >
                <Bluetooth /> Scan for cameras
              </button>
              {cams.length > 0 && (
                <label>
                  Camera
                  <select value={address} onChange={(e) => choose(e.target.value)}>
                    {cams.map((c) => (
                      <option key={c.address} value={c.address}>
                        {c.name || c.model} · {c.address.slice(-5)}
                      </option>
                    ))}
                  </select>
                </label>
              )}
              <label>
                Wi-Fi name
                <input
                  value={ssid}
                  placeholder="Network name (SSID)"
                  onChange={(e) => {
                    network(e.target.value)
                    secret("")
                  }}
                />
              </label>
              <label>
                Password
                <input
                  type="password"
                  value={password}
                  placeholder={remember ? "Saved or new password" : "Wi-Fi password"}
                  onChange={(e) => secret(e.target.value)}
                />
              </label>
              <label className="check">
                <input type="checkbox" checked={remember} onChange={(e) => save(e.target.checked)} />
                Remember in Keychain
              </label>
              <details open={nets.length > 1}>
                <summary>Network details</summary>
                <label>
                  Local IPv4 address
                  <select value={nic} onChange={(e) => adapter(e.target.value)}>
                    {nets.map((n) => (
                      <option key={n}>{n}</option>
                    ))}
                  </select>
                </label>
                <label>
                  Camera IP
                  <input
                    value={host}
                    onChange={(e) => ip(e.target.value)}
                    placeholder="Find automatically"
                  />
                </label>
              </details>
              {!nic && <small>Connect your Mac to a private local network.</small>}
            </fieldset>
            <button
              className="primary"
              disabled={!busy && !(address && ssid && nic)}
              onClick={() => {
                warn("")
                if (busy) void send("stop")
                else {
                  void send("connect", { address, ssid, password, remember, host, interface: nic })
                  secret("")
                }
              }}
            >
              {busy ? "Disconnect" : "Connect camera"}
            </button>
            {error && <p role="alert">{error}</p>}
          </section>
          <section>
            <h2>
              <Camera />
              Virtual camera
              <input
                aria-label="Virtual camera output"
                role="switch"
                type="checkbox"
                disabled={previewBuild}
                checked={virtual}
                onChange={(e) => toggle(e.target.checked)}
              />
            </h2>
            <small>{previewBuild ? "Preview build · The signed full app includes the virtual camera." : camera}</small>
            <div className="row">
              <button disabled={previewBuild} onClick={() => extension(true)}>Enable</button>
              <button disabled={previewBuild} onClick={() => extension(false)}>Remove</button>
            </div>
          </section>
        </aside>
      </div>
    </main>
  )
}
createRoot(document.getElementById("root")!).render(<App />)
