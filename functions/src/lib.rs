//! Shared helpers for every benchmark function.
//! Each function prints exactly ONE JSON line on stdout:
//! {"fn":"matmul","exec_ms":12.3,"checksum":"...","cgroup_peak_kb":1234}
//! `exec_ms` is measured INSIDE the sandbox, so the harness can split
//! end-to-end time into  startup = e2e - exec.
use std::time::Instant;

/// Directory where input files live (same path in every sandbox: /data).
pub const DATA_DIR: &str = "/data";

/// Deterministic pseudo-random generator (no external crate, identical
/// sequence on native, Docker and Wasm => identical work everywhere).
pub struct Lcg(u64);
impl Lcg {
    pub fn new(seed: u64) -> Self { Lcg(seed ^ 0x9E37_79B9_7F4A_7C15) }
    pub fn next_u64(&mut self) -> u64 {
        self.0 = self.0.wrapping_mul(6364136223846793005).wrapping_add(1442695040888963407);
        let mut x = self.0;
        x ^= x >> 33; x = x.wrapping_mul(0xff51afd7ed558ccd); x ^= x >> 33;
        x
    }
    pub fn next_f64(&mut self) -> f64 { (self.next_u64() >> 11) as f64 / (1u64 << 53) as f64 }
    pub fn below(&mut self, n: u64) -> u64 { self.next_u64() % n }
}

/// Peak memory of the container's cgroup (only when WVC_CGROUP=1, i.e. in Docker).
fn cgroup_peak_kb() -> Option<u64> {
    if std::env::var("WVC_CGROUP").ok().as_deref() != Some("1") { return None; }
    // cgroup v2 (Amazon Linux 2023) first, cgroup v1 as fallback
    ["/sys/fs/cgroup/memory.peak", "/sys/fs/cgroup/memory/memory.max_usage_in_bytes"].iter()
        .find_map(|p| std::fs::read_to_string(p).ok())
        .and_then(|s| s.trim().parse::<u64>().ok()).map(|b| b / 1024)
}

/// Time `work`, then print the result line.
pub fn run<F: FnOnce() -> String>(name: &str, work: F) {
    let t0 = Instant::now();
    let checksum = work();
    let exec_ms = t0.elapsed().as_secs_f64() * 1000.0;
    let cg = match cgroup_peak_kb() { Some(v) => v.to_string(), None => "null".into() };
    println!("{{\"fn\":\"{}\",\"exec_ms\":{:.4},\"checksum\":\"{}\",\"cgroup_peak_kb\":{}}}",
             name, exec_ms, checksum, cg);
}

pub fn read_input(name: &str) -> Vec<u8> {
    let p = format!("{}/{}", DATA_DIR, name);
    std::fs::read(&p).unwrap_or_else(|e| panic!("cannot read {p}: {e} (did you run gen_inputs and mount /data?)"))
}
