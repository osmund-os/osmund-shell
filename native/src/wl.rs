//! The shell's side of Wayland: its panels, windows and lock screen, what is pointed at, touched
//! and typed, the screens and the open windows. Bloodlang does the waiting: it asks for the
//! descriptor, sleeps on it with everything else, and calls `oss_read` when something came in.

use kbvm::{Components, GroupIndex, Keycode, ModifierMask, lookup::LookupTable, xkb};
use rustix::fs::{MemfdFlags, ftruncate, memfd_create};
use safer_ffi::prelude::*;
use std::{
    cell::RefCell,
    collections::{BTreeMap, VecDeque},
    fs::File,
    os::{fd::{AsFd, AsRawFd}, unix::fs::FileExt},
    sync::{Arc, atomic::{AtomicBool, Ordering::Relaxed}},
    time::{Duration, Instant},
};
use wayland_client::{
    Connection, Dispatch, EventQueue, Proxy, QueueHandle, WEnum, backend::WaylandError, delegate_noop, event_created_child,
    protocol::{wl_buffer, wl_compositor, wl_keyboard, wl_output, wl_pointer, wl_region, wl_registry, wl_seat, wl_shm, wl_shm_pool, wl_surface, wl_touch},
};
use wayland_protocols::{
    ext::{
        foreign_toplevel_list::v1::client::{ext_foreign_toplevel_handle_v1 as handle, ext_foreign_toplevel_list_v1 as list},
        session_lock::v1::client::{ext_session_lock_manager_v1 as lock_mgr, ext_session_lock_surface_v1 as lock_surface, ext_session_lock_v1 as lock},
    },
    wp::cursor_shape::v1::client::{wp_cursor_shape_device_v1 as shape_dev, wp_cursor_shape_manager_v1 as shape_mgr},
    xdg::shell::client::{xdg_surface, xdg_toplevel, xdg_wm_base},
};
use wayland_protocols_wlr::layer_shell::v1::client::{zwlr_layer_shell_v1 as layer_shell, zwlr_layer_surface_v1 as layer};

const CONFIGURE: u32 = 1;
const CLOSED: u32 = 2;
const POINTER_ENTER: u32 = 3;
const POINTER_LEAVE: u32 = 4;
const POINTER_MOTION: u32 = 5;
const POINTER_BUTTON: u32 = 6;
const KEY: u32 = 7;
const OUTPUT_ADDED: u32 = 8;
const OUTPUT_REMOVED: u32 = 9;
const POINTER_AXIS: u32 = 10;
const SESSION_LOCKED: u32 = 11;
const SESSION_FINISHED: u32 = 12;
const BTN_LEFT: u32 = 0x110;
/// Where a cancelled touch goes: on nothing
const NOWHERE: i32 = -100_000;

#[derive_ReprC]
#[repr(C)]
#[derive(Clone, Copy, Default)]
pub struct OssEvent {
    kind: u32,
    surface_id: u32,
    a: i32,
    b: i32,
    u0: u32,
    u1: u32,
    time_ms: u64,
}

#[derive_ReprC]
#[repr(C)]
#[derive(Clone, Copy, Default)]
pub struct OssOutputInfo {
    id: u32,
    x: i32,
    y: i32,
    width: i32,
    height: i32,
    scale: i32,
    name_len: u32,
}

struct Output { id: u32, global: u32, wl: Option<wl_output::WlOutput>, x: i32, y: i32, width: i32, height: i32, scale: i32, name: String, told: bool }

enum Role {
    /// Without a compositor, or before the lock is granted
    None,
    Layer(layer::ZwlrLayerSurfaceV1),
    Window(xdg_surface::XdgSurface, xdg_toplevel::XdgToplevel),
    Lock(lock_surface::ExtSessionLockSurfaceV1),
}

struct Picture { file: File, pool: wl_shm_pool::WlShmPool, buffer: wl_buffer::WlBuffer, width: i32, height: i32, busy: Arc<AtomicBool> }

impl Drop for Picture {
    fn drop(&mut self) {
        self.buffer.destroy();
        self.pool.destroy();
    }
}

struct Surface { wl: Option<wl_surface::WlSurface>, role: Role, width: i32, height: i32, pictures: Vec<Picture> }

struct Held { key: u32, next: Instant }

#[derive(Default)]
struct Ui {
    compositor: Option<wl_compositor::WlCompositor>,
    shm: Option<wl_shm::WlShm>,
    seat: Option<wl_seat::WlSeat>,
    pointer: Option<wl_pointer::WlPointer>,
    keyboard: Option<wl_keyboard::WlKeyboard>,
    touch: Option<wl_touch::WlTouch>,
    layer_shell: Option<layer_shell::ZwlrLayerShellV1>,
    wm_base: Option<xdg_wm_base::XdgWmBase>,
    lock_mgr: Option<lock_mgr::ExtSessionLockManagerV1>,
    lock: Option<lock::ExtSessionLockV1>,
    shape_mgr: Option<shape_mgr::WpCursorShapeManagerV1>,
    shape_dev: Option<shape_dev::WpCursorShapeDeviceV1>,
    list: Option<list::ExtForeignToplevelListV1>,
    windows: Vec<(handle::ExtForeignToplevelHandleV1, String)>,
    outputs: Vec<Output>,
    next_output: u32,
    surfaces: BTreeMap<u32, Surface>,
    next_surface: u32,
    pointer_on: u32,
    pointer_at: (i32, i32),
    enter_serial: u32,
    keyboard_on: u32,
    keys: Option<LookupTable>,
    mods: Components,
    repeat: (Duration, Duration),
    held: Option<Held>,
    finger: Option<(i32, u32)>,
    events: VecDeque<OssEvent>,
}

struct Ctx { conn: Option<(Connection, EventQueue<Ui>)>, ui: Ui }

thread_local!(static ALL: RefCell<(u64, BTreeMap<u64, Ctx>)> = RefCell::default());

fn with<T: Default>(ctx: u64, f: impl FnOnce(&mut Ctx) -> T) -> T {
    ALL.with_borrow_mut(|a| a.1.get_mut(&ctx).map(f).unwrap_or_default())
}

fn text(b: &Option<c_slice::Ref<'_, u8>>) -> String {
    b.as_ref().map_or_else(String::new, |b| String::from_utf8_lossy(b.as_slice()).into_owned())
}

fn now_ms() -> u64 {
    let t = rustix::time::clock_gettime(rustix::time::ClockId::Monotonic);
    t.tv_sec as u64 * 1000 + t.tv_nsec as u64 / 1_000_000
}

impl Ui {
    fn tell(&mut self, kind: u32, surface_id: u32, a: i32, b: i32, u0: u32, u1: u32) {
        let e = OssEvent { kind, surface_id, a, b, u0, u1, time_ms: now_ms() };
        // Only where the pointer ended up matters
        if kind == POINTER_MOTION && let Some(last) = self.events.back_mut() && last.kind == kind && last.surface_id == surface_id {
            *last = e;
            return;
        }
        self.events.push_back(e);
    }

    fn id_of(&self, s: &wl_surface::WlSurface) -> u32 {
        self.surfaces.iter().find(|(_, x)| x.wl.as_ref() == Some(s)).map_or(0, |(id, _)| *id)
    }

    fn resized(&mut self, id: u32, w: i32, h: i32, serial: u32) {
        let Some(s) = self.surfaces.get_mut(&id) else { return };
        if w > 0 { s.width = w }
        if h > 0 { s.height = h }
        let (w, h) = (s.width, s.height);
        self.tell(CONFIGURE, id, w, h, serial, 0);
    }

    fn key(&mut self, key: u32, down: bool) {
        let (mut sym, mut letter) = (0, 0);
        if let Some(k) = &self.keys
            && let Some(p) = k.lookup(self.mods.group, self.mods.mods, Keycode::from_evdev(key)).into_iter().next()
        {
            sym = p.keysym().0;
            letter = p.char().map_or(0, |c| c as u32);
        }
        self.tell(KEY, self.keyboard_on, key as i32, down as i32, sym, letter);
    }

    fn repeat_due(&mut self) {
        let now = Instant::now();
        let Some(h) = &mut self.held else { return };
        if h.next > now { return }
        h.next = now + self.repeat.1;
        let key = h.key;
        self.key(key, true);
    }

    fn add_surface(&mut self, wl: Option<wl_surface::WlSurface>, role: Role, width: i32, height: i32) -> u32 {
        self.next_surface += 1;
        self.surfaces.insert(self.next_surface, Surface { wl, role, width, height, pictures: Vec::new() });
        self.next_surface
    }

    fn screen(&self, id: u32) -> Option<&wl_output::WlOutput> {
        self.outputs.iter().find(|o| o.id == id).and_then(|o| o.wl.as_ref())
    }

    fn add_screen(&mut self, global: u32, wl: Option<wl_output::WlOutput>, width: i32, height: i32, name: Option<&str>) {
        self.next_output += 1;
        let id = self.next_output;
        let name = name.map_or_else(|| format!("WL-{id}"), Into::into);
        self.outputs.push(Output { id, global, wl, x: 0, y: 0, width, height, scale: 1, name, told: false });
    }
}

impl Dispatch<wl_registry::WlRegistry, ()> for Ui {
    fn event(ui: &mut Self, reg: &wl_registry::WlRegistry, ev: wl_registry::Event, _: &(), _: &Connection, q: &QueueHandle<Self>) {
        match ev {
            wl_registry::Event::Global { name, interface, version } => match interface.as_str() {
                "wl_compositor" => ui.compositor = Some(reg.bind(name, version.min(4), q, ())),
                "wl_shm" => ui.shm = Some(reg.bind(name, 1, q, ())),
                "wl_seat" if ui.seat.is_none() => ui.seat = Some(reg.bind(name, version.min(5), q, ())),
                "wl_output" => {
                    let o = reg.bind(name, version.min(4), q, name);
                    ui.add_screen(name, Some(o), 1920, 1080, None);
                }
                "zwlr_layer_shell_v1" => ui.layer_shell = Some(reg.bind(name, version.min(4), q, ())),
                "xdg_wm_base" => ui.wm_base = Some(reg.bind(name, version.min(2), q, ())),
                "ext_session_lock_manager_v1" => ui.lock_mgr = Some(reg.bind(name, 1, q, ())),
                "wp_cursor_shape_manager_v1" => ui.shape_mgr = Some(reg.bind(name, 1, q, ())),
                "ext_foreign_toplevel_list_v1" if ui.list.is_none() => ui.list = Some(reg.bind(name, 1, q, ())),
                _ => {}
            },
            wl_registry::Event::GlobalRemove { name } => {
                if let Some(i) = ui.outputs.iter().position(|o| o.global == name && o.wl.is_some()) {
                    let o = ui.outputs.remove(i);
                    if let Some(w) = o.wl && w.version() >= 3 { w.release() }
                    ui.tell(OUTPUT_REMOVED, 0, o.id as i32, 0, 0, 0);
                }
            }
            _ => {}
        }
    }
}

impl Dispatch<wl_output::WlOutput, u32> for Ui {
    fn event(ui: &mut Self, _: &wl_output::WlOutput, ev: wl_output::Event, global: &u32, _: &Connection, _: &QueueHandle<Self>) {
        let Some(o) = ui.outputs.iter_mut().find(|o| o.global == *global) else { return };
        match ev {
            wl_output::Event::Geometry { x, y, .. } => (o.x, o.y) = (x, y),
            wl_output::Event::Mode { flags: WEnum::Value(f), width, height, .. } if f.contains(wl_output::Mode::Current) => (o.width, o.height) = (width, height),
            wl_output::Event::Scale { factor } => o.scale = factor.max(1),
            wl_output::Event::Name { name } => o.name = name,
            // Also sent when a screen turns or changes size
            wl_output::Event::Done => {
                o.told = true;
                let id = o.id as i32;
                ui.tell(OUTPUT_ADDED, 0, id, 0, 0, 0);
            }
            _ => {}
        }
    }
}

impl Dispatch<wl_seat::WlSeat, ()> for Ui {
    fn event(ui: &mut Self, seat: &wl_seat::WlSeat, ev: wl_seat::Event, _: &(), _: &Connection, q: &QueueHandle<Self>) {
        let wl_seat::Event::Capabilities { capabilities: WEnum::Value(c) } = ev else { return };
        if c.contains(wl_seat::Capability::Pointer) {
            if ui.pointer.is_none() { ui.pointer = Some(seat.get_pointer(q, ())) }
        } else if let Some(p) = ui.pointer.take() {
            if let Some(d) = ui.shape_dev.take() { d.destroy() }
            if p.version() >= 3 { p.release() }
        }
        if c.contains(wl_seat::Capability::Keyboard) {
            if ui.keyboard.is_none() { ui.keyboard = Some(seat.get_keyboard(q, ())) }
        } else if let Some(k) = ui.keyboard.take() {
            ui.held = None;
            if k.version() >= 3 { k.release() }
        }
        if c.contains(wl_seat::Capability::Touch) {
            if ui.touch.is_none() { ui.touch = Some(seat.get_touch(q, ())) }
        } else if let Some(t) = ui.touch.take() {
            if t.version() >= 3 { t.release() }
        }
    }
}

impl Dispatch<wl_pointer::WlPointer, ()> for Ui {
    fn event(ui: &mut Self, _: &wl_pointer::WlPointer, ev: wl_pointer::Event, _: &(), _: &Connection, _: &QueueHandle<Self>) {
        match ev {
            wl_pointer::Event::Enter { serial, surface, surface_x, surface_y } => {
                ui.enter_serial = serial;
                let id = ui.id_of(&surface);
                if id == 0 { return }
                ui.pointer_on = id;
                ui.pointer_at = (surface_x as i32, surface_y as i32);
                ui.tell(POINTER_ENTER, id, ui.pointer_at.0, ui.pointer_at.1, 0, 0);
            }
            wl_pointer::Event::Leave { surface, .. } => {
                let id = ui.id_of(&surface);
                let id = if id == 0 { ui.pointer_on } else { id };
                ui.pointer_on = 0;
                ui.tell(POINTER_LEAVE, id, 0, 0, 0, 0);
            }
            wl_pointer::Event::Motion { surface_x, surface_y, .. } => {
                ui.pointer_at = (surface_x as i32, surface_y as i32);
                ui.tell(POINTER_MOTION, ui.pointer_on, ui.pointer_at.0, ui.pointer_at.1, 0, 0);
            }
            wl_pointer::Event::Button { button, state, .. } => {
                let down = state == WEnum::Value(wl_pointer::ButtonState::Pressed);
                ui.tell(POINTER_BUTTON, ui.pointer_on, ui.pointer_at.0, ui.pointer_at.1, button, down as u32);
            }
            wl_pointer::Event::Axis { axis: WEnum::Value(axis), value, .. } => {
                ui.tell(POINTER_AXIS, ui.pointer_on, axis as i32, value as i32, 0, 0);
            }
            _ => {}
        }
    }
}

/// The first finger points and presses, like a mouse that is only there while it is down.
impl Dispatch<wl_touch::WlTouch, ()> for Ui {
    fn event(ui: &mut Self, _: &wl_touch::WlTouch, ev: wl_touch::Event, _: &(), _: &Connection, _: &QueueHandle<Self>) {
        match ev {
            wl_touch::Event::Down { surface, id, x, y, .. } if ui.finger.is_none() => {
                let on = ui.id_of(&surface);
                if on == 0 { return }
                ui.finger = Some((id, on));
                ui.pointer_at = (x as i32, y as i32);
                let (x, y) = ui.pointer_at;
                ui.tell(POINTER_ENTER, on, x, y, 0, 0);
                ui.tell(POINTER_BUTTON, on, x, y, BTN_LEFT, 1);
            }
            wl_touch::Event::Motion { id, x, y, .. } if ui.finger.is_some_and(|f| f.0 == id) => {
                ui.pointer_at = (x as i32, y as i32);
                let on = ui.finger.map_or(0, |f| f.1);
                ui.tell(POINTER_MOTION, on, ui.pointer_at.0, ui.pointer_at.1, 0, 0);
            }
            wl_touch::Event::Up { id, .. } if ui.finger.is_some_and(|f| f.0 == id) => {
                let on = ui.finger.take().map_or(0, |f| f.1);
                ui.tell(POINTER_BUTTON, on, ui.pointer_at.0, ui.pointer_at.1, BTN_LEFT, 0);
                ui.tell(POINTER_LEAVE, on, 0, 0, 0, 0);
            }
            wl_touch::Event::Cancel => if let Some((_, on)) = ui.finger.take() {
                ui.tell(POINTER_MOTION, on, NOWHERE, NOWHERE, 0, 0);
                ui.tell(POINTER_BUTTON, on, NOWHERE, NOWHERE, BTN_LEFT, 0);
                ui.tell(POINTER_LEAVE, on, 0, 0, 0, 0);
            },
            _ => {}
        }
    }
}

fn read_keys(file: File, size: usize) -> Option<LookupTable> {
    let mut map = vec![0; size];
    file.read_exact_at(&mut map, 0).ok()?;
    while map.last() == Some(&0) { map.pop(); }
    let mut b = xkb::Context::builder();
    b.enable_environment(false);
    let map = b.build().keymap_from_bytes(Vec::new(), None, &map).ok()?;
    Some(map.to_builder().build_lookup_table())
}

impl Dispatch<wl_keyboard::WlKeyboard, ()> for Ui {
    fn event(ui: &mut Self, _: &wl_keyboard::WlKeyboard, ev: wl_keyboard::Event, _: &(), _: &Connection, _: &QueueHandle<Self>) {
        match ev {
            wl_keyboard::Event::Keymap { format: WEnum::Value(wl_keyboard::KeymapFormat::XkbV1), fd, size } => {
                ui.keys = read_keys(File::from(fd), size as usize);
                ui.held = None;
            }
            wl_keyboard::Event::Enter { surface, .. } => ui.keyboard_on = ui.id_of(&surface),
            wl_keyboard::Event::Leave { .. } => {
                ui.keyboard_on = 0;
                ui.held = None;
            }
            wl_keyboard::Event::Key { key, state, .. } => {
                let down = state == WEnum::Value(wl_keyboard::KeyState::Pressed);
                if down && !ui.repeat.1.is_zero() && ui.keys.as_ref().is_some_and(|k| k.repeats(Keycode::from_evdev(key))) {
                    ui.held = Some(Held { key, next: Instant::now() + ui.repeat.0 });
                } else if !down && ui.held.as_ref().is_some_and(|h| h.key == key) {
                    ui.held = None;
                }
                ui.key(key, down);
            }
            wl_keyboard::Event::Modifiers { mods_depressed, mods_latched, mods_locked, group, .. } => {
                ui.mods.mods_pressed = ModifierMask(mods_depressed);
                ui.mods.mods_latched = ModifierMask(mods_latched);
                ui.mods.mods_locked = ModifierMask(mods_locked);
                ui.mods.group_locked = GroupIndex(group);
                ui.mods.update_effective();
            }
            wl_keyboard::Event::RepeatInfo { rate, delay } => {
                let every = if rate > 0 { Duration::from_secs(1) / rate as u32 } else { Duration::ZERO };
                ui.repeat = (Duration::from_millis(delay.max(0) as u64), every);
            }
            _ => {}
        }
    }
}

impl Dispatch<layer::ZwlrLayerSurfaceV1, u32> for Ui {
    fn event(ui: &mut Self, s: &layer::ZwlrLayerSurfaceV1, ev: layer::Event, id: &u32, _: &Connection, _: &QueueHandle<Self>) {
        match ev {
            layer::Event::Configure { serial, width, height } => {
                s.ack_configure(serial);
                ui.resized(*id, width as i32, height as i32, serial);
            }
            layer::Event::Closed => ui.tell(CLOSED, *id, 0, 0, 0, 0),
            _ => {}
        }
    }
}

impl Dispatch<xdg_surface::XdgSurface, u32> for Ui {
    fn event(ui: &mut Self, s: &xdg_surface::XdgSurface, ev: xdg_surface::Event, id: &u32, _: &Connection, _: &QueueHandle<Self>) {
        if let xdg_surface::Event::Configure { serial } = ev {
            s.ack_configure(serial);
            ui.resized(*id, 0, 0, serial);
        }
    }
}

impl Dispatch<xdg_toplevel::XdgToplevel, u32> for Ui {
    fn event(ui: &mut Self, _: &xdg_toplevel::XdgToplevel, ev: xdg_toplevel::Event, id: &u32, _: &Connection, _: &QueueHandle<Self>) {
        match ev {
            xdg_toplevel::Event::Configure { width, height, .. } => if let Some(s) = ui.surfaces.get_mut(id) {
                if width > 0 { s.width = width }
                if height > 0 { s.height = height }
            },
            xdg_toplevel::Event::Close => ui.tell(CLOSED, *id, 0, 0, 0, 0),
            _ => {}
        }
    }
}

impl Dispatch<xdg_wm_base::XdgWmBase, ()> for Ui {
    fn event(_: &mut Self, b: &xdg_wm_base::XdgWmBase, ev: xdg_wm_base::Event, _: &(), _: &Connection, _: &QueueHandle<Self>) {
        if let xdg_wm_base::Event::Ping { serial } = ev { b.pong(serial) }
    }
}

impl Dispatch<lock::ExtSessionLockV1, ()> for Ui {
    fn event(ui: &mut Self, _: &lock::ExtSessionLockV1, ev: lock::Event, _: &(), _: &Connection, _: &QueueHandle<Self>) {
        match ev {
            lock::Event::Locked => ui.tell(SESSION_LOCKED, 0, 1, 0, 0, 0),
            lock::Event::Finished => ui.tell(SESSION_FINISHED, 0, 0, 0, 0, 0),
            _ => {}
        }
    }
}

impl Dispatch<lock_surface::ExtSessionLockSurfaceV1, u32> for Ui {
    fn event(ui: &mut Self, s: &lock_surface::ExtSessionLockSurfaceV1, ev: lock_surface::Event, id: &u32, _: &Connection, _: &QueueHandle<Self>) {
        if let lock_surface::Event::Configure { serial, width, height } = ev {
            s.ack_configure(serial);
            ui.resized(*id, width as i32, height as i32, serial);
        }
    }
}

impl Dispatch<list::ExtForeignToplevelListV1, ()> for Ui {
    fn event(ui: &mut Self, _: &list::ExtForeignToplevelListV1, ev: list::Event, _: &(), _: &Connection, _: &QueueHandle<Self>) {
        if let list::Event::Toplevel { toplevel } = ev { ui.windows.push((toplevel, String::new())) }
    }
    event_created_child!(Ui, list::ExtForeignToplevelListV1, [list::EVT_TOPLEVEL_OPCODE => (handle::ExtForeignToplevelHandleV1, ())]);
}

impl Dispatch<handle::ExtForeignToplevelHandleV1, ()> for Ui {
    fn event(ui: &mut Self, h: &handle::ExtForeignToplevelHandleV1, ev: handle::Event, _: &(), _: &Connection, _: &QueueHandle<Self>) {
        match ev {
            handle::Event::Title { title } => if let Some(w) = ui.windows.iter_mut().find(|w| w.0 == *h) { w.1 = title },
            handle::Event::Closed => {
                ui.windows.retain(|w| w.0 != *h);
                h.destroy();
            }
            _ => {}
        }
    }
}

impl Dispatch<wl_buffer::WlBuffer, Arc<AtomicBool>> for Ui {
    fn event(_: &mut Self, _: &wl_buffer::WlBuffer, ev: wl_buffer::Event, busy: &Arc<AtomicBool>, _: &Connection, _: &QueueHandle<Self>) {
        if let wl_buffer::Event::Release = ev { busy.store(false, Relaxed) }
    }
}

// These say nothing the shell needs
delegate_noop!(Ui: ignore wl_compositor::WlCompositor);
delegate_noop!(Ui: ignore wl_surface::WlSurface);
delegate_noop!(Ui: ignore wl_region::WlRegion);
delegate_noop!(Ui: ignore wl_shm::WlShm);
delegate_noop!(Ui: ignore wl_shm_pool::WlShmPool);
delegate_noop!(Ui: ignore layer_shell::ZwlrLayerShellV1);
delegate_noop!(Ui: ignore lock_mgr::ExtSessionLockManagerV1);
delegate_noop!(Ui: ignore shape_mgr::WpCursorShapeManagerV1);
delegate_noop!(Ui: ignore shape_dev::WpCursorShapeDeviceV1);

impl Ctx {
    fn queue(&self) -> Option<QueueHandle<Ui>> { self.conn.as_ref().map(|c| c.1.handle()) }

    fn settle(&mut self) {
        if let Some((_, q)) = &mut self.conn { let _ = q.roundtrip(&mut self.ui); }
    }

    fn flush(&self) {
        if let Some((c, _)) = &self.conn { let _ = c.flush(); }
    }

    fn window(&mut self, title: &str, app: &str, w: i32, h: i32) -> u32 {
        let (w, h) = (if w > 0 { w } else { 640 }, if h > 0 { h } else { 400 });
        let (Some(q), Some(comp), Some(base)) = (self.queue(), self.ui.compositor.clone(), self.ui.wm_base.clone()) else {
            return self.ui.add_surface(None, Role::None, w, h);
        };
        let id = self.ui.next_surface + 1;
        let wl = comp.create_surface(&q, ());
        wl.set_opaque_region(None);
        let xs = base.get_xdg_surface(&wl, &q, id);
        let top = xs.get_toplevel(&q, id);
        if !title.is_empty() { top.set_title(title.into()) }
        if !app.is_empty() { top.set_app_id(app.into()) }
        wl.commit();
        self.ui.add_surface(Some(wl), Role::Window(xs, top), w, h);
        self.settle();
        id
    }

    /// A picture the compositor isn't reading any more, of the right size.
    fn free_picture(&mut self, id: u32, w: i32, h: i32) -> Option<usize> {
        let (q, shm) = (self.queue()?, self.ui.shm.clone()?);
        let s = self.ui.surfaces.get_mut(&id)?;
        s.pictures.retain(|p| p.width == w && p.height == h);
        if let Some(i) = s.pictures.iter().position(|p| !p.busy.load(Relaxed)) { return Some(i) }
        let size = w.checked_mul(h)?.checked_mul(4)?;
        let fd = memfd_create("osmund-shell", MemfdFlags::CLOEXEC).ok()?;
        ftruncate(&fd, size as u64).ok()?;
        let busy = Arc::new(AtomicBool::new(false));
        let pool = shm.create_pool(fd.as_fd(), size, &q, ());
        let buffer = pool.create_buffer(0, w, h, w * 4, wl_shm::Format::Argb8888, &q, busy.clone());
        s.pictures.push(Picture { file: File::from(fd), pool, buffer, width: w, height: h, busy });
        Some(s.pictures.len() - 1)
    }
}

#[ffi_export]
fn oss_create(headless: u32, w: i32, h: i32) -> u64 {
    create(if headless == 0 { Connection::connect_to_env().ok() } else { None }, w, h)
}

fn create(conn: Option<Connection>, w: i32, h: i32) -> u64 {
    let (w, h) = (if w > 0 { w } else { 1920 }, if h > 0 { h } else { 1080 });
    let mut c = Ctx { conn: None, ui: Ui { repeat: (Duration::from_millis(600), Duration::from_millis(40)), ..Default::default() } };
    if let Some(conn) = conn {
        let mut q = conn.new_event_queue();
        conn.display().get_registry(&q.handle(), ());
        if q.roundtrip(&mut c.ui).is_ok() && q.roundtrip(&mut c.ui).is_ok() { c.conn = Some((conn, q)) }
    }
    if c.conn.is_none() { c.ui = Ui::default() }
    if c.ui.outputs.is_empty() {
        let name = if c.conn.is_some() { "DEFAULT-1" } else { "HEADLESS-1" };
        c.ui.add_screen(0, None, w, h, Some(name));
    }
    c.ui.events.retain(|e| e.kind != OUTPUT_ADDED);
    ALL.with_borrow_mut(|a| {
        a.0 += 1;
        a.1.insert(a.0, c);
        a.0
    })
}

#[ffi_export]
fn oss_destroy(ctx: u64) {
    let ids = with(ctx, |c| c.ui.surfaces.keys().copied().collect::<Vec<_>>());
    for id in ids { oss_destroy_surface(ctx, id) }
    with(ctx, |c| c.flush());
    ALL.with_borrow_mut(|a| a.1.remove(&ctx));
}

/// The descriptor that turns readable when the compositor says something, -1 without one.
#[ffi_export]
fn oss_fd(ctx: u64) -> i32 {
    ALL.with_borrow(|a| a.1.get(&ctx).and_then(|c| c.conn.as_ref()).map_or(-1, |c| c.0.as_fd().as_raw_fd()))
}

/// To be called before sleeping: how long is fine, at most `timeout_ms`. 0 when there is something to
/// do already, -1 when the compositor is gone.
#[ffi_export]
fn oss_before_sleep(ctx: u64, timeout_ms: i32) -> i32 {
    with(ctx, |c| {
        let mut wait = timeout_ms.max(0);
        if let Some((conn, q)) = &mut c.conn {
            if q.dispatch_pending(&mut c.ui).is_err() { return -1 }
            match conn.flush() {
                Ok(()) => {}
                // It isn't reading: try again soon
                Err(WaylandError::Io(e)) if e.kind() == std::io::ErrorKind::WouldBlock => wait = wait.min(5),
                Err(_) => return -1,
            }
        }
        if !c.ui.events.is_empty() { return 0 }
        if let Some(h) = &c.ui.held {
            wait = wait.min(h.next.saturating_duration_since(Instant::now()).as_millis() as i32 + 1);
        }
        wait
    })
}

/// Takes in what came, without waiting. -1 when the compositor is gone.
#[ffi_export]
fn oss_read(ctx: u64) -> i32 {
    with(ctx, |c| {
        if let Some((conn, q)) = &mut c.conn {
            if let Some(g) = conn.prepare_read() {
                match g.read() {
                    Ok(_) => {}
                    Err(WaylandError::Io(e)) if e.kind() == std::io::ErrorKind::WouldBlock => {}
                    Err(_) => return -1,
                }
            }
            if q.dispatch_pending(&mut c.ui).is_err() { return -1 }
        }
        c.ui.repeat_due();
        c.ui.events.len() as i32
    })
}

#[ffi_export]
fn oss_poll_event(ctx: u64, out: &mut OssEvent) -> i32 {
    with(ctx, |c| c.ui.events.pop_front().map_or(0, |e| { *out = e; 1 }))
}

#[ffi_export]
fn oss_output_count(ctx: u64) -> u32 { with(ctx, |c| c.ui.outputs.len() as u32) }

#[ffi_export]
fn oss_output_info(mut name: c_slice::Mut<'_, u8>, ctx: u64, index: u32, info: &mut OssOutputInfo) -> i32 {
    let found = with(ctx, |c| c.ui.outputs.get(index as usize).map(|o| {
        let n = o.name.len().min(name.len());
        name[..n].copy_from_slice(&o.name.as_bytes()[..n]);
        *info = OssOutputInfo { id: o.id, x: o.x, y: o.y, width: o.width, height: o.height, scale: o.scale, name_len: n as u32 };
    }));
    if found.is_some() { 0 } else { -1 }
}

#[ffi_export]
fn oss_create_layer_surface(
    ns: Option<c_slice::Ref<'_, u8>>, ctx: u64, output: u32, layer: u32, anchors: u32, w: i32, h: i32, zone: i32,
    top: i32, right: i32, bottom: i32, left: i32, keys: u32,
) -> u32 {
    let ns = Some(text(&ns)).filter(|s| !s.is_empty()).unwrap_or_else(|| "osmund-shell".into());
    with(ctx, |c| {
        if c.conn.is_some() && c.ui.layer_shell.is_none() && c.ui.wm_base.is_some() { return c.window(&ns, "osmund-shell", w, h) }
        let size = (if w > 0 { w } else { 1920 }, if h > 0 { h } else { 24 });
        let (Some(q), Some(comp), Some(shell)) = (c.queue(), c.ui.compositor.clone(), c.ui.layer_shell.clone()) else {
            return c.ui.add_surface(None, Role::None, size.0, size.1);
        };
        let Ok(on) = layer_shell::Layer::try_from(layer) else { return 0 };
        let id = c.ui.next_surface + 1;
        let wl = comp.create_surface(&q, ());
        wl.set_opaque_region(None);
        let ls = shell.get_layer_surface(&wl, c.ui.screen(output), on, ns, &q, id);
        dress(&ls, anchors, w, h, zone, [top, right, bottom, left], keys);
        wl.commit();
        c.ui.add_surface(Some(wl), Role::Layer(ls), size.0, size.1);
        c.settle();
        id
    })
}

fn dress(s: &layer::ZwlrLayerSurfaceV1, anchors: u32, w: i32, h: i32, zone: i32, m: [i32; 4], keys: u32) {
    s.set_anchor(layer::Anchor::from_bits_truncate(anchors));
    s.set_size(w.max(0) as u32, h.max(0) as u32);
    s.set_exclusive_zone(zone);
    s.set_margin(m[0], m[1], m[2], m[3]);
    if let Ok(k) = layer::KeyboardInteractivity::try_from(keys) { s.set_keyboard_interactivity(k) }
}

#[ffi_export]
fn oss_create_toplevel_surface(title: Option<c_slice::Ref<'_, u8>>, app: Option<c_slice::Ref<'_, u8>>, ctx: u64, w: i32, h: i32) -> u32 {
    with(ctx, |c| c.window(&text(&title), &text(&app), w, h))
}

#[ffi_export]
fn oss_destroy_surface(ctx: u64, id: u32) {
    with(ctx, |c| {
        let Some(s) = c.ui.surfaces.remove(&id) else { return };
        match s.role {
            Role::Layer(l) => l.destroy(),
            Role::Window(x, t) => { t.destroy(); x.destroy() }
            Role::Lock(l) => l.destroy(),
            Role::None => {}
        }
        if let Some(w) = s.wl { w.destroy() }
        if c.ui.pointer_on == id { c.ui.pointer_on = 0 }
        if c.ui.finger.is_some_and(|f| f.1 == id) { c.ui.finger = None }
        if c.ui.keyboard_on == id { c.ui.keyboard_on = 0; c.ui.held = None }
    })
}

#[ffi_export]
fn oss_update_layer_props(margins: Option<c_slice::Ref<'_, i32>>, ctx: u64, id: u32, layer: u32, anchors: u32, w: i32, h: i32, zone: i32, keys: u32) {
    with(ctx, |c| {
        let Some(s) = c.ui.surfaces.get_mut(&id) else { return };
        let Role::Layer(l) = &s.role else { return };
        if w > 0 { s.width = w }
        if h > 0 { s.height = h }
        if l.version() >= 2 && let Ok(on) = layer_shell::Layer::try_from(layer) { l.set_layer(on) }
        let m = margins.as_ref().and_then(|m| m.as_slice().first_chunk().copied()).unwrap_or_default();
        dress(l, anchors, w, h, zone, m, keys);
        if let Some(w) = &s.wl { w.commit() }
    })
}

/// Where the surface takes the pointer. Nothing given and not `passthrough`: everywhere.
#[ffi_export]
fn oss_set_input_region(rects: Option<c_slice::Ref<'_, i32>>, ctx: u64, id: u32, passthrough: u32) {
    with(ctx, |c| {
        let (Some(q), Some(comp)) = (c.queue(), &c.ui.compositor) else { return };
        let Some(wl) = c.ui.surfaces.get(&id).and_then(|s| s.wl.as_ref()) else { return };
        let rects = rects.as_ref().map_or(&[][..], |r| r.as_slice());
        if passthrough == 0 && rects.is_empty() { return wl.set_input_region(None) }
        let r = comp.create_region(&q, ());
        for x in rects.chunks_exact(4) { r.add(x[0], x[1], x[2], x[3]) }
        wl.set_input_region(Some(&r));
        r.destroy();
    })
}

#[ffi_export]
fn oss_commit_frame(pixels: c_slice::Ref<'_, u32>, ctx: u64, id: u32, w: i32, h: i32, dx: i32, dy: i32, dw: i32, dh: i32) -> i32 {
    with(ctx, |c| {
        if w <= 0 || h <= 0 { return -1 }
        match c.ui.surfaces.get(&id) {
            None => return -1,
            Some(s) if s.wl.is_none() => return 0,
            _ => {}
        }
        let Some(i) = c.free_picture(id, w, h) else { return -1 };
        let Some(Surface { wl: Some(wl), pictures, .. }) = c.ui.surfaces.get(&id) else { return -1 };
        let p = &pictures[i];
        let n = pixels.len().min(w as usize * h as usize);
        if p.file.write_all_at(bytemuck::cast_slice(&pixels[..n]), 0).is_err() { return -1 }
        p.busy.store(true, Relaxed);
        wl.set_opaque_region(None);
        wl.attach(Some(&p.buffer), 0, 0);
        if dw > 0 && dh > 0 { wl.damage_buffer(dx, dy, dw, dh) } else { wl.damage_buffer(0, 0, w, h) }
        wl.commit();
        c.flush();
        0
    })
}

#[ffi_export]
fn oss_session_lock(ctx: u64) -> i32 {
    with(ctx, |c| {
        let Some(q) = c.queue() else {
            c.ui.tell(SESSION_LOCKED, 0, 1, 0, 0, 0);
            return 1;
        };
        let (Some(m), None) = (&c.ui.lock_mgr, &c.ui.lock) else { return 0 };
        c.ui.lock = Some(m.lock(&q, ()));
        c.flush();
        1
    })
}

#[ffi_export]
fn oss_session_unlock(ctx: u64) {
    with(ctx, |c| {
        if let Some(l) = c.ui.lock.take() {
            l.unlock_and_destroy();
            c.flush();
        }
    })
}

#[ffi_export]
fn oss_create_lock_surface(ctx: u64, output: u32, w: i32, h: i32) -> u32 {
    with(ctx, |c| {
        let (w, h) = (if w > 0 { w } else { 1920 }, if h > 0 { h } else { 1080 });
        let first = c.ui.outputs.first().map_or(0, |o| o.id);
        let screen = c.ui.screen(if output == 0 { first } else { output }).cloned();
        let (Some(q), Some(comp), Some(lock), Some(screen)) = (c.queue(), c.ui.compositor.clone(), c.ui.lock.clone(), screen) else {
            return c.ui.add_surface(None, Role::None, w, h);
        };
        let id = c.ui.next_surface + 1;
        let wl = comp.create_surface(&q, ());
        // Not committed before the first configure: the protocol forbids it
        let ls = lock.get_lock_surface(&wl, &screen, &q, id);
        c.ui.add_surface(Some(wl), Role::Lock(ls), w, h);
        c.settle();
        id
    })
}

#[ffi_export]
fn oss_set_cursor_shape(ctx: u64, shape: u32) {
    with(ctx, |c| {
        let (Some(q), Some(m), Some(p)) = (c.queue(), &c.ui.shape_mgr, &c.ui.pointer) else { return };
        let d = c.ui.shape_dev.get_or_insert_with(|| m.get_pointer(p, &q, ()));
        if let Ok(s) = shape_dev::Shape::try_from(shape) { d.set_shape(c.ui.enter_serial, s) }
    })
}

#[ffi_export]
fn oss_toplevel_count(ctx: u64) -> u32 { with(ctx, |c| c.ui.windows.len() as u32) }

#[ffi_export]
fn oss_toplevel_title(mut out: c_slice::Mut<'_, u8>, ctx: u64, index: u32) -> u32 {
    with(ctx, |c| c.ui.windows.get(index as usize).map_or(0, |w| {
        let n = w.1.len().min(out.len());
        out[..n].copy_from_slice(&w.1.as_bytes()[..n]);
        n as u32
    }))
}

#[cfg(test)]
mod tests;
