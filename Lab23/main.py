from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from Lab23.app.experiment import configure, run_chat, run_demo
from rag_common import run_cli


if __name__ == '__main__':
    raise SystemExit(run_cli(day=23, title='Реранкинг и фильтрация',
                             description='Векторный поиск, BM25 и поисковые запросы Terra',
                             demo=run_demo, chat=run_chat, configure=configure))
