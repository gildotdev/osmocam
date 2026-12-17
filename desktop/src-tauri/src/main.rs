use serde_json::{json, Value};
use std::{
    ffi::{c_char, CStr},
    io::{Read, Write},
    process::{ChildStdin, Command, Stdio},
    sync::{Mutex, OnceLock},
};
use tauri::{Emitter, Manager};

static APP: OnceLock<tauri::AppHandle> = OnceLock::new();
const FRAME: usize = 1280 * 720 * 4;

extern "C" {
    fn camera_request(install: bool, callback: extern "C" fn(*const c_char));
    fn camera_frame(pixels: *const u8) -> bool;
    fn camera_stop();
}

fn emit(event: Value) {
    if let Some(app) = APP.get() {
        let _ = app.emit("engine", event);
    }
}

extern "C" fn approval(message: *const c_char) {
    // Bridge passes a non-null UTF-8 string for the duration of this call.
    let text = unsafe { CStr::from_ptr(message) }.to_string_lossy();
    emit(json!({"camera":text}));
}

#[tauri::command]
fn extension(install: bool) {
    unsafe { camera_request(install, approval) };
}

#[tauri::command]
fn command(data: Value, pipe: tauri::State<Mutex<ChildStdin>>) -> Result<(), String> {
    let mut writer = pipe.lock().map_err(|_| "Engine unavailable")?;
    writeln!(writer, "{data}").map_err(|_| "Engine stopped. Reopen OsmoCam.".to_owned())
}

fn receive(mut reader: impl Read) {
    let mut size = [0; 4];
    let mut buffer = vec![0; FRAME];
    let mut publishing = None;
    while reader.read_exact(&mut size).is_ok() {
        let n = u32::from_le_bytes(size) as usize;
        if n > FRAME || reader.read_exact(&mut buffer[..n]).is_err() {
            break;
        }
        if n == FRAME {
            // The bridge copies one fixed-size BGRA frame into an IOSurface before returning.
            let sent = unsafe { camera_frame(buffer.as_ptr()) };
            if publishing != Some(sent) {
                publishing = Some(sent);
                emit(
                    json!({"camera":if sent {"Virtual camera live"} else {"Camera unavailable · Enable the extension"}}),
                );
            }
        } else if let Ok(event) = serde_json::from_slice::<Value>(&buffer[..n]) {
            if event["busy"] == false || event["virtual"] == false {
                unsafe { camera_stop() };
                publishing = None;
            }
            emit(event);
        }
    }
    unsafe { camera_stop() };
    emit(json!({"busy":false,"error":"Engine exited. Reopen OsmoCam."}));
}

fn main() {
    tauri::Builder::default()
        .invoke_handler(tauri::generate_handler![command, extension])
        .setup(|app| {
            let _ = APP.set(app.handle().clone());
            let engine = std::env::current_exe()?.with_file_name("osmocam-engine");
            let mut child = Command::new(engine)
                .stdin(Stdio::piped())
                .stdout(Stdio::piped())
                .spawn()?;
            app.manage(Mutex::new(child.stdin.take().unwrap()));
            std::thread::spawn(move || {
                receive(child.stdout.take().unwrap());
                let _ = child.wait();
            });
            Ok(())
        })
        .run(tauri::generate_context!())
        .expect("Could not start OsmoCam");
}
