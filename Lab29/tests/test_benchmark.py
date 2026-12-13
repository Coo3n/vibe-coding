import unittest

from Lab29 import benchmark as b


class BenchmarkTests(unittest.TestCase):
    def test_ten_questions_have_independent_answers(self):
        self.assertEqual(len(b.QUESTIONS), 10)
        self.assertEqual(len({q["id"] for q in b.QUESTIONS}), 10)
        self.assertEqual([q["answer"] for q in b.QUESTIONS],
                         [42, 17, 15, 8, 24, 21, 9, 5, 14, 3])

    def test_exact_json_answer_not_substring(self):
        for answer in ['{"answer":42}', '```json\n{"answer":42}\n```']:
            self.assertTrue(b.grade(answer, 42))
        for answer in ['42', '{"answer":142}', '{"answer":true}',
                       'Maybe 42, or 17', '{"answer":"42"}',
                       '{"answer":42,"other":17}', '{"answer":42} trailing']:
            self.assertFalse(b.grade(answer, 42), answer)

    def test_all_templates_contain_question_but_not_answer(self):
        for template in b.TEMPLATES:
            prompt = b.make_prompt("Unique question?", template)
            self.assertIn("Unique question?", prompt)
            self.assertIn("answer", prompt)
        with self.assertRaises(ValueError):
            b.make_prompt("Q", "not-a-template")

    def test_matrix_controls_one_variable_at_a_time(self):
        baseline = b.VARIANTS[0]
        self.assertEqual(baseline["model"], "qwen2.5:3b")
        for variant in b.VARIANTS[1:]:
            changes = [key for key in ("model", "context", "template")
                       if variant[key] != baseline[key]]
            self.assertEqual(len(changes), 1, variant)
        self.assertEqual({v["quantization"] for v in b.VARIANTS}, {"Q4_K_M", "Q8_0"})

    def test_metadata_mismatch_is_rejected(self):
        variant = b.VARIANTS[0]
        good = {"details": {"family": "qwen2", "parameter_size": "3.1B",
                            "quantization_level": "Q4_K_M"}}
        self.assertIsNone(b.validate_metadata(variant, good))
        for field, value in [("quantization_level", "Q8_0"),
                             ("family", "llama"), ("parameter_size", "1.5B")]:
            wrong = {"details": dict(good["details"], **{field: value})}
            self.assertIsNotNone(b.validate_metadata(variant, wrong))
        self.assertIsNotNone(b.validate_metadata(variant, {}))


if __name__ == "__main__":
    unittest.main()
