"""SHA-256 checksums for local input and output integrity.

The small embedded Python has no OpenSSL module. Use the system SHA-256
provider on Windows for large buffers and files, with hashlib as fallback.
"""
import hashlib
import os

_native = None


def _system_hasher():
    import ctypes as ct
    # LOAD_LIBRARY_SEARCH_SYSTEM32: never load DLLs from a card or mod folder.
    dll = ct.WinDLL("bcrypt.dll",winmode=0x800)
    ptr,word = ct.c_void_p,ct.c_uint32

    def bind(name,*types):
        function=getattr(dll,name)
        function.argtypes=types
        function.restype=ct.c_int32
        return function

    begin=bind("BCryptOpenAlgorithmProvider",ct.POINTER(ptr),ct.c_wchar_p,ct.c_wchar_p,word)
    close=bind("BCryptCloseAlgorithmProvider",ptr,word)
    create=bind("BCryptCreateHash",ptr,ct.POINTER(ptr),ptr,word,ptr,word,word)
    update=bind("BCryptHashData",ptr,ptr,word,word)
    finish=bind("BCryptFinishHash",ptr,ptr,word,word)
    destroy=bind("BCryptDestroyHash",ptr)

    def check(status):
        if status<0:
            raise OSError("Windows SHA-256 provider unavailable")

    def checksum(blocks):
        provider,handle=ptr(),ptr()
        check(begin(ct.byref(provider),"SHA256",None,0))
        try:
            check(create(provider,ct.byref(handle),None,0,None,0,0))
            try:
                for data in blocks:
                    if not data:
                        continue
                    if not isinstance(data,(bytes,bytearray)) or len(data)>0xffffffff:
                        raise OSError("Unsupported checksum buffer")
                    address=ct.c_char_p(data) if isinstance(data,bytes) else ct.byref(ct.c_char.from_buffer(data))
                    check(update(handle,address,len(data),0))
                result=ct.create_string_buffer(32)
                check(finish(handle,result,32,0))
                return result.raw.hex()
            finally:
                destroy(handle)
        finally:
            close(provider,0)
    return checksum


if os.name=="nt" and hashlib.sha256.__module__!="_hashlib":
    try:
        candidate=_system_hasher()
        if candidate([b"KK\0",bytearray(b"zipmod")])==hashlib.sha256(b"KK\0zipmod").hexdigest():
            _native=candidate
    except (OSError,AttributeError):
        pass


def digest(data):
    if _native and isinstance(data,(bytes,bytearray)) and len(data)>=64*1024:
        try:
            return _native((data,))
        except OSError:
            pass
    return hashlib.sha256(data).hexdigest()


def file_digest(stream):
    if _native:
        start=stream.tell()
        try:
            return _native(iter(lambda:stream.read(1024*1024),b""))
        except OSError:
            stream.seek(start)
    return hashlib.file_digest(stream,"sha256").hexdigest()
