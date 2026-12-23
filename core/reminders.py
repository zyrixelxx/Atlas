from .whenparse import extract_when, fmt_clock, fmt_days, fmt_duration, fmt_when, split_schedule


class Reminders:
    def _need_sched(self):
        if self.scheduler is None:
            raise RuntimeError(self.t("Планировщик не запущен.", "Scheduler is not running."))

    def tool_set_timer(self, seconds, label=""):
        self._need_sched()
        seconds = int(float(seconds))
        if not 1 <= seconds <= 7 * 24 * 3600:
            return self.t("Таймер можно поставить от одной секунды до семи суток.", "Timer: 1 second to 7 days.")
        self.scheduler.add_timer(seconds, label)
        tail = f" «{label}»" if label else ""
        return self.t(f"Таймер{tail} на {fmt_duration(seconds, True)} запущен{self._sir()}.", f"Timer set for {seconds // 3600:d}:{seconds // 60 % 60:02d}:{seconds % 60:02d}.")

    def tool_set_reminder(self, when, text=""):
        """when — «через 20 минут», «в 18:30», «завтра в 9 утра» (можно вместе с текстом напоминания)."""
        self._need_sched()
        import datetime as _dt
        now = _dt.datetime.now()
        r = extract_when(f"{when} {text}".strip(), now)
        if not r:
            return self.t("Не понял, когда напомнить. Скажите, например: «напомни через 20 минут выключить плиту» или «напомни завтра в 9 утра про встречу».",
                          "I did not get when. Say: remind me in 20 minutes to ...")
        if r["due"] <= now:
            return self.t("Это время уже прошло. Назовите время в будущем.", "That time has already passed.")
        label = (text or "").strip() or r["rest"]
        self.scheduler.add_at(r["due"].timestamp(), label or self.t("Напоминание", "Reminder"), "reminder")
        tail = f": {label}" if label else ""
        return self.t(f"Хорошо{self._sir()}, напомню {fmt_when(r['due'], now)}{tail}.", f"I will remind you on {r['due']:%Y-%m-%d at %H:%M}{tail}.")

    def tool_list_timers(self):
        self._need_sched()
        import time as _t
        items = self.scheduler.list_timers()
        if not items:
            return self.t("Активных таймеров и напоминаний нет.", "No active timers.")
        now = _t.time()
        rows = []
        for it in items[:6]:
            left = self.t(fmt_duration(it["due"] - now), f'{max(0, round(it["due"] - now))} s')
            name = it.get("label") or (self.t("таймер на " + fmt_duration(it.get("dur") or 0, True), f'timer for {it["dur"]} s') if it.get("dur") else self.t("напоминание", "reminder"))
            rows.append(f"{name}: " + self.t(f"до сигнала {left}", f"{left} left"))
        return "; ".join(rows) + "."

    def tool_cancel_timer(self, which=""):
        self._need_sched()
        gone = self.scheduler.cancel(which)
        if not gone:
            return self.t("Не нашёл такой таймер.", "No such timer.")
        if len(gone) == 1:
            return self.t("Таймер отменён.", "Timer cancelled.") if gone[0]["kind"] == "timer" else self.t("Напоминание отменено.", "Reminder cancelled.")
        return self.t(f"Отменил: {len(gone)}.", f"Cancelled {len(gone)}.")

    def tool_schedule_task(self, when, task):
        """Добавить задачу в расписание: when — «каждый день в 9:00», «по будням в 8:30»; task — фраза, как если бы вы сказали её сами."""
        self._need_sched()
        import datetime as _dt
        now = _dt.datetime.now()
        sp = split_schedule(f"{when} {task}", now) or split_schedule(f"запланируй {when} {task}", now)
        task = (task or "").strip()
        if not sp or not task:
            return self.t("Не понял расписание. Скажите, например: «каждый день в 9 утра открывай почту» или «по будням в 8:30 включай рабочий режим».",
                          "Could not parse the schedule.")
        job = {"name": sp["task"][:40], "time": fmt_clock(sp["h"], sp["mi"]), "days": sp["days"] or [], "enabled": True}
        if sp["days"] is None:
            job["date"] = sp["due"].strftime("%Y-%m-%d")
        if sp["task"].startswith("напомни"):
            job["say"] = self.t("Напоминаю: ", "Reminder: ") + sp["task"].replace("напомни", "", 1).strip()
        else:
            job["phrase"] = sp["task"]
        try:
            self.scheduler.put_job(job)
        except ValueError as e:
            return str(e)
        when_txt = fmt_days(sp["days"]) if sp["days"] else fmt_when(sp["due"], now).split(" в ")[0]
        return self.t(f"Добавил в расписание: {when_txt} в {job['time']} — «{sp['task']}».", f"Scheduled: {when_txt} {job['time']} — {sp['task']}.")

    # --- питание и яркость ---
