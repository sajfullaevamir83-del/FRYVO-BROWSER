from urllib.parse import quote


class SearchEngineManager:
    """
    Хранит список поисковиков и текущий выбранный (используется командой
    /F SEARCH). URL-шаблон каждого движка должен содержать плейсхолдер
    {q}, куда подставляется URL-encoded запрос.
    """

    def __init__(self):
        self.engines = {
            "google": "https://www.google.com/search?q={q}",
            "duckduckgo": "https://duckduckgo.com/?q={q}",
            "bing": "https://www.bing.com/search?q={q}",
            "yandex": "https://yandex.com/search/?text={q}",
        }
        # Короткие алиасы для удобства /F ENGINE SET ddg
        self.aliases = {
            "ddg": "duckduckgo",
            "g": "google",
            "b": "bing",
            "y": "yandex",
        }
        self.current = "google"

    def _resolve(self, name):
        name = name.lower()
        return self.aliases.get(name, name)

    def set_engine(self, name, term):
        if not name:
            return term.print("Missing argument: <engine>")
        key = self._resolve(name)
        if key not in self.engines:
            return term.print(
                f"Unknown engine '{name}'. Use /F ENGINE LIST to see available options."
            )
        self.current = key
        term.print(f"Default search engine set to: {key}")

    def add_engine(self, args, term):
        parts = args.split(" ", 1)
        if len(parts) < 2 or not parts[0]:
            return term.print(
                "Usage: /F ENGINE ADD <name> <url_template>\n"
                "The URL template must contain {q} where the query goes.\n"
                "Example: /F ENGINE ADD startpage https://www.startpage.com/sp/search?query={q}"
            )
        name, url = parts[0].lower(), parts[1].strip()
        if "{q}" not in url:
            return term.print("Error: URL template must contain a {q} placeholder for the query.")
        self.engines[name] = url
        term.print(f"Added search engine: {name}")

    def remove_engine(self, name, term):
        if not name:
            return term.print("Missing argument: <engine>")
        key = self._resolve(name)
        if key not in self.engines:
            return term.print(f"Unknown engine '{name}'.")
        if key == self.current:
            return term.print("Error: Cannot remove the currently active engine. Switch first.")
        del self.engines[key]
        term.print(f"Removed search engine: {key}")

    def list_engines(self, term):
        term.print("Search engines:\n")
        for name, url in self.engines.items():
            marker = "●" if name == self.current else " "
            term.print(f"{marker} {name:<12} {url}")

    def build_url(self, query):
        template = self.engines[self.current]
        return template.replace("{q}", quote(query))
