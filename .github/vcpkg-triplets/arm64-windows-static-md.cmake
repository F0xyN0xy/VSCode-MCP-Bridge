# Static OpenSSL libraries for the native Windows ARM64 Python build.
# Keep the MSVC runtime dynamic to match the Python interpreter.
set(VCPKG_TARGET_ARCHITECTURE arm64)
set(VCPKG_CRT_LINKAGE dynamic)
set(VCPKG_LIBRARY_LINKAGE static)
