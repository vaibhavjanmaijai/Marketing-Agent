"""
Tests for chunk_text (src/shared/utils/text_chunking.py). This had been
verified ad-hoc during initial development and again during a later
stress-testing pass, but never had a permanent test file - this closes
that gap.
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from src.shared.utils.text_chunking import chunk_text


class TestChunkTextBasic(unittest.TestCase):
    def test_empty_string_returns_no_chunks(self):
        self.assertEqual(chunk_text(""), [])

    def test_whitespace_only_returns_no_chunks(self):
        self.assertEqual(chunk_text("   \n\t  "), [])

    def test_short_text_returns_single_chunk_unchanged(self):
        text = "Hello world."
        self.assertEqual(chunk_text(text, max_chars=1000, overlap_chars=150), [text])

    def test_text_exactly_at_max_chars_is_one_chunk(self):
        text = "a" * 100
        result = chunk_text(text, max_chars=100, overlap_chars=20)
        self.assertEqual(result, [text])

    def test_single_character_text(self):
        self.assertEqual(chunk_text("a", max_chars=100, overlap_chars=20), ["a"])


class TestChunkTextSplitting(unittest.TestCase):
    def test_long_text_produces_multiple_chunks_within_limit(self):
        text = " ".join(f"This is sentence number {i} with padding words." for i in range(30))
        chunks = chunk_text(text, max_chars=200, overlap_chars=40)
        self.assertGreater(len(chunks), 1)
        for chunk in chunks:
            self.assertLessEqual(len(chunk), 205)  # small tolerance for the overlap-seeded prefix

    def test_every_sentence_appears_in_at_least_one_chunk(self):
        text = " ".join(f"Sentence number {i} here." for i in range(30))
        chunks = chunk_text(text, max_chars=200, overlap_chars=40)
        for i in range(30):
            marker = f"Sentence number {i} "
            self.assertTrue(any(marker in c for c in chunks), f"missing {marker!r}")

    def test_single_sentence_longer_than_max_chars_is_hard_split(self):
        long_sentence = "word " * 500  # no sentence-ending punctuation
        chunks = chunk_text(long_sentence, max_chars=100, overlap_chars=20)
        self.assertGreater(len(chunks), 1)
        for chunk in chunks:
            self.assertLessEqual(len(chunk), 100)

    def test_no_chunk_silently_drops_content(self):
        """Every character of the original (non-whitespace-collapsed) text
        should be recoverable from the concatenation of chunks, even
        though chunks overlap - this checks total coverage, not exact
        reconstruction (overlap means chunks aren't a clean partition)."""
        text = " ".join(f"Fact {i} about construction pricing in Hyderabad." for i in range(50))
        chunks = chunk_text(text, max_chars=300, overlap_chars=50)
        combined = " ".join(chunks)
        for i in range(50):
            self.assertIn(f"Fact {i} about", combined)


class TestChunkTextParameterValidation(unittest.TestCase):
    def test_zero_max_chars_rejected(self):
        with self.assertRaises(ValueError):
            chunk_text("hello", max_chars=0, overlap_chars=0)

    def test_negative_max_chars_rejected(self):
        with self.assertRaises(ValueError):
            chunk_text("hello", max_chars=-1, overlap_chars=0)

    def test_negative_overlap_rejected(self):
        with self.assertRaises(ValueError):
            chunk_text("hello", max_chars=10, overlap_chars=-1)

    def test_overlap_equal_to_max_chars_rejected(self):
        with self.assertRaises(ValueError):
            chunk_text("hello", max_chars=10, overlap_chars=10)

    def test_overlap_greater_than_max_chars_rejected(self):
        with self.assertRaises(ValueError):
            chunk_text("hello", max_chars=10, overlap_chars=15)

    def test_overlap_one_less_than_max_chars_is_accepted_but_terminates(self):
        """Documents the degenerate-but-correct behavior at the edge of
        valid parameters: near-max overlap produces many small chunks but
        always terminates in bounded time/output size, never an infinite
        loop - see chunk_text's docstring note on this tradeoff."""
        result = chunk_text("a" * 1000, max_chars=100, overlap_chars=99)
        self.assertEqual(len(result), 1000)  # one chunk per character, as documented
        for chunk in result:
            self.assertLessEqual(len(chunk), 100)


class TestChunkTextProductionParameters(unittest.TestCase):
    """Exercises the exact parameters UploadKnowledgeDocumentUseCase uses
    (max_chars=1000, overlap_chars=150) against realistic document sizes."""

    def test_realistic_faq_document(self):
        text = (
            "Mason day rate in Hyderabad ranges from 900 to 1100 rupees per day. "
            "Helper day rate ranges from 500 to 700 rupees. " * 20
        )
        chunks = chunk_text(text, max_chars=1000, overlap_chars=150)
        self.assertGreaterEqual(len(chunks), 1)
        for chunk in chunks:
            self.assertLessEqual(len(chunk), 1010)

    def test_short_faq_entry_stays_single_chunk(self):
        text = "ChooseAgain.in does not provide legal or medical advice."
        chunks = chunk_text(text, max_chars=1000, overlap_chars=150)
        self.assertEqual(chunks, [text])


if __name__ == "__main__":
    unittest.main(verbosity=2)
