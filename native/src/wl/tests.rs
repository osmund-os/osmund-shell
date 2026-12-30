//! The shell against a small compositor in the same process: what is asked for and shown, and what
//! typing, touching and plugging in a screen turn into.

use super::*;
use std::os::unix::net::UnixStream;
use wayland_protocols_wlr::layer_shell::v1::server::{zwlr_layer_shell_v1 as s_shell, zwlr_layer_surface_v1 as s_layer};
use wayland_server::{
    Client, DataInit, Dispatch as Serve, Display, DisplayHandle, GlobalDispatch, New, Resource, backend::GlobalId,
    protocol::{
        wl_buffer as s_buffer, wl_compositor as s_comp, wl_keyboard as s_kbd, wl_output as s_out, wl_region as s_region, wl_seat as s_seat,
        wl_shm as s_shm, wl_shm_pool as s_pool, wl_surface as s_surf, wl_touch as s_touch,
    },
};

const KEYS: &str = r#"xkb_keymap {
  xkb_keycodes { <a> = 38; <lfsh> = 50; };
  xkb_types { type "TWO_LEVEL" { modifiers = Shift; map[Shift] = Level2; }; };
  xkb_compat { };
  xkb_symbols { key <a> { type = "TWO_LEVEL", [ a, A ] }; };
};"#;

#[derive(Default)]
struct Server {
    surface: Option<s_surf::WlSurface>,
    layer: Option<s_layer::ZwlrLayerSurfaceV1>,
    keyboard: Option<s_kbd::WlKeyboard>,
    touch: Option<s_touch::WlTouch>,
    pool: Option<File>,
    attached: Option<s_buffer::WlBuffer>,
    shown: Vec<u32>,
    commits: u32,
    size: (u32, u32),
    gone: bool,
}

macro_rules! global {
    ($i:ty, $r:ident => $e:expr) => {
        impl GlobalDispatch<$i, ()> for Server {
            fn bind(_: &mut Self, _: &DisplayHandle, _: &Client, new: New<$i>, _: &(), init: &mut DataInit<'_, Self>) {
                let $r = init.init(new, ());
                $e;
            }
        }
    };
}
global!(s_comp::WlCompositor, _r => ());
global!(s_shell::ZwlrLayerShellV1, _r => ());
global!(s_shm::WlShm, r => r.format(s_shm::Format::Argb8888));
global!(s_seat::WlSeat, r => r.capabilities(s_seat::Capability::Keyboard | s_seat::Capability::Touch));
global!(s_out::WlOutput, r => {
    r.mode(s_out::Mode::Current, 1440, 3120, 120_000);
    r.scale(3);
    r.name("PHONE".into());
    r.done();
});

macro_rules! serve {
    ($i:ty, |$s:ident, $me:ident, $req:ident, $init:ident| $e:expr) => {
        impl Serve<$i, ()> for Server {
            fn request($s: &mut Self, _: &Client, $me: &$i, $req: <$i as Resource>::Request, _: &(), _: &DisplayHandle, $init: &mut DataInit<'_, Self>) { $e }
        }
    };
}
serve!(s_comp::WlCompositor, |s, _me, req, init| match req {
    s_comp::Request::CreateSurface { id } => s.surface = Some(init.init(id, ())),
    s_comp::Request::CreateRegion { id } => { init.init(id, ()); }
    _ => {}
});
serve!(s_region::WlRegion, |_s, _me, _req, _init| ());
serve!(s_out::WlOutput, |_s, _me, _req, _init| ());
serve!(s_kbd::WlKeyboard, |_s, _me, _req, _init| ());
serve!(s_touch::WlTouch, |_s, _me, _req, _init| ());
serve!(s_buffer::WlBuffer, |_s, _me, _req, _init| ());
serve!(s_shell::ZwlrLayerShellV1, |s, _me, req, init| if let s_shell::Request::GetLayerSurface { id, .. } = req { s.layer = Some(init.init(id, ())) });
serve!(s_layer::ZwlrLayerSurfaceV1, |s, me, req, _init| match req {
    s_layer::Request::SetSize { width, height } => {
        s.size = (width, height);
        me.configure(7, 480, 40);
    }
    s_layer::Request::Destroy => s.gone = true,
    _ => {}
});
serve!(s_shm::WlShm, |s, _me, req, init| if let s_shm::Request::CreatePool { id, fd, .. } = req {
    s.pool = Some(File::from(fd));
    init.init(id, ());
});
serve!(s_pool::WlShmPool, |_s, _me, req, init| if let s_pool::Request::CreateBuffer { id, .. } = req { init.init(id, ()); });
serve!(s_surf::WlSurface, |s, _me, req, _init| match req {
    s_surf::Request::Attach { buffer, .. } => s.attached = buffer,
    s_surf::Request::Commit => if let (Some(b), Some(f)) = (s.attached.take(), &s.pool) {
        let mut px = [0u32; 4];
        f.read_exact_at(bytemuck::cast_slice_mut(&mut px), 0).unwrap();
        s.shown = px.to_vec();
        s.commits += 1;
        b.release();
    },
    _ => {}
});
serve!(s_seat::WlSeat, |s, _me, req, init| match req {
    s_seat::Request::GetKeyboard { id } => {
        let k = init.init(id, ());
        let f = memfd_create("keys", MemfdFlags::CLOEXEC).unwrap();
        let f = File::from(f);
        f.write_all_at(KEYS.as_bytes(), 0).unwrap();
        k.keymap(s_kbd::KeymapFormat::XkbV1, f.as_fd(), KEYS.len() as u32);
        s.keyboard = Some(k);
    }
    s_seat::Request::GetTouch { id } => s.touch = Some(init.init(id, ())),
    _ => {}
});

struct Both { display: Display<Server>, server: Server, ctx: u64 }

impl Both {
    /// Lets both sides say and hear everything there is; returns what the shell was told.
    fn settle(&mut self) -> Vec<(u32, u32, i32, i32, u32, u32)> {
        for _ in 0..5 {
            assert!(oss_before_sleep(self.ctx, 0) >= 0);
            self.display.dispatch_clients(&mut self.server).unwrap();
            self.display.flush_clients().unwrap();
            assert!(oss_read(self.ctx) >= 0);
        }
        let mut all = Vec::new();
        let mut e = OssEvent::default();
        while oss_poll_event(self.ctx, &mut e) == 1 { all.push((e.kind, e.surface_id, e.a, e.b, e.u0, e.u1)) }
        all
    }
}

/// `f` waits for answers, so the compositor runs beside it.
fn beside<T: Send>(display: &mut Display<Server>, server: &mut Server, f: impl FnOnce() -> T) -> T {
    let stop = AtomicBool::new(false);
    std::thread::scope(|s| {
        s.spawn(|| while !stop.load(Relaxed) {
            display.dispatch_clients(server).unwrap();
            display.flush_clients().unwrap();
            std::thread::sleep(Duration::from_millis(1));
        });
        let out = f();
        stop.store(true, Relaxed);
        out
    })
}

fn start() -> (Both, GlobalId) {
    let (ours, theirs) = UnixStream::pair().unwrap();
    let mut display = Display::<Server>::new().unwrap();
    let mut server = Server::default();
    let mut h = display.handle();
    h.create_global::<Server, s_comp::WlCompositor, ()>(4, ());
    h.create_global::<Server, s_shm::WlShm, ()>(1, ());
    h.create_global::<Server, s_seat::WlSeat, ()>(5, ());
    h.create_global::<Server, s_shell::ZwlrLayerShellV1, ()>(4, ());
    let screen = h.create_global::<Server, s_out::WlOutput, ()>(4, ());
    h.insert_client(theirs, Arc::new(())).unwrap();
    let ctx = beside(&mut display, &mut server, || create(Some(Connection::from_socket(ours).unwrap()), 0, 0));
    (Both { display, server, ctx }, screen)
}

fn panel(b: &mut Both) -> u32 {
    let ctx = b.ctx;
    beside(&mut b.display, &mut b.server, || oss_create_layer_surface(None, ctx, 0, 2, 13, 0, 40, 40, 0, 0, 0, 0, 1))
}

#[test]
fn a_panel_is_shown_and_removed() {
    let (mut b, _) = start();
    let mut name = [0u8; 16];
    let mut info = OssOutputInfo::default();
    assert_eq!(oss_output_info(name.as_mut_slice().into(), b.ctx, 0, &mut info), 0);
    assert_eq!((info.width, info.height, info.scale, &name[..info.name_len as usize]), (1440, 3120, 3, &b"PHONE"[..]));

    let id = panel(&mut b);
    assert_eq!(b.server.size, (0, 40));
    assert_eq!(b.settle(), [(CONFIGURE, id, 480, 40, 7, 0)]);
    for colour in [0xFF04_0B1C_u32, 0xFFC8_102E, 0xFF00_0001] {
        assert_eq!(oss_commit_frame(vec![colour; 480 * 40].as_slice().into(), b.ctx, id, 480, 40, 0, 0, 480, 40), 0);
        b.settle();
        assert_eq!(b.server.shown, [colour; 4]);
    }
    assert_eq!(b.server.commits, 3);
    // Shown and given back each time, so one picture was enough
    with(b.ctx, |c| assert_eq!(c.ui.surfaces[&id].pictures.len(), 1));
    oss_destroy_surface(b.ctx, id);
    b.settle();
    assert!(b.server.gone);
    oss_destroy(b.ctx);
}

#[test]
fn keys_are_read_with_the_compositors_map_and_repeat() {
    let (mut b, _) = start();
    let id = panel(&mut b);
    b.settle();
    let (k, s) = (b.server.keyboard.clone().unwrap(), b.server.surface.clone().unwrap());
    k.enter(1, &s, Vec::new());
    k.repeat_info(50, 20);
    k.key(2, 0, 30, s_kbd::KeyState::Pressed);
    k.key(3, 0, 30, s_kbd::KeyState::Released);
    k.modifiers(4, 1, 0, 0, 0);
    k.key(5, 0, 30, s_kbd::KeyState::Pressed);
    assert_eq!(b.settle(), [(KEY, id, 30, 1, 0x61, 97), (KEY, id, 30, 0, 0x61, 97), (KEY, id, 30, 1, 0x41, 65)]);
    let wait = oss_before_sleep(b.ctx, 1000);
    assert!((1..=21).contains(&wait), "{wait}");
    std::thread::sleep(Duration::from_millis(wait as u64));
    assert_eq!(b.settle()[0], (KEY, id, 30, 1, 0x41, 65));
    k.leave(6, &s);
    b.settle();
    assert_eq!(oss_before_sleep(b.ctx, 1000), 1000);
}

#[test]
fn a_finger_presses_and_a_cancelled_one_does_not() {
    let (mut b, _) = start();
    let id = panel(&mut b);
    b.settle();
    let (t, s) = (b.server.touch.clone().unwrap(), b.server.surface.clone().unwrap());
    t.down(1, 0, &s, 4, 30.0, 12.0);
    t.down(2, 0, &s, 5, 200.0, 12.0); // a second finger changes nothing
    t.motion(0, 4, 31.0, 13.0);
    t.motion(0, 4, 40.0, 20.0);
    t.up(3, 0, 4);
    t.frame();
    assert_eq!(b.settle(), [
        (POINTER_ENTER, id, 30, 12, 0, 0),
        (POINTER_BUTTON, id, 30, 12, BTN_LEFT, 1),
        (POINTER_MOTION, id, 40, 20, 0, 0),
        (POINTER_BUTTON, id, 40, 20, BTN_LEFT, 0),
        (POINTER_LEAVE, id, 0, 0, 0, 0),
    ]);
    t.down(4, 0, &s, 6, 30.0, 12.0);
    t.cancel();
    let e = b.settle();
    assert_eq!(e[2..4], [(POINTER_MOTION, id, NOWHERE, NOWHERE, 0, 0), (POINTER_BUTTON, id, NOWHERE, NOWHERE, BTN_LEFT, 0)]);
}

#[test]
fn screens_come_and_go() {
    let (mut b, first) = start();
    assert_eq!(b.settle(), []);
    let h = b.display.handle();
    h.create_global::<Server, s_out::WlOutput, ()>(4, ());
    assert_eq!(b.settle(), [(OUTPUT_ADDED, 0, 2, 0, 0, 0)]);
    assert_eq!(oss_output_count(b.ctx), 2);
    h.remove_global::<Server>(first);
    assert_eq!(b.settle(), [(OUTPUT_REMOVED, 0, 1, 0, 0, 0)]);
    assert_eq!(oss_output_count(b.ctx), 1);
}

#[test]
fn a_compositor_that_ends_is_noticed() {
    let (b, _) = start();
    let Both { display, server, ctx } = b;
    drop((display, server));
    assert!(oss_before_sleep(ctx, 0) < 0 || oss_read(ctx) < 0);
}

#[test]
fn without_a_compositor_everything_still_answers() {
    let ctx = create(None, 1440, 3120);
    assert_eq!((oss_fd(ctx), oss_output_count(ctx), oss_before_sleep(ctx, 250)), (-1, 1, 250));
    let id = oss_create_layer_surface(None, ctx, 0, 2, 13, 0, 40, 40, 0, 0, 0, 0, 1);
    assert_eq!(oss_commit_frame([0u32; 4].as_slice().into(), ctx, id, 2, 2, 0, 0, 2, 2), 0);
    assert_eq!(oss_commit_frame([0u32; 4].as_slice().into(), ctx, 99, 2, 2, 0, 0, 2, 2), -1);
    oss_destroy(ctx);
    assert_eq!(oss_output_count(ctx), 0);
}
