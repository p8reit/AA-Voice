import unittest

from aa_voice.conversation import question_key


class QuestionTests(unittest.TestCase):
    def test_equivalent_questions(self):
        self.assertEqual(question_key("  WHO is Patrick? "), question_key("who  is patrick"))

    def test_distinct_questions(self):
        self.assertNotEqual(question_key("ready?"), question_key("not ready?"))

    def test_invalid_questions(self):
        for text in ("", "???", "x" * 181):
            with self.subTest(text=text), self.assertRaises(ValueError):
                question_key(text)
