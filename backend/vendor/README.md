`lib/libatomic.so.1` (from GCC's runtime, x86_64, needs glibc >= 2.14) is shipped because the
Node.js driver inside the `playwright` Python package needs it and Vercel's Python runtime does
not include it. It is only added to `LD_LIBRARY_PATH` when running on Vercel.
