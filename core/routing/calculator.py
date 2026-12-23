"""Bounded arithmetic with an explicit operator allowlist."""
import ast
import math
import operator
import re
from ..router import words_to_digits
from ..whenparse import plural

OPS = {ast.Add: operator.add, ast.Sub:operator.sub, ast.Mult:operator.mul, ast.Div:operator.truediv}
UNITS = {}
for dimension, rows in enumerate([
    [(1,"м метр метра метров метры"), (1000,"км километр километра километров"),(.01,"см сантиметров"),(.001,"мм миллиметров"),(1609.344,"мили миль миля")],
    [(1,"кг килограмм килограмма килограммов"),(.001,"г грамм грамма граммов"),(1000,"т тонн")],
    [(1,"секунд секунды сек с"),(60,"мин минут минуты"),(3600,"час часов часа часы ч"),(86400,"суток дней дня день")],
    [(1,"л литра литров"),(.001,"мл миллилитров")]]):
    for scale, names in rows:
        for name in names.split():
            UNITS[name] = dimension,scale


def value(node):
    if isinstance(node,ast.Constant) and type(node.value) in (int,float):
        return node.value
    if isinstance(node,ast.UnaryOp) and type(node.op) in (ast.USub,ast.UAdd):
        return (-1 if isinstance(node.op,ast.USub) else 1)*value(node.operand)
    if isinstance(node,ast.BinOp) and type(node.op) in OPS:
        return OPS[type(node.op)](value(node.left),value(node.right))
    raise ValueError()


for key, names in {
    "м":"m meter meters", "км":"km kilometer kilometers", "см":"cm centimeters",
    "мм":"mm millimeters", "мили":"mi mile miles", "кг":"kg kilograms", "г":"g grams",
    "сек":"s seconds", "мин":"min minutes", "ч":"h hours", "дней":"days",
    "л":"l liters", "мл":"ml milliliters",
}.items():
    for name in names.split():
        UNITS[name] = UNITS[key]


def calculate(text):
    english = bool(re.search("[a-z]", text.lower()))
    result = _calculate(text)
    if not english or not result:
        return result
    return {"На ноль делить нельзя.":"Cannot divide by zero.",
            "Проверьте выражение.":"Check the expression.",
            "Нельзя перевести разные типы величин.":"Incompatible units."}.get(result,result.replace(",","."))


def _calculate(text):
    t = re.sub(r"^(?:сколько(?: будет)?|вычисли|посчитай|реши|what is|calculate|convert|переведи|пересчитай)\s+", "", text.lower().strip(" ?!="))
    t = words_to_digits(t).replace(",",".")
    for word,sign in (("плюс","+"),("минус","-"),("умножить на","*"),("разделить на","/"),("plus","+"),("minus","-"),("times","*"),("divided by","/"),("×","*"),("÷","/")):
        t = t.replace(word,sign)
    if len(t)>180:
        return None
    unit = ""
    try:
        pct = re.fullmatch(r"([\d.]+)\s*(?:%|percent|процент(?:а|ов)?)\s*(?:of|от)\s*(-?[\d.]+)",t)
        conv = re.fullmatch(r"(-?[\d.]+)\s*([а-яa-z]+) (?:в|это|in|to) ([а-яa-z]+)",t)
        if pct:
            n = float(pct[1])*float(pct[2])/100
        elif conv and conv[2] in UNITS and conv[3] in UNITS:
            a,b = UNITS[conv[2]],UNITS[conv[3]]
            if a[0]!=b[0]:
                return "Нельзя перевести разные типы величин."
            n = float(conv[1])*a[1]/b[1]
            target = conv[3]
            if target in ("час", "часа", "часов", "часы"):
                target = plural(n, ("час","часа","часов")) if n.is_integer() else "часа"
            if target in ("метр","метра","метров","метры"):
                target = plural(n, ("метр","метра","метров")) if n.is_integer() else "метра"
            unit = " "+target
        elif re.fullmatch(r"[\d.()+*/\s-]+",t) and re.search(r"\d\s*[+*/-]|\)\s*[+*/-]",t):
            if re.fullmatch(r"\d{4}-\d\d-\d\d",t):
                return None
            n = value(ast.parse(t,mode="eval").body)
        else:
            return None
        if not math.isfinite(n):
            raise ValueError()
        return f"{n:.12g}".replace(".",",")+unit
    except ZeroDivisionError:
        return "На ноль делить нельзя."
    except (SyntaxError,ValueError,OverflowError):
        return "Проверьте выражение."
