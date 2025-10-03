# filename: event_app.py
import tkinter as tk
from tkinter import ttk, messagebox, simpledialog
import pyodbc
import hashlib

# --- Cấu hình kết nối (Trusted Connection) ---
SERVER = r'localhost'
DATABASE = 'EventManagement'
DRIVER = 'ODBC Driver 17 for SQL Server'

CONN_STR = f"DRIVER={{{DRIVER}}};SERVER={SERVER};DATABASE={DATABASE};Trusted_Connection=yes;"

# --- Helper DB functions ---
def get_conn():
    return pyodbc.connect(CONN_STR, autocommit=False)

def hash_password(password: str) -> str:
    # dùng SHA256 làm ví dụ (trong production dùng bcrypt/scrypt/argon2)
    return hashlib.sha256(password.encode('utf-8')).hexdigest()

def register_user(fullname, email, password, role='customer'):
    ph = hash_password(password)
    sql = "INSERT INTO dbo.Users (FullName, Email, PasswordHash, Role) VALUES (?, ?, ?, ?)"
    try:
        conn = get_conn()
        cur = conn.cursor()
        cur.execute(sql, fullname, email, ph, role)
        conn.commit()
        return True
    except pyodbc.IntegrityError as e:
        return False
    finally:
        conn.close()

def login_user(email, password):
    ph = hash_password(password)
    sql = "SELECT Id, FullName, Role FROM dbo.Users WHERE Email=? AND PasswordHash=?"
    conn = get_conn()
    cur = conn.cursor()
    cur.execute(sql, email, ph)
    row = cur.fetchone()
    conn.close()
    if row:
        return {'id': row[0], 'fullname': row[1], 'role': row[2]}
    return None

def fetch_events(filter_text=None):
    sql = "SELECT Id, Title, EventType, Location, StartTime, EndTime, Status FROM dbo.Events WHERE 1=1"
    params = []
    if filter_text:
        sql += " AND (Title LIKE ? OR EventType LIKE ? OR Location LIKE ?)"
        like = f"%{filter_text}%"
        params.extend([like, like, like])
    sql += " ORDER BY StartTime"
    conn = get_conn()
    cur = conn.cursor()
    cur.execute(sql, *params)
    rows = cur.fetchall()
    conn.close()
    return rows

def fetch_tickets_for_event(event_id):
    sql = "SELECT Id, TicketType, Price, Quantity FROM dbo.Tickets WHERE EventId=?"
    conn = get_conn()
    cur = conn.cursor()
    cur.execute(sql, event_id)
    rows = cur.fetchall()
    conn.close()
    return rows

def place_order(user_id, ticket_id, quantity):
    conn = get_conn()
    cur = conn.cursor()
    try:
        # gọi stored procedure usp_PlaceOrder
        cur.execute("EXEC dbo.usp_PlaceOrder @UserId=?, @TicketId=?, @Quantity=?", user_id, ticket_id, quantity)
        conn.commit()
        return True, "Order placed (reserved)."
    except Exception as e:
        conn.rollback()
        return False, str(e)
    finally:
        conn.close()

# --- Tkinter UI ---
class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Event Management")
        self.geometry("900x600")
        self.user = None  # hiện đăng nhập user
        self.create_widgets()

    def create_widgets(self):
        top_frame = ttk.Frame(self)
        top_frame.pack(fill='x', padx=8, pady=8)

        self.lbl_user = ttk.Label(top_frame, text="Not logged in")
        self.lbl_user.pack(side='left')

        btn_login = ttk.Button(top_frame, text="Login", command=self.open_login)
        btn_login.pack(side='right')

        btn_register = ttk.Button(top_frame, text="Register", command=self.open_register)
        btn_register.pack(side='right', padx=(0,8))

        # search
        search_frame = ttk.Frame(self)
        search_frame.pack(fill='x', padx=8, pady=(0,8))
        ttk.Label(search_frame, text="Search:").pack(side='left')
        self.search_var = tk.StringVar()
        ent_search = ttk.Entry(search_frame, textvariable=self.search_var)
        ent_search.pack(side='left', padx=(4,8))
        ttk.Button(search_frame, text="Find", command=self.reload_events).pack(side='left')

        # events tree
        self.tree = ttk.Treeview(self, columns=('Type','Location','Start','End','Status'), show='headings')
        self.tree.heading('Type', text='Type')
        self.tree.heading('Location', text='Location')
        self.tree.heading('Start', text='Start')
        self.tree.heading('End', text='End')
        self.tree.heading('Status', text='Status')
        self.tree.pack(fill='both', expand=True, padx=8, pady=8)
        self.tree.bind("<Double-1>", self.on_event_double)

        # buttons bottom
        bottom = ttk.Frame(self)
        bottom.pack(fill='x', padx=8, pady=8)
        self.btn_refresh = ttk.Button(bottom, text="Refresh", command=self.reload_events)
        self.btn_refresh.pack(side='left')
        self.btn_view_tickets = ttk.Button(bottom, text="View Tickets", command=self.view_selected_event_tickets)
        self.btn_view_tickets.pack(side='left', padx=(8,0))

        self.reload_events()

    def reload_events(self):
        for i in self.tree.get_children():
            self.tree.delete(i)
        rows = fetch_events(self.search_var.get().strip())
        for r in rows:
            # r: (Id, Title, EventType, Location, StartTime, EndTime, Status)
            self.tree.insert('', 'end', iid=str(r[0]), values=(r[2], r[3], r[4], r[5], r[6]), text=r[1])
            # set display text as Title in first column via tag? we'll show Title as tree item text
            self.tree.item(str(r[0]), text=r[1])

    def open_login(self):
        dlg = LoginDialog(self)
        self.wait_window(dlg)
        if dlg.user:
            self.user = dlg.user
            self.lbl_user.config(text=f"{self.user['fullname']} ({self.user['role']})")
            messagebox.showinfo("Login", f"Welcome {self.user['fullname']}")
        # else nothing

    def open_register(self):
        dlg = RegisterDialog(self)
        self.wait_window(dlg)
        if dlg.registered:
            messagebox.showinfo("Register", "Registered successfully. Please login.")

    def on_event_double(self, event):
        item = self.tree.focus()
        if not item:
            return
        event_id = int(item)
        # show event detail & tickets
        self.view_tickets_for_event(event_id)

    def view_selected_event_tickets(self):
        item = self.tree.focus()
        if not item:
            messagebox.showwarning("Select", "Please select an event first (double-click or select then View Tickets).")
            return
        self.view_tickets_for_event(int(item))

    def view_tickets_for_event(self, event_id):
        # fetch event title
        conn = get_conn()
        cur = conn.cursor()
        cur.execute("SELECT Title FROM dbo.Events WHERE Id=?", event_id)
        row = cur.fetchone()
        conn.close()
        title = row[0] if row else f"Event {event_id}"

        tickets = fetch_tickets_for_event(event_id)
        # show simple dialog with list and option to buy
        dlg = TicketsDialog(self, event_id, title, tickets, self.user)
        self.wait_window(dlg)
        if dlg.ordered:
            ok, msg = dlg.order_result
            if ok:
                messagebox.showinfo("Order", msg)
            else:
                messagebox.showerror("Order failed", msg)


class LoginDialog(tk.Toplevel):
    def __init__(self, parent):
        super().__init__(parent)
        self.user = None
        self.title("Login")
        self.geometry("300x180")
        self.build()

    def build(self):
        frm = ttk.Frame(self)
        frm.pack(padx=12, pady=12, fill='both', expand=True)
        ttk.Label(frm, text="Email:").pack(anchor='w')
        self.e_email = ttk.Entry(frm)
        self.e_email.pack(fill='x')
        ttk.Label(frm, text="Password:").pack(anchor='w', pady=(8,0))
        self.e_pwd = ttk.Entry(frm, show='*')
        self.e_pwd.pack(fill='x')
        btn = ttk.Button(frm, text="Login", command=self.do_login)
        btn.pack(pady=(12,0))

    def do_login(self):
        email = self.e_email.get().strip()
        pwd = self.e_pwd.get().strip()
        user = login_user(email, pwd)
        if user:
            self.user = user
            self.destroy()
        else:
            messagebox.showerror("Login failed", "Wrong email or password")


class RegisterDialog(tk.Toplevel):
    def __init__(self, parent):
        super().__init__(parent)
        self.registered = False
        self.title("Register")
        self.geometry("320x280")
        self.build()

    def build(self):
        frm = ttk.Frame(self)
        frm.pack(padx=12, pady=12, fill='both', expand=True)
        ttk.Label(frm, text="Full name:").pack(anchor='w')
        self.e_name = ttk.Entry(frm)
        self.e_name.pack(fill='x')
        ttk.Label(frm, text="Email:").pack(anchor='w', pady=(8,0))
        self.e_email = ttk.Entry(frm)
        self.e_email.pack(fill='x')
        ttk.Label(frm, text="Password:").pack(anchor='w', pady=(8,0))
        self.e_pwd = ttk.Entry(frm, show='*')
        self.e_pwd.pack(fill='x')
        ttk.Label(frm, text="Confirm Password:").pack(anchor='w', pady=(8,0))
        self.e_pwd2 = ttk.Entry(frm, show='*')
        self.e_pwd2.pack(fill='x')
        btn = ttk.Button(frm, text="Register", command=self.do_register)
        btn.pack(pady=(12,0))

    def do_register(self):
        name = self.e_name.get().strip()
        email = self.e_email.get().strip()
        p1 = self.e_pwd.get().strip()
        p2 = self.e_pwd2.get().strip()
        if not name or not email or not p1:
            messagebox.showwarning("Input", "Please fill all fields")
            return
        if p1 != p2:
            messagebox.showwarning("Input", "Passwords do not match")
            return
        ok = register_user(name, email, p1)
        if ok:
            self.registered = True
            self.destroy()
        else:
            messagebox.showerror("Register failed", "Email may be already used")

class TicketsDialog(tk.Toplevel):
    def __init__(self, parent, event_id, title, tickets, user):
        super().__init__(parent)
        self.event_id = event_id
        self.tickets = tickets
        self.user = user
        self.ordered = False
        self.order_result = (False, "")
        self.title(f"Tickets for: {title}")
        self.geometry("560x360")
        self.build()

    def build(self):
        frm = ttk.Frame(self)
        frm.pack(fill='both', expand=True, padx=8, pady=8)
        cols = ('Type','Price','Quantity')
        self.tree = ttk.Treeview(frm, columns=cols, show='headings')
        for c in cols:
            self.tree.heading(c, text=c)
        self.tree.pack(fill='both', expand=True)
        for t in self.tickets:
            # t: (Id, TicketType, Price, Quantity)
            self.tree.insert('', 'end', iid=str(t[0]), values=(t[1], t[2], t[3]))
        btn_frame = ttk.Frame(self)
        btn_frame.pack(fill='x', pady=(8,0))
        ttk.Button(btn_frame, text="Buy Selected", command=self.buy_selected).pack(side='left')
        ttk.Button(btn_frame, text="Close", command=self.destroy).pack(side='right')

    def buy_selected(self):
        if not self.user:
            messagebox.showwarning("Login required", "Please login or register to buy tickets.")
            return
        sel = self.tree.focus()
        if not sel:
            messagebox.showwarning("Select", "Please select a ticket type")
            return
        ticket_id = int(sel)
        q = simpledialog.askinteger("Quantity", "Enter quantity to buy:", parent=self, minvalue=1)
        if not q:
            return
        ok, msg = place_order(self.user['id'], ticket_id, q)
        self.ordered = True
        self.order_result = (ok, msg)
        if ok:
            # optionally refresh ticket view
            messagebox.showinfo("Success", msg)
            self.destroy()
        else:
            messagebox.showerror("Error", msg)

if __name__ == "__main__":
    app = App()
    app.mainloop()
