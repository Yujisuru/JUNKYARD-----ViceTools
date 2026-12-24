"""Which files of numpy, scipy, Pillow and mmh3 go into the downloads: not their tests and headers, and not the parts that nothing here
loads (found by running the programs and all tests, and looking at what Python had open)."""
SCIPY = {"stats", "io", "signal", "interpolate", "integrate", "odr", "misc", "fftpack", "differentiate", "datasets", "cluster", "optimize", "fft"}
NOT = ("PIL/_avif", "PIL/_imagingft.", "PIL/_imagingcms.", "PIL/_imagingtk.", "scipy/special/cython_special", "scipy/special/_test_internal", "scipy/_external/cobyqa/", "scipy/_external/pyprima/", "scipy/linalg/_decomp_interpolative.",
       "scipy/ndimage/_cytest", "scipy/ndimage/_ctest", "numpy/_core/_simd.", "numpy/_core/_multiarray_tests.", "numpy/_core/_rational_tests.", "numpy/_core/_umath_tests.", "numpy/_core/_operand_flag_tests.",
       "numpy/_core/_struct_ufunc_tests.")
LIBS = ("libavif", "libfreetype", "libharfbuzz", "libbrotli", "liblcms2", "libpng16")  # asked for only by the parts of Pillow left out above


def wanted(name: str) -> bool:
    """A file of a wheel, by its name in there."""
    bits = name.split("/")
    if name.endswith(("/", ".pyi", ".lib", ".a", ".h", ".pxd", ".pyx", ".c", ".f90")) or "tests" in bits or ".data/scripts" in name or bits[0] == "bin":
        return False
    if bits[0] == "scipy" and len(bits) > 2 and bits[1] in SCIPY:
        return False
    return not (name.startswith(NOT) or bits[-1].startswith(LIBS) and (".libs/" in name or ".dylibs/" in name))
