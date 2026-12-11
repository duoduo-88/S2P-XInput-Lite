"""A notebook whose pages stay mapped and are switched by stacking order.

A ``ttk.Notebook`` unmaps the old page and maps the new one on every tab
switch.  On Windows every Tk widget is a native child window, so a page of
about a hundred controls spends most of a switch hiding and showing windows
and laying them out again.  Here the real notebook only shows the tabs: each
tab holds an empty frame, and the pages are gridded into one shared cell
over the notebook's client area.  Switching raises the chosen page above the
others, which only repaints it.

Mapping every page costs about as much as the switches it saves, so at start
only the selected page is placed; the others are placed one at a time once
the window is on screen and idle, or at once when their tab is chosen.  Until
then the shared cell keeps the size of the largest page, checked again every
tick, so the window does not change size when they arrive.

Pages are created as children of this frame and added with :meth:`add`, as
with a notebook, and :meth:`select`, :meth:`tab`, :meth:`index` and
:meth:`tabs` accept pages as well as the notebook's own tab ids.
"""

import time
import tkinter as tk
from tkinter import ttk


class StackedNotebook(ttk.Frame):
    def __init__(self, master=None, **kwargs):
        super().__init__(master)
        self.columnconfigure(0, weight=1)
        self.rowconfigure(0, weight=1)
        self.notebook = ttk.Notebook(self, **kwargs)
        self.notebook.grid(row=0, column=0, sticky="nsew")
        self._pages = []
        self._holders = []
        # The client area's offsets inside the notebook: left, top, right,
        # bottom.  Measured from a tab's empty frame once it is laid out.
        self._insets = (0, 0, 0, 0)
        # Pages not placed yet, in tab order.
        self._pending = []
        self._placing_job = None
        self._next_place_at = None
        self.bind("<Map>", self._schedule_placing, add="+")
        self.notebook.bind(
            "<<NotebookTabChanged>>", self._raise_selected, add="+"
        )
        # Hidden pages are still mapped, so Tab traversal could reach them.
        self._last_visible_focus = None
        self._focus_binding = self.bind_all(
            "<FocusIn>", self._skip_hidden_focus, add="+"
        )

    # ------------------------------------------------------------- pages

    def add(self, page, **options):
        holder = ttk.Frame(self.notebook, width=0, height=0)
        self.notebook.add(holder, **options)
        holder.bind("<Configure>", self._measure_insets, add="+")
        self._pages.append(page)
        self._holders.append(holder)
        if len(self._pages) == 1:
            self._grid_page(page)
            page.lift()
        else:
            self._pending.append(page)
            self._update_pending_size()
            if self.winfo_ismapped():
                self._schedule_placing()

    # The window shows first; the other pages follow this long after.
    PLACING_DELAY_MS = 800
    # Gap between two pages, so input is handled in between.
    PLACING_GAP_MS = 150
    # How often the held size is checked while pages wait.
    PLACING_TICK_MS = 50

    def _schedule_placing(self, _event=None):
        if self._placing_job is None and self._pending:
            self._next_place_at = self._now_ms() + self.PLACING_DELAY_MS
            self._placing_job = self._after(
                min(self.PLACING_TICK_MS, self.PLACING_DELAY_MS), self._tick
            )

    def _now_ms(self):
        return time.monotonic() * 1000.0

    def _tick(self):
        """Keep the held size current, and place a page when it is due."""
        # Also stops a second timer chain, should one have been started.
        self._cancel_placing()
        if not self._pending:
            return
        self._update_pending_size()
        if self._next_place_at is None or self._now_ms() >= self._next_place_at:
            self._place_next()
            return
        self._placing_job = self._after(self.PLACING_TICK_MS, self._tick)

    def _after(self, delay, callback):
        # Registered on the root window, so cancelling it from there (or the
        # root's own destroy) also drops the Tcl command it holds.
        return self._root().after(delay, callback)

    def _cancel_placing(self):
        job, self._placing_job = self._placing_job, None
        if job is not None:
            try:
                self._root().after_cancel(job)
            except tk.TclError:
                pass

    def destroy(self):
        self._cancel_placing()
        self._unbind_focus()
        super().destroy()

    def _unbind_focus(self):
        """Remove only this notebook's handler from the 'all' FocusIn tag."""
        funcid, self._focus_binding = self._focus_binding, None
        if not funcid:
            return
        try:
            script = self.tk.call("bind", "all", "<FocusIn>")
            kept = "\n".join(
                line for line in str(script).split("\n")
                if funcid not in line
            )
            self.tk.call("bind", "all", "<FocusIn>", kept)
            # bind_all registers the command on the root.
            self._root().deletecommand(funcid)
        except tk.TclError:
            pass

    def _place_next(self):
        self._cancel_placing()
        if not self._pending:
            return
        self._update_pending_size()
        self._place(self._pending[0])
        if self._pending:
            self._next_place_at = self._now_ms() + self.PLACING_GAP_MS
            self._placing_job = self._after(
                min(self.PLACING_TICK_MS, self.PLACING_GAP_MS), self._tick
            )

    def _place(self, page):
        if page not in self._pending:
            return
        self._pending.remove(page)
        self._grid_page(page)
        self._update_pending_size()
        # A page placed later goes below the selected one.
        self._raise_selected()

    def _update_pending_size(self):
        """Hold the cell at the largest page that is not placed yet."""
        left, top, right, bottom = self._insets
        width = height = 0
        for page in self._pending:
            try:
                width = max(width, page.winfo_reqwidth() + left + right)
                height = max(height, page.winfo_reqheight() + top + bottom)
            except tk.TclError:
                pass
        self.columnconfigure(0, minsize=width)
        self.rowconfigure(0, minsize=height)

    def _grid_page(self, page):
        left, top, right, bottom = self._insets
        page.grid(
            in_=self, row=0, column=0, sticky="nsew",
            padx=(left, right), pady=(top, bottom),
        )

    def _measure_insets(self, _event=None):
        holder = self._selected_holder()
        if holder is None:
            return
        try:
            width = self.notebook.winfo_width()
            height = self.notebook.winfo_height()
            x, y = holder.winfo_x(), holder.winfo_y()
            insets = (
                x,
                y,
                width - x - holder.winfo_width(),
                height - y - holder.winfo_height(),
            )
        except tk.TclError:
            return
        if min(insets) < 0 or insets == self._insets:
            return
        self._insets = insets
        for page in self._pages:
            if page not in self._pending:
                self._grid_page(page)
        self._update_pending_size()

    def _selected_holder(self):
        try:
            selected = self.notebook.select()
        except tk.TclError:
            return None
        if not selected:
            return None
        return self.nametowidget(selected)

    def _raise_selected(self, _event=None):
        holder = self._selected_holder()
        if holder is None:
            return
        page = self._pages[self._holders.index(holder)]
        if page in self._pending:
            self._place(page)
        page.lift()

    def _hidden_page_of(self, widget):
        """The page under the selected one that holds ``widget``, if any."""
        holder = self._selected_holder()
        selected = (
            self._pages[self._holders.index(holder)] if holder else None
        )
        path = str(widget)
        for page in self._pages:
            if page is selected:
                continue
            name = str(page)
            if path == name or path.startswith(name + "."):
                return page
        return None

    def _skip_hidden_focus(self, event):
        widget = event.widget
        if not isinstance(widget, tk.Misc):
            return
        if self._hidden_page_of(widget) is None:
            self._last_visible_focus = widget
            return
        # Move on to the next control the user can see, in the direction
        # the user was going: going forward from the control focus came
        # from would land on that same control again after Shift+Tab.
        forward = self._first_visible(widget, "tk_focusNext")
        if forward is not None and forward is self._last_visible_focus:
            backward = self._first_visible(widget, "tk_focusPrev")
            if backward is not None:
                forward = backward
        if forward is not None:
            forward.focus_set()

    def _first_visible(self, widget, step):
        candidate = widget
        for _ in range(500):
            try:
                candidate = getattr(candidate, step)()
            except (tk.TclError, KeyError):
                return None
            if candidate is None or candidate is widget:
                return None
            if self._hidden_page_of(candidate) is None:
                return candidate
        return None

    # ------------------------------------------------- notebook interface

    def _tab_id(self, tab_id):
        """Turn a page (or its path name) into its tab's id."""
        for page, holder in zip(self._pages, self._holders):
            if tab_id is page or tab_id == str(page):
                return holder
        return tab_id

    def select(self, tab_id=None):
        """Select a tab, or return the selected page's path name."""
        if tab_id is None:
            holder = self._selected_holder()
            if holder is None:
                return ""
            return str(self._pages[self._holders.index(holder)])
        self.notebook.select(self._tab_id(tab_id))
        self._raise_selected()
        return None

    def tab(self, tab_id, option=None, **kwargs):
        return self.notebook.tab(self._tab_id(tab_id), option, **kwargs)

    def index(self, tab_id):
        return self.notebook.index(self._tab_id(tab_id))

    def tabs(self):
        return tuple(str(page) for page in self._pages)

    @property
    def pages(self):
        return tuple(self._pages)
