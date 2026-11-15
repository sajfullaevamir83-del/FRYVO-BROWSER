class HistoryManager:
    """
    История переходов по каждой сессии. Хранится в общем конфиге под
    ключом "history": {"<session>": ["url1", "url2", ...]}.

    Записывает только то, что реально было выполнено командой /F GO,
    /F OPEN или /F SEARCH из терминала - переходы по ссылкам внутри
    самой страницы браузера сюда не попадают (это ограничение текущей
    архитектуры: browser_manager не сообщает CLI о внутренней навигации).
    """

    MAX_PER_SESSION = 500
    DEFAULT_LIST_LIMIT = 20

    def __init__(self, config=None):
        self.config = config
        self.data = {}
        if config is not None:
            self.data = config.data.setdefault("history", {})

    def _save(self):
        if self.config is not None:
            self.config.save()

    def record(self, session, url):
        if not session or not url:
            return
        entries = self.data.setdefault(session, [])
        if entries and entries[-1] == url:
            # Не дублируем подряд идущие одинаковые переходы
            # (например, /F RELOAD не должен раздувать историю).
            return
        entries.append(url)
        if len(entries) > self.MAX_PER_SESSION:
            del entries[: len(entries) - self.MAX_PER_SESSION]
        self._save()

    def get_url(self, session, index):
        entries = self.data.get(session, [])
        if index < 1 or index > len(entries):
            return None
        return entries[index - 1]

    def list_history(self, session, term, args=""):
        entries = self.data.get(session, [])
        if not entries:
            return term.print(f"No history for workspace '{session}'.")

        show_all = args.strip().upper() == "ALL"
        limit = len(entries) if show_all else min(self.DEFAULT_LIST_LIMIT, len(entries))
        start = len(entries) - limit

        term.print(f"History for workspace '{session}' ({len(entries)} total, most recent last):\n")
        for i in range(start, len(entries)):
            term.print(f"  {i + 1:>3}  {entries[i]}")

        if not show_all and start > 0:
            term.print(
                f"\n  ...{start} earlier entries hidden. "
                f"Use /F HISTORY LIST ALL to show everything."
            )

    def clear(self, session, term):
        if session in self.data:
            self.data[session] = []
            self._save()
        term.print(f"Cleared history for workspace '{session}'.")

    def clear_all(self, term):
        self.data.clear()
        self._save()
        term.print("Cleared history for all workspaces.")
