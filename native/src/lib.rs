//! What osmund-shell needs from outside Bloodlang: the Wayland connection, the keyboard map, fonts
//! and images. The compiler refuses `unsafe` in this crate; everything that needs it lives in
//! widely used libraries behind safe interfaces.
//!
//! Every function takes its lists first. A list is an address and a length, and while argument
//! registers last that is exactly how Bloodlang passes one, on x86-64 and arm64 Linux alike.
#![forbid(unsafe_code)]

pub mod gfx;
#[cfg(target_os = "linux")]
pub mod wl;
