"""История и рабочая память с отдельным снимком на диске."""

from contextlib import contextmanager
import fcntl
import json
from pathlib import Path

from rag_common import write_json


class Session:
    def __init__(self, path, window=4):
        if window < 1:
            raise ValueError('Окно должно содержать хотя бы одно сообщение.')
        self.path = Path(path)
        self.window = window
        self.state = self._load()

    @staticmethod
    def _empty():
        return {'schema_version': 1, 'history': [], 'opening': '',
                'task': {'goal': '', 'constraints': [], 'clarified': []}}

    def _load(self):
        try:
            state = json.loads(self.path.read_text(encoding='utf-8'))
        except FileNotFoundError:
            return self._empty()
        if not isinstance(state, dict) or state.get('schema_version') != 1:
            raise ValueError('Неизвестный формат файла диалога.')
        history, task = state.get('history'), state.get('task')
        if not isinstance(state.get('opening', ''), str):
            raise ValueError('Повреждена начальная реплика диалога.')
        if not isinstance(history, list) or len(history) % 2:
            raise ValueError('История должна содержать завершённые пары сообщений.')
        for index, message in enumerate(history):
            role = 'user' if index % 2 == 0 else 'assistant'
            if (not isinstance(message, dict) or message.get('role') != role
                    or not isinstance(message.get('content'), str)):
                raise ValueError('Повреждена запись истории диалога.')
        if (not isinstance(task, dict) or not isinstance(task.get('goal'), str)
                or any(not isinstance(task.get(key), list) or not all(isinstance(item, str) for item in task[key])
                       for key in ('constraints', 'clarified'))):
            raise ValueError('Повреждена рабочая память задачи.')
        return state

    @property
    def history(self):
        opening = self.state.get('opening')
        messages = [{'role': 'user', 'content': opening}] if opening else []
        return messages + self.state['history']

    def context(self):
        history = [{key: message[key] for key in ('role', 'content')}
                   for message in self.history[-self.window:]]
        task = self.state['task']
        return history, dict(goal=task['goal'], constraints=list(task['constraints']),
                             clarified=list(task['clarified'][-6:]))

    @contextmanager
    def locked(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.with_name(self.path.name + '.lock').open('a', encoding='utf-8') as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise ValueError('Этот файл диалога уже открыт в другом процессе.') from None
            self.state = self._load()
            yield

    def _save(self, state):
        write_json(self.path, state)
        self.state = state

    def start(self, goal, constraints=(), record_opening=False):
        """Set a new explicit task and clear details from the previous topic."""
        if not goal.strip():
            raise ValueError('Укажите цель после /goal.')
        task = {'goal': goal.strip(), 'constraints': list(constraints), 'clarified': []}
        opening = self.state.get('opening', '')
        if record_opening:
            if self.history:
                raise ValueError('Начальная реплика возможна только в новом диалоге.')
            opening = '\n'.join((goal.strip(), *constraints))
        self._save(dict(self.state, task=task, opening=opening))

    def remember(self, key, text):
        text = text.strip()
        if not text:
            raise ValueError('Добавьте текст к команде.')
        task = self.state['task']
        if text not in task[key]:
            self._save(dict(self.state, task=dict(task, **{key: task[key] + [text]})))

    def append(self, question, result):
        history = self.state['history'] + [
            {'role': 'user', 'content': question},
            {'role': 'assistant', 'content': result.answer, 'sources': result.citations},
        ]
        task = self.state['task']
        if result.citations and result.answer not in task['clarified']:
            task = dict(task, clarified=task['clarified'] + [result.answer])
        self._save(dict(self.state, history=history, task=task))

    def reset(self):
        self._save(self._empty())
