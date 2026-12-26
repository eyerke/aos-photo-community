fn main() {
    if std::env::var("CARGO_CFG_TARGET_OS").as_deref() == Ok("macos") {
        println!("cargo:rerun-if-changed=src/photos.m");
        println!("cargo:rustc-link-lib=framework=Photos");
        cc::Build::new()
            .file("src/photos.m")
            .flag("-fobjc-arc")
            .flag("-fblocks")
            .compile("aos_photos");
    }
    tauri_build::build()
}
