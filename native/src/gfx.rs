//! Text is placed by HarfRust (HarfBuzz's rules, so the same as Qt), letters are drawn by Swash,
//! SVG by resvg and PNG by the png crate. A font is opened once and known by its number after that.

use harfrust::{Buffer, ShapeOptions, ShaperFont, font::Font as ShapeFont};
use resvg::{tiny_skia, usvg, usvg::fontdb};
use safer_ffi::prelude::*;
use std::{cell::RefCell, collections::HashMap, path::Path, process::Command, sync::Arc};
use swash::{
    FontRef,
    scale::{Render, ScaleContext, Source, StrikeWith, image::Content},
    zeno::{Format, Vector},
};

/// Bigger fonts (emoji, Chinese) stay on disk and are read where needed.
const KEEP_IN_MEMORY: u64 = 4 << 20;

struct Face {
    path: String,
    index: u32,
    data: Option<Arc<Vec<u8>>>,
    mapped: Option<fontdb::ID>,
    shaper: Option<ShapeFont>,
    pictures: bool,
    upem: f64,
    ascent: f64,
    descent: f64,
}

#[derive(Default)]
struct Gfx {
    faces: Vec<Face>,
    asked: HashMap<(String, i32, bool), i32>,
    letters: HashMap<(u32, i32), i32>,
    files: fontdb::Database,
    system: Option<fontdb::Database>,
    scaler: Option<ScaleContext>,
}

thread_local!(static GFX: RefCell<Gfx> = RefCell::default());

impl Face {
    fn with_data<T>(&self, files: &fontdb::Database, f: impl FnOnce(&[u8]) -> T) -> Option<T> {
        match (&self.data, self.mapped) {
            (Some(d), _) => Some(f(d)),
            (None, Some(id)) => files.with_face_data(id, |d, _| f(d)),
            _ => None,
        }
    }

    fn has(&self, files: &fontdb::Database, c: char) -> bool {
        self.with_data(files, |d| FontRef::from_index(d, self.index as usize).is_some_and(|f| f.charmap().map(c) != 0)).unwrap_or(false)
    }
}

/// Fontconfig's own numbers for a CSS weight.
fn fc_weight(w: i32) -> i32 {
    match w {
        800.. => 205,
        700.. => 200,
        600.. => 180,
        500.. => 100,
        400.. => 80,
        300.. => 50,
        _ => 0,
    }
}

impl Gfx {
    fn open_file(&mut self, path: &str, index: u32) -> i32 {
        if let Some(i) = self.faces.iter().position(|f| f.index == index && f.path == path) {
            return i as i32;
        }
        let Ok(meta) = std::fs::metadata(path) else { return -1 };
        let mut face = Face {
            path: path.into(), index, data: None, mapped: None, shaper: None,
            pictures: false, upem: 1000.0, ascent: 0.0, descent: 0.0,
        };
        if meta.len() <= KEEP_IN_MEMORY {
            let Ok(d) = std::fs::read(path) else { return -1 };
            face.data = Some(Arc::new(d));
        } else {
            if self.files.load_font_file(path).is_err() { return -1 }
            face.mapped = self.files.faces()
                .find(|f| f.index == index && matches!(&f.source, fontdb::Source::File(p) | fontdb::Source::SharedFile(p, _) if p == Path::new(path)))
                .map(|f| f.id);
        }
        let read = face.with_data(&self.files, |d| {
            let f = FontRef::from_index(d, index as usize)?;
            let m = f.metrics(&[]);
            let table = |t: &[u8; 4]| f.table(swash::tag_from_bytes(t)).is_some();
            Some((m.units_per_em as f64, m.ascent as f64, m.descent as f64, table(b"CBDT") || table(b"sbix")))
        });
        let Some(Some((upem, ascent, descent, pictures))) = read else { return -1 };
        (face.upem, face.ascent, face.descent, face.pictures) = (upem.max(1.0), ascent, descent.abs(), pictures);
        self.faces.push(face);
        self.faces.len() as i32 - 1
    }

    /// The font Fontconfig picks, so text looks the same as in every other program. `letter`: one
    /// that has it, whatever the family.
    fn find(&mut self, family: &str, weight: i32, italic: bool, letter: Option<char>) -> i32 {
        let mut ask = String::new();
        for c in family.chars() {
            if matches!(c, '\\' | '-' | ':' | ',') { ask.push('\\') }
            ask.push(c);
        }
        ask += &format!(":weight={}:slant={}:scalable=true", fc_weight(weight), if italic { 100 } else { 0 });
        if let Some(c) = letter { ask += &format!(":charset={:x}", c as u32) }
        if let Ok(out) = Command::new("fc-match").args(["-f", "%{index}\n%{file}", "--", &ask]).output()
            && out.status.success()
            && let Ok(text) = String::from_utf8(out.stdout)
            && let Some((index, file)) = text.split_once('\n')
        {
            // Above 16 bits: a named instance of a variable font
            let id = self.open_file(file.trim_end(), index.parse::<u32>().unwrap_or(0) & 0xffff);
            if id >= 0 { return id }
        }
        self.find_without_fontconfig(family, weight, italic, letter)
    }

    fn find_without_fontconfig(&mut self, family: &str, weight: i32, italic: bool, letter: Option<char>) -> i32 {
        let db = self.system.get_or_insert_with(|| {
            let mut db = fontdb::Database::new();
            db.load_system_fonts();
            db
        });
        let query = fontdb::Query {
            families: &[fontdb::Family::Name(family), fontdb::Family::SansSerif],
            weight: fontdb::Weight(weight.clamp(1, 1000) as u16),
            style: if italic { fontdb::Style::Italic } else { fontdb::Style::Normal },
            ..Default::default()
        };
        let has = |id: fontdb::ID| letter.is_none_or(|c| {
            db.with_face_data(id, |d, i| FontRef::from_index(d, i as usize).is_some_and(|f| f.charmap().map(c) != 0)).unwrap_or(false)
        });
        let hit = db.query(&query).filter(|id| has(*id)).or_else(|| db.faces().map(|f| f.id).find(|id| has(*id)));
        let place = hit.and_then(|id| db.face(id)).and_then(|f| match &f.source {
            fontdb::Source::File(p) | fontdb::Source::SharedFile(p, _) => Some((p.to_string_lossy().into_owned(), f.index)),
            _ => None,
        });
        place.map_or(-1, |(p, i)| self.open_file(&p, i))
    }

    fn open(&mut self, family: &str, weight: i32, italic: bool) -> i32 {
        let family = if family.is_empty() { "sans-serif" } else { family };
        let key = (family.to_string(), weight, italic);
        if let Some(id) = self.asked.get(&key) { return *id }
        // OSmund's own two fonts are opened where Ubuntu puts them, without asking around
        let w = match weight {
            800.. => "ExtraBold", 700.. => "Bold", 600.. => "SemiBold", 500.. => "Medium", 400.. => "Regular", _ => "Light",
        };
        let mut id = match family {
            "Inter" if !italic => self.open_file(&format!("/usr/share/fonts/opentype/inter/Inter-{w}.otf"), 0),
            "JetBrains Mono" if !italic => self.open_file(&format!("/usr/share/fonts/truetype/jetbrains-mono/JetBrainsMono-{w}.ttf"), 0),
            _ => -1,
        };
        if id < 0 { id = self.find(family, weight, italic, None) }
        self.asked.insert(key, id);
        id
    }

    fn for_letter(&mut self, font: i32, weight: i32, c: char) -> i32 {
        if self.faces[font as usize].has(&self.files, c) { return font }
        if let Some(f) = self.letters.get(&(c as u32, weight)) { return if *f < 0 { font } else { *f } }
        let mut id = self.find("sans-serif", weight, false, Some(c));
        if id >= 0 && !self.faces[id as usize].has(&self.files, c) { id = -1 }
        self.letters.insert((c as u32, weight), id);
        if id < 0 { font } else { id }
    }

    /// One stretch of text in one font: glyph, x, y and the pen after it, in 1/64 px.
    fn place(&mut self, font: i32, px: i32, before: &str, text: &str, after: &str, mut each: impl FnMut(u32, i32, i32)) -> i32 {
        let face = &mut self.faces[font as usize];
        if face.shaper.is_none() && let Some(d) = &face.data {
            face.shaper = ShapeFont::new(d.as_ref().clone(), face.index);
        }
        // A big font is read for this one stretch and given back: the result is kept by the caller
        let brief = if face.shaper.is_none() {
            face.with_data(&self.files, |d| ShapeFont::new(d.to_vec(), face.index)).flatten()
        } else { None };
        let Some(font) = face.shaper.as_ref().or(brief.as_ref()) else { return 0 };
        let shaper = ShaperFont::new(font).with_scale(px * 64);
        let mut b = Buffer::new();
        b.set_pre_context(before);
        b.push_str(text);
        b.set_post_context(after);
        b.guess_segment_properties();
        if harfrust::shape(&shaper, &mut b, ShapeOptions::new()).is_err() { return 0 }
        let mut pen = 0;
        for (g, p) in b.glyph_infos().iter().zip(b.glyph_positions()) {
            each(g.glyph_id, pen + p.x_offset, p.y_offset);
            pen += p.x_advance;
        }
        pen
    }
}

/// Stays in the font of the letter before it.
fn joins_last(c: char) -> bool {
    matches!(c as u32, 0x200D | 0xFE00..=0xFE0F | 0x300..=0x36F | 0x1F3FB..=0x1F3FF)
}

fn text(b: &Option<c_slice::Ref<'_, u8>>) -> String {
    b.as_ref().map_or_else(String::new, |b| String::from_utf8_lossy(b.as_slice()).into_owned())
}

#[ffi_export]
fn oss_gfx_font_open(family: Option<c_slice::Ref<'_, u8>>, weight: i32, italic: i32) -> i32 {
    GFX.with_borrow_mut(|g| g.open(&text(&family), weight, italic != 0))
}

/// `out`: 4 numbers a glyph (font, glyph, x, y), positions in 1/64 px. `metrics`: width (1/64 px),
/// height, ascent, descent. Returns the number of glyphs.
#[ffi_export]
fn oss_gfx_shape(utf8: Option<c_slice::Ref<'_, u8>>, mut out: c_slice::Mut<'_, i32>, mut metrics: c_slice::Mut<'_, i32>, font: i32, px: i32, weight: i32) -> i32 {
    let s = text(&utf8);
    GFX.with_borrow_mut(|g| {
        if font < 0 || font as usize >= g.faces.len() || px <= 0 || metrics.len() < 4 { return -1 }
        let base = &g.faces[font as usize];
        let up = px as f64 / base.upem;
        let ascent = (base.ascent * up + 0.5) as i32;
        let height = ((base.ascent + base.descent) * up - 1e-6).ceil() as i32;
        let (mut n, mut pen, mut start) = (0usize, 0, 0);
        while start < s.len() {
            let mut run = -1;
            let mut end = s.len();
            for (at, c) in s[start..].char_indices() {
                let f = if run >= 0 && joins_last(c) { run } else { g.for_letter(font, weight, c) };
                if run >= 0 && f != run { end = start + at; break }
                run = f;
            }
            let from = pen;
            pen += g.place(run, px, &s[..start], &s[start..end], &s[end..], |glyph, x, y| {
                if let Some(o) = out.get_mut(n * 4..n * 4 + 4) {
                    o.copy_from_slice(&[run, glyph as i32, from + x, y]);
                    n += 1;
                }
            });
            start = end;
        }
        metrics[..4].copy_from_slice(&[pen, height, ascent, height - ascent]);
        n as i32
    })
}

/// `sub`: quarter pixels to the right. `metrics`: width, height, left, top, colour (1: `out` holds
/// ARGB, 0: how much of each pixel is covered).
#[ffi_export]
fn oss_gfx_glyph(mut out: c_slice::Mut<'_, u32>, mut metrics: c_slice::Mut<'_, i32>, font: i32, px: i32, glyph: u32, sub: i32) -> i32 {
    GFX.with_borrow_mut(|g| {
        let Gfx { faces, files, scaler, .. } = g;
        let (Some(face), Ok(glyph)) = (usize::try_from(font).ok().and_then(|i| faces.get(i)), u16::try_from(glyph)) else { return 0 };
        if metrics.len() < 5 { return 0 }
        let ctx = scaler.get_or_insert_with(ScaleContext::new);
        let image = face.with_data(files, |d| {
            let mut s = ctx.builder(FontRef::from_index(d, face.index as usize)?).size(px as f32).hint(false).build();
            Render::new(&[Source::ColorOutline(0), Source::ColorBitmap(StrikeWith::BestFit), Source::Outline])
                .format(Format::Alpha)
                .offset(Vector::new(if face.pictures { 0.0 } else { sub as f32 / 4.0 }, 0.0))
                .render(&mut s, glyph)
        }).flatten();
        let Some(i) = image else { return 0 };
        let (w, h) = (i.placement.width as usize, i.placement.height as usize);
        if w * h > out.len() { return 0 }
        let colour = i.content == Content::Color;
        if colour {
            for (o, p) in out.iter_mut().zip(i.data.chunks_exact(4)) { *o = u32::from_be_bytes([p[3], p[0], p[1], p[2]]) }
        } else {
            for (o, p) in out.iter_mut().zip(&i.data) { *o = *p as u32 }
        }
        metrics[..5].copy_from_slice(&[w as i32, h as i32, i.placement.left, i.placement.top, colour as i32]);
        1
    })
}

fn png_pixels(path: &str, room: usize) -> Option<(Vec<u32>, i32, i32)> {
    let mut d = png::Decoder::new(std::io::BufReader::new(std::fs::File::open(path).ok()?));
    d.set_transformations(png::Transformations::normalize_to_color8() | png::Transformations::ALPHA);
    let mut r = d.read_info().ok()?;
    let (w, h) = (r.info().width as usize, r.info().height as usize);
    if w == 0 || h == 0 || w.checked_mul(h)? > room { return None }
    let mut buf = vec![0; r.output_buffer_size()?];
    let info = r.next_frame(&mut buf).ok()?;
    let px = match info.color_type {
        png::ColorType::GrayscaleAlpha => buf.chunks_exact(2).map(|p| u32::from_be_bytes([p[1], p[0], p[0], p[0]])).collect(),
        png::ColorType::Rgba => buf.chunks_exact(4).map(|p| u32::from_be_bytes([p[3], p[0], p[1], p[2]])).collect(),
        _ => return None,
    };
    Some((px, w as i32, h as i32))
}

#[ffi_export]
fn oss_gfx_load_png(path: Option<c_slice::Ref<'_, u8>>, mut out: c_slice::Mut<'_, u32>, mut dims: c_slice::Mut<'_, i32>) -> u32 {
    let Some((px, w, h)) = png_pixels(&text(&path), out.len()) else { return 0 };
    if dims.len() < 2 { return 0 }
    out[..px.len()].copy_from_slice(&px);
    dims[..2].copy_from_slice(&[w, h]);
    px.len() as u32
}

fn svg_pixels(path: &str, w: u32, h: u32) -> Option<tiny_skia::Pixmap> {
    let data = std::fs::read(path).ok()?;
    let opt = usvg::Options { resources_dir: Path::new(path).parent().map(Into::into), ..Default::default() };
    // Looks for fonts only when the picture has text in it
    let fonts = usvg::FontdbResolver::system();
    let tree = usvg::Tree::from_data(&data, &opt, &usvg::Resolvers { font: &fonts, ..Default::default() }).ok()?;
    let mut map = tiny_skia::Pixmap::new(w, h)?;
    let (sw, sh) = (tree.size().width(), tree.size().height());
    let k = (w as f32 / sw).min(h as f32 / sh);
    let at = tiny_skia::Transform::from_scale(k, k).post_translate((w as f32 - sw * k) / 2.0, (h as f32 - sh * k) / 2.0);
    resvg::render(&tree, at, &mut map.as_mut());
    Some(map)
}

#[ffi_export]
fn oss_gfx_load_svg(path: Option<c_slice::Ref<'_, u8>>, mut out: c_slice::Mut<'_, u32>, w: i32, h: i32) -> u32 {
    if w < 1 || h < 1 || w as usize * h as usize > out.len() { return 0 }
    let Some(map) = svg_pixels(&text(&path), w as u32, h as u32) else { return 0 };
    for (o, p) in out.iter_mut().zip(map.pixels()) {
        let c = p.demultiply();
        *o = u32::from_be_bytes([c.alpha(), c.red(), c.green(), c.blue()]);
    }
    w as u32 * h as u32
}
