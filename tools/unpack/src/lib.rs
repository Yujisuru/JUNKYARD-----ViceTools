//! Kraken data -> the bytes it was made from, for JUNKYARD's reader of Cyberpunk 2077 mods (junkyard/red.py).
//!
//! What it reads comes from the internet, so it must not trust a byte of it. The decoder, oozextract (MIT), is written in Rust without `unsafe`:
//! damaged data ends in an error or a panic, and never outside its own memory. A panic is caught here and becomes an error as well.
//!
//! Built by build.py in this folder; the libraries lie in junkyard/native.

use std::panic::{catch_unwind, AssertUnwindSafe};

/// The number of bytes written to `to`, or -1.
///
/// # Safety
/// `from` must hold `packed` bytes and `to` have room for `size`, as JUNKYARD's own caller sees to.
#[no_mangle]
pub unsafe extern "C" fn junkyard_unpack(from: *const u8, packed: usize, to: *mut u8, size: usize) -> i64 {
    if from.is_null() || to.is_null() || packed == 0 || size == 0 || size > 1 << 30 || packed > 1 << 30 {
        return -1;
    }
    let from = unsafe { std::slice::from_raw_parts(from, packed) };
    let to = unsafe { std::slice::from_raw_parts_mut(to, size) };
    let done = catch_unwind(AssertUnwindSafe(|| oozextract::Extractor::new().read_from_slice(from, to)));
    match done {
        Ok(Ok(n)) => n as i64,
        _ => -1,
    }
}

/// Quiet: a panic's message would go to a console that the app doesn't have.
#[no_mangle]
pub extern "C" fn junkyard_unpack_quiet() {
    std::panic::set_hook(Box::new(|_| {}));
}
