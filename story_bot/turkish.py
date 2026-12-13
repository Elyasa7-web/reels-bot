"""Turkish upper/lower case (i/İ, ı/I), which str.upper() gets wrong."""


def upper(s: str) -> str:
    return s.replace("i", "İ").replace("ı", "I").upper()


def lower(s: str) -> str:
    return s.replace("İ", "i").replace("I", "ı").lower()


def title(s: str) -> str:
    return upper(s[:1]) + lower(s[1:])
