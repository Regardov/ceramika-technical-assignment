"""Input checks and errors returned by the API."""

import math


class BusinessError(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def require(condition, message, status=400):
    if not condition:
        raise BusinessError(message, status)


LABELS = {
    "name": "Наименование",
    "code": "Код",
    "description": "Описание",
    "comment": "Комментарий",
    "resolution": "Решение",
    "value": "Значение",
    "line": "Линия",
    "notes": "Комментарий",
    "type": "Тип",
    "format": "Формат",
    "collection": "Коллекция",
    "surface": "Поверхность",
    "due": "Срок",
    "quantity": "Количество",
    "supplier": "Поставщик",
    "password": "Пароль",
    "login": "Логин",
    "current": "Текущий пароль",
}


def text(data, field):
    value = str(data.get(field) or "").strip()
    require(value, f"Заполните поле «{LABELS.get(field, field)}».")
    return value


def number(value):
    require(not isinstance(value, bool) and value not in ("", None), "Введите число.")
    result = float(str(value).replace(",", "."))
    require(math.isfinite(result), "Введите конечное число.")
    return result


def integer(value):
    result = number(value)
    require(result.is_integer() and abs(result) < 2**53, "Введите целое число.")
    return int(result)
