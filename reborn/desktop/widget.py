"""Floating REBORN Windows desktop copilot."""
import os
import queue
import threading
import tkinter as tk
from tkinter import messagebox
from .widget_backend import app_request, explicit_new, write_request, open_or_reuse, append_notepad, inspect_desktop, WidgetResult

BG = "#101520"
PANEL = "#202938"
EDGE = "#354258"
BLUE = "#B0C7FF"
WHITE = "#F3F6FC"
MUTED = "#96A3B9"


class DesktopWidget:
    def __init__(self, root):
        self.root = root
        self.root.title("REBORN")
        self.root.overrideredirect(True)
        self.root.attributes("-topmost", True)
        self.root.configure(bg=EDGE)
        self.x = max(0, root.winfo_screenwidth() - 96)
        self.y = max(0, root.winfo_screenheight() - 160)
        self.expanded = False
        self.busy = False
        self.results = queue.Queue()
        self.cloud = tk.BooleanVar(value=False)
        self.fallback = tk.BooleanVar(value=False)
        self.goal = ""
        self.last = "Ready for your command."
        self.status = "READY"
        self.drag = None
        self.root.bind("<Escape>", lambda _: self.collapse())
        self.root.after(100, self.poll)
        self.collapse()

    def clear(self):
        for child in self.root.winfo_children():
            child.destroy()

    def geometry(self, w, h):
        x = min(max(0, self.x), max(0, self.root.winfo_screenwidth() - w))
        y = min(max(0, self.y), max(0, self.root.winfo_screenheight() - h - 48))
        self.root.geometry(f"{w}x{h}+{x}+{y}")

    def collapse(self):
        if self.expanded and hasattr(self, "prompt"):
            self.goal = self.prompt.get("1.0", "end-1c")
        self.expanded = False
        self.clear()
        self.geometry(64, 64)
        c = tk.Canvas(self.root, bg=BG, highlightthickness=0, width=62, height=62)
        c.pack(fill="both", expand=True, padx=1, pady=1)
        c.create_rectangle(5, 5, 57, 57, outline=EDGE, fill=PANEL, width=2)
        c.create_line(6, 6, 56, 6, fill=BLUE, width=1)
        c.create_text(31, 29, text="</>", fill=BLUE, font=("Consolas", 19, "bold"))
        c.create_oval(47, 46, 53, 52, fill="#86D6A5", outline="")
        c.bind("<ButtonPress-1>", self.start_drag)
        c.bind("<B1-Motion>", self.move_drag)
        c.bind("<ButtonRelease-1>", self.finish_drag)
        c.bind("<Button-3>", lambda _: self.menu())

    def start_drag(self, e):
        self.drag = (e.x_root, e.y_root, self.root.winfo_x(), self.root.winfo_y())

    def move_drag(self, e):
        if self.drag:
            a, b, x, y = self.drag
            if abs(e.x_root-a)+abs(e.y_root-b)>5:
                self.x, self.y = x+e.x_root-a, y+e.y_root-b
                self.geometry(64, 64)

    def finish_drag(self, e):
        if self.drag:
            a,b,_,_ = self.drag
            self.drag = None
            if abs(e.x_root-a)+abs(e.y_root-b)<=5:
                self.expand()

    def menu(self):
        menu = tk.Menu(self.root, tearoff=False)
        menu.add_command(label="Open REBORN", command=self.expand)
        menu.add_command(label="Exit", command=self.root.destroy)
        menu.tk_popup(self.root.winfo_pointerx(), self.root.winfo_pointery())

    def label(self, parent, text, **kw):
        return tk.Label(parent, text=text, bg=kw.pop("bg", BG), fg=kw.pop("fg", WHITE),
                        font=kw.pop("font", ("Segoe UI", 10)), **kw)

    def button(self, parent, text, command, primary=False):
        return tk.Button(parent, text=text, command=command, bg=BLUE if primary else PANEL,
                         fg=BG if primary else WHITE, activebackground="#D1DFFF",
                         activeforeground=BG, relief="flat", bd=0, padx=12, pady=7,
                         cursor="hand2", font=("Segoe UI", 10, "bold"))

    def expand(self):
        if self.expanded:
            return
        self.expanded = True
        self.clear()
        self.geometry(420, 530)
        frame = tk.Frame(self.root, bg=BG, padx=17, pady=14)
        frame.pack(fill="both", expand=True, padx=1, pady=1)
        header = tk.Frame(frame, bg=BG)
        header.pack(fill="x")
        self.label(header, "</>", fg=BLUE, font=("Consolas", 20, "bold")).pack(side="left")
        self.label(header, "REBORN", font=("Segoe UI", 16, "bold")).pack(side="left", padx=10)
        self.button(header, "×", self.collapse).pack(side="right")
        self.label(frame, "DESKTOP COPILOT  /  LOCAL FIRST", fg=MUTED,
                   font=("Consolas", 9)).pack(anchor="w", pady=(5,14))
        self.label(frame, "What do you want to do?", font=("Segoe UI", 13,"bold")).pack(anchor="w")
        self.prompt = tk.Text(frame, height=4, wrap="word", bg=PANEL, fg=WHITE,
                              insertbackground=BLUE, relief="flat", padx=10, pady=10,
                              font=("Segoe UI", 11), highlightthickness=1,
                              highlightbackground=EDGE, highlightcolor=BLUE)
        self.prompt.pack(fill="x", pady=(8,8))
        self.prompt.insert("1.0", self.goal)
        self.prompt.bind("<Control-Return>", lambda _: self.submit())
        for text, var in [("AI preview (sends screen labels to NVIDIA Nemotron)", self.cloud),
                          ("Local screenshot fallback (all monitors)", self.fallback)]:
            tk.Checkbutton(frame, text=text, variable=var, bg=BG, fg=MUTED,
                           selectcolor=PANEL, activebackground=BG, activeforeground=WHITE,
                           font=("Segoe UI", 9), anchor="w").pack(fill="x")
        self.run_button = self.button(frame, "Run command  ↗", self.submit, True)
        self.run_button.pack(fill="x", pady=(9,10))
        if self.busy:
            self.run_button.configure(state="disabled")
        self.status_label = self.label(frame, self.status, fg=BLUE, font=("Consolas", 10,"bold"))
        self.status_label.pack(anchor="w")
        output = tk.Frame(frame,bg=PANEL)
        output.pack(fill="both", expand=True, pady=(5,0))
        self.output = tk.Text(output, wrap="word", bg=PANEL, fg=WHITE, relief="flat",
                              padx=10,pady=8,font=("Segoe UI",10), height=5)
        bar = tk.Scrollbar(output,command=self.output.yview)
        self.output.configure(yscrollcommand=bar.set)
        bar.pack(side="right",fill="y")
        self.output.pack(side="left",fill="both",expand=True)
        self.show_result()
        self.prompt.focus_set()

    def show_result(self):
        if self.expanded:
            self.status_label.configure(text=self.status)
            self.output.configure(state="normal")
            self.output.delete("1.0","end")
            self.output.insert("1.0",self.last)
            self.output.configure(state="disabled")
            self.run_button.configure(state="disabled" if self.busy else "normal")

    def submit(self):
        if self.busy:
            return
        goal = self.prompt.get("1.0","end-1c").strip()
        if not goal:
            return
        self.goal = goal
        name = app_request(goal)
        if name:
            if messagebox.askyesno("REBORN", f"Open {name}?", parent=self.root):
                self.root.withdraw()
                try:
                    result = open_or_reuse(name, approved=True, new=explicit_new(goal))
                    self.last,self.status = result.text,result.status
                except Exception:
                    self.last,self.status = "Unable to open application.","ERROR"
                self.collapse()
                self.root.deiconify()
            return
        literal = write_request(goal)
        if literal is not None:
            if len(literal) > 10000:
                self.last,self.status = "Text exceeds 10000 characters.","RETRY"
                self.show_result()
                return
            if messagebox.askyesno("REBORN", "Append this literal text to an existing Notepad document? No save.", parent=self.root):
                self.root.withdraw()
                try:
                    result = append_notepad(literal)
                    self.last,self.status = result.text,result.status
                except Exception:
                    self.last,self.status = "Unable to verify Notepad write.","RETRY"
                self.collapse()
                self.root.deiconify()
            return
        cloud, fallback = self.cloud.get(), self.fallback.get()
        if (cloud or fallback) and not messagebox.askyesno("REBORN privacy",
                "Use only non-private content. AI preview may send screen labels to NVIDIA Nemotron; "
                "fallback may capture all monitors locally. Continue?",parent=self.root):
            return
        self.busy = True
        self.status = "OBSERVING"
        self.last = "Switch to the intended app now. Observation starts in 4 seconds."
        self.show_result()
        self.root.withdraw()
        self.root.after(4000, lambda: self.start_worker(goal,cloud,fallback))

    def start_worker(self,goal,cloud,fallback):
        def work():
            try:
                result = inspect_desktop(goal,cloud=cloud,fallback=fallback)
            except Exception:
                result = WidgetResult("Observation failed. Check Windows UIA dependencies.","ERROR")
            self.results.put(result)
        threading.Thread(target=work,daemon=True).start()

    def poll(self):
        try:
            result = self.results.get_nowait()
        except queue.Empty:
            pass
        else:
            self.busy = False
            self.last,self.status = result.text,result.status
            self.root.deiconify()
            self.show_result()
        self.root.after(100,self.poll)


def main():
    if os.name != "nt":
        raise SystemExit("REBORN desktop widget requires Windows.")
    from reborn.perception.uia_tree import enable_dpi_awareness
    enable_dpi_awareness()
    root = tk.Tk()
    DesktopWidget(root)
    root.mainloop()
