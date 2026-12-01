"""Голосовые команды для ноутбука (Windows). Разбор текста и выполнение."""
import os, re, subprocess, sys, urllib.parse, webbrowser, time

IS_WIN = sys.platform.startswith("win")
if IS_WIN:
    import ctypes
    _u = ctypes.windll.user32

VK = {"vol_mute": 0xAD, "vol_down": 0xAE, "vol_up": 0xAF, "next": 0xB0, "prev": 0xB1,
      "stop": 0xB2, "play": 0xB3, "alt": 0x12, "f4": 0x73, "win": 0x5B, "d": 0x44,
      "shift": 0x10, "ctrl": 0x11, "tab": 0x09, "printscreen": 0x2C, "m": 0x4D}


def press(*keys):
    if not IS_WIN:
        return
    codes = [VK[k] for k in keys]
    for c in codes:
        _u.keybd_event(c, 0, 0, 0)
    for c in reversed(codes):
        _u.keybd_event(c, 0, 2, 0)
    time.sleep(0.03)


APPS = {  # что говорить -> что запускать
    "хром": "chrome", "браузер": "chrome", "гугл хром": "chrome", "яндекс браузер": "browser",
    "эдж": "msedge", "блокнот": "notepad", "калькулятор": "calc", "проводник": "explorer",
    "диспетчер задач": "taskmgr", "paint": "mspaint", "пейнт": "mspaint", "командную строку": "cmd",
    "настройки": "ms-settings:", "стим": "steam", "дискорд": "discord", "телеграм": "telegram",
    "ворд": "winword", "эксель": "excel", "спотифай": "spotify", "блендер": "blender",
    "майнкрафт": "minecraft-launcher", "панель управления": "control",
}
SITES = {"ютуб": "https://youtube.com", "youtube": "https://youtube.com", "яндекс": "https://ya.ru",
         "гугл": "https://google.com", "вк": "https://vk.com", "почту": "https://mail.yandex.ru",
         "гитхаб": "https://github.com", "github": "https://github.com"}

pending = {"action": None}  # ожидание подтверждения опасных команд


def _run(cmd):
    if IS_WIN:
        subprocess.Popen(cmd, shell=True)


def _open_app(name):
    for k, v in APPS.items():
        if k in name:
            _run(f'start "" {v}')
            return f"Открываю {k}."
    for k, v in SITES.items():
        if k in name:
            webbrowser.open(v)
            return f"Открываю {k}."
    if name:
        _run(f'start "" "{name}"')
        return f"Пробую запустить {name}."
    return "Что открыть?"


def _volume_set(n):
    n = max(0, min(100, n))
    for _ in range(50):
        press("vol_down")
    for _ in range(n // 2):
        press("vol_up")
    return f"Громкость {n} процентов."


def _sleep():
    _run("rundll32.exe powrprof.dll,SetSuspendState 0,1,0")


def execute(text):
    """Возвращает ответ Алисы для фразы."""
    t = text.lower().replace("ё", "е").strip()
    t = re.sub(r"^(пожалуйста|алиса|ноутбук|на ноутбуке)\s+", "", t).strip()
    if not t:
        return "Я слушаю."

    if pending["action"]:
        act, pending["action"] = pending["action"], None
        if re.search(r"\b(да|подтвержда\w*|давай|выполняй)\b", t):
            if act == "shutdown":
                _run("shutdown /s /t 20")
                return "Выключаю ноутбук через двадцать секунд. Скажите «отмени выключение», чтобы остановить."
            if act == "restart":
                _run("shutdown /r /t 20")
                return "Перезагружаю через двадцать секунд."
        return "Хорошо, отменила."

    if re.search(r"отмен\w* (выключение|перезагрузк\w*)", t):
        _run("shutdown /a")
        return "Выключение отменено."
    if re.search(r"(выключи|выруби|заверши работу)( ноут\w*| компьютер| пк)?$", t) and "звук" not in t:
        pending["action"] = "shutdown"
        return "Точно выключить ноутбук? Скажите «подтверждаю»."
    if re.search(r"перезагрузи\w*( ноут\w*| компьютер| пк)?$", t):
        pending["action"] = "restart"
        return "Точно перезагрузить ноутбук? Скажите «подтверждаю»."
    if re.search(r"(заблокируй|блокировк\w*)", t):
        _run("rundll32.exe user32.dll,LockWorkStation")
        return "Ноутбук заблокирован."
    if re.search(r"(спящий режим|усыпи|сон)", t):
        _sleep()
        return "Перевожу ноутбук в спящий режим."

    m = re.search(r"громкость (?:на )?(\d{1,3})", t)
    if m:
        return _volume_set(int(m.group(1)))
    if re.search(r"(громче|прибавь|увеличь громкость)", t):
        for _ in range(5):
            press("vol_up")
        return "Сделала громче."
    if re.search(r"(тише|убавь|уменьши громкость)", t):
        for _ in range(5):
            press("vol_down")
        return "Сделала тише."
    if re.search(r"(выключи звук|без звука|заглуши)", t):
        press("vol_mute"); return "Звук выключен."
    if re.search(r"включи звук", t):
        press("vol_mute"); return "Звук включён."
    if re.search(r"(пауза|поставь на паузу|останови (музыку|видео))", t):
        press("play"); return "Пауза."
    if re.search(r"(продолжи|играй|воспроизведи)$", t):
        press("play"); return "Продолжаю."
    if re.search(r"(следующ\w+|дальше|переключи)( трек| песн\w+| видео)?$", t):
        press("next"); return "Следующий трек."
    if re.search(r"(предыдущ\w+|назад)( трек| песн\w+)?$", t):
        press("prev"); return "Предыдущий трек."
    if re.search(r"(закрой окно|закрой это)", t):
        press("alt", "f4"); return "Закрываю окно."
    if re.search(r"(сверни все|покажи рабочий стол)", t):
        press("win", "d"); return "Показываю рабочий стол."
    if re.search(r"скриншот|снимок экрана", t):
        press("win", "shift", "s"); return "Выберите область экрана."
    if re.search(r"(переключи окно|следующее окно)", t):
        press("alt", "tab"); return "Переключаю окно."

    m = re.search(r"(?:найди|загугли|поищи|погугли)(?: в (интернете|яндексе|гугле|ютубе))?\s+(.+)", t)
    if m:
        where, q = m.group(1) or "", urllib.parse.quote(m.group(2))
        if "ютуб" in where:
            url = f"https://www.youtube.com/results?search_query={q}"
        elif "гугл" in where:
            url = f"https://www.google.com/search?q={q}"
        else:
            url = f"https://yandex.ru/search/?text={q}"
        webbrowser.open(url)
        return f"Ищу: {m.group(2)}."

    m = re.search(r"(?:открой|запусти|включи)\s+(?:сайт\s+|программу\s+|приложение\s+)?(.+)", t)
    if m:
        return _open_app(m.group(1).strip())
    return "Не поняла команду для ноутбука. Скажите, например: открой хром или сделай громче."


HELP = [
    ("открой / запусти <программа или сайт>", "хром, блокнот, калькулятор, ютуб, стим, дискорд…"),
    ("найди <запрос> [в ютубе / в гугле]", "поиск в браузере"),
    ("громче / тише / громкость 40 / выключи звук", "громкость"),
    ("пауза / продолжи / следующий трек / назад", "медиа"),
    ("закрой окно / сверни все окна / переключи окно", "окна"),
    ("скриншот", "снимок экрана"),
    ("заблокируй ноутбук / спящий режим", "питание"),
    ("выключи ноутбук / перезагрузи → «подтверждаю»", "с подтверждением; «отмени выключение»"),
]
