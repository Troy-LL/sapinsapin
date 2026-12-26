"""Complete-audio contract shared by the relay and physical device."""

import struct

SAMPLE_RATE = 24_000
MAX_WAV_BYTES = 64 * 1024 * 1024


def pcm_frames(wav: bytes) -> memoryview:
    """Walk the whole RIFF, including ancillary chunks; never trust a decoder's frame count."""
    invalid = "Boses returned an invalid or incomplete WAV."
    if (len(wav) < 12 or wav[:4] != b"RIFF" or wav[8:12] != b"WAVE"
            or struct.unpack_from("<I", wav, 4)[0] != len(wav) - 8):
        raise ValueError(invalid)
    pos = 12
    have_fmt = False
    frames = None
    while pos < len(wav):
        if len(wav) - pos < 8:
            raise ValueError(invalid)
        tag, size = struct.unpack_from("<4sI", wav, pos)
        begin = pos + 8
        end = begin + size
        pos = end + size % 2  # RIFF chunks are word-aligned, including unknown chunks.
        if pos > len(wav):
            raise ValueError(invalid)
        if tag == b"fmt ":
            if have_fmt or size < 16:
                raise ValueError(invalid)
            kind, channels, hz, byte_rate, align, bits = struct.unpack_from("<HHIIHH", wav, begin)
            if size != 16 and (size < 18 or struct.unpack_from("<H", wav, begin + 16)[0] != size - 18):
                raise ValueError(invalid)
            if kind == 0xFFFE and size >= 40:  # WAVE_FORMAT_EXTENSIBLE, PCM subformat
                if (wav[begin + 24:begin + 40] == bytes.fromhex("0100000000001000800000aa00389b71")
                        and struct.unpack_from("<H", wav, begin + 18)[0] == 16):
                    kind = 1
            if (kind, channels, hz, byte_rate, align, bits) != (1, 1, SAMPLE_RATE, SAMPLE_RATE * 2, 2, 16):
                raise ValueError("Boses WAV must be 24 kHz mono PCM16.")
            have_fmt = True
        elif tag == b"data":
            if not have_fmt or frames is not None or not size or size % 2:
                raise ValueError(invalid)
            frames = memoryview(wav)[begin:end]
    if frames is None:
        raise ValueError(invalid)
    return frames
