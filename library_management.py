"""
Library Management System
-------------------------
A desktop library app built with Tkinter and SQLite.

Features:
- Book and member management
- Issue and return tracking
- Automatic due dates and late-fine calculation
- Searchable history and dashboard

Run:
    python library_management.py
"""

import sqlite3
import tkinter as tk
from tkinter import ttk, messagebox
from datetime import date, datetime, timedelta

DB_NAME = "library.db"
DATE_FMT = "%Y-%m-%d"
LOAN_DAYS = 14
FINE_PER_DAY = 5


class Database:
    def __init__(self, path=DB_NAME):
        self.conn = sqlite3.connect(path)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys = ON")
        self.create_tables()

    def create_tables(self):
        with self.conn:
            self.conn.executescript("""
                CREATE TABLE IF NOT EXISTS books (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT NOT NULL,
                    author TEXT NOT NULL,
                    isbn TEXT UNIQUE,
                    copies INTEGER NOT NULL DEFAULT 1 CHECK(copies >= 0),
                    available INTEGER NOT NULL DEFAULT 1 CHECK(available >= 0)
                );
                CREATE TABLE IF NOT EXISTS members (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL,
                    phone TEXT,
                    email TEXT
                );
                CREATE TABLE IF NOT EXISTS issues (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    book_id INTEGER NOT NULL REFERENCES books(id),
                    member_id INTEGER NOT NULL REFERENCES members(id),
                    issue_date TEXT NOT NULL,
                    due_date TEXT NOT NULL,
                    return_date TEXT,
                    fine INTEGER NOT NULL DEFAULT 0
                );
            """)

    def query(self, sql, params=()):
        return self.conn.execute(sql, params).fetchall()

    def run(self, sql, params=()):
        with self.conn:
            cur = self.conn.execute(sql, params)
            return cur.lastrowid

    def close(self):
        self.conn.close()


def make_tree(parent, columns, widths, height=12):
    wrapper = ttk.Frame(parent)
    tree = ttk.Treeview(wrapper, columns=columns, show="headings", height=height)
    yscroll = ttk.Scrollbar(wrapper, orient="vertical", command=tree.yview)
    xscroll = ttk.Scrollbar(wrapper, orient="horizontal", command=tree.xview)
    tree.configure(yscrollcommand=yscroll.set, xscrollcommand=xscroll.set)
    for col, width in zip(columns, widths):
        tree.heading(col, text=col)
        tree.column(col, width=width, anchor="w")
    tree.grid(row=0, column=0, sticky="nsew")
    yscroll.grid(row=0, column=1, sticky="ns")
    xscroll.grid(row=1, column=0, sticky="ew")
    wrapper.rowconfigure(0, weight=1)
    wrapper.columnconfigure(0, weight=1)
    return wrapper, tree


class BooksTab(ttk.Frame):
    COLS = ("ID", "Title", "Author", "ISBN", "Copies", "Available")

    def __init__(self, parent, db, app):
        super().__init__(parent, padding=10)
        self.db, self.app = db, app
        form = ttk.LabelFrame(self, text="Book details", padding=10)
        form.pack(fill="x", pady=(0, 10))
        self.title_v = tk.StringVar()
        self.author_v = tk.StringVar()
        self.isbn_v = tk.StringVar()
        self.copies_v = tk.StringVar(value="1")
        fields = (("Title", self.title_v), ("Author", self.author_v),
                  ("ISBN", self.isbn_v), ("Copies", self.copies_v))
        for i, (label, var) in enumerate(fields):
            ttk.Label(form, text=label).grid(row=0, column=i, sticky="w", padx=4)
            ttk.Entry(form, textvariable=var, width=24).grid(row=1, column=i, padx=4, pady=4)
        ttk.Button(form, text="Add book", command=self.add).grid(row=1, column=4, padx=6)
        ttk.Button(form, text="Delete selected", command=self.delete).grid(row=1, column=5, padx=6)

        bar = ttk.Frame(self)
        bar.pack(fill="x", pady=(0, 6))
        ttk.Label(bar, text="Search:").pack(side="left")
        self.search_v = tk.StringVar()
        self.search_v.trace_add("write", lambda *_: self.refresh())
        ttk.Entry(bar, textvariable=self.search_v, width=35).pack(side="left", padx=6)
        frame, self.tree = make_tree(self, self.COLS, (55, 260, 180, 150, 75, 85), 14)
        frame.pack(fill="both", expand=True)
        self.refresh()

    def add(self):
        title, author, isbn = self.title_v.get().strip(), self.author_v.get().strip(), self.isbn_v.get().strip()
        try:
            copies = int(self.copies_v.get())
            if not title or not author or copies < 1:
                raise ValueError
            self.db.run("INSERT INTO books(title,author,isbn,copies,available) VALUES(?,?,?,?,?)",
                        (title, author, isbn or None, copies, copies))
        except ValueError:
            messagebox.showerror("Invalid input", "Enter a title, author, and a copies value of at least 1.")
            return
        except sqlite3.IntegrityError:
            messagebox.showerror("Duplicate ISBN", "A book with this ISBN already exists.")
            return
        self.title_v.set(""); self.author_v.set(""); self.isbn_v.set(""); self.copies_v.set("1")
        self.app.refresh_all()

    def delete(self):
        selected = self.tree.selection()
        if not selected:
            messagebox.showwarning("Select a book", "Choose a book to delete.")
            return
        book_id = self.tree.item(selected[0], "values")[0]
        if self.db.query("SELECT 1 FROM issues WHERE book_id=? AND return_date IS NULL", (book_id,)):
            messagebox.showerror("Cannot delete", "This book currently has an active issue.")
            return
        if messagebox.askyesno("Confirm", "Delete the selected book and its history?"):
            self.db.run("DELETE FROM issues WHERE book_id=?", (book_id,))
            self.db.run("DELETE FROM books WHERE id=?", (book_id,))
            self.app.refresh_all()

    def refresh(self):
        self.tree.delete(*self.tree.get_children())
        like = f"%{self.search_v.get().strip()}%"
        rows = self.db.query("""SELECT * FROM books
                                WHERE title LIKE ? OR author LIKE ? OR isbn LIKE ?
                                ORDER BY title""", (like, like, like))
        for r in rows:
            self.tree.insert("", "end", values=(r["id"], r["title"], r["author"],
                                                 r["isbn"] or "-", r["copies"], r["available"]))


class MembersTab(ttk.Frame):
    COLS = ("ID", "Name", "Phone", "Email")

    def __init__(self, parent, db, app):
        super().__init__(parent, padding=10)
        self.db, self.app = db, app
        form = ttk.LabelFrame(self, text="Member details", padding=10)
        form.pack(fill="x", pady=(0, 10))
        self.name_v, self.phone_v, self.email_v = tk.StringVar(), tk.StringVar(), tk.StringVar()
        for i, (label, var) in enumerate((("Name", self.name_v), ("Phone", self.phone_v), ("Email", self.email_v))):
            ttk.Label(form, text=label).grid(row=0, column=i, sticky="w", padx=4)
            ttk.Entry(form, textvariable=var, width=30).grid(row=1, column=i, padx=4, pady=4)
        ttk.Button(form, text="Add member", command=self.add).grid(row=1, column=3, padx=6)
        ttk.Button(form, text="Delete selected", command=self.delete).grid(row=1, column=4, padx=6)
        bar = ttk.Frame(self)
        bar.pack(fill="x", pady=(0, 6))
        ttk.Label(bar, text="Search:").pack(side="left")
        self.search_v = tk.StringVar()
        self.search_v.trace_add("write", lambda *_: self.refresh())
        ttk.Entry(bar, textvariable=self.search_v, width=35).pack(side="left", padx=6)
        frame, self.tree = make_tree(self, self.COLS, (60, 230, 140, 260), 16)
        frame.pack(fill="both", expand=True)
        self.refresh()

    def add(self):
        name = self.name_v.get().strip()
        if not name:
            messagebox.showerror("Missing name", "Enter the member's name.")
            return
        self.db.run("INSERT INTO members(name,phone,email) VALUES(?,?,?)",
                    (name, self.phone_v.get().strip(), self.email_v.get().strip()))
        self.name_v.set(""); self.phone_v.set(""); self.email_v.set("")
        self.app.refresh_all()

    def delete(self):
        selected = self.tree.selection()
        if not selected:
            messagebox.showwarning("Select a member", "Choose a member to delete.")
            return
        member_id = self.tree.item(selected[0], "values")[0]
        if self.db.query("SELECT 1 FROM issues WHERE member_id=? AND return_date IS NULL", (member_id,)):
            messagebox.showerror("Cannot delete", "This member has a book that has not been returned.")
            return
        if messagebox.askyesno("Confirm", "Delete this member and their issue history?"):
            self.db.run("DELETE FROM issues WHERE member_id=?", (member_id,))
            self.db.run("DELETE FROM members WHERE id=?", (member_id,))
            self.app.refresh_all()

    def refresh(self):
        self.tree.delete(*self.tree.get_children())
        like = f"%{self.search_v.get().strip()}%"
        rows = self.db.query("""SELECT * FROM members
                                WHERE name LIKE ? OR phone LIKE ? OR email LIKE ?
                                ORDER BY name""", (like, like, like))
        for r in rows:
            self.tree.insert("", "end", values=(r["id"], r["name"], r["phone"] or "-", r["email"] or "-"))


class IssueReturnTab(ttk.Frame):
    COLS = ("Issue ID", "Book", "Member", "Issued", "Due")

    def __init__(self, parent, db, app):
        super().__init__(parent, padding=10)
        self.db, self.app = db, app
        form = ttk.LabelFrame(self, text="Issue a book", padding=10)
        form.pack(fill="x", pady=(0, 10))
        self.book_v, self.member_v = tk.StringVar(), tk.StringVar()
        ttk.Label(form, text="Available book").grid(row=0, column=0, sticky="w")
        self.book_box = ttk.Combobox(form, textvariable=self.book_v, state="readonly", width=48)
        self.book_box.grid(row=1, column=0, padx=(0, 10), pady=4)
        ttk.Label(form, text="Member").grid(row=0, column=1, sticky="w")
        self.member_box = ttk.Combobox(form, textvariable=self.member_v, state="readonly", width=35)
        self.member_box.grid(row=1, column=1, padx=(0, 10), pady=4)
        ttk.Button(form, text="Issue book", command=self.issue).grid(row=1, column=2, padx=5)
        ttk.Button(form, text="Return selected", command=self.return_book).grid(row=1, column=3, padx=5)
        ttk.Label(self, text="Currently issued books", font=("Segoe UI", 11, "bold")).pack(anchor="w", pady=(4, 6))
        frame, self.tree = make_tree(self, self.COLS, (75, 260, 190, 100, 100), 16)
        frame.pack(fill="both", expand=True)
        self.refresh()

    def issue(self):
        book_text, member_text = self.book_v.get(), self.member_v.get()
        if not book_text or not member_text:
            messagebox.showwarning("Missing selection", "Add a book and a member, then select both.")
            return
        book_id, member_id = int(book_text.split(" | ", 1)[0]), int(member_text.split(" | ", 1)[0])
        book = self.db.query("SELECT available FROM books WHERE id=?", (book_id,))
        if not book or book[0]["available"] < 1:
            messagebox.showerror("Unavailable", "No copies of this book are currently available.")
            return
        today = date.today()
        due = today + timedelta(days=LOAN_DAYS)
        self.db.run("""INSERT INTO issues(book_id,member_id,issue_date,due_date)
                       VALUES(?,?,?,?)""", (book_id, member_id, today.strftime(DATE_FMT), due.strftime(DATE_FMT)))
        self.db.run("UPDATE books SET available=available-1 WHERE id=?", (book_id,))
        self.app.refresh_all()
        messagebox.showinfo("Issued", f"Book issued successfully. Due date: {due.strftime(DATE_FMT)}")

    def return_book(self):
        selected = self.tree.selection()
        if not selected:
            messagebox.showwarning("Select an issue", "Choose an issued book to return.")
            return
        issue_id = self.tree.item(selected[0], "values")[0]
        row = self.db.query("SELECT book_id,due_date FROM issues WHERE id=? AND return_date IS NULL", (issue_id,))
        if not row:
            messagebox.showerror("Not found", "This issue is no longer active.")
            return
        today = date.today()
        due = datetime.strptime(row[0]["due_date"], DATE_FMT).date()
        fine = max(0, (today - due).days) * FINE_PER_DAY
        self.db.run("UPDATE issues SET return_date=?, fine=? WHERE id=?",
                    (today.strftime(DATE_FMT), fine, issue_id))
        self.db.run("UPDATE books SET available=available+1 WHERE id=?", (row[0]["book_id"],))
        msg = "Book returned successfully."
        if fine:
            msg += f"\n\nLate return - fine to collect: Rs {fine}"
        messagebox.showinfo("Returned", msg)
        self.app.refresh_all()

    def refresh(self):
        books = self.db.query("SELECT id,title,author,available FROM books WHERE available>0 ORDER BY title")
        members = self.db.query("SELECT id,name FROM members ORDER BY name")
        self.book_box["values"] = [f'{r["id"]} | {r["title"]} — {r["author"]} ({r["available"]} available)' for r in books]
        self.member_box["values"] = [f'{r["id"]} | {r["name"]}' for r in members]
        if self.book_v.get() not in self.book_box["values"]:
            self.book_v.set("")
        if self.member_v.get() not in self.member_box["values"]:
            self.member_v.set("")
        self.tree.delete(*self.tree.get_children())
        rows = self.db.query("""SELECT i.id,b.title,m.name,i.issue_date,i.due_date
                                FROM issues i JOIN books b ON b.id=i.book_id
                                JOIN members m ON m.id=i.member_id
                                WHERE i.return_date IS NULL ORDER BY i.due_date""")
        for r in rows:
            self.tree.insert("", "end", values=(r["id"], r["title"], r["name"], r["issue_date"], r["due_date"]))


class HistoryTab(ttk.Frame):
    COLS = ("Issue ID", "Book", "Member", "Issued", "Due", "Returned", "Fine (Rs)")

    def __init__(self, parent, db, app):
        super().__init__(parent, padding=10)
        self.db = db
        bar = ttk.Frame(self)
        bar.pack(fill="x", pady=(0, 6))
        ttk.Label(bar, text="Search (book / member):").pack(side="left")
        self.search_v = tk.StringVar()
        self.search_v.trace_add("write", lambda *_: self.refresh())
        ttk.Entry(bar, textvariable=self.search_v, width=30).pack(side="left", padx=6)
        self.total_lbl = ttk.Label(bar, text="")
        self.total_lbl.pack(side="right")
        frame, self.tree = make_tree(self, self.COLS, (70, 230, 150, 90, 90, 90, 80), height=18)
        frame.pack(fill="both", expand=True)
        self.refresh()

    def refresh(self):
        self.tree.delete(*self.tree.get_children())
        like = f"%{self.search_v.get().strip()}%"
        rows = self.db.query("""SELECT i.*, b.title, m.name FROM issues i
                                JOIN books b ON b.id=i.book_id JOIN members m ON m.id=i.member_id
                                WHERE b.title LIKE ? OR m.name LIKE ? ORDER BY i.id DESC""", (like, like))
        total = 0
        for r in rows:
            total += r["fine"]
            self.tree.insert("", "end", values=(r["id"], r["title"], r["name"], r["issue_date"],
                                                r["due_date"], r["return_date"] or "-", r["fine"]))
        self.total_lbl.config(text=f"Total fines collected (shown): Rs {total}")


class DashboardTab(ttk.Frame):
    def __init__(self, parent, db, app):
        super().__init__(parent, padding=20)
        self.db = db
        ttk.Label(self, text="Library Overview", font=("Segoe UI", 16, "bold")).pack(anchor="w")
        grid = ttk.Frame(self)
        grid.pack(fill="x", pady=15)
        self.cards = {}
        for i, key in enumerate(("Titles", "Total copies", "Members", "Issued now", "Overdue")):
            card = ttk.LabelFrame(grid, text=key, padding=15)
            card.grid(row=0, column=i, padx=6, sticky="nsew")
            grid.columnconfigure(i, weight=1)
            lbl = ttk.Label(card, text="0", font=("Segoe UI", 22, "bold"))
            lbl.pack()
            self.cards[key] = lbl
        self.refresh()

    def refresh(self):
        q = lambda sql: self.db.query(sql)[0][0] or 0
        today = date.today().strftime(DATE_FMT)
        self.cards["Titles"].config(text=q("SELECT COUNT(*) FROM books"))
        self.cards["Total copies"].config(text=q("SELECT SUM(copies) FROM books"))
        self.cards["Members"].config(text=q("SELECT COUNT(*) FROM members"))
        self.cards["Issued now"].config(text=q("SELECT COUNT(*) FROM issues WHERE return_date IS NULL"))
        self.cards["Overdue"].config(text=self.db.query(
            "SELECT COUNT(*) FROM issues WHERE return_date IS NULL AND due_date<?", (today,))[0][0])


class LibraryApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Library Management System")
        self.geometry("1050x560")
        self.minsize(900, 500)
        ttk.Style(self).theme_use("clam")
        self.db = Database()
        nb = ttk.Notebook(self)
        nb.pack(fill="both", expand=True, padx=8, pady=8)
        self.tabs = [
            ("Dashboard", DashboardTab(nb, self.db, self)),
            ("Books", BooksTab(nb, self.db, self)),
            ("Members", MembersTab(nb, self.db, self)),
            ("Issue / Return", IssueReturnTab(nb, self.db, self)),
            ("History & Fines", HistoryTab(nb, self.db, self)),
        ]
        for name, tab in self.tabs:
            nb.add(tab, text=f"  {name}  ")
        nb.bind("<<NotebookTabChanged>>", lambda _: self.refresh_all())
        self.protocol("WM_DELETE_WINDOW", self.on_close)

    def refresh_all(self):
        for _, tab in self.tabs:
            tab.refresh()

    def on_close(self):
        self.db.close()
        self.destroy()


if __name__ == "__main__":
    LibraryApp().mainloop()
