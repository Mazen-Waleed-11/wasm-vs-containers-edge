//! FunctionBench `json_dumps_loads`: parse and re-serialise a ~2 MB JSON document (I/O + parsing).
fn main() {
    wvc_functions::run("json_serdes", || {
        let raw = wvc_functions::read_input("sample.json");
        let v: serde_json::Value = serde_json::from_slice(&raw).expect("valid json");
        let out = serde_json::to_string(&v).expect("serialise");
        format!("{}", out.len())
    });
}
