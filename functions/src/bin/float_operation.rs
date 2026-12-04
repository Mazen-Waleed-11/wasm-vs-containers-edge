//! FunctionBench `float_operation`: sin/cos/sqrt over N values (light CPU).
fn main() {
    wvc_functions::run("float_operation", || {
        let n = 2_000_000u64;
        let mut acc = 0.0f64;
        for i in 0..n {
            let x = i as f64;
            acc += x.sin() + x.cos() + x.sqrt();
        }
        format!("{:.3}", acc)
    });
}
