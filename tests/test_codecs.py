"""Behavioral checks for the agreed Phase 1 byte layouts and algorithms."""

from __future__ import annotations

import itertools
import struct
import unittest
from unittest import mock
import zlib

import numpy as np

from reference_delta import codecs


def binary_rows(*rows: str) -> np.ndarray:
    return np.array([[int(bit) for bit in row] for row in rows], dtype=np.uint8)


class CodecTests(unittest.TestCase):
    def test_original_method_sets_remain_available(self):
        self.assertEqual(
            codecs.METHODS, ("raw", "zlib", "first", "best_observed", "majority")
        )
        self.assertEqual(
            codecs.REFERENCE_METHODS, ("first", "best_observed", "majority")
        )
        self.assertEqual(
            codecs.ALL_METHODS, codecs.METHODS + codecs.ZLIB_REFERENCE_METHODS
        )
        self.assertEqual(
            codecs.ALL_REFERENCE_METHODS,
            codecs.REFERENCE_METHODS + codecs.ZLIB_REFERENCE_METHODS,
        )

    def test_roundtrip_padding_and_independent_output(self):
        rng = np.random.default_rng(314159)
        for shape in ((1, 1), (1, 9), (3, 3), (3, 5), (5, 9), (2, 8)):
            matrix = rng.integers(0, 2, size=shape, dtype=np.uint8)
            original = matrix.copy()
            matrix.setflags(write=False)
            for method in codecs.ALL_METHODS:
                with self.subTest(shape=shape, method=method):
                    archive = codecs.encode(matrix, method)
                    self.assertIsInstance(archive, bytes)
                    self.assertEqual(struct.unpack(">II", archive[:8]), shape)
                    restored = codecs.decode(archive, method)
                    np.testing.assert_array_equal(restored, original)
                    self.assertEqual(restored.dtype, np.uint8)
                    self.assertTrue(restored.flags.writeable)
                    self.assertFalse(np.shares_memory(restored, matrix))
                    restored[0, 0] ^= 1
                    np.testing.assert_array_equal(matrix, original)
                    np.testing.assert_array_equal(
                        codecs.decode(archive, method), original
                    )

    def test_documented_five_bit_archive_exact_bytes(self):
        matrix = binary_rows("10110", "10111", "00110")
        header = struct.pack(">II", 3, 5)
        self.assertEqual(codecs.encode(matrix, "first"), header + b"\xb0\x00\x60")
        self.assertEqual(codecs.encode(matrix, "raw"), header + b"\xb5\xcc")
        self.assertEqual(len(codecs.encode(matrix, "first")), 11)

    def test_reference_and_whole_matrix_padding_are_separate(self):
        for n_bits in (3, 5, 9):
            matrix = np.ones((3, n_bits), dtype=np.uint8)
            matrix[1, -1] = 0
            archive = codecs.encode(matrix, "first")
            reference_bytes = (n_bits + 7) // 8
            difference_bytes = (matrix.size + 7) // 8
            self.assertEqual(len(archive), 8 + reference_bytes + difference_bytes)
            reference_padding = (-n_bits) % 8
            difference_padding = (-matrix.size) % 8
            self.assertEqual(
                archive[8 + reference_bytes - 1] & ((1 << reference_padding) - 1),
                0,
            )
            self.assertEqual(archive[-1] & ((1 << difference_padding) - 1), 0)

    def test_majority_cost_matches_the_proven_minimum(self):
        matrix = binary_rows("100", "010", "001")
        candidate_costs = [
            codecs.hamming_cost(matrix, np.array(bits, dtype=np.uint8))
            for bits in itertools.product((0, 1), repeat=matrix.shape[1])
        ]
        for method in ("majority", "majority_zlib"):
            reference = codecs.extract_reference(codecs.encode(matrix, method), method)
            np.testing.assert_array_equal(reference, [0, 0, 0])
            self.assertFalse(any(np.array_equal(reference, row) for row in matrix))
            self.assertEqual(codecs.hamming_cost(matrix, reference), 3)
            self.assertEqual(codecs.hamming_cost(matrix, matrix[0]), 4)
            self.assertEqual(codecs.hamming_cost(matrix, reference), min(candidate_costs))

    def test_majority_uses_zero_on_ties(self):
        matrix = binary_rows("000", "001", "010", "111")
        for method in ("majority", "majority_zlib"):
            reference = codecs.extract_reference(codecs.encode(matrix, method), method)
            np.testing.assert_array_equal(reference, [0, 0, 0])
            self.assertEqual(codecs.hamming_cost(matrix, reference), 5)

    def test_best_observed_performs_every_full_trial_and_keeps_first_tie(self):
        matrix = binary_rows("10110", "10111", "00110")
        serialize = codecs._encode_reference_candidate
        xor = np.bitwise_xor
        with mock.patch.object(
            codecs, "_encode_reference_candidate", wraps=serialize
        ) as trials, mock.patch.object(codecs.np, "bitwise_xor", wraps=xor) as xors:
            archive = codecs.encode(matrix, "best_observed")
        self.assertEqual(trials.call_count, matrix.shape[0])
        self.assertEqual(xors.call_count, matrix.shape[0])
        buffers = set()
        for i, call in enumerate(trials.call_args_list):
            np.testing.assert_array_equal(call.args[1], matrix[i])
            buffers.add(id(call.args[2]))
        self.assertEqual(len(buffers), 1)
        self.assertEqual(archive, codecs.encode(matrix, "first"))
        np.testing.assert_array_equal(codecs.extract_reference(archive), matrix[0])

    def test_all_reference_methods_share_the_decoder(self):
        matrix = binary_rows("100", "010", "001")
        for family in (codecs.REFERENCE_METHODS, codecs.ZLIB_REFERENCE_METHODS):
            for encoder_method in family:
                archive = codecs.encode(matrix, encoder_method)
                for decoder_method in family:
                    np.testing.assert_array_equal(
                        codecs.decode(archive, decoder_method), matrix
                    )

    def test_zlib_reference_layout_and_compression_parameters(self):
        matrix = binary_rows("10110", "10111", "00110")
        for level in (0, 6, 9):
            for wbits in (9, 15):
                archive = codecs.encode(
                    matrix, "first_zlib", zlib_level=level, zlib_wbits=wbits
                )
                self.assertEqual(archive[:9], struct.pack(">II", 3, 5) + b"\xb0")
                stream = zlib.decompressobj(wbits=wbits)
                differences = stream.decompress(archive[9:]) + stream.flush()
                # All 15 difference bits are packed together, not row by row.
                self.assertEqual(differences, b"\x00\x60")
                self.assertTrue(stream.eof)
                self.assertEqual(stream.unused_data, b"")
                self.assertEqual(stream.unconsumed_tail, b"")
                compressor = zlib.compressobj(level=level, wbits=wbits)
                expected_stream = compressor.compress(differences) + compressor.flush()
                self.assertEqual(archive[9:], expected_stream)
                np.testing.assert_array_equal(
                    codecs.decode(archive, "first_zlib", zlib_wbits=wbits), matrix
                )
                np.testing.assert_array_equal(
                    codecs.extract_reference(archive, "first_zlib", zlib_wbits=wbits),
                    matrix[0],
                )
        # The format retains expansion instead of silently falling back to raw.
        self.assertGreater(
            len(codecs.encode(matrix, "first_zlib")),
            len(codecs.encode(matrix, "first")),
        )

    def test_best_zlib_tries_every_candidate_once_and_keeps_earliest_minimum(self):
        search = np.zeros((3, 32), dtype=np.uint8)
        search[0, 0] = 1
        tied = binary_rows("10110", "10111", "00110")
        for matrix, level, nonfirst in ((search, 6, True), (tied, 0, False)):
            candidates = []
            serialize = codecs._encode_reference_candidate

            def record_candidate(*args, **kwargs):
                candidate = serialize(*args, **kwargs)
                candidates.append(candidate)
                return candidate

            with mock.patch.object(
                codecs, "_encode_reference_candidate", side_effect=record_candidate
            ) as trials, mock.patch.object(
                codecs.zlib, "compressobj", wraps=zlib.compressobj
            ) as streams, mock.patch.object(
                codecs.np, "bitwise_xor", wraps=np.bitwise_xor
            ) as xors:
                archive = codecs.encode(matrix, "best_observed_zlib", zlib_level=level)

            self.assertEqual(trials.call_count, len(matrix))
            self.assertEqual(streams.call_count, len(matrix))
            self.assertEqual(xors.call_count, len(matrix))
            self.assertEqual(len({id(call.args[2]) for call in trials.call_args_list}), 1)
            for i, call in enumerate(trials.call_args_list):
                np.testing.assert_array_equal(call.args[1], matrix[i])
                self.assertTrue(call.kwargs["compress_differences"])
            for call in streams.call_args_list:
                self.assertEqual(call.kwargs, {"level": level, "wbits": 15})

            lengths = list(map(len, candidates))
            earliest = min(range(len(matrix)), key=lengths.__getitem__)
            # Identity also checks that the winner is returned without re-encoding.
            self.assertIs(archive, candidates[earliest])
            np.testing.assert_array_equal(
                codecs.extract_reference(archive, "best_observed_zlib"), matrix[earliest]
            )
            if nonfirst:
                self.assertGreater(earliest, 0)
                self.assertLess(len(archive), lengths[0])
            else:
                self.assertEqual(len(set(lengths)), 1)
                self.assertEqual(earliest, 0)

    def test_reference_extraction_requires_a_reference_format(self):
        matrix = binary_rows("10110", "10111", "00110")
        raw_reference = codecs.encode(matrix, "first")
        np.testing.assert_array_equal(codecs.extract_reference(raw_reference), matrix[0])
        for method in ("raw", "zlib", "unknown"):
            with self.subTest(method=method), self.assertRaises(ValueError):
                codecs.extract_reference(raw_reference, method)
        compressed = codecs.encode(matrix, "first_zlib", zlib_wbits=15)
        with self.assertRaises(ValueError):
            codecs.extract_reference(compressed, "first_zlib", zlib_wbits=9)

    def test_pilot_sizes_and_no_ascii_storage(self):
        matrix = np.zeros((31, 2048), dtype=np.uint8)
        raw = codecs.encode(matrix, "raw")
        self.assertEqual(len(raw), 7944)
        self.assertEqual(raw[8:], bytes(7936))
        for method in codecs.REFERENCE_METHODS:
            archive = codecs.encode(matrix, method)
            self.assertEqual(len(archive), 8200)
            self.assertEqual(archive[8:], bytes(8192))
            np.testing.assert_array_equal(codecs.decode(archive, method), matrix)

    def test_direct_zlib_is_one_new_stream_over_packed_input(self):
        matrix = binary_rows("10110", "10111", "00110")
        packed = codecs.encode(matrix, "raw")[8:]
        for level in (0, 6, 9):
            archive = codecs.encode(matrix, "zlib", zlib_level=level, zlib_wbits=15)
            stream = zlib.decompressobj(wbits=15)
            self.assertEqual(stream.decompress(archive[8:]) + stream.flush(), packed)
            self.assertTrue(stream.eof)
            self.assertEqual(stream.unused_data, b"")
            np.testing.assert_array_equal(
                codecs.decode(archive, "zlib", zlib_wbits=15), matrix
            )
            self.assertEqual(
                archive,
                codecs.encode(matrix, "zlib", zlib_level=level, zlib_wbits=15),
            )

    def test_zlib_rejects_truncated_trailing_and_concatenated_streams(self):
        matrix = binary_rows("10110", "10111", "00110")
        for method in ("zlib",) + codecs.ZLIB_REFERENCE_METHODS:
            archive = codecs.encode(matrix, method)
            stream_start = 8 if method == "zlib" else 9
            for end in range(len(archive)):
                with self.subTest(method=method, truncated_at=end):
                    with self.assertRaises(ValueError):
                        codecs.decode(archive[:end], method)
            for trailing in (b"\x00", b"extra", zlib.compress(b""), archive[stream_start:]):
                with self.subTest(method=method, trailing=trailing):
                    with self.assertRaises(ValueError):
                        codecs.decode(archive + trailing, method)
                    if method in codecs.ZLIB_REFERENCE_METHODS:
                        with self.assertRaises(ValueError):
                            codecs.extract_reference(archive + trailing, method)
            damaged_checksum = archive[:-1] + bytes([archive[-1] ^ 1])
            with self.assertRaises(ValueError):
                codecs.decode(damaged_checksum, method)

    def test_zlib_output_must_match_header_dimensions(self):
        matrix = binary_rows("10110", "10111", "00110")
        for method in ("zlib",) + codecs.ZLIB_REFERENCE_METHODS:
            content = codecs.encode(matrix, method)[8:]
            for shape in ((1, 1), (3, 6)):
                with self.subTest(method=method, shape=shape), self.assertRaises(ValueError):
                    codecs.decode(struct.pack(">II", *shape) + content, method)

            # One packed byte is expected. Inflation must stop after a second
            # byte proves that the payload exceeds the header's dimensions.
            payload = zlib.compress(bytes(1024))
            reference = b"" if method == "zlib" else b"\x00"
            archive = struct.pack(">II", 1, 1) + reference + payload
            stream = mock.Mock(wraps=zlib.decompressobj())
            with mock.patch.object(codecs.zlib, "decompressobj", return_value=stream):
                with self.assertRaises(ValueError):
                    codecs.decode(archive, method)
            stream.decompress.assert_called_once_with(memoryview(payload), max_length=2)

            for empty_or_invalid in (zlib.compress(b""), b"not zlib"):
                with self.assertRaises(ValueError):
                    codecs.decode(struct.pack(">II", 1, 1) + reference + empty_or_invalid, method)

    def test_unused_padding_bits_must_be_zero(self):
        matrix = binary_rows("100", "010", "001")
        raw = codecs.encode(matrix, "raw")
        nonzero_padding = raw[:-1] + bytes([raw[-1] | 1])
        with self.assertRaises(ValueError):
            codecs.decode(nonzero_padding, "raw")
        with self.assertRaises(ValueError):
            codecs.decode(raw[:8] + zlib.compress(nonzero_padding[8:]), "zlib")
        for method in codecs.REFERENCE_METHODS:
            archive = codecs.encode(matrix, method)
            for padding_byte in (8, len(archive) - 1):
                changed = bytearray(archive)
                changed[padding_byte] |= 1
                with self.subTest(method=method, byte=padding_byte):
                    with self.assertRaises(ValueError):
                        codecs.decode(bytes(changed), method)
        for method in codecs.ZLIB_REFERENCE_METHODS:
            archive = codecs.encode(matrix, method)
            bad_reference = archive[:8] + bytes([archive[8] | 1]) + archive[9:]
            packed_delta = zlib.decompress(archive[9:])
            bad_delta = packed_delta[:-1] + bytes([packed_delta[-1] | 1])
            bad_differences = archive[:9] + zlib.compress(bad_delta)
            for altered in (bad_reference, bad_differences):
                with self.subTest(method=method), self.assertRaises(ValueError):
                    codecs.decode(altered, method)
                with self.assertRaises(ValueError):
                    codecs.extract_reference(altered, method)

    def test_noncontiguous_input_preserves_logical_row_order(self):
        matrix = binary_rows("101010", "010101", "111000")[:, ::2]
        self.assertFalse(matrix.flags.c_contiguous)
        matrix.setflags(write=False)
        original = matrix.copy()
        for method in codecs.ALL_METHODS:
            np.testing.assert_array_equal(
                codecs.decode(codecs.encode(matrix, method), method), matrix
            )
            np.testing.assert_array_equal(matrix, original)

    def test_matrix_validation(self):
        for method in codecs.ALL_METHODS:
            for matrix in (
                np.zeros((0, 3), dtype=np.uint8),
                np.zeros((3, 0), dtype=np.uint8),
                np.zeros(3, dtype=np.uint8),
                np.array([[0, 2]], dtype=np.uint8),
            ):
                with self.subTest(method=method, shape=matrix.shape):
                    with self.assertRaises(ValueError):
                        codecs.encode(matrix, method)
            for invalid in ([[0, 1]], np.zeros((1, 3), dtype=np.int64)):
                with self.subTest(method=method), self.assertRaises(TypeError):
                    codecs.encode(invalid, method)
        with self.assertRaises(ValueError):
            codecs.encode(np.zeros((1, 3), dtype=np.uint8), "unknown")

    def test_archive_boundaries(self):
        matrix = binary_rows("10110", "10111", "00110")
        for method in ("raw", "first", "best_observed", "majority"):
            archive = codecs.encode(matrix, method)
            for altered in (archive[:-1], archive + b"\x00"):
                with self.subTest(method=method), self.assertRaises(ValueError):
                    codecs.decode(altered, method)
        for method in codecs.ALL_METHODS:
            for invalid in (b"short", struct.pack(">II", 0, 3), struct.pack(">II", 3, 0)):
                with self.subTest(method=method), self.assertRaises(ValueError):
                    codecs.decode(invalid, method)
            with self.assertRaises(TypeError):
                codecs.decode(bytearray(codecs.encode(matrix, method)), method)
        with self.assertRaises(ValueError):
            codecs.decode(struct.pack(">II", 3, 5) + b"not zlib", "zlib")


if __name__ == "__main__":
    unittest.main()
