//! SeBS `110.dynamic-html`: render an HTML page with 10,000 random numbers (web/templating).
use std::fmt::Write;
fn main() {
    wvc_functions::run("dynamic_html", || {
        let mut rng = wvc_functions::Lcg::new(110);
        let n = 10_000;
        let mut html = String::with_capacity(n * 24);
        html.push_str("<!DOCTYPE html><html><head><title>Randomly generated data.</title></head><body>");
        html.push_str("<p>Welcome testname!</p><p>Data generated at: 2026-12-01</p><ul>");
        for _ in 0..n { let _ = write!(html, "<li>{}</li>", rng.below(1_000_000)); }
        html.push_str("</ul></body></html>");
        format!("{}", html.len())
    });
}
