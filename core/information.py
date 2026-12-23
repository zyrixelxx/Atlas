import datetime
import re
import webbrowser
import requests

WMO = {0: "ясно", 1: "в основном ясно", 2: "переменная облачность", 3: "пасмурно", 45: "туман", 48: "изморозь",
       51: "лёгкая морось", 53: "морось", 55: "сильная морось", 61: "небольшой дождь", 63: "дождь", 65: "сильный дождь",
       71: "небольшой снег", 73: "снег", 75: "сильный снегопад", 80: "ливни", 81: "сильные ливни", 82: "очень сильные ливни",
       95: "гроза", 96: "гроза с градом", 99: "сильная гроза с градом"}
class Information:
    # --- курс валют (официальный API НБУ, ключ не нужен) ---
    CUR_WORDS = {"usd": ("USD", "доллар", "доллара", "долларов"), "eur": ("EUR", "евро", "евро", "евро"),
                 "pln": ("PLN", "злотый", "злотых", "злотых"), "gbp": ("GBP", "фунт", "фунта", "фунтов"),
                 "chf": ("CHF", "франк", "франка", "франков"), "cny": ("CNY", "юань", "юаня", "юаней"),
                 "jpy": ("JPY", "иена", "иены", "иен"), "try": ("TRY", "лира", "лиры", "лир"),
                 "czk": ("CZK", "крона", "кроны", "крон"), "cad": ("CAD", "канадский доллар", "канадского доллара", "канадских долларов")}

    @staticmethod
    def _grn(v):
        if abs(v - round(v)) > 1e-9:
            return "гривны"                 # дробное число: «45,08 гривны»
        n = int(abs(v)) % 100
        w = "гривен" if 11 <= n <= 14 else {1: "гривна", 2: "гривны", 3: "гривны", 4: "гривны"}.get(n % 10, "гривен")
        return w

    def tool_get_rate(self, currency="usd", amount=1):
        """Официальный курс НБУ. Никогда не отвечаем «из головы»: нет данных — так и говорим."""
        c = (currency or "usd").strip().lower()
        code = next((k for k, v in self.CUR_WORDS.items() if c == k or c.startswith(v[1][:5].lower()) or c == v[0].lower()), None)
        if not code:
            return self.t(f"Такую валюту не знаю: {currency}.", f"Unknown currency {currency}.")
        iso = self.CUR_WORDS[code][0]
        try:
            r = requests.get("https://bank.gov.ua/NBUStatService/v1/statdirectory/exchange", params={"valcode": iso, "json": ""}, timeout=7)
            row = r.json()[0]
            rate, date = float(row["rate"]), row.get("exchangedate", "")
        except Exception:
            return self.t("Не получилось узнать курс: сайт Нацбанка не отвечает. Называть цифру на глаз не стану.",
                          "Could not get the rate: the NBU site is not responding. I won't guess a number.")
        try:
            amount = float(amount or 1)
        except Exception:
            amount = 1.0
        fmt = lambda x: f"{x:,.2f}".replace(",", " ").replace(".", ",")
        name = self.CUR_WORDS[code][1]
        if amount == 1:
            return self.t(f"Официальный курс НБУ на {date}: один {name} — {fmt(rate)} {self._grn(rate)}. В обменниках обычно чуть иначе.",
                          f"NBU official rate on {date}: 1 {iso} = {fmt(rate)} UAH.")
        total = rate * amount
        return self.t(f"По курсу НБУ на {date}: {amount:g} {iso} — это {fmt(total)} {self._grn(total)}.",
                      f"NBU rate on {date}: {amount:g} {iso} = {fmt(total)} UAH.")

    # --- ютуб и музыка ---
    # --- время, погода, система ---
    def tool_get_time(self, what="time"):
        now = datetime.datetime.now()
        if what == "date":
            months = ["января", "февраля", "марта", "апреля", "мая", "июня", "июля", "августа", "сентября",
                      "октября", "ноября", "декабря"]
            days = ["понедельник", "вторник", "среда", "четверг", "пятница", "суббота", "воскресенье"]
            return self.t(f"Сегодня {days[now.weekday()]}, {now.day} {months[now.month - 1]} {now.year} года.",
                          now.strftime("Today is %A, %B %d, %Y."))
        return self.t(f"Сейчас {now.strftime('%H:%M')}{self._sir()}.", now.strftime("It is %H:%M."))

    def weather_data(self, city="", tomorrow=False):
        city = (city or self.cfg["city"]).strip()
        lang = "ru" if self.cfg["language"] == "ru" else "en"
        geo = None
        variants = [city] + [city[:-k] for k in (1, 2, 3) if len(city) - k >= 3]
        for v in variants:
            r = requests.get("https://geocoding-api.open-meteo.com/v1/search",
                             params={"name": v, "count": 1, "language": lang}, timeout=8).json()
            if r.get("results"):
                geo = r["results"][0]
                break
        if not geo:
            raise RuntimeError(self.t(f"город «{city}» не найден", f"city “{city}” not found"))
        w = requests.get("https://api.open-meteo.com/v1/forecast", params={
            "latitude": geo["latitude"], "longitude": geo["longitude"], "timezone": "auto", "forecast_days": 2,
            "current": "temperature_2m,apparent_temperature,relative_humidity_2m,weather_code,wind_speed_10m",
            "daily": "temperature_2m_max,temperature_2m_min,precipitation_probability_max,weather_code"},
            timeout=8).json()
        return geo, w

    def tool_get_weather(self, city="", tomorrow=False):
        geo, w = self.weather_data(city, tomorrow)
        name = geo.get("name", city)
        d = w["daily"]
        if tomorrow:
            i = 1
            desc = WMO.get(d["weather_code"][i], "")
            return self.t(
                f"Завтра в городе {name}: {desc}, от {round(d['temperature_2m_min'][i])} до "
                f"{round(d['temperature_2m_max'][i])} градусов, вероятность осадков {d['precipitation_probability_max'][i]} процентов.",
                f"Tomorrow in {name}: {desc}, {round(d['temperature_2m_min'][i])} to {round(d['temperature_2m_max'][i])} degrees.")
        c = w["current"]
        desc = WMO.get(c["weather_code"], "")
        return self.t(
            f"{name}: сейчас {round(c['temperature_2m'])} градусов, ощущается как {round(c['apparent_temperature'])}, {desc}. "
            f"Ветер {round(c['wind_speed_10m'])} километров в час, влажность {c['relative_humidity_2m']} процентов. "
            f"Днём до {round(d['temperature_2m_max'][0])}.",
            f"{name}: {round(c['temperature_2m'])} degrees now, feels like {round(c['apparent_temperature'])}, {desc}.")

    def tool_news_brief(self, query="", open=False):
        """Главные заголовки прямо из ленты, без модели: она выдумывала «новостей нет» и подсовывала погоду."""
        try:
            rows = self.sources.news(query or "", "", 3)
        except Exception as e:
            return self.t(f"Не получилось получить новости: {e}", f"Failed to get news: {e}")
        if open:
            try:
                webbrowser.open_new_tab(self.sources.news_url())
            except Exception:
                pass
        if not rows:
            return self.t("По этому запросу новостей не нашёл.", "No news found.")
        heads = [re.sub(r"\s+[-–—]\s+[^-–—]{2,40}$", "", r["title"]).strip().rstrip(".") for r in rows]
        return (self.t("Открываю новости. ", "Opening news. ") if open else "") + self.t("Главное: ", "Top stories: ") + "; ".join(heads) + "."

    def tool_system_info(self):
        import psutil
        cpu = psutil.cpu_percent(interval=0.1)
        ram = psutil.virtual_memory()
        parts = [self.t(f"Процессор загружен на {round(cpu)} процентов", f"CPU {round(cpu)} percent"),
                 self.t(f"память занята на {round(ram.percent)} процентов", f"RAM {round(ram.percent)} percent")]
        b = psutil.sensors_battery()
        if b:
            parts.append(self.t(f"заряд батареи {round(b.percent)} процентов", f"battery {round(b.percent)} percent"))
        return ", ".join(parts) + "."

    # --- память ---
