"""Interactive, SSH-bound enrollment for the dedicated server collector."""
import argparse
import json
import re
import subprocess
import tkinter as tk
from tkinter import ttk

COMMAND = ["ssh", "-T", "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=yes",
           "-o", "ConnectTimeout=10", "hxy",
           "cd /opt/hxy-zhb-collector && /usr/bin/python3 -I -B credential_enroll.py"]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--replace-after", help="Exact failed server read-only run")
    run_id = parser.parse_args().replace_after
    if run_id and not re.fullmatch(r"[0-9]{8}T[0-9]{6}Z-[0-9a-f]{8}", run_id):
        parser.error("Invalid read-only run")
    command = COMMAND.copy()
    if run_id:
        command[-1] += " --replace-after " + run_id
    window = tk.Tk()
    window.title("荷小悦 · 智荟宝服务器自动登录")
    panel = ttk.Frame(window, padding=22)
    panel.grid()
    ttk.Label(panel, text="重新登记紫薇壹号店账号" if run_id else "为 hxy 服务器登记紫薇壹号店的智荟宝账号", font=("Microsoft YaHei UI", 12)).grid(
        row=0, column=0, columnspan=2, sticky="w", pady=(0, 10))
    description = ("上次未确认到荷小悦账号，已停止登录。重新填写并保存后，\n服务器可用标准 Chrome 再登录一次。"
                   if run_id else "仅供每日后台同步。凭据通过已验证的 SSH 连接提交，\n由 hxy 本机加密保存。")
    ttk.Label(panel, text=description).grid(
        row=1, column=0, columnspan=2, sticky="w", pady=(0, 12))
    ttk.Label(panel, text="智荟宝账号").grid(row=2, column=0, sticky="w")
    account = ttk.Entry(panel, width=34)
    account.grid(row=2, column=1, pady=5)
    ttk.Label(panel, text="密码").grid(row=3, column=0, sticky="w")
    password = ttk.Entry(panel, show="*", width=34)
    password.grid(row=3, column=1, pady=5)
    message = ttk.Label(panel, text="")
    message.grid(row=4, column=0, columnspan=2, sticky="w")

    saved = False

    def save():
        nonlocal saved
        if not account.get() or not password.get():
            message.configure(text="请填入账号和密码。")
            return
        data = json.dumps(dict(schema=1, origin="https://gray.aizhb.net",
                               tenant_id=1581452, shop_id=1581453,
                               account=account.get(), password=password.get()), ensure_ascii=False)
        try:
            result = subprocess.run(command, input=data.encode(), stdout=subprocess.PIPE,
                                    stderr=subprocess.DEVNULL, timeout=40,
                                    creationflags=subprocess.CREATE_NO_WINDOW)
            ok = result.returncode == 0 and result.stdout.strip() == b"credential_installed"
        except (OSError, subprocess.TimeoutExpired):
            ok = False
        if not ok:
            message.configure(text="未确认保存，请告知总控检查登记状态。")
            return
        saved = True
        password.delete(0, tk.END)
        account.delete(0, tk.END)
        button.state(["disabled"])
        message.configure(text="hxy 已加密保存。可以关闭此窗口。")
        if run_id:
            window.after(1300, window.destroy)

    button = ttk.Button(panel, text="在 hxy 加密保存", command=save)
    button.grid(row=5, column=1, sticky="e", pady=(12, 0))
    ttk.Button(panel, text="关闭", command=window.destroy).grid(row=5, column=0, sticky="w", pady=(12, 0))
    window.mainloop()
    return 0 if saved else 2


if __name__ == "__main__":
    raise SystemExit(main())
