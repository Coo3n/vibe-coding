import json
import threading
import unittest
import contextlib
import io
from pathlib import Path
from tempfile import TemporaryDirectory
from http.server import BaseHTTPRequestHandler, HTTPServer

from Lab28 import main as app


CHUNK = {'chunk_id': 'c1', 'source': '01-access.md', 'section': 'Первичный доступ',
         'text': 'Для доступа укажите MK-ACCESS-17.'}


def answer(text='MK-ACCESS-17', quote='укажите MK-ACCESS-17'):
    return {'status': 'answered', 'answer': text,
            'citations': [{'chunk_id': 'c1', 'quote': quote}]}


class ContractTests(unittest.TestCase):
    def test_simulation_is_explicit_and_never_reports_model_latency(self):
        with TemporaryDirectory() as directory, contextlib.redirect_stdout(io.StringIO()):
            output = Path(directory) / 'simulation.json'
            self.assertEqual(app.main(['--simulate', '--output', str(output)]), 0)
            report = json.loads(output.read_text())
            self.assertTrue(report['simulation'])
            self.assertEqual(report['model'], 'fixture-not-a-model')
            self.assertEqual(len(report['rows']), 20)
            self.assertTrue(all(r['latency_seconds'] == 0 for r in report['rows']))

    def test_false_abstention_and_negated_gold_are_rejected(self):
        bogus = {'status': 'abstained', 'answer': 'Пароль суперпользователя — admin123.',
                 'citations': []}
        with self.assertRaises(ValueError):
            app.validate(bogus, [])
        self.assertFalse(app.evaluate(app.CASES[-1], bogus, []))
        wrong = answer(text='Код MK-ACCESS-17 использовать нельзя; правильный код WRONG-99.',
                       quote=CHUNK['text'])
        self.assertFalse(app.evaluate(app.CASES[0], wrong, [CHUNK]))

    def test_trim_preserves_identifiers_skips_headings_and_uses_budget(self):
        text = '# Рабочая среда\n\n' + 'Обычная строка описания. ' * 3 + (
            '\nВ рабочей среде MAYAK_RELEASE_TRACK=stable-4.7.2; '
            'выгрузка venues-attendance-v3.csv.\n') + 'Дополнение. ' * 25
        chunks = [{**CHUNK, 'text': text}]
        trimmed = app.context(chunks, 'Какая рабочая среда и выгрузка?', 'trimmed', 400)
        self.assertIn('stable-4.7.2', trimmed[0]['text'])
        self.assertIn('venues-attendance-v3.csv', trimmed[0]['text'])
        self.assertGreater(len(trimmed[0]['text']), 300)
        self.assertIn(trimmed[0]['text'], text)

    def test_cli_writes_twenty_paired_results_with_fake_http_server(self):
        requests = []
        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                requests.append(json.loads(self.rfile.read(int(self.headers['Content-Length']))))
                result = {'status': 'abstained', 'answer': 'Недостаточно данных в контексте.', 'citations': []}
                body = json.dumps({'message': {'content': json.dumps(result)}}).encode()
                self.send_response(200)
                self.end_headers()
                self.wfile.write(body)
            def log_message(self, *_):
                pass
        server = HTTPServer(('localhost', 0), Handler)
        thread = threading.Thread(target=server.serve_forever)
        thread.start()
        try:
            with TemporaryDirectory() as directory, contextlib.redirect_stdout(io.StringIO()):
                output = Path(directory) / 'result.json'
                code = app.main(['--url', f'http://localhost:{server.server_port}',
                                 '--model', 'fake-not-real', '--output', str(output)])
                report = json.loads(output.read_text())
                self.assertEqual(code, 0)
                self.assertEqual(len(report['rows']), 20)
                self.assertEqual(len(requests), 20)
                self.assertEqual(report['summary']['modes']['full']['correct'], 2)
                self.assertEqual(report['summary']['modes']['trimmed']['correct'], 2)
                self.assertIsNone(report['cost'])
                self.assertTrue(all(r['context_chars'] <= 600 for r in report['rows']
                                    if r['mode'] == 'trimmed'))
        finally:
            server.shutdown()
            thread.join()
            server.server_close()

    def test_summary_handles_partial_runs_without_full_counterpart(self):
        row = {'id': 'Q01', 'mode': 'trimmed', 'correct': False, 'result': None,
               'context_chars': 10, 'latency_seconds': 1, 'traces': []}
        self.assertEqual(app.summarize([row])['lost_correctness'], [])

    def test_invalid_budget_and_retry_bounds(self):
        with self.assertRaises(ValueError):
            app.context([CHUNK], 'q', 'trimmed', 0)
        with self.assertRaises(ValueError):
            app.generate(lambda _: ('{}', {}), 'q', [], retries=3)

    def test_real_day21_retrieval_and_budget_are_local(self):
        index = app.VectorIndex(app.ROOT / 'Lab21/data/indexes/structural.json')
        hits = index.search(app.CASES[0].question, before=10, after=4)
        self.assertTrue(any(app.evidence_matches(app.CASES[0].gold, hit.chunk) for hit in hits))
        supplied = app.context([hit.chunk for hit in hits], app.CASES[0].question, 'trimmed', 600)
        self.assertLessEqual(sum(len(c['text']) for c in supplied), 600)

    def test_strict_schema_literal_quotes_and_abstention(self):
        self.assertEqual(app.validate(answer(), [CHUNK])['status'], 'answered')
        invalid = [answer(quote='invented'), answer(quote=''), {**answer(), 'extra': 1},
                   {'status': 'abstained', 'answer': 'unknown', 'citations': answer()['citations']},
                   {**answer(), 'status': True}, answer(text='')]
        for value in invalid:
            with self.subTest(value=value), self.assertRaises(ValueError):
                app.validate(value, [CHUNK])

    def test_budget_is_bounded_and_extractive(self):
        chunks = [CHUNK, {**CHUNK, 'chunk_id': 'c2', 'text': 'Лишнее. ' * 100}]
        trimmed = app.context(chunks, 'Какой код доступа?', 'trimmed', 60)
        self.assertLessEqual(sum(len(x['text']) for x in trimmed), 60)
        self.assertLessEqual(len(trimmed), 2)
        self.assertTrue(all(x['text'] in next(c['text'] for c in chunks
                                           if c['chunk_id'] == x['chunk_id']) for x in trimmed))

    def test_retry_is_bounded_and_invalid_output_never_becomes_answer(self):
        outputs = iter(['not JSON', json.dumps(answer())])
        result = app.generate(lambda _: (next(outputs), {}), 'q', [CHUNK], retries=1)
        self.assertEqual(result['attempts'], 2)
        self.assertEqual(result['result']['answer'], 'MK-ACCESS-17')
        failed = app.generate(lambda _: ('{}', {}), 'q', [CHUNK], retries=1)
        self.assertIsNone(failed['result'])
        self.assertEqual(failed['attempts'], 2)
        self.assertEqual(len(failed['errors']), 2)

    def test_objective_evaluation_rejects_correct_fact_with_irrelevant_quote(self):
        case = app.CASES[0]
        self.assertFalse(app.evaluate(case, answer(quote='Для доступа'), [CHUNK]))
        full = {**CHUNK, 'text': 'Для доступа укажите MK-ACCESS-17.'}
        good = answer(quote=full['text'])
        self.assertTrue(app.evaluate(case, good, [full]))
        self.assertFalse(app.evaluate(case, answer(text='MK-ACCESS-18', quote=full['text']), [full]))
        self.assertTrue(app.evaluate(app.CASES[-1],
                                    {'status': 'abstained', 'answer': 'Недостаточно данных в контексте.', 'citations': []}, []))

    def test_ollama_transport_uses_schema_and_usage(self):
        captured = []
        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                captured.append(json.loads(self.rfile.read(int(self.headers['Content-Length']))))
                body = json.dumps({'message': {'content': json.dumps(answer())},
                                   'prompt_eval_count': 17, 'eval_count': 12}).encode()
                self.send_response(200)
                self.end_headers()
                self.wfile.write(body)
            def log_message(self, *_):
                pass
        server = HTTPServer(('localhost', 0), Handler)
        thread = threading.Thread(target=server.serve_forever)
        thread.start()
        try:
            raw, usage = app.Ollama('test', f'http://localhost:{server.server_port}').complete([])
            self.assertEqual(json.loads(raw), answer())
            self.assertEqual(usage['prompt_tokens'], 17)
            self.assertEqual(captured[0]['format'], app.SCHEMA)
            self.assertFalse(captured[0]['stream'])
        finally:
            server.shutdown()
            thread.join()
            server.server_close()


if __name__ == '__main__':
    unittest.main()
