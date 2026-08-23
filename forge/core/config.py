import json
import os


class ConfigStore:
    """
    Простое персистентное хранилище настроек Forge.
    Читает/пишет один JSON-файл. Ничего не знает о том, что в нём лежит -
    остальные модули (SessionManager, SearchEngineManager, HistoryManager)
    сами читают и пишут свои ключи в self.data.
    """

    DEFAULT_PATH = os.path.expanduser("~/.config/forge/config.json")

    def __init__(self, path=None):
        self.path = path or self.DEFAULT_PATH
        self.data = self._load()

    def _load(self):
        try:
            with open(self.path, "r", encoding="utf-8") as f:
                return json.load(f)
        except (FileNotFoundError, json.JSONDecodeError):
            return {}

    def save(self):
        try:
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            tmp_path = self.path + ".tmp"
            with open(tmp_path, "w", encoding="utf-8") as f:
                json.dump(self.data, f, indent=2, ensure_ascii=False)
            # Атомарная замена - если что-то оборвётся посреди записи
            # (крэш, отключение питания), старый конфиг не побьётся.
            os.replace(tmp_path, self.path)
        except OSError:
            # Не роняем браузер из-за проблем с диском/правами -
            # в худшем случае просто не сохранится текущее состояние.
            pass
