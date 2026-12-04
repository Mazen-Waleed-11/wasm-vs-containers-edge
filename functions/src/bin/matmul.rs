//! FunctionBench `matmul`: dense 384x384 f64 matrix multiplication (heavy CPU).
fn main() {
    wvc_functions::run("matmul", || {
        let n = 384usize;
        let mut rng = wvc_functions::Lcg::new(42);
        let a: Vec<f64> = (0..n * n).map(|_| rng.next_f64()).collect();
        let b: Vec<f64> = (0..n * n).map(|_| rng.next_f64()).collect();
        let mut c = vec![0.0f64; n * n];
        for i in 0..n {
            for k in 0..n {
                let aik = a[i * n + k];
                for j in 0..n { c[i * n + j] += aik * b[k * n + j]; }
            }
        }
        format!("{:.3}", c.iter().sum::<f64>())
    });
}
