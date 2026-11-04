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
    def test_roundtrip_padding_and_independent_output(self):
        rng = np.random.default_rng(314159)
        for shape in ((1, 3), (3, 3), (3, 5), (5, 9), (2, 8)):
            matrix = rng.integers(0, 2, size=shape, dtype=np.uint8)
            original = matrix.copy()
            matrix.setflags(write=False)
            for method in codecs.METHODS:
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
        reference = codecs.extract_reference(codecs.encode(matrix, "majority"))
        np.testing.assert_array_equal(reference, [0, 0, 0])
        self.assertEqual(codecs.hamming_cost(matrix, reference), 3)
        self.assertEqual(codecs.hamming_cost(matrix, matrix[0]), 4)
        candidate_costs = [
            codecs.hamming_cost(matrix, np.array(bits, dtype=np.uint8))
            for bits in itertools.product((0, 1), repeat=matrix.shape[1])
        ]
        self.assertEqual(codecs.hamming_cost(matrix, reference), min(candidate_costs))

    def test_majority_uses_zero_on_ties(self):
        matrix = binary_rows("000", "001", "010", "111")
        reference = codecs.extract_reference(codecs.encode(matrix, "majority"))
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
        for encoder_method in codecs.REFERENCE_METHODS:
            archive = codecs.encode(matrix, encoder_method)
            for decoder_method in codecs.REFERENCE_METHODS:
                np.testing.assert_array_equal(
                    codecs.decode(archive, decoder_method), matrix
                )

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
        archive = codecs.encode(matrix, "zlib")
        for end in range(8, len(archive)):
            with self.subTest(truncated_at=end), self.assertRaises(ValueError):
                codecs.decode(archive[:end], "zlib")
        for trailing in (b"\x00", b"extra", zlib.compress(b""), archive[8:]):
            with self.subTest(trailing=trailing), self.assertRaises(ValueError):
                codecs.decode(archive + trailing, "zlib")
        damaged_checksum = archive[:-1] + bytes([archive[-1] ^ 1])
        with self.assertRaises(ValueError):
            codecs.decode(damaged_checksum, "zlib")

    def test_zlib_output_must_match_header_dimensions(self):
        matrix = binary_rows("10110", "10111", "00110")
        content = codecs.encode(matrix, "zlib")[8:]
        for shape in ((1, 1), (3, 6)):
            with self.subTest(shape=shape), self.assertRaises(ValueError):
                codecs.decode(struct.pack(">II", *shape) + content, "zlib")
        # The header describes one packed byte, not the whole inflated stream.
        archive = struct.pack(">II", 1, 1) + zlib.compress(bytes(1024))
        with self.assertRaises(ValueError):
            codecs.decode(archive, "zlib")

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

    def test_noncontiguous_input_preserves_logical_row_order(self):
        matrix = binary_rows("101010", "010101", "111000")[:, ::2]
        self.assertFalse(matrix.flags.c_contiguous)
        for method in codecs.METHODS:
            np.testing.assert_array_equal(
                codecs.decode(codecs.encode(matrix, method), method), matrix
            )

    def test_matrix_validation(self):
        for matrix in (
            np.zeros((0, 3), dtype=np.uint8),
            np.zeros((3, 0), dtype=np.uint8),
            np.zeros(3, dtype=np.uint8),
            np.array([[0, 2]], dtype=np.uint8),
        ):
            with self.subTest(shape=matrix.shape), self.assertRaises(ValueError):
                codecs.encode(matrix, "raw")
        with self.assertRaises(TypeError):
            codecs.encode(np.zeros((1, 3), dtype=np.int64), "raw")
        with self.assertRaises(ValueError):
            codecs.encode(np.zeros((1, 3), dtype=np.uint8), "unknown")

    def test_archive_boundaries(self):
        matrix = binary_rows("10110", "10111", "00110")
        for method in ("raw", "first", "best_observed", "majority"):
            archive = codecs.encode(matrix, method)
            for altered in (archive[:-1], archive + b"\x00"):
                with self.subTest(method=method), self.assertRaises(ValueError):
                    codecs.decode(altered, method)
        with self.assertRaises(ValueError):
            codecs.decode(b"short", "raw")
        with self.assertRaises(ValueError):
            codecs.decode(struct.pack(">II", 0, 3), "raw")
        with self.assertRaises(ValueError):
            codecs.decode(struct.pack(">II", 3, 5) + b"not zlib", "zlib")


if __name__ == "__main__":
    unittest.main()
