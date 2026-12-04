//! SeBS `210.thumbnailer` / FunctionBench `image_processing`:
//! decode a 1280x720 JPEG, resize to 200x200, encode PNG (multimedia, file I/O).
use std::io::Cursor;
fn main() {
    wvc_functions::run("thumbnailer", || {
        let raw = wvc_functions::read_input("image.jpg");
        let img = image::load_from_memory(&raw).expect("decode jpeg");
        let thumb = img.thumbnail(200, 200);
        let mut out = Cursor::new(Vec::new());
        thumb.write_to(&mut out, image::ImageFormat::Png).expect("encode png");
        format!("{}", out.get_ref().len())
    });
}
