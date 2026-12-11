import sys
import tkinter as tk
import unittest
from pathlib import Path
from tkinter import ttk

SRC = Path(__file__).resolve().parents[1] / "src"
sys.path.insert(0, str(SRC))

from stacked_notebook import StackedNotebook  # noqa: E402


class StackedNotebookTests(unittest.TestCase):
    def setUp(self):
        try:
            self.root = tk.Tk()
        except tk.TclError as exc:
            self.skipTest(f"Tk unavailable: {exc}")
        self.addCleanup(self.root.destroy)
        self.stack = StackedNotebook(self.root)
        self.stack.grid(row=0, column=0, sticky="n")
        self.pages = []
        for index, (width, height) in enumerate(((200, 120), (260, 80), (150, 300))):
            page = ttk.Frame(self.stack)
            ttk.Frame(page, width=width, height=height).grid()
            entry = ttk.Entry(page)
            entry.grid()
            page.entry = entry
            self.stack.add(page, text=f" Page {index} ")
            self.pages.append(page)
        self.root.update()

    def place_all(self):
        while self.stack._pending:
            self.stack._place_next()
        self.root.update()

    def plain_notebook_size(self):
        """The size ttk.Notebook itself would ask for with the same pages."""
        notebook = ttk.Notebook(self.root)
        for index, (width, height) in enumerate(((200, 120), (260, 80), (150, 300))):
            page = ttk.Frame(notebook)
            ttk.Frame(page, width=width, height=height).grid()
            ttk.Entry(page).grid()
            notebook.add(page, text=f" Page {index} ")
        notebook.grid(row=1, column=0)
        self.root.update()
        size = notebook.winfo_reqwidth(), notebook.winfo_reqheight()
        notebook.destroy()
        return size

    def test_asks_for_the_same_size_as_a_notebook(self):
        expected = self.plain_notebook_size()
        # Before the other pages are placed, and after.
        self.assertTrue(self.stack._pending)
        self.assertEqual(
            (self.stack.winfo_reqwidth(), self.stack.winfo_reqheight()),
            expected,
        )
        self.place_all()
        self.assertEqual(
            (self.stack.winfo_reqwidth(), self.stack.winfo_reqheight()),
            expected,
        )

    def test_only_the_first_page_is_placed_at_start(self):
        self.assertTrue(self.pages[0].winfo_ismapped())
        self.assertFalse(self.pages[1].winfo_ismapped())
        self.assertEqual(self.stack._pending, self.pages[1:])

    def test_choosing_a_tab_places_its_page_at_once(self):
        self.stack.notebook.select(2)
        self.root.update()
        self.assertTrue(self.pages[2].winfo_ismapped())
        self.assertEqual(self.stack._pending, [self.pages[1]])

    def test_the_other_pages_are_placed_once_the_window_is_idle(self):
        self.stack.PLACING_DELAY_MS = 1
        self.stack.PLACING_GAP_MS = 1
        self.stack._placing_job = None
        self.stack._schedule_placing()
        deadline = 200
        while self.stack._pending and deadline:
            self.root.after(5)
            self.root.update()
            deadline -= 1
        self.assertEqual(self.stack._pending, [])
        self.assertEqual(self.stack.select(), str(self.pages[0]))

    def test_pages_fill_the_client_area_of_the_selected_tab(self):
        self.place_all()
        holder = self.stack.nametowidget(self.stack.notebook.select())
        for page in self.pages:
            self.assertTrue(page.winfo_ismapped())
            self.assertEqual(
                (page.winfo_rootx(), page.winfo_rooty(),
                 page.winfo_width(), page.winfo_height()),
                (holder.winfo_rootx(), holder.winfo_rooty(),
                 holder.winfo_width(), holder.winfo_height()),
            )

    def test_select_accepts_pages_and_reports_the_page(self):
        self.assertEqual(self.stack.select(), str(self.pages[0]))
        self.stack.select(self.pages[2])
        self.root.update()
        self.assertEqual(self.stack.select(), str(self.pages[2]))
        self.assertEqual(self.stack.index(self.pages[2]), 2)
        self.assertEqual(self.stack.tab(self.pages[1], "text"), " Page 1 ")
        self.assertEqual(self.stack.tabs(), tuple(str(page) for page in self.pages))

    def topmost_page(self):
        """The page whose native window is highest among its siblings."""
        import ctypes

        user32 = ctypes.windll.user32
        user32.GetParent.restype = ctypes.c_void_p
        user32.GetParent.argtypes = (ctypes.c_void_p,)
        user32.GetTopWindow.restype = ctypes.c_void_p
        user32.GetTopWindow.argtypes = (ctypes.c_void_p,)
        user32.GetWindow.restype = ctypes.c_void_p
        user32.GetWindow.argtypes = (ctypes.c_void_p, ctypes.c_uint)
        pages = {page.winfo_id(): page for page in self.pages}
        hwnd = user32.GetTopWindow(user32.GetParent(self.pages[0].winfo_id()))
        while hwnd:
            if hwnd in pages:
                return pages[hwnd]
            hwnd = user32.GetWindow(hwnd, 2)  # GW_HWNDNEXT
        return None

    @unittest.skipUnless(sys.platform == "win32", "uses the Windows z-order")
    def test_the_selected_page_is_on_top(self):
        # Ask Windows for the stacking order rather than hit-testing the
        # screen, which depends on the test window being visible.
        self.place_all()
        for index in (1, 2, 0):
            self.stack.notebook.select(index)
            self.root.update()
            self.assertIs(self.topmost_page(), self.pages[index])

    def test_focus_skips_controls_on_hidden_pages(self):
        self.place_all()
        self.root.deiconify()
        self.root.update()
        self.pages[1].entry.focus_force()
        self.root.update()
        focused = self.root.focus_get()
        self.assertIsNotNone(focused)
        self.assertIsNone(self.stack._hidden_page_of(focused))

    def test_shift_tab_into_a_hidden_page_keeps_going_back(self):
        self.place_all()
        self.root.deiconify()
        self.pages[0].entry.focus_force()
        self.root.update()
        # Shift+Tab from the visible page's only control reaches the last
        # hidden page first; focus must not bounce back to where it was.
        self.pages[0].entry.tk_focusPrev().focus_force()
        self.root.update()
        focused = self.root.focus_get()
        self.assertIsNone(self.stack._hidden_page_of(focused))
        self.assertIsNot(focused, self.pages[0].entry)

    def focus_bindings(self):
        return str(self.root.tk.call("bind", "all", "<FocusIn>"))

    def test_destroy_removes_only_its_focus_handler(self):
        other = StackedNotebook(self.root)
        own = self.stack._focus_binding
        self.assertIn(own, self.focus_bindings())
        self.assertIn(other._focus_binding, self.focus_bindings())
        other_id = other._focus_binding
        other.destroy()
        self.assertNotIn(other_id, self.focus_bindings())
        self.assertIn(own, self.focus_bindings())

    def test_a_waiting_page_that_grows_keeps_the_window_still(self):
        self.stack.PLACING_DELAY_MS = 10_000
        self.stack._schedule_placing()
        ttk.Frame(self.pages[2], width=150, height=500).grid()
        deadline = 100
        while deadline:
            self.root.after(10)
            self.root.update()
            deadline -= 1
            if self.stack.winfo_reqheight() > 450:
                break
        held = self.stack.winfo_reqwidth(), self.stack.winfo_reqheight()
        self.stack._cancel_placing()
        self.place_all()
        self.assertEqual(
            (self.stack.winfo_reqwidth(), self.stack.winfo_reqheight()), held
        )


if __name__ == "__main__":
    unittest.main()
