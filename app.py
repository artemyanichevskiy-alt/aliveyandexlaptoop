"""Alice Laptop - Яндекс Станции рядом + управление ноутбуком голосом через Алису."""
import json, os, queue, random, re, secrets, shutil, subprocess, sys, threading, time
import tkinter as tk
from tkinter import ttk, messagebox
import mdns, commands
from server import Server

PORT = 8765
BASE = os.path.dirname(os.path.abspath(sys.argv[0] if getattr(sys, "frozen", False) else __file__))
CFG_DIR = os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")), "AliceLaptop")
CFG_FILE = os.path.join(CFG_DIR, "config.json")
BG, CARD, FG, ACC, DIM = "#14121f", "#1f1c30", "#f2efff", "#7c5cff", "#9a94b8"


def load_cfg():
    try:
        with open(CFG_FILE, encoding="utf-8") as f:
            c = json.load(f)
    except Exception:
        c = {}
    c.setdefault("secret", secrets.token_urlsafe(12))
    c.setdefault("allowed_users", [])
    c.setdefault("pair_code", "")
    c.setdefault("my_station", "")
    return c


def save_cfg(c):
    os.makedirs(CFG_DIR, exist_ok=True)
    with open(CFG_FILE, "w", encoding="utf-8") as f:
        json.dump(c, f, ensure_ascii=False, indent=2)


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Alice Laptop")
        self.geometry("820x600")
        self.configure(bg=BG)
        self.cfg = load_cfg()
        save_cfg(self.cfg)
        self.logq = queue.Queue()
        self.server = Server(self.cfg, lambda: save_cfg(self.cfg), self.log)
        self.tunnel = None
        self.public_url = ""
        self.stations = []
        self._style()
        self._ui()
        self.after(200, self._pump)
        self.protocol("WM_DELETE_WINDOW", self._close)
        self.after(400, self.scan)

    # ---------- оформление ----------
    def _style(self):
        s = ttk.Style(self)
        s.theme_use("clam")
        s.configure(".", background=BG, foreground=FG, fieldbackground=CARD, font=("Segoe UI", 10))
        s.configure("TNotebook", background=BG, borderwidth=0)
        s.configure("TNotebook.Tab", background=CARD, foreground=DIM, padding=(16, 8))
        s.map("TNotebook.Tab", background=[("selected", ACC)], foreground=[("selected", "#fff")])
        s.configure("TButton", background=ACC, foreground="#fff", padding=(14, 8), borderwidth=0)
        s.map("TButton", background=[("active", "#9277ff")])
        s.configure("Treeview", background=CARD, foreground=FG, fieldbackground=CARD, rowheight=30, borderwidth=0)
        s.configure("Treeview.Heading", background=BG, foreground=DIM)
        s.map("Treeview", background=[("selected", ACC)])
        s.configure("H.TLabel", font=("Segoe UI", 15, "bold"))
        s.configure("D.TLabel", foreground=DIM)

    def _ui(self):
        nb = ttk.Notebook(self)
        nb.pack(fill="both", expand=True, padx=12, pady=12)
        self.t1, self.t2, self.t3, self.t4 = (ttk.Frame(nb, padding=14) for _ in range(4))
        for t, n in ((self.t1, "Колонки"), (self.t2, "Подключение Алисы"), (self.t3, "Команды"), (self.t4, "Журнал")):
            nb.add(t, text=n)
        # --- колонки
        ttk.Label(self.t1, text="Яндекс Станции рядом", style="H.TLabel").pack(anchor="w")
        ttk.Label(self.t1, text="Ищу колонки в вашей Wi-Fi сети (ноутбук и колонка должны быть в одной сети).",
                  style="D.TLabel").pack(anchor="w", pady=(0, 8))
        cols = ("name", "ip", "platform", "id")
        self.tree = ttk.Treeview(self.t1, columns=cols, show="headings", height=10)
        for c, t, w in (("name", "Название", 220), ("ip", "IP", 120), ("platform", "Модель", 150), ("id", "ID устройства", 260)):
            self.tree.heading(c, text=t); self.tree.column(c, width=w)
        self.tree.pack(fill="both", expand=True)
        row = ttk.Frame(self.t1); row.pack(fill="x", pady=10)
        self.scan_btn = ttk.Button(row, text="🔍 Сканировать", command=self.scan); self.scan_btn.pack(side="left")
        ttk.Button(row, text="✔ Это моя колонка", command=self.mark_mine).pack(side="left", padx=8)
        self.scan_lbl = ttk.Label(row, text="", style="D.TLabel"); self.scan_lbl.pack(side="left", padx=8)
        self.mine_lbl = ttk.Label(self.t1, text="", style="D.TLabel"); self.mine_lbl.pack(anchor="w")
        self._mine()
        # --- подключение
        ttk.Label(self.t2, text="Подключить Алису к ноутбуку", style="H.TLabel").pack(anchor="w")
        steps = ("1. Нажмите «Запустить» - приложение поднимет сервер и интернет-туннель.\n"
                 "2. Скопируйте адрес (Webhook URL) и вставьте его в навык на dialogs.yandex.ru\n"
                 "    (Создать диалог → Навык в Алисе → Backend: Webhook URL). Название: «Ноутбук».\n"
                 "3. Нажмите «Новый код» и скажите колонке: «Алиса, запусти навык Ноутбук».\n"
                 "4. Назовите код - и Алиса подключена. Дальше: «открой хром», «сделай громче» и т.д.")
        ttk.Label(self.t2, text=steps, style="D.TLabel", justify="left").pack(anchor="w", pady=8)
        r = ttk.Frame(self.t2); r.pack(fill="x", pady=6)
        self.start_btn = ttk.Button(r, text="▶ Запустить", command=self.toggle); self.start_btn.pack(side="left")
        ttk.Button(r, text="🔑 Новый код", command=self.new_code).pack(side="left", padx=8)
        ttk.Button(r, text="⛔ Отвязать Алису", command=self.unpair).pack(side="left")
        self.status = ttk.Label(self.t2, text="● Остановлено", style="D.TLabel"); self.status.pack(anchor="w", pady=8)
        ttk.Label(self.t2, text="Webhook URL:").pack(anchor="w")
        self.url_var = tk.StringVar()
        e = ttk.Entry(self.t2, textvariable=self.url_var, state="readonly"); e.pack(fill="x", pady=4)
        ttk.Button(self.t2, text="Копировать адрес", command=self.copy_url).pack(anchor="w")
        self.code_lbl = ttk.Label(self.t2, text="", font=("Segoe UI", 26, "bold")); self.code_lbl.pack(anchor="w", pady=12)
        self.users_lbl = ttk.Label(self.t2, text="", style="D.TLabel"); self.users_lbl.pack(anchor="w")
        self._users()
        # --- команды
        ttk.Label(self.t3, text="Что умеет Алиса на ноутбуке", style="H.TLabel").pack(anchor="w", pady=(0, 8))
        for ph, d in commands.HELP:
            f = ttk.Frame(self.t3); f.pack(fill="x", pady=2)
            ttk.Label(f, text="🎙 " + ph).pack(anchor="w"); ttk.Label(f, text=d, style="D.TLabel").pack(anchor="w", padx=22)
        ttk.Label(self.t3, text="Проверка без колонки:").pack(anchor="w", pady=(14, 2))
        r = ttk.Frame(self.t3); r.pack(fill="x")
        self.test_var = tk.StringVar()
        en = ttk.Entry(r, textvariable=self.test_var); en.pack(side="left", fill="x", expand=True)
        en.bind("<Return>", lambda e: self.test())
        ttk.Button(r, text="Выполнить", command=self.test).pack(side="left", padx=8)
        # --- журнал
        self.logbox = tk.Text(self.t4, bg=CARD, fg=FG, relief="flat", state="disabled", font=("Consolas", 10))
        self.logbox.pack(fill="both", expand=True)

    # ---------- логика ----------
    def log(self, msg):
        self.logq.put(time.strftime("[%H:%M:%S] ") + msg)

    def _pump(self):
        try:
            while True:
                m = self.logq.get_nowait()
                self.logbox.config(state="normal"); self.logbox.insert("end", m + "\n")
                self.logbox.see("end"); self.logbox.config(state="disabled")
                if "подключена" in m:
                    self._users(); self.code_lbl.config(text="")
        except queue.Empty:
            pass
        self.after(200, self._pump)

    def scan(self):
        self.scan_btn.config(state="disabled"); self.scan_lbl.config(text="Сканирую…")
        def work():
            try:
                res = mdns.scan(4.5)
            except Exception as e:
                res = []; self.log(f"Ошибка сканирования: {e}")
            self.after(0, lambda: self._scan_done(res))
        threading.Thread(target=work, daemon=True).start()

    def _scan_done(self, res):
        self.stations = res
        self.tree.delete(*self.tree.get_children())
        for s in res:
            self.tree.insert("", "end", values=(s["name"], s["ip"], s["platform"], s["id"]))
        self.scan_btn.config(state="normal")
        self.scan_lbl.config(text=f"Найдено: {len(res)}" if res else "Колонок не найдено - проверьте Wi-Fi")
        self.log(f"Сканирование: найдено колонок {len(res)}")

    def mark_mine(self):
        sel = self.tree.selection()
        if not sel:
            return messagebox.showinfo("Колонка", "Выберите колонку в списке.")
        self.cfg["my_station"] = self.tree.item(sel[0])["values"][0]
        save_cfg(self.cfg); self._mine()

    def _mine(self):
        n = self.cfg.get("my_station")
        self.mine_lbl.config(text=f"Моя колонка: {n}" if n else "Колонка не выбрана")

    def _users(self):
        n = len(self.cfg["allowed_users"])
        self.users_lbl.config(text=f"Подключено аккаунтов Алисы: {n}")

    def toggle(self):
        if self.server.httpd:
            self.server.stop()
            if self.tunnel:
                self.tunnel.terminate(); self.tunnel = None
            self.public_url = ""; self.url_var.set("")
            self.start_btn.config(text="▶ Запустить"); self.status.config(text="● Остановлено")
            return self.log("Сервер остановлен.")
        try:
            self.server.start(PORT)
        except OSError as e:
            return messagebox.showerror("Ошибка", f"Порт {PORT} занят: {e}")
        self.start_btn.config(text="■ Остановить"); self.status.config(text="● Сервер работает, запускаю туннель…")
        self.log(f"Локальный сервер на порту {PORT}.")
        self.start_tunnel()

    def start_tunnel(self):
        exe = shutil.which("cloudflared") or next((p for p in (os.path.join(BASE, "cloudflared.exe"),
                                                              os.path.join(BASE, "cloudflared")) if os.path.exists(p)), None)
        if not exe:
            self.status.config(text="● Сервер работает, но cloudflared не найден")
            self.url_var.set(f"http://localhost:{PORT}/{self.cfg['secret']}")
            return self.log("cloudflared не найден. Положите cloudflared.exe рядом с приложением или укажите свой https-адрес.")
        flags = 0x08000000 if sys.platform.startswith("win") else 0
        self.tunnel = subprocess.Popen([exe, "tunnel", "--url", f"http://127.0.0.1:{PORT}", "--no-autoupdate"],
                                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, creationflags=flags)
        def read():
            for line in self.tunnel.stdout:
                m = re.search(r"https://[a-z0-9-]+\.trycloudflare\.com", line)
                if m:
                    url = f"{m.group(0)}/{self.cfg['secret']}"
                    self.after(0, lambda u=url: self._tunnel_ok(u)); break
        threading.Thread(target=read, daemon=True).start()

    def _tunnel_ok(self, url):
        self.public_url = url; self.url_var.set(url)
        self.status.config(text="● Работает. Вставьте адрес в навык на dialogs.yandex.ru")
        self.log("Туннель готов: " + url)

    def copy_url(self):
        if self.url_var.get():
            self.clipboard_clear(); self.clipboard_append(self.url_var.get())
            self.log("Адрес скопирован.")

    def new_code(self):
        self.cfg["pair_code"] = "".join(random.choice("0123456789") for _ in range(4))
        save_cfg(self.cfg); self.code_lbl.config(text="Код: " + self.cfg["pair_code"])
        self.log("Создан новый код подключения.")

    def unpair(self):
        if messagebox.askyesno("Отвязать", "Алиса больше не сможет управлять ноутбуком. Продолжить?"):
            self.cfg["allowed_users"] = []; save_cfg(self.cfg); self._users(); self.log("Все аккаунты отвязаны.")

    def test(self):
        t = self.test_var.get().strip()
        if t:
            self.log(f"Тест: {t} → {commands.execute(t)}")
            self.test_var.set("")

    def _close(self):
        self.server.stop()
        if self.tunnel:
            self.tunnel.terminate()
        self.destroy()


if __name__ == "__main__":
    App().mainloop()
