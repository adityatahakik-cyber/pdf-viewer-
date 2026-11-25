import os
import json
import time


class Settings:
    def __init__(self):
        base = os.environ.get("APPDATA") or os.path.join(os.path.expanduser("~"), ".config")
        self.dir = os.path.join(base, "PDF_Viewer")
        os.makedirs(self.dir, exist_ok=True)
        self.path = os.path.join(self.dir, "settings.json")
        try:
            with open(self.path, "r", encoding="utf-8") as f:
                self.data = json.load(f)
        except Exception:
            self.data = {}

    def get(self, key, default=None):
        return self.data.get(key, default)

    def set(self, key, value):
        self.data[key] = value

    # ---- recent files --------------------------------------------------------
    def recent(self):
        return [p for p in self.data.get("recent", []) if os.path.exists(p)]

    def add_recent(self, path):
        lst = [p for p in self.data.get("recent", []) if os.path.normcase(p) != os.path.normcase(path)]
        self.data["recent"] = ([path] + lst)[:12]

    def clear_recent(self):
        self.data["recent"] = []

    # ---- per-file view state -------------------------------------------------
    def file_state(self, path):
        return self.data.get("files", {}).get(os.path.normcase(path))

    def set_file_state(self, path, state):
        files = self.data.setdefault("files", {})
        state = dict(state, ts=time.time())
        files[os.path.normcase(path)] = state
        if len(files) > 300:
            for k, _ in sorted(files.items(), key=lambda kv: kv[1].get("ts", 0))[: len(files) - 300]:
                del files[k]

    # ---- pinned files ---------------------------------------------------------
    def pinned(self):
        return [p for p in self.data.get("pinned", []) if os.path.exists(p)]

    def is_pinned(self, path):
        return any(os.path.normcase(p) == os.path.normcase(path)
                   for p in self.data.get("pinned", []))

    def set_pinned(self, path, on):
        lst = [p for p in self.data.get("pinned", [])
               if os.path.normcase(p) != os.path.normcase(path)]
        if on:
            lst.append(path)
        self.data["pinned"] = lst[:20]

    # ---- the user's own bookmarks, kept per file ---------------------------------
    def bookmarks(self, path):
        return list(self.data.get("bookmarks", {}).get(os.path.normcase(path), []))

    def set_bookmarks(self, path, items):
        allb = self.data.setdefault("bookmarks", {})
        key = os.path.normcase(path)
        if items:
            allb[key] = items
        else:
            allb.pop(key, None)

    def save(self):
        tmp = self.path + ".tmp"
        try:
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(self.data, f, indent=1)
            os.replace(tmp, self.path)
        except Exception:
            pass
