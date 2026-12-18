import tkinter as tk
from tkinter import ttk

from audio_sources import (
    format_source_list,
    list_audio_sessions,
    parse_source_list,
    process_loopback_supported,
)
from gui_sections.language_rows import register_language_sized_row


# Every slider row is as wide as a 7-character label and a 190 px slider.
# Rows with longer names take a wider label in that language and a shorter
# slider, so no block widens the right half of the settings window.
AUDIO_LABEL_CHARS = 7
AUDIO_SLIDER_LENGTH = 190
# "LF／HF 重心" needs 10 characters; "LF/HF Balance" needs 12.
ROUTING_LABEL_CHARS = {"zh": 10, "en": 12}
# The Chinese names fit the base width; "Motor Emulation" needs 14.
FINAL_LABEL_CHARS = {"zh": 7, "en": 14}
# Tight rows keep this tab, with the MIX row always shown, no taller than
# the tallest other tab, so the notebook and the status rows below it never
# move when the output source changes.
ROW_PADY = 1
GROUP_PADDING = (10, 5)

AUDIO_ATTACK_VALUES = (
    1, 2, 3, 4, 5, 6, 8, 10, 15, 20, 35, 50, 75, 100,
    150, 200, 300, 500,
)
AUDIO_RELEASE_VALUES = (
    5, 10, 20, 35, 45, 50, 75, 100, 110, 120, 150, 175,
    200, 225, 300, 500, 750, 1000, 1500, 2000,
)
AUDIO_TAIL_DECAY_VALUES = (
    50, 75, 100, 125, 150, 175, 200, 225, 300, 400, 500,
    750, 1000, 1500, 2000,
)


def build_audio_haptics_section(gui, mapping_notebook):
    """Build the advanced audio-haptics tab."""
    # =========================
    # 頁籤 4：進階震動
    # =========================
    audio_haptics_frame = ttk.Frame(mapping_notebook, padding=(12, 8))
    mapping_notebook.add(audio_haptics_frame, text=" 進階震動 ")
    audio_haptics_frame.columnconfigure(0, weight=1)

    # The source button is 4 px taller than the radio buttons; take that
    # from the group's padding so this tab does not outgrow the others.
    mode_frame = ttk.LabelFrame(
        audio_haptics_frame, text="輸出來源", padding=(10, 3)
    )
    mode_frame.grid(row=0, column=0, sticky="ew", pady=(0, 6))
    mode_frame.columnconfigure(0, weight=1)
    mode_content = ttk.Frame(mode_frame)
    gui.audio_haptics_mode_content = mode_content
    mode_content.grid(row=0, column=0, sticky="ns")
    for column, (label_text, value) in enumerate((
        ("遊戲", "GAME"), ("音訊", "AUDIO"), ("混合", "MIX")
    )):
        ttk.Radiobutton(
            mode_content,
            text=label_text,
            value=value,
            variable=gui.audio_haptics_mode_var,
        # Tighter than a lone row of buttons so the source button fits
        # without widening the right column.
        ).grid(row=0, column=column, padx=8, sticky="w")
    # The sound sources sit on the same row as the mode buttons, so the tab
    # gains no height; the list itself opens in a dialog.
    gui.audio_source_button = ttk.Button(
        mode_content,
        text="來源：全部 ▼",
        command=lambda: open_audio_source_dialog(gui),
    )
    gui.audio_source_button.grid(row=0, column=3, padx=(4, 0), sticky="w")

    def refresh_audio_source_button(*_args):
        excluded = parse_source_list(
            gui.audio_haptics_excluded_sources_var.get()
        )
        if excluded:
            text = gui.tr("來源：排除 {count} ▼").format(count=len(excluded))
        else:
            text = gui.tr("來源：全部 ▼")
        try:
            gui.audio_source_button.configure(text=text)
            # apply_language re-translates from this key; keep it current.
            gui.audio_source_button._s2p_zh_text = text
        except tk.TclError:
            pass

    gui._refresh_audio_source_button = refresh_audio_source_button
    gui.audio_haptics_excluded_sources_var.trace_add(
        "write", refresh_audio_source_button
    )
    refresh_audio_source_button()
    gui.create_help(
        mode_content,
        "遊戲：只輸出遊戲原生震動。\n\n"
        "音訊：只將 Windows 預設輸出裝置的聲音轉成震動。\n\n"
        "混合：以柔和飽和方式合併遊戲與音訊震動，避免直接相加造成削波。\n\n"
        "來源：選擇哪些程式的聲音會產生音訊震動，預設全部。"
        "取消勾選的程式照常播放聲音，只是不會震動。"
        "依程式選擇需要 Windows 11，較舊的 Windows 會使用全部聲音。"
    ).grid(row=0, column=4, padx=(8, 0))

    def add_audio_scale_row(
        parent, row_index, label_text, variable,
        minimum, maximum, step, number_format, help_text,
        allowed_values=None,
        label_chars=None,
        show_help=True,
    ):
        label_widget = ttk.Label(
            parent, text=label_text, width=AUDIO_LABEL_CHARS, anchor="e"
        )
        label_widget.grid(row=row_index, column=0, sticky="e", pady=ROW_PADY)

        allowed_values = tuple(allowed_values or ())

        def snap_audio_value(value):
            if allowed_values:
                index = max(
                    0,
                    min(len(allowed_values) - 1, int(round(float(value)))),
                )
                numeric = allowed_values[index]
            else:
                numeric = max(minimum, min(maximum, float(value)))
                numeric = round(numeric / step) * step
            variable.set(format(numeric, number_format))

        if allowed_values:
            try:
                initial = float(variable.get())
            except (ValueError, TypeError, tk.TclError):
                initial = float(allowed_values[0])
            scale_variable = tk.DoubleVar(
                value=min(
                    range(len(allowed_values)),
                    key=lambda index: abs(allowed_values[index] - initial),
                )
            )
            scale_minimum = 0
            scale_maximum = len(allowed_values) - 1
        else:
            scale_variable = variable
            scale_minimum = minimum
            scale_maximum = maximum

        scale = ttk.Scale(
            parent,
            from_=scale_minimum,
            to=scale_maximum,
            variable=scale_variable,
            command=snap_audio_value,
            orient="horizontal",
            length=AUDIO_SLIDER_LENGTH,
        )
        if label_chars is not None:
            register_language_sized_row(
                gui, label_widget, scale, label_chars,
                base_chars=AUDIO_LABEL_CHARS, base_length=AUDIO_SLIDER_LENGTH,
            )
        # Discrete time sliders store an index in the Scale while ``variable``
        # stores the real millisecond value.  Keep the real setting attached so
        # the shared right-click reset menu can resolve it correctly.
        scale._s2p_parameter_variable = variable
        scale.grid(row=row_index, column=1, padx=(8, 8), pady=ROW_PADY)
        value_label = ttk.Label(
            parent, width=6, anchor="w",
            text=format(float(variable.get()), number_format),
        )
        value_label.grid(row=row_index, column=2, sticky="w", pady=ROW_PADY)

        def update_value_label(*_args):
            try:
                value_label.configure(
                    text=format(float(variable.get()), number_format)
                )
            except (ValueError, tk.TclError):
                pass

        variable.trace_add("write", update_value_label)
        if allowed_values:
            def sync_discrete_scale(*_args):
                try:
                    current = float(variable.get())
                    index = min(
                        range(len(allowed_values)),
                        key=lambda item: abs(allowed_values[item] - current),
                    )
                    if int(round(scale_variable.get())) != index:
                        scale_variable.set(index)
                except (ValueError, TypeError, tk.TclError):
                    pass

            variable.trace_add("write", sync_discrete_scale)
            scale._discrete_value_variable = scale_variable
        help_widget = None
        if show_help:
            help_widget = gui.create_help(parent, help_text)
            help_widget.grid(row=row_index, column=3, sticky="w", pady=ROW_PADY)
        gui.bind_slider_value_editor(
            value_label,
            variable,
            label_text,
            minimum,
            maximum,
            help_text,
            step=None if allowed_values else step,
            number_format=number_format,
            allowed_values=allowed_values or None,
        )
        widgets = [label_widget, scale, value_label]
        if help_widget is not None:
            widgets.append(help_widget)
        return widgets

    response_frame = ttk.LabelFrame(
        audio_haptics_frame, text="音訊反應", padding=GROUP_PADDING
    )
    gui.audio_haptics_response_frame = response_frame
    response_frame.grid(row=1, column=0, sticky="ew", pady=(0, 6))
    response_frame.columnconfigure(0, weight=1)
    response_content = ttk.Frame(response_frame)
    gui.audio_haptics_response_content = response_content
    response_content.grid(row=0, column=0, sticky="ns")
    audio_rows = (
        ("混合", gui.audio_haptics_mix_ratio_var, 0.0, 1.0, 0.05, ".2f",
         "只在「混合」模式生效。\n\n"
         "0.00 = 只保留遊戲原生震動\n"
         "0.00 ～ 0.50：遊戲震動維持完整強度，音訊震動依比例加入\n"
         "0.50 ～ 1.00：音訊比例繼續增加，遊戲震動逐步減弱\n"
         "1.00 = 只保留音訊震動"),
        ("強度", gui.audio_haptics_strength_var, 0.0, 1.0, 0.05, ".2f",
         "控制音訊轉換成震動前的總靈敏度。\n\n"
         "降低：整體音訊震動較弱\n"
         "提高：較小的聲音也會產生明顯震動"),
        ("細節增強", gui.audio_haptics_detail_var, 0.0, 0.70, 0.05, ".2f",
         "讓中小音量的聲音震得更明顯，只影響音訊震動。\n\n"
         "0.00 = 不增強（原本的手感）\n"
         "提高：細小的聲音更容易感覺到；最大強度不變，噪音閘附近的背景聲也不會被放大\n"
         "建議：從 0.10 開始，覺得太雜就調低。"),
        ("頻率跟隨", gui.audio_haptics_freq_follow_var, 0.0, 1.0, 0.05, ".2f",
         "讓 HD Rumble 的頻率跟著聲音的音色與動態移動，只影響音訊震動。\n\n"
         "0.00 = 關閉（固定使用進階震動的 LF／HF 頻率）\n"
         "提高：短促的擊打讓頻率往上（較清脆）；聲音衰減或比周圍小聲時往下（較低沉）；低沉的聲音往下（顆粒感更明顯），明亮的聲音往上（較滑順）\n"
         "連續的節拍（例如每拍都彈的 bass、鼓點）會讓頻率穩住，不會每一下都跳\n"
         "最多能移動多遠由「頻率範圍」決定，1.00 會用滿；頻率不會低於 190 Hz 或高於 350 Hz。\n"
         "建議：想要更有質感的變化時試 0.50 ～ 0.80。"),
        ("噪閘", gui.audio_haptics_noise_gate_var, 0.0, 0.25, 0.005, ".3f",
         "低於此音量的背景聲不會產生震動。\n\n"
         "提高：過濾更多背景聲\n"
         "降低：較小的聲音也能觸發震動"),
        ("啟動", gui.audio_haptics_attack_var, 1.0, 500.0, 1.0, ".0f",
         "聲音出現後，震動升起所需的反應時間。\n\n"
         "降低：反應更快、更銳利\n"
         "提高：較平順，但可能弱化短促音效\n"
         "建議：一般用途 3 ～ 6 ms；節奏用途 1 ～ 3 ms。\n"
         "拉桿在常用低延遲區較密，之後逐步加大間距。",
         AUDIO_ATTACK_VALUES),
        ("音訊釋放", gui.audio_haptics_release_var, 5.0, 2000.0, 5.0, ".0f",
         "只平滑音訊分析結果的下降速度。\n\n"
         "降低：停止更乾脆\n提高：下降更平順，但會拖得較久。\n"
         "建議：節奏用途 35 ～ 75 ms；一般用途 100 ～ 150 ms。\n"
         "拉桿採非線性刻度，例如 5 → 10 → 20 → 35 ms。",
         AUDIO_RELEASE_VALUES),
    )
    gui.audio_mix_ratio_widgets = []
    gui.audio_haptics_response_widgets = []
    for row_index, row_data in enumerate(audio_rows):
        row_widgets = add_audio_scale_row(
            response_content, row_index, *row_data
        )
        gui.audio_haptics_response_widgets.extend(row_widgets)
        if row_index == 0:
            gui.audio_mix_ratio_widgets = row_widgets

    eq_frame = ttk.LabelFrame(
        audio_haptics_frame, text="六頻段調整", padding=GROUP_PADDING
    )
    gui.audio_haptics_eq_frame = eq_frame
    eq_frame.grid(row=2, column=0, sticky="ew", pady=(0, 6))
    eq_frame.columnconfigure(0, weight=1)
    eq_content = ttk.Frame(eq_frame)
    eq_content.grid(row=0, column=0, sticky="ns")
    eq_content.columnconfigure(0, weight=1)
    eq_canvas = tk.Canvas(
        eq_content, width=320, height=120, background="#FFFFFF",
        highlightthickness=1, highlightbackground="#A0A0A0",
    )
    gui.audio_haptics_eq_canvas = eq_canvas
    eq_canvas.grid(row=0, column=0)
    band_labels = ("Low", "L-Mid", "Mid", "H-Mid", "High", "Ultra")
    # The chart is kept short so the HF Rhythm and Low Cut rows fit below
    # it without making this tab taller than the tallest other tab.
    chart_left, chart_top = 32, 12
    chart_right, chart_bottom = 306, 96
    band_label_y = 109
    dragged_band = {"index": None}
    # The band under the pointer, ringed so it is clear which one the wheel
    # adjusts.
    hovered_band = {"index": None}
    # Within this distance of a band's column the pointer is on that band,
    # for dragging and for the wheel.
    band_reach = 28
    wheel_step = 0.05
    fine_wheel_step = 0.01

    def audio_eq_enabled():
        return gui.audio_haptics_mode_var.get().strip().upper() in (
            "AUDIO", "MIX"
        )

    def band_x(index):
        return chart_left + (
            (chart_right - chart_left) * index / (len(band_labels) - 1)
        )

    def draw_audio_eq(*_args):
        enabled = audio_eq_enabled()
        eq_canvas.configure(
            background="#FFFFFF" if enabled else "#F2F2F2",
            cursor="hand2" if enabled else "",
        )
        eq_canvas.delete("all")
        grid_color = "#E2E2E2" if enabled else "#D8D8D8"
        curve_color = "#1976D2" if enabled else "#9E9E9E"
        text_color = "#555555" if enabled else "#909090"
        for gain in (0.0, 0.5, 1.0, 1.5, 2.0):
            y = chart_bottom - (
                (chart_bottom - chart_top) * gain / 2.0
            )
            eq_canvas.create_line(
                chart_left, y, chart_right, y, fill=grid_color
            )
            eq_canvas.create_text(
                4, y, text=f"{gain:g}", anchor="w",
                fill=text_color, font=("Segoe UI", 8),
            )
        points = []
        gains = []
        for index, variable in enumerate(
            gui.audio_haptics_band_gain_vars
        ):
            try:
                gain = max(0.0, min(2.0, float(variable.get())))
            except (ValueError, tk.TclError):
                gain = 1.0
            gains.append(gain)
            x = band_x(index)
            y = chart_bottom - (
                (chart_bottom - chart_top) * gain / 2.0
            )
            points.extend((x, y))
            eq_canvas.create_line(
                x, chart_top, x, chart_bottom, fill=grid_color
            )
        eq_canvas.create_line(
            *points, fill=curve_color, width=3, smooth=True
        )
        for index, gain in enumerate(gains):
            x = band_x(index)
            y = chart_bottom - (
                (chart_bottom - chart_top) * gain / 2.0
            )
            if enabled and index == hovered_band["index"]:
                eq_canvas.create_oval(
                    x - 10, y - 10, x + 10, y + 10,
                    outline=curve_color, width=2,
                )
            eq_canvas.create_oval(
                x - 6, y - 6, x + 6, y + 6,
                fill=curve_color, outline="#FFFFFF", width=2,
            )
            value_y = y + 15 if y < chart_top + 20 else y - 14
            eq_canvas.create_text(
                x, value_y, text=f"{gain:.2f}",
                fill=text_color, font=("Segoe UI", 8),
            )
            eq_canvas.create_text(
                x, band_label_y, text=band_labels[index],
                fill=text_color, font=("Segoe UI", 8),
            )

    def update_dragged_band(event):
        index = dragged_band["index"]
        if index is None or not audio_eq_enabled():
            return
        y = max(chart_top, min(chart_bottom, event.y))
        gain = 2.0 * (
            chart_bottom - y
        ) / (chart_bottom - chart_top)
        gain = round(gain / 0.05) * 0.05
        gui.audio_haptics_band_gain_vars[index].set(
            f"{max(0.0, min(2.0, gain)):.2f}"
        )

    def band_under_pointer(x):
        index = min(
            range(len(band_labels)),
            key=lambda item: abs(x - band_x(item)),
        )
        return index if abs(x - band_x(index)) <= band_reach else None

    def begin_audio_eq_drag(event):
        if not audio_eq_enabled():
            return
        index = band_under_pointer(event.x)
        if index is not None:
            dragged_band["index"] = index
            update_dragged_band(event)

    def update_hovered_band(event):
        index = band_under_pointer(event.x) if audio_eq_enabled() else None
        if dragged_band["index"] is not None:
            index = dragged_band["index"]
        if index != hovered_band["index"]:
            hovered_band["index"] = index
            draw_audio_eq()

    def clear_hovered_band(_event):
        if hovered_band["index"] is not None:
            hovered_band["index"] = None
            draw_audio_eq()

    def wheel_audio_eq_band(event):
        """Step the band under the pointer; elsewhere the page scrolls."""
        if not audio_eq_enabled():
            return None
        index = band_under_pointer(event.x)
        delta = int(getattr(event, "delta", 0) or 0)
        if index is None or not delta:
            return None
        notches = delta / 120.0
        if abs(notches) < 1.0:
            notches = 1.0 if notches > 0 else -1.0
        # Shift is bit 0 of the event state.
        step = fine_wheel_step if int(event.state) & 0x0001 else wheel_step
        variable = gui.audio_haptics_band_gain_vars[index]
        try:
            gain = float(variable.get())
        except (ValueError, tk.TclError):
            gain = 1.0
        gain = round((gain + notches * step) / fine_wheel_step) * fine_wheel_step
        variable.set(f"{max(0.0, min(2.0, gain)):.2f}")
        hovered_band["index"] = index
        return "break"

    def end_audio_eq_drag(_event):
        dragged_band["index"] = None

    def reset_audio_eq_band(event):
        if not audio_eq_enabled():
            return
        nearest_index = None
        nearest_distance = None
        for index, variable in enumerate(
            gui.audio_haptics_band_gain_vars
        ):
            try:
                gain = max(0.0, min(2.0, float(variable.get())))
            except (ValueError, tk.TclError):
                gain = 1.0
            point_y = chart_bottom - (
                (chart_bottom - chart_top) * gain / 2.0
            )
            x_distance = abs(event.x - band_x(index))
            y_distance = abs(event.y - point_y)
            distance = x_distance + y_distance
            if (
                x_distance <= 14
                and y_distance <= 14
                and (
                    nearest_distance is None
                    or distance < nearest_distance
                )
            ):
                nearest_index = index
                nearest_distance = distance
        if nearest_index is not None:
            dragged_band["index"] = None
            defaults = gui.audio_haptics_defaults_for_mode()
            gui.audio_haptics_band_gain_vars[nearest_index].set(
                defaults["band_gains"][nearest_index]
            )

    eq_canvas.bind("<Button-1>", begin_audio_eq_drag)
    eq_canvas.bind("<Double-Button-1>", reset_audio_eq_band)
    eq_canvas.bind("<B1-Motion>", update_dragged_band)
    eq_canvas.bind("<ButtonRelease-1>", end_audio_eq_drag)
    eq_canvas.bind("<Motion>", update_hovered_band)
    eq_canvas.bind("<Leave>", clear_hovered_band)
    eq_canvas.bind("<MouseWheel>", wheel_audio_eq_band)
    for variable in gui.audio_haptics_band_gain_vars:
        variable.trace_add("write", draw_audio_eq)

    routing_content = ttk.Frame(eq_content)
    routing_content.grid(row=1, column=0, pady=(1, 0))
    routing_widgets = add_audio_scale_row(
        routing_content,
        0,
        "LF／HF 重心",
        gui.audio_haptics_lf_hf_balance_var,
        -1.0,
        1.0,
        0.05,
        ".2f",
        # The full six-band guide; the chart has no help of its own.
        "六頻段與 LF／HF 重心完整說明\n\n"
        "圖表標籤與頻率對照：\n"
        "Low：20 ～ 120 Hz（低沉衝擊與重低音）\n"
        "L-Mid：120 ～ 300 Hz（低頻厚度）\n"
        "Mid：300 ～ 700 Hz（中低頻細節）\n"
        "H-Mid：700 ～ 2000 Hz（中高頻細節）\n"
        "High：2000 ～ 4000 Hz（高頻摩擦與人聲邊緣）\n"
        "Ultra：4000 ～ 8000 Hz（尖銳提示音與極高頻細節）\n\n"
        "拖曳控制點調整增益；雙擊控制點還原該頻段預設。\n"
        "滑鼠移到頻段上滾動滾輪也能調整：每格 0.05，按住 Shift 為 0.01。\n"
        "1.00 代表原始增益。\n\n"
        "LF／HF 重心只改變中間頻段的輸出分配，不改變六段增益：\n"
        "-1.00 偏向 LF；0.00 平衡；+1.00 偏向 HF。\n"
        "建議先在 -0.15 ～ +0.15 內調整。\n\n"
        "本區只影響音訊與混合模式，不影響純遊戲震動。",
        label_chars=ROUTING_LABEL_CHARS,
    )
    gui.audio_haptics_response_widgets.extend(routing_widgets)
    # Voice Suppression decides which sounds become rumble, like the bands
    # above it.
    voice_widgets = add_audio_scale_row(
        routing_content,
        1,
        "人聲抑制",
        gui.audio_haptics_voice_suppression_var,
        0.0,
        1.0,
        0.05,
        ".2f",
        "看電影、聽音樂時，讓講話和歌聲不再一直震動，只影響音訊震動。\n\n"
        "0.00 = 關閉（原本的手感）\n"
        "提高：辨識到人聲時，壓低左右聲道正中央、人聲所在頻段的震動；"
        "擺在兩側的樂器與低音照常震動\n"
        "爆炸、槍聲、拳腳、刀劍等撞擊聲不會被壓低，"
        "疊在對白上時也會照常震動。\n"
        "單聲道的聲音沒有左右之分，中央的樂器會跟著人聲一起被壓低。\n"
        "建議：看電影 0.80 ～ 1.00；聽音樂覺得歌聲的震動不自然時從 0.50 開始，不夠再提高。",
        label_chars=ROUTING_LABEL_CHARS,
    )
    gui.audio_haptics_response_widgets.extend(voice_widgets)
    # HF Rhythm also decides which sounds reach HF, so it sits with routing.
    rhythm_widgets = add_audio_scale_row(
        routing_content,
        2,
        "HF 節奏",
        gui.audio_haptics_hf_rhythm_var,
        0.0,
        1.0,
        0.05,
        ".2f",
        "中高頻出現急促的起音時，加一下短促的 HF 震動，即使它比低音小聲很多。只影響音訊震動。\n"
        "\n"
        "0.00 = 關閉（原本的手感）\n"
        "提高：刷弦、撥弦、鼓點這類 20 ms 內就響起的聲音，每一下會讓 HF 跳一下；數值就是每一下的強度，也會跟著音量和「強度」變化\n"
        "長音漸強、顫音、旋律換音不會觸發；管樂每句的第一個音可能會跳一下。低音的 LF 震動不受影響。\n"
        "想讓長音也有輕輕麻麻的感覺，請提高六頻段的 H-Mid、High。\n"
        "建議：聽音樂 0.40 左右（0.25 ～ 0.75）。",
        label_chars=ROUTING_LABEL_CHARS,
    )
    gui.audio_haptics_response_widgets.extend(rhythm_widgets)
    # Low Cut weights the Low band like hearing, for the speakers in use.
    low_cut_widgets = add_audio_scale_row(
        routing_content,
        3,
        "低頻削減 Hz",
        gui.audio_haptics_low_cut_var,
        0.0,
        80.0,
        5.0,
        ".0f",
        "讓喇叭放不出來、聽不太到的超低音震得比較輕。只影響音訊震動的 Low 頻段。\n"
        "\n"
        "數值是開始削減的頻率：在這個頻率約保留 70%，越低削得越多，低一半的頻率約剩 25%。\n"
        "0 = 不削減（原始低頻）\n"
        "50 = 預設：40 Hz 約剩一半，50 ～ 60 Hz 的大鼓保留大部分\n"
        "依喇叭能放出的最低頻率設定：\n"
        "有重低音、密封的耳機：0 ～ 30\n"
        "書架喇叭：40 ～ 50\n"
        "小型電腦喇叭、Soundbar：60 ～ 80",
        label_chars=ROUTING_LABEL_CHARS,
    )
    gui.audio_haptics_response_widgets.extend(low_cut_widgets)
    gui.audio_haptics_response_widgets.append(gui.audio_source_button)
    draw_audio_eq()

    final_frame = ttk.LabelFrame(
        audio_haptics_frame, text="最終輸出", padding=GROUP_PADDING
    )
    final_frame.grid(row=3, column=0, sticky="ew", pady=(0, 6))
    final_frame.columnconfigure(0, weight=1)
    final_content = ttk.Frame(final_frame)
    final_content.grid(row=0, column=0, sticky="ns")
    # English "Motor Emulation" needs a wider label column than the audio
    # rows; its shorter slider keeps the block the same width.
    final_row_layout = {"label_chars": FINAL_LABEL_CHARS}
    add_audio_scale_row(
        final_content, 0, "餘震強度",
        gui.audio_haptics_final_tail_strength_var,
        0.0, 1.0, 0.05, ".2f",
        "餘震是震動訊號減弱或停止時，暫時保留一部分剛才的震動，"
        "再依「衰減 ms」逐漸降到 0，讓停止感較柔和。\n\n"
        "0.00 = 關閉，立即跟隨原始訊號\n"
        "0.50 = 保留約一半的下降落差\n"
        "1.00 = 完整保留後再逐漸衰減\n\n"
        "套用於遊戲與音訊混合後的最終輸出；不會產生新的重複震動。",
        **final_row_layout,
    )
    add_audio_scale_row(
        final_content, 1, "衰減 ms",
        gui.audio_haptics_final_tail_decay_var,
        50.0, 2000.0, 25.0, ".0f",
        "控制餘震逐漸消失的時間。\n\n"
        "只在餘震強度大於 0 時生效；數值越高，震動消失得越慢。\n"
        "建議：100 ～ 225 ms；拉桿在常用區較密，之後逐步加大間距。",
        AUDIO_TAIL_DECAY_VALUES,
        **final_row_layout,
    )
    # Motor Emulation only shapes game rumble, so AUDIO mode greys it out.
    gui.audio_motor_emulation_widgets = add_audio_scale_row(
        final_content, 2, "馬達模擬",
        gui.audio_haptics_motor_emulation_var,
        0.0, 1.0, 0.05, ".2f",
        "模擬 Xbox 傳統震動馬達的特性：震動越強，頻率越高。只影響遊戲震動。\n\n"
        "0.00 = 關閉（固定使用 LF／HF 頻率）\n"
        "1.00 = 最弱到最強的震動用滿「頻率範圍」（頻率限制在 190 ～ 350 Hz）\n"
        "中等強度的震動維持原本的頻率。\n"
        "和真的馬達一樣有轉速慣性：短促的震動從較低的頻率往上爬，停止後頻率慢慢滑落；強度仍然即時反應。\n"
        "頻率越低顆粒感越明顯：輕震動較粗糙，強震動較滑順飽滿。\n"
        "建議：一般用途 0.50 ～ 0.75；想要更多路感與顆粒感時可到 1.00；競技射擊 0.40 以下。\n"
        "獨立模式不支援此功能。",
        **final_row_layout,
    )

    # Frequency Range bounds both Frequency Follow and Motor Emulation, so it
    # stays enabled in every mode.
    add_audio_scale_row(
        final_content, 3, "頻率範圍",
        gui.audio_haptics_freq_range_var,
        0.10, 0.30, 0.05, ".2f",
        "頻率最多可以偏離 LF／HF 設定頻率多少，單位是八度。"
        "「頻率跟隨」與「馬達模擬」決定實際用掉多少。\n\n"
        "0.20 = 約 ±15%（例如 215 Hz 在約 195 ～ 246 Hz 之間移動；越接近 190 或 350 Hz 移動得越慢，不會卡在邊界）\n"
        "0.30 = 約 ±23%\n"
        "不論怎麼設，頻率都限制在 190 ～ 350 Hz：低於 190 會突然變弱、顆粒感太重，"
        "高於 350 手感變怪、還會聽到聲音。\n"
        "LF 和 HF 會保持至少 100 Hz 的距離，太接近會互相干擾，摸起來一顆一顆的。\n"
        "頻率越高震動越有力，越低越柔和。\n"
        "建議：競技射擊 0.15；一般用途 0.20；動作遊戲 0.25；電影、音樂、賽車 0.30。",
        **final_row_layout,
    )

    footer = ttk.Frame(audio_haptics_frame)
    footer.grid(row=4, column=0, sticky="ew")
    footer.columnconfigure(0, weight=1)
    gui.audio_haptics_reset_button = ttk.Button(
        footer,
        text="還原進階震動預設",
        command=gui.reset_audio_haptics,
    )
    gui.audio_haptics_reset_button.grid(row=0, column=1, sticky="e")

    gui._audio_haptics_last_mode = (
        gui.audio_haptics_mode_var.get().strip().upper()
    )

    def update_audio_response_state(*_args):
        mode = gui.audio_haptics_mode_var.get().strip().upper()

        # Profile files own the complete [audio_haptics] section.  During
        # a profile reload every Tk variable is restored in a batch; the
        # intermediate mode write must therefore not be treated as a user
        # action or allowed to resize the notebook before the remaining
        # saved values have been copied.
        if getattr(gui, "_loading_profile_values", False):
            gui._audio_haptics_last_mode = mode
            return

        # Changing GAME / AUDIO / MIX only changes which controls are
        # active.  It must never inject preset values.  Presets are applied
        # only by the explicit "reset advanced haptics" action, so custom
        # values remain intact and can be stored in each profile.
        gui._audio_haptics_last_mode = mode
        enabled = mode in ("AUDIO", "MIX")
        response_frame.state(["!disabled"] if enabled else ["disabled"])
        eq_frame.state(["!disabled"] if enabled else ["disabled"])
        for widget in gui.audio_haptics_response_widgets:
            try:
                widget.state(["!disabled"] if enabled else ["disabled"])
            except (AttributeError, tk.TclError):
                try:
                    widget.configure(
                        state="normal" if enabled else "disabled"
                    )
                except tk.TclError:
                    pass
        game_enabled = mode in ("GAME", "MIX")
        for widget in gui.audio_motor_emulation_widgets:
            try:
                widget.state(["!disabled"] if game_enabled else ["disabled"])
            except (AttributeError, tk.TclError):
                try:
                    widget.configure(
                        state="normal" if game_enabled else "disabled"
                    )
                except tk.TclError:
                    pass
        # The MIX row stays in place in every mode, greyed out unless MIX is
        # chosen, so the rows below it and the tab height never move.
        mix_enabled = mode == "MIX"
        for widget in gui.audio_mix_ratio_widgets:
            try:
                widget.state(["!disabled"] if mix_enabled else ["disabled"])
            except (AttributeError, tk.TclError):
                try:
                    widget.configure(
                        state="normal" if mix_enabled else "disabled"
                    )
                except tk.TclError:
                    pass
        draw_audio_eq()

    # Profile reload calls this once after all saved values are restored.
    gui._update_audio_response_state = update_audio_response_state
    gui.audio_haptics_mode_var.trace_add(
        "write", update_audio_response_state
    )
    update_audio_response_state()


# The source list shows this many rows and scrolls past them.
AUDIO_SOURCE_VISIBLE_ROWS = 8


def audio_source_choices(sessions, excluded):
    """Rows for the source list: ``(exe, playing, checked)``.

    Every application with a session is listed once, and an excluded one
    that is not playing now is listed too so it can be turned back on.
    Applications playing now come first, then the rest, each by name.
    """
    excluded = set(parse_source_list(excluded))
    playing = {}
    for session in sessions:
        playing[session.exe] = playing.get(session.exe, False) or session.active
    names = set(playing) | excluded
    return [
        (name, playing.get(name, False), name not in excluded)
        for name in sorted(
            names, key=lambda name: (not playing.get(name, False), name)
        )
    ]


def open_audio_source_dialog(gui):
    """Let the user pick which applications audio rumble hears."""
    supported = process_loopback_supported()
    window = tk.Toplevel(gui.root)
    window.withdraw()
    window.title(gui.tr("聲音來源"))
    window.resizable(False, False)
    window.transient(gui.root)

    content = ttk.Frame(window, padding=(12, 12))
    content.pack(fill="both", expand=True)
    ttk.Label(
        content,
        text=gui.tr(
            "勾選的程式會產生音訊震動。取消勾選的程式照常播放聲音，只是不會震動。"
            "之後才開始播放的程式預設會一起震動。"
        ),
        justify="left",
        wraplength=360,
    ).pack(fill="x", pady=(0, 8))
    if not supported:
        ttk.Label(
            content,
            text=gui.tr(
                "這個 Windows 版本不支援依程式選擇聲音來源（需要 Windows 11），"
                "目前會聽全部聲音。"
            ),
            justify="left",
            wraplength=360,
            foreground="#B00020",
        ).pack(fill="x", pady=(0, 8))

    all_var = tk.BooleanVar(master=window, value=True)
    all_check = ttk.Checkbutton(content, text=gui.tr("全部"), variable=all_var)
    all_check.pack(anchor="w")
    ttk.Separator(content).pack(fill="x", pady=4)
    # A long list scrolls inside a fixed height instead of growing the
    # dialog past the screen.
    list_area = ttk.Frame(content)
    list_area.pack(fill="both", expand=True)
    list_canvas = tk.Canvas(
        list_area, borderwidth=0, highlightthickness=0, height=1, width=1
    )
    list_canvas.configure(background=ttk.Style().lookup("TFrame", "background"))
    list_scrollbar = ttk.Scrollbar(
        list_area, orient="vertical", command=list_canvas.yview
    )
    list_canvas.configure(yscrollcommand=list_scrollbar.set)
    list_canvas.pack(side="left", fill="both", expand=True)
    list_frame = ttk.Frame(list_canvas)
    list_canvas.create_window((0, 0), window=list_frame, anchor="nw")
    rows = {}
    scroll_state = {"enabled": False}

    def on_wheel(event):
        if scroll_state["enabled"]:
            list_canvas.yview_scroll(int(-event.delta / 120) or (
                -1 if event.delta > 0 else 1
            ), "units")
        return "break"

    window.bind("<MouseWheel>", on_wheel)

    def fit_list():
        list_frame.update_idletasks()
        children = list_frame.winfo_children()
        visible = children[:AUDIO_SOURCE_VISIBLE_ROWS]
        height = sum(child.winfo_reqheight() for child in visible) or 1
        scroll_state["enabled"] = len(children) > AUDIO_SOURCE_VISIBLE_ROWS
        list_canvas.configure(
            width=max(240, list_frame.winfo_reqwidth()),
            height=height,
            scrollregion=(
                0, 0, list_frame.winfo_reqwidth(), list_frame.winfo_reqheight()
            ),
            yscrollincrement=max(1, visible[0].winfo_reqheight())
            if visible else 1,
        )
        list_canvas.yview_moveto(0)
        if scroll_state["enabled"]:
            list_scrollbar.pack(side="right", fill="y")
        else:
            list_scrollbar.pack_forget()

    def sync_all(*_args):
        # With nothing listed, nothing is turned off: that is "all".
        all_var.set(all(var.get() for var in rows.values()))

    def set_all():
        checked = all_var.get()
        for var in rows.values():
            var.set(checked)

    all_check.configure(command=set_all)

    def fill(excluded):
        for child in list_frame.winfo_children():
            child.destroy()
        rows.clear()
        choices = audio_source_choices(list_audio_sessions(), excluded)
        if not choices:
            ttk.Label(
                list_frame, text=gui.tr("目前沒有程式在播放聲音。")
            ).pack(anchor="w")
        for name, playing, checked in choices:
            var = tk.BooleanVar(master=window, value=checked)
            label = name if not playing else (
                name + gui.tr("（播放中）")
            )
            check = ttk.Checkbutton(
                list_frame, text=label, variable=var, command=sync_all
            )
            check._s2p_zh_text = label
            check.pack(anchor="w")
            if not supported:
                check.state(["disabled"])
            rows[name] = var
        if not supported:
            all_check.state(["disabled"])
        sync_all()
        fit_list()
        window.update_idletasks()

    def current_excluded():
        return format_source_list(
            [name for name, var in rows.items() if not var.get()]
        )

    fill(gui.audio_haptics_excluded_sources_var.get())

    actions = ttk.Frame(content)
    actions.pack(fill="x", pady=(12, 0))

    def accept():
        gui.audio_haptics_excluded_sources_var.set(current_excluded())
        window.destroy()

    cancel_button = ttk.Button(
        actions, text=gui.tr("取消"), command=window.destroy
    )
    cancel_button.pack(side="right")
    ok_button = ttk.Button(actions, text=gui.tr("確定"), command=accept)
    ok_button.pack(side="right", padx=(0, 8))
    ttk.Button(
        actions,
        text=gui.tr("重新整理"),
        command=lambda: fill(current_excluded()),
    ).pack(side="left")

    window.bind("<Escape>", lambda _event: window.destroy())
    window.protocol("WM_DELETE_WINDOW", window.destroy)
    window.update_idletasks()
    gui._center_child_window(window)
    gui._bring_child_to_front(window, ok_button)
    try:
        gui.root.wait_window(window)
    except tk.TclError:
        pass
