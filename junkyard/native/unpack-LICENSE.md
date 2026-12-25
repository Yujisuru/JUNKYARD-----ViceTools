The unpacker (unpack_win64.dll, libunpack_*) is part of JUNKYARD, GPL-3.0-or-later. Its source is in tools/unpack.

It is built around oozextract 0.5.8 (https://github.com/lvlvllvlvllvlvl/oozextract, MIT), a Rust port of ooz by Powzix
(https://github.com/powzix/ooz, GPL-3.0-or-later) by way of zao's fork, and it holds Rust's standard library and these libraries of its, all under
the MIT License (most of them under others as well, by choice):

- oozextract: Copyright (c) its authors
- bytemuck, safe_arch, wide: Copyright (c) 2019-2023 Daniel "Lokathor" Gee
- bytes: Copyright (c) 2018 Carl Lerche; slab: Copyright (c) 2019 Carl Lerche
- futures, futures-channel, futures-core, futures-executor, futures-io, futures-sink, futures-task, futures-util: Copyright (c) 2016 Alex Crichton, Copyright (c) 2017 The Tokio Authors
- log, the Rust standard library: Copyright (c) The Rust Project Developers
- memchr: Copyright (c) 2015 Andrew Gallant
- pin-project-lite: Copyright (c) Taiki Endo

MIT License

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
