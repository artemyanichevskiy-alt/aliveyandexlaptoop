"""Webhook для навыка Яндекс Диалогов: Алиса -> ноутбук."""
import json, threading, secrets
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import commands


class Server:
    def __init__(self, cfg, save_cfg, log):
        self.cfg, self.save_cfg, self.log = cfg, save_cfg, log
        self.httpd = None

    def handle(self, body):
        req = body.get("request", {})
        sess = body.get("session", {})
        uid = sess.get("user", {}).get("user_id") or sess.get("application", {}).get("application_id", "")
        text = (req.get("command") or req.get("original_utterance") or "").strip()
        allowed = self.cfg.get("allowed_users", [])
        if uid not in allowed:
            code = self.cfg.get("pair_code", "")
            digits = "".join(c for c in text if c.isdigit())
            spoken = {"ноль": "0", "один": "1", "два": "2", "три": "3", "четыре": "4",
                      "пять": "5", "шесть": "6", "семь": "7", "восемь": "8", "девять": "9"}
            for w in text.lower().split():
                digits += spoken.get(w, "")
            if code and digits == code:
                allowed.append(uid)
                self.cfg["allowed_users"] = allowed
                self.cfg["pair_code"] = ""
                self.save_cfg()
                self.log("Алиса подключена к ноутбуку (новый пользователь).")
                reply = "Готово! Ноутбук подключён. Говорите команды, например: открой хром."
            else:
                reply = "Назовите код подключения, который показан в приложении на ноутбуке."
        else:
            if sess.get("new") and not text:
                reply = "Ноутбук на связи. Что сделать?"
            elif text.lower() in ("хватит", "выход", "стоп", "закончить"):
                self.log("Сессия завершена.")
                return {"response": {"text": "Хорошо, отключаюсь.", "end_session": True},
                        "session": sess, "version": body.get("version", "1.0")}
            else:
                self.log(f"Команда: {text}")
                try:
                    reply = commands.execute(text)
                except Exception as e:
                    reply = "Не получилось выполнить команду."
                    self.log(f"Ошибка: {e}")
        return {"response": {"text": reply, "tts": reply, "end_session": False},
                "session": sess, "version": body.get("version", "1.0")}

    def start(self, port):
        srv = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                self.send_response(200); self.end_headers()
                self.wfile.write("Alice Laptop работает".encode())

            def do_POST(self):
                if self.path.strip("/") != srv.cfg["secret"]:
                    self.send_response(404); self.end_headers(); return
                try:
                    n = int(self.headers.get("Content-Length", 0))
                    out = srv.handle(json.loads(self.rfile.read(n) or b"{}"))
                except Exception as e:
                    srv.log(f"Ошибка запроса: {e}")
                    out = {"response": {"text": "Ошибка.", "end_session": False}, "version": "1.0"}
                data = json.dumps(out, ensure_ascii=False).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

        self.httpd = ThreadingHTTPServer(("127.0.0.1", port), H)
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def stop(self):
        if self.httpd:
            self.httpd.shutdown(); self.httpd.server_close(); self.httpd = None
