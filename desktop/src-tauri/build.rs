fn main() {
    if std::env::var("TARGET").unwrap().ends_with("apple-darwin") {
        println!("cargo:rerun-if-changed=../../native/Bridge.m");
        cc::Build::new()
            .file("../../native/Bridge.m")
            .flag("-fobjc-arc")
            .compile("camera");
        for lib in [
            "Foundation",
            "CoreMediaIO",
            "SystemExtensions",
            "CoreMedia",
            "CoreVideo",
        ] {
            println!("cargo:rustc-link-lib=framework={lib}");
        }
    }
    tauri_build::build()
}
