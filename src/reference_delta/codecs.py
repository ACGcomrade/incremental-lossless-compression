"""Phase 1 codecs: an eight-byte shape header followed by packed binary data.

All public encoders return complete archives. Reference methods share one
decoder and store their differences directly, without residual compression.
The method identifier is supplied by the run configuration, not the archive.
"""

from __future__ import annotations

import struct
import zlib
from typing import Literal

import numpy as np
from numpy.typing import NDArray


Method = Literal["raw", "zlib", "first", "best_observed", "majority"]
METHODS: tuple[Method, ...] = (
    "raw", "zlib", "first", "best_observed", "majority"
)
REFERENCE_METHODS: tuple[Method, ...] = ("first", "best_observed", "majority")
HEADER_BYTES = 8
_HEADER = struct.Struct(">II")
_MAX_DIMENSION = (1 << 32) - 1


def _validate_method(method: str) -> None:
    if method not in METHODS:
        raise ValueError(f"Unknown method {method!r}; expected one of {METHODS}.")


def _validate_matrix(matrix: NDArray[np.uint8]) -> tuple[int, int]:
    if not isinstance(matrix, np.ndarray) or matrix.dtype != np.uint8:
        raise TypeError("X must be a NumPy array with dtype uint8.")
    if matrix.ndim != 2:
        raise ValueError("X must have shape (B, n).")
    rows, n_bits = matrix.shape
    if not (1 <= rows <= _MAX_DIMENSION and 1 <= n_bits <= _MAX_DIMENSION):
        raise ValueError("Both B and n must be between 1 and 2**32 - 1.")
    if int(matrix.max()) > 1:
        raise ValueError("X must contain only binary values 0 and 1.")
    return rows, n_bits


def _pack_bits(values: NDArray[np.uint8]) -> bytes:
    """Flatten in row order, then pack once, zero-padding the final byte."""
    return np.packbits(values.reshape(-1, order="C"), 
                       bitorder="big").tobytes()


def _unpack_bits(packed: bytes | memoryview, bit_count: int) -> NDArray[np.uint8]:
    expected_bytes = (bit_count + 7) // 8
    if len(packed) != expected_bytes:
        raise ValueError(
            f"Expected {expected_bytes} packed bytes, received {len(packed)}."
        )
    padding_bits = (-bit_count) % 8
    if padding_bits and packed[-1] & ((1 << padding_bits) - 1):
        raise ValueError("Unused padding bits must be zero.")
    return np.unpackbits(
        np.frombuffer(packed, dtype=np.uint8), count=bit_count, bitorder="big"
    )


def _read_header(archive: bytes) -> tuple[int, int]:
    if not isinstance(archive, bytes):
        raise TypeError("The archive must be bytes.")
    if len(archive) < HEADER_BYTES:
        raise ValueError("The archive is shorter than the eight-byte header.")
    rows, n_bits = _HEADER.unpack_from(archive)
    if rows == 0 or n_bits == 0:
        raise ValueError("Archive dimensions must both be positive.")
    return rows, n_bits


def _reference_parts(
    archive: bytes, rows: int, n_bits: int
) -> tuple[memoryview, memoryview]:
    reference_end = HEADER_BYTES + (n_bits + 7) // 8
    expected_bytes = reference_end + (rows * n_bits + 7) // 8
    if len(archive) != expected_bytes:
        raise ValueError(
            f"Expected {expected_bytes} reference-archive bytes, "
            f"received {len(archive)}."
        )
    view = memoryview(archive)
    return view[HEADER_BYTES:reference_end], view[reference_end:]


def _encode_reference_candidate(
    matrix: NDArray[np.uint8],
    reference: NDArray[np.uint8],
    differences: NDArray[np.uint8],
) -> bytes:
    """Construct every difference and serialize one complete candidate file.

    The caller owns the reusable difference buffer. Keeping this operation
    explicit makes the required full trials observable in tests.
    """
    np.bitwise_xor(matrix, reference, out=differences)
    return b"".join(
        (
            _HEADER.pack(*matrix.shape),
            _pack_bits(reference),
            _pack_bits(differences),
        )
    )


def encode(
    X: NDArray[np.uint8],
    method: Method,
    *,
    zlib_level: int = 6,
    zlib_wbits: int = 15,
) -> bytes:
    """Encode X without modifying it; return only the complete archive bytes.

    ``best_observed`` deliberately constructs and serializes every candidate,
    although raw-difference files have equal lengths. Strict comparison keeps
    the earliest candidate. Its difference buffer is reused across trials.
    """
    _validate_method(method)
    rows, _ = _validate_matrix(X)

    if method in ("raw", "zlib"):
        packed = _pack_bits(X)
        if method == "zlib":
            compressor = zlib.compressobj(level=zlib_level, wbits=zlib_wbits)
            packed = compressor.compress(packed) + compressor.flush()
        return _HEADER.pack(*X.shape) + packed

    if method == "best_observed":
        differences = np.empty_like(X, order="C")
        best_archive: bytes | None = None
        for i in range(rows):
            reference = X[i].copy()
            candidate = _encode_reference_candidate(X, reference, differences)
            if best_archive is None or len(candidate) < len(best_archive):
                best_archive = candidate
            # Do not keep a losing archive alive while creating the next one.
            del candidate, reference
        assert best_archive is not None  # Positive B was validated above.
        return best_archive

    if method == "first":
        reference = X[0].copy()
    else:  # majority
        counts = X.sum(axis=0, dtype=np.uint64)
        reference = (counts > rows // 2).astype(np.uint8)
        del counts
    differences = np.empty_like(X, order="C")
    return _encode_reference_candidate(X, reference, differences)


def decode(
    archive: bytes,
    method: Method,
    *,
    zlib_wbits: int = 15,
) -> NDArray[np.uint8]:
    """Return a newly reconstructed uint8 matrix using archive dimensions.

    Reference selection is never repeated during decoding. All three reference
    methods have exactly the same decoding path.
    """
    _validate_method(method)
    rows, n_bits = _read_header(archive)
    if method in REFERENCE_METHODS:
        packed_reference, packed_differences = _reference_parts(
            archive, rows, n_bits
        )
        reference = _unpack_bits(packed_reference, n_bits)
        differences = _unpack_bits(packed_differences, rows * n_bits).reshape(
            rows, n_bits
        )
        return np.bitwise_xor(differences, reference)

    packed = memoryview(archive)[HEADER_BYTES:]
    if method == "zlib":
        expected_bytes = (rows * n_bits + 7) // 8
        try:
            stream = zlib.decompressobj(wbits=zlib_wbits)
            # One extra byte distinguishes an oversized payload without
            # materializing all data beyond the dimensions in the header.
            packed = stream.decompress(packed, max_length=expected_bytes + 1)
        except zlib.error as error:
            raise ValueError("Invalid zlib archive content.") from error
        if len(packed) != expected_bytes:
            raise ValueError(
                f"Expected {expected_bytes} decompressed bytes, "
                f"received {len(packed)}."
            )
        if not stream.eof:
            raise ValueError("The zlib stream is incomplete.")
        if stream.unused_data or stream.unconsumed_tail:
            raise ValueError("The archive must contain exactly one zlib stream.")
    return _unpack_bits(packed, rows * n_bits).reshape(rows, n_bits)


def extract_reference(archive: bytes) -> NDArray[np.uint8]:
    """Read a reference archive's reference for diagnostics outside timing."""
    rows, n_bits = _read_header(archive)
    packed_reference, _ = _reference_parts(archive, rows, n_bits)
    return _unpack_bits(packed_reference, n_bits)


def hamming_cost(
    X: NDArray[np.uint8], reference: NDArray[np.uint8]
) -> int:
    """Count all mismatching matrix bits; use outside timed codec calls."""
    _, n_bits = _validate_matrix(X)
    if not isinstance(reference, np.ndarray) or reference.dtype != np.uint8:
        raise TypeError("The reference must be a NumPy array with dtype uint8.")
    if reference.shape != (n_bits,):
        raise ValueError("The reference must be a row of n bits.")
    if int(reference.max()) > 1:
        raise ValueError("The reference must contain only 0 and 1.")
    return int(np.count_nonzero(X != reference))
