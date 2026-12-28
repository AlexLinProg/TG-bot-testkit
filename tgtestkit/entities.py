import re

# команды и упоминания телега размечает сама, а многие библиотеки смотрят именно на entities,
# а не на текст. например CommandHandler в python-telegram-bot без них команду не видит
COMMAND_RE = re.compile(r"(?<![\w/])/[A-Za-z0-9_]{1,32}(?:@[A-Za-z0-9_]{3,32})?(?![\w/])")
MENTION_RE = re.compile(r"(?<![\w@/])@[A-Za-z0-9_]{5,32}(?!\w)")


def utf16_len(s):
    # offset и length в entities считаются в UTF-16, эмодзи занимают 2 единицы
    return len(s.encode("utf-16-le")) // 2


def parse_entities(text):
    found = []
    for kind, rx in (("bot_command", COMMAND_RE), ("mention", MENTION_RE)):
        for m in rx.finditer(text):
            found.append((m.start(), m.end(), kind))
    found.sort()
    return [
        {"type": kind, "offset": utf16_len(text[:start]), "length": utf16_len(text[start:end])}
        for start, end, kind in found
    ]
