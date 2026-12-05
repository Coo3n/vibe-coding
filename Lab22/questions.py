"""Контрольные вопросы и проверяемые признаки по базе «Маяк»."""

from dataclasses import dataclass
import re
import unicodedata


@dataclass(frozen=True)
class Question:
    id: str
    question: str
    source: str
    section: str
    expected: str
    required: tuple
    evidence: tuple


QUESTIONS = (
    Question(
        'Q01', 'Какой код надо указать в заявке на первичный доступ к новой площадке?',
        '01-access.md', 'Первичный доступ', 'MK-ACCESS-17',
        (('MK-ACCESS-17',),), ('MK-ACCESS-17',),
    ),
    Question(
        'Q02', 'После какого согласования вызывается publish_availability_snapshot?',
        '02-catalog.md', 'Публикация каталога', 'После одобрения черновика администратором площадки',
        (('черновик', 'черновика', 'черновики'),
         ('администратор', 'администратора', 'администратором')),
        ('publish_availability_snapshot', 'подтвердил черновик доступности'),
    ),
    Question(
        'Q03', 'На сколько времени «Маяк» временно удерживает слот перед подтверждением брони?',
        '03-reservations.md', 'Временное удержание', '18 минут',
        (('18 минут', '18 мин', '18-минутное', 'восемнадцать минут'),), ('18 минут',),
    ),
    Question(
        'Q04', 'В какой переменной для рабочей среды хранится значение stable-4.7.2?',
        '04-environments.md', 'Рабочая среда', 'MAYAK_RELEASE_TRACK',
        (('MAYAK_RELEASE_TRACK',),), ('MAYAK_RELEASE_TRACK', 'stable-4.7.2'),
    ),
    Question(
        'Q05', 'Что отсутствует в уведомлении, если при его доставке «Маяк» возвращает NTN-204?',
        '05-notifications.md', 'Сбой доставки', 'Получатель уведомления отсутствует',
        (('получатель', 'получателя', 'адресат', 'адресата'),),
        ('NTN-204', 'отсутствует получатель'),
    ),
    Question(
        'Q06', 'Какой срок возврата депозита указан в регламенте «Маяка»?',
        '06-billing.md', 'Возврат депозита', '7 рабочих дней',
        (('7 рабочих дней', 'семь рабочих дней'),), ('7 рабочих дней',),
    ),
    Question(
        'Q07', 'Как точно называется CSV-файл выгрузки посещений?',
        '07-reports.md', 'Экспорт посещений', 'venues-attendance-v3.csv',
        (('venues-attendance-v3.csv',),), ('venues-attendance-v3.csv',),
    ),
    Question(
        'Q08', 'В какую очередь передают инцидент при эскалации в службе поддержки?',
        '08-support.md', 'Эскалация инцидента', 'Дежурный координатор',
        (('дежурный координатор', 'дежурного координатора', 'дежурному координатору'),),
        ('дежурный координатор',),
    ),
    Question(
        'Q09', 'Сколько дней «Маяк» хранит черновики?',
        '09-retention.md', 'Хранение черновиков', '45 дней',
        (('45 дней', 'сорок пять дней'),), ('45 дней',),
    ),
    Question(
        'Q10', 'Какой меткой в «Маяке» обозначается маршрут без ступеней?',
        '10-accessibility.md', 'Маршрут без ступеней', 'step_free_route',
        (('step_free_route',),), ('step_free_route',),
    ),
)


def _normalize(text):
    normalized = unicodedata.normalize('NFKC', text).casefold().replace('ё', 'е')
    return ' '.join(normalized.translate(str.maketrans('–—‑', '---')).split())


def _contains(text, match):
    prefix = r'(?<!\w)' if match[0].isalnum() else ''
    suffix = r'(?!\w)' if match[-1].isalnum() else ''
    return re.search(prefix + re.escape(match) + suffix, text) is not None


def check_answer(case, answer):
    normalized = _normalize(answer)
    return all(
        any(_contains(normalized, _normalize(value)) for value in options)
        for options in case.required
    )


def evidence_matches(case, chunk):
    if chunk['source'] != case.source:
        return False
    normalized = _normalize(chunk['text'])
    return all(_contains(normalized, _normalize(value)) for value in case.evidence)
