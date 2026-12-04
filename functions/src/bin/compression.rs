//! SeBS `311.compression`: gzip a ~4 MB text file (utility, file I/O + CPU).
use std::io::Write;
fn main() {
    wvc_functions::run("compression", || {
        let raw = wvc_functions::read_input("text.txt");
        let mut enc = flate2::write::GzEncoder::new(Vec::new(), flate2::Compression::default());
        enc.write_all(&raw).unwrap();
        let out = enc.finish().unwrap();
        format!("{}", out.len())
    });
}
