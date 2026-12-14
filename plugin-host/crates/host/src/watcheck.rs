//! Ват-чекер: печатает ПОЛНУЮ ошибку компиляции wasmtime для .wash/.wat.
//! cargo run --bin watcheck -- path/to/main.wash

fn main() {
    let path = match std::env::args().nth(1) {
        Some(p) => p,
        None => {
            eprintln!("usage: watcheck <file.wash|file.wat>");
            std::process::exit(2);
        }
    };
    let wat = match std::fs::read(&path) {
        Ok(bytes) => bytes,
        Err(e) => {
            eprintln!("read {path}: {e}");
            std::process::exit(1);
        }
    };
    let engine = wasmtime::Engine::default();
    match wasmtime::Module::new(&engine, &wat) {
        Ok(_) => println!("OK"),
        Err(e) => {
            println!("{e:#}");
            std::process::exit(1);
        }
    }
}
