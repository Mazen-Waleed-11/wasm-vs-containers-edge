//! Generates the input dataset into a directory (default /data):
//!   image.jpg   1280x720 synthetic JPEG   (thumbnailer)
//!   sample.json ~2 MB nested JSON          (json_serdes)
//!   text.txt    ~4 MB pseudo-English text  (compression)
//! Deterministic (seeded) => every node gets byte-identical inputs.
use std::io::Write;
fn main() {
    let dir = std::env::args().nth(1).unwrap_or_else(|| "/data".into());
    std::fs::create_dir_all(&dir).unwrap();
    let mut rng = wvc_functions::Lcg::new(2026);

    // 1) image
    let (w, h) = (1280u32, 720u32);
    let img = image::RgbImage::from_fn(w, h, |x, y| {
        let r = ((x as f64 / w as f64) * 255.0) as u8;
        let g = ((y as f64 / h as f64) * 255.0) as u8;
        let b = (((x ^ y) % 256) as u8).wrapping_add((x / 7 % 13) as u8);
        image::Rgb([r, g, b])
    });
    img.save(format!("{dir}/image.jpg")).unwrap();

    // 2) json
    let mut s = String::from("{\"users\":[");
    for i in 0..12_000 {
        if i > 0 { s.push(','); }
        s.push_str(&format!(
            "{{\"id\":{i},\"name\":\"user{}\",\"score\":{:.4},\"active\":{},\"tags\":[\"edge\",\"wasm\",\"t{}\"],\"geo\":{{\"lat\":{:.5},\"lon\":{:.5}}}}}",
            rng.below(1_000_000), rng.next_f64() * 100.0, rng.below(2) == 1, rng.below(50),
            rng.next_f64() * 180.0 - 90.0, rng.next_f64() * 360.0 - 180.0));
    }
    s.push_str("]}");
    std::fs::write(format!("{dir}/sample.json"), &s).unwrap();

    // 3) text
    let words = ["cloud", "edge", "function", "container", "webassembly", "serverless", "latency",
                 "memory", "runtime", "cold", "start", "throughput", "isolation", "the", "a", "of",
                 "and", "to", "in", "is", "benchmark", "node", "request", "data"];
    let mut f = std::io::BufWriter::new(std::fs::File::create(format!("{dir}/text.txt")).unwrap());
    let mut written = 0usize;
    while written < 4 * 1024 * 1024 {
        let wd = words[rng.below(words.len() as u64) as usize];
        let sep = if rng.below(12) == 0 { ".\n" } else { " " };
        f.write_all(wd.as_bytes()).unwrap(); f.write_all(sep.as_bytes()).unwrap();
        written += wd.len() + sep.len();
    }
    println!("inputs written to {dir}");
}
