"""Traditional Chinese / English text used by the settings GUI."""

from functools import lru_cache
import re

EN_TEXT = {
    # Punctuation placed between separately translated parts of one line.
    "：": ": ",
    "；": "; ",
    " ～ ": " – ",
    "點擊放大方向死區雷達圖。": "Click to enlarge the direction deadzone radar.",
    "拖曳紅色死區以旋轉。外圈的 0–90% 是死區佔相鄰方向夾角的比例。":
        "Drag the red deadzones to rotate them. The outer 0–90% fields set each width relative to the gap between adjacent directions.",
    "統一死區": "Uniform deadzone",
    "使用統一死區": "Use uniform deadzone",
    "方向死區設定已變更。請重新開啟雷達圖再編輯。":
        "Direction deadzone settings changed. Reopen the radar to edit them.",
    "統一死區須為 0–20°。觸發須為 10–100%，放開須至少比觸發低 3 個百分點。":
        "Uniform deadzone must be 0–20°. Activation must be 10–100%, and release must be at least 3 percentage points lower.",
    "瞄準設定": "Aim Settings",
    "測試設定": "Test Settings",
    "補償計算": "Calculator",
    "補償預覽": "Gyro Preview",
    "補償設定": "Compensation Settings",
    "陀螺儀補償計算": "Gyro Compensation Calculator",
    "陀螺儀補償設定": "Gyro Compensation Settings",
    "3D 陀螺儀補償預覽": "3D Gyro Compensation Preview",
    "原始視角速度": "Original turn speeds",
    "調整後視角速度": "Adjusted turn speeds",
    "按確定後，請在主視窗按儲存/套用。": "After clicking OK, click Save/Apply in the main window.",
    "開啟 S2P 陀螺儀設定": "Open S2P Gyro Settings",
    "開啟 S2P 補償設定": "Open S2P Compensation Settings",
    "無法開啟 S2P 主視窗。": "Could not open S2P settings.",
    "量測原始 {axis}…": "Measuring original {axis}…",
    "量測": "Measure",
    "量測調整後 {axis}…": "Measuring adjusted {axis}…",
    "以上以原補償倍率 1.00 試算。": "Preview assumes an original multiplier of 1.00.",
    "請輸入大於 0 的倍率及耗時。": "Enter a positive multiplier and positive times.",
    "調高遊戲視角速度後，如果陀螺儀微瞄變得太敏感，\n"
    "可降低對應的倍率。X 調水平，Y 調垂直。\n"
    "維持 1.00 會保留原本的陀螺儀輸出。\n"
    "例如 X 設為 0.50，水平輸出在反死區前會減半。\n"
    "倍率只作用於陀螺儀，實體搖桿維持原本的輸出。":
        "If raising the in-game look speed makes gyro aim too\n"
        "sensitive, lower X for horizontal or Y for vertical aim.\n"
        "A multiplier of 1.00 keeps the original gyro output.\n"
        "X at 0.50 halves horizontal output before anti-deadzone.\n"
        "The physical stick keeps its original output.",
    "補償倍率已填入，請按主視窗的儲存/套用。":
        "Multipliers entered. Click Save/Apply in the main window.",
    "1. 選 X 或 Y，確認自動帶入的補償倍率。\n"
    "2. 改遊戲視角速度前後，用相同搖桿推幅\n"
    "   從同一地標轉到另一地標，錄影並填入兩次耗時。\n"
    "3. 到 S2P 的「補償設定」輸入建議倍率。":
        "1. Pick X or Y and check the current multiplier.\n"
        "2. Record turns between the same landmarks before and\n"
        "   after the speed change. Use the same stick deflection.\n"
        "3. Enter both times and use the result in S2P settings.",
    "原補償倍率": "Original compensation",
    "目前補償倍率": "Current compensation",
    "已儲存的補償倍率": "Saved compensation",
    "套用至瞄準測試": "Apply to Aim Test",
    "已套用至瞄準測試：水平 {horizontal}／垂直 {vertical}°/秒。":
        "Applied to the Aim Test: horizontal {horizontal} / vertical {vertical}°/s.",
    "無法套用至瞄準測試。": "Could not apply to the Aim Test.",
    "現行設定或方案使用滑鼠輸出，無法調整搖桿補償。":
        "The current settings or profile use mouse output. Stick compensation is unavailable.",
    "調整視角速度前": "Before changing turn speed",
    "調整視角速度後": "After changing turn speed",
    "耗時（秒）": "Time (s)",
    "目前方案已調整補償倍率": "Compensation is already adjusted",
    "目前補償倍率為 X {x:.2f}、Y {y:.2f}。\n\n"
    "要將目前 S2P 設定的 X／Y 補償倍率還原為 1.00 嗎？"
    "選「否」會以目前的倍率繼續。":
        "Current compensation is X {x:.2f}, Y {y:.2f}.\n\n"
        "Reset both axes to 1.00 in the current S2P settings? Choose No to keep these values.",
    "手把或方案設定已變更，請重新開啟補償視窗。":
        "The controller or profile settings changed. Reopen the compensation window.",
    "無法讀取或還原補償倍率": "Could not read or reset compensation",
    "手把或方案設定已變更，請關閉後重新開啟計算器。":
        "The controller or profile settings changed. Close and reopen the calculator.",
    "無法驗證目前的補償設定，請關閉後重新開啟計算器。":
        "Could not verify the current compensation settings. Close and reopen the calculator.",
    "目前方案有尚未儲存的變更。要儲存並套用目前方案嗎？":
        "The current profile has unsaved changes. Save and apply it now?",
    "目前使用唯讀的系統預設。要將尚未儲存的變更另存為新方案並套用嗎？":
        "The system default is read-only. Save and apply the changes as a new profile?",
    "補償倍率": "Compensation multiplier",
    "補償倍率須介於 {low:.2f} 和 {high:.2f}。": "Enter a multiplier between {low:.2f} and {high:.2f}.",
    "X（水平）": "X (Horizontal)",
    "Y（垂直）": "Y (Vertical)",
    "右搖桿輸出（%）": "Right-stick output (%)",
    "輸出時間（秒）": "Output duration (s)",
    "舊設定轉過角度（°）": "Old setting angle (°)",
    "新設定轉過角度（°）": "New setting angle (°)",
    "舊設定耗時（秒）": "Old setting time (s)",
    "新設定耗時（秒）": "New setting time (s)",
    "量測舊設定": "Measure old",
    "量測新設定": "Measure new",
    "倒數結束後會在 S2P 內開始模擬。": "Simulation starts inside S2P after the countdown.",
    "正在模擬 {axis} 軸轉動。\n完成後會自動填入角度。":
        "Simulating {axis}-axis movement.\nThe measured angle will fill in automatically.",
    "請輸入大於 0 的原補償倍率。": "Enter an original compensation multiplier greater than zero.",
    "請輸入大於 0 的角度。": "Enter an angle greater than zero.",
    "請輸入大於 0 的秒數。": "Enter a time greater than zero.",
    "1. 選擇 X 或 Y，填入原本的視角速度。\n按「量測舊設定」在 3D 預覽中模擬。":
        "1. Pick X or Y and enter the original turn speed.\nClick Measure old to run the 3D preview.",
    "1. 選好 X 或 Y，確認原補償倍率。\n錄下用舊設定從地標 A 轉到 B 的過程。\n回看錄影，填入舊設定的秒數。":
        "1. Pick X or Y and check the original compensation.\n"
        "Record a turn from landmark A to B with the old setting.\n"
        "Review the clip and enter the turn time in seconds.",
    "2. 在上方調整同一軸的視角速度。\n維持相同輸出與時間，再按「量測新設定」。":
        "2. Change the same axis's turn speed above.\nKeep the output and duration, then click Measure new.",
    "2. 調整遊戲內同一軸的視角速度。\n以相同推幅和瞄準狀態，再錄一次 A 到 B。\n回看錄影，填入新設定的秒數。":
        "2. Change the in-game turn speed for that axis.\n"
        "Keep the same stick deflection and aim state.\n"
        "Record the turn from A to B again.\n"
        "Review the clip and enter the new turn time.",
    "請確認兩次量測值，必要時重測。": "Check the two measurements and repeat if needed.",
    "3. 套用建議倍率，或手動輸入並套用。\n再到主視窗按「儲存/套用」。":
        "3. Apply the suggested multiplier or enter one manually.\nThen click Save/Apply in the main window.",
    "3. 查看所選軸的建議補償倍率。": "3. Check the suggested compensation for the selected axis.",
    "取消量測": "Cancel measurement",
    "套用建議倍率": "Apply suggestion",
    "建議 {axis} 補償倍率 {value:.2f}": "Suggested {axis} compensation: {value:.2f}",
    "建議 {axis} 補償倍率 {value:.2f}，超出 {low:.2f}–{high:.2f} 的設定範圍。":
        "Suggested {axis} compensation {value:.2f} is outside the {low:.2f}–{high:.2f} range.",
    "{axis} 補償倍率已填入，請按主視窗的儲存/套用。":
        "{axis} compensation entered. Click Save/Apply in the main window.",
    "設定的額外按鍵按下或放開時觸發防晃。\n\n"
    "暫停輸出：在防晃時間內暫停陀螺儀輸出，視角可能短暫停住。\n\n"
    "抑制突波：保留原本的轉動，限制按鍵瞬間的突波。若同時快速轉向，部分動作也可能被壓低。":
        "Pressing or releasing a selected extra button activates protection.\n\n"
        "Freeze output: Pauses gyro output for the configured duration. The view may briefly stop.\n\n"
        "Suppress spikes: Preserves ongoing motion and limits sudden changes when the button toggles. "
        "A fast turn at the same time may also be reduced.",
    "請輸入 1–100% 的輸出和 0.1–5 秒的時間。": "Enter 1–100% output and a duration of 0.1–5 seconds.",
    "請用相同的輸出與時間，或重新量測舊設定。":
        "Use the same output and duration, or repeat the old measurement.",
    "垂直轉動會超過 {limit}°。請降低輸出或縮短時間，再重測兩組設定。":
        "The vertical turn would exceed {limit}°. Lower the output or duration and measure both settings again.",
    "{seconds} 秒後開始量測": "Measuring in {seconds} s",
    "正在量測 3D 預覽。": "Measuring the 3D preview.",
    "量測完成。": "Measurement complete.",
    "量測完成。補償倍率已寫入 S2P 設定。": "Measurement complete. Compensation was saved to S2P settings.",
    "補償倍率已儲存，等待連接程式套用。": "Compensation saved. Waiting for the connector to apply it.",
    "補償倍率已儲存並套用至目前連線。": "Compensation saved and applied to the current connection.",
    "補償倍率即時套用失敗。": "Could not apply the compensation to the current connection.",
    "補償倍率已儲存，尚未確認即時套用結果。": "Compensation saved. The connector has not confirmed live application.",
    "建議倍率超出設定範圍，未寫入。": "Suggested compensation is outside the supported range and was not saved.",
    "無法寫入補償倍率。": "Could not save compensation.",
    "量測已取消。": "Measurement canceled.",
    "開始": "Start",
    "請先結束目前的測試再切換語言。": "End the current test before switching languages.",
    "無法儲存手把測試語言。": "Could not save the Gamepad Tester language.",
    "視窗大小": "Window Size",
    "解析度": "Resolution",
    "自動（最高）": "Auto (Highest)",
    "全螢幕": "Fullscreen",
    "全螢幕會暫時切換螢幕解析度。關閉測試後會還原。":
        "Fullscreen temporarily switches the display resolution. Closing the test restores it.",
    "這台螢幕不支援 {size} 的全螢幕解析度。": "This display does not support {size} in fullscreen.",
    "無法以 {size} 開啟全螢幕測試。請在測試設定選擇其他解析度。":
        "Could not start the test fullscreen at {size}. Choose another resolution in Test Settings.",
    "關閉 (Esc)": "Close (Esc)",
    "關閉 (Esc / B)": "Close (Esc / B)",
    "無法儲存測試設定。": "Could not save test settings.",
    "按 Enter 或手把 START 開始測試。": "Press Enter or controller START to begin.",
    "測試已中斷。按 Enter 或手把 START 重新開始。": "Test interrupted. Press Enter or controller START to restart.",
    "瞄準測試說明": "Aim Test Help",
    "2D 用滑鼠或右搖桿移動準心。3D 用滑鼠或右搖桿轉動視角。":
        "Use the mouse or right stick to move the reticle in 2D or turn the camera in 3D.",
    "偵測到手把時預設只用手把瞄準。若要在同一回合交替使用滑鼠，請開啟測試設定的自動銜接。":
        "By default, a detected controller takes priority. To switch between it and the mouse during a round, "
        "turn on automatic switching in Test Settings.",
    "跟槍時盡量讓準心留在移動的靶上。跟靶率是準心在靶上的時間比例。":
        "In Tracking, keep the reticle on the moving target. "
        "The on-target percentage measures how long the reticle stayed on the target.",
    "點靶時按滑鼠左鍵、RT 或空白鍵射擊。按 Enter 或手把 START 可開始或重測。":
        "In Targets, left-click or press RT or Space to shoot. "
        "Press Enter or controller START to start or retry.",
    "比對只看「回合與靶」的設定：模式、解析度、出靶種子，以及該模式的靶數、秒數、靶心大小、"
    "遠近、出靶範圍、環繞範圍與靶速。"
    "手把視角速度、滑鼠感度、顏色、準心、震動與音效不影響比對。":
        "History matches only the Drills and targets settings: the mode, resolution, layout seed, "
        "and any target count, duration, target size, depth, spread, arc, and target speed that apply. "
        "Controller turn speed, mouse sensitivity, colors, reticle, vibration, and sound are ignored.",
    "每項成績各自與同設定的歷史最佳值比較：命中數、命中率與跟靶率比最高值，"
    "完成耗時與平均偏差比最低值。":
        "Each result is compared with its own best from earlier rounds using the same settings: "
        "the highest hits, accuracy, and time on target, and the lowest completion time and mean error.",
    "↑ 和 ↓ 表示數值上升或下降，綠色代表刷新最佳紀錄，紅色代表不及最佳紀錄。"
    "命中率和跟靶率的差異以百分點（pp）表示，例如從 80% 降到 65.6% 顯示 −14.4 pp。":
        "↑ and ↓ show whether a value rose or fell. Green marks a new best and red marks a result short of the best. "
        "Accuracy and on-target changes use percentage points (pp). A drop from 80% to 65.6% is shown as −14.4 pp.",
    "命中率是命中數除以射擊次數。打完所有靶的回合才比較耗時。"
    "平均偏差是準心與靶心的平均距離，2D 用像素（px），3D 用角度（°）。"
    "耗時和平均偏差越小越好。":
        "Accuracy is hits divided by shots. Completion time is compared only across rounds that hit every target. "
        "Mean error is the average distance from the reticle to the target center, in pixels for 2D and degrees for 3D. "
        "Lower time and mean error are better.",
    "重新開始": "Restart",
    "恢復預設": "Restore Defaults",
    "測試紀錄": "History",
    "點靶數量": "Target count",
    "點靶秒數（0 為不限時）": "Targets time limit (0 for none)",
    "跟槍秒數": "Tracking duration",
    "限時點靶秒數": "Timed targets duration",
    "出靶種子（0 為固定配置）": "Layout seed (0 for fixed layout)",
    "按 ↻ 隨機產生種子。相同種子可重播路線。3D 環繞在種子非 0 時可往左或往右起跑。":
        "Press ↻ to randomize the seed. Reuse a seed to replay the route. A nonzero seed can start a 3D orbit left or right.",
    "重新抽靶": "Randomize",
    "3D 點靶遠近差異": "3D target depth variation",
    "加深遠近效果": "Darken distant targets",
    "啟用手把與滑鼠自動銜接": "Auto-switch between controller and mouse",
    "關閉時，偵測到手把就停用滑鼠瞄準與左鍵射擊。未偵測到手把時可用滑鼠。":
        "When off, a detected controller disables mouse aim and left-click shooting. "
        "You can still use the mouse without a controller.",
    "3D 點靶水平範圍": "3D target horizontal spread",
    "3D 點靶垂直範圍": "3D target vertical spread",
    "提高後，3D 點靶會在更多不同的距離出現。": "Raise this to spawn 3D targets at a wider range of distances.",
    "控制 3D 點靶左右的出現範圍。數值越高，越常需要大幅轉身。":
        "Controls how far left or right 3D targets appear. Higher values require more large turns.",
    "控制 3D 點靶上下的出現範圍。數值越高，越常需要抬高或壓低視角。":
        "Controls how high or low 3D targets appear. Higher values require more vertical aiming.",
    "以畫面短邊的百分比設定 2D 靶心大小。": "Sets the 2D target diameter as a percentage of the shorter screen edge.",
    "3D 靶離視角越遠，顏色越暗。": "Darkens 3D targets as their distance from the camera increases.",
    "3D 滑鼠感度（%）": "3D mouse sensitivity (%)",
    "回合與靶（列入成績比對）": "Drills and targets (compared)",
    "震動與音效": "Rumble and sound",
    "視角與顯示": "Look and display",
    "3D 水平視角速度（°/秒）": "3D horizontal turn speed (°/s)",
    "3D 垂直視角速度（°/秒）": "3D vertical turn speed (°/s)",
    "3D 跟槍環繞範圍（°）": "3D tracking arc (°)",
    "3D 跟槍靶速（%）": "3D tracking target speed (%)",
    "0° 使用原本的路線。180° 在左右各 90° 處折返。360° 在正後方折返，經過正面後往另一側移動。":
        "0° uses the original path. 180° reverses 90° to either side. At 360°, the target reverses directly behind you and crosses the front toward the other side.",
    "環繞路線在 100% 時為 90°/秒，最高 600% 為 540°/秒。":
        "The orbit moves at 90°/s at 100%, up to 540°/s at 600%.",
    "3D 跟槍可在測試設定調整環繞範圍與靶速。360° 會在正後方折返。":
        "Set the tracking arc and target speed in Test Settings. At 360°, the target reverses directly behind you.",
    "環繞 {angle}°": "Tracking arc {angle}°",
    "原本路線": "Original path",
    "靶速 {value}%": "Target speed {value}%",
    "水平輸出峰值 {peak:.1f}%　最長連續滿桿 {duration:.0f} ms":
        "Peak horizontal output {peak:.1f}% · Longest at full stick {duration:.0f} ms",
    "右搖桿水平推到底時的轉向速度，包含映射至右搖桿的陀螺儀輸出。":
        "Turn speed at full horizontal right-stick output, including gyro mapped to the right stick.",
    "右搖桿垂直推到底時的轉向速度，包含映射至右搖桿的陀螺儀輸出。":
        "Turn speed at full vertical right-stick output, including gyro mapped to the right stick.",
    "手把視角速度 {horizontal}／{vertical}°/秒": "Stick turn speed {horizontal}/{vertical}°/s",
    "回合中切換手把視角速度": "Stick turn speed changed during the round",
    "100% 為預設感度，每像素轉動 0.18°。50% 為一半感度。":
        "100% is the default (0.18° per cursor pixel). 50% halves the sensitivity.",
    "滑鼠感度 {value}%": "Mouse sensitivity {value}%",
    "震動強度": "Vibration strength",
    "準心顏色": "Reticle color",
    "準心對靶色": "Reticle on target",
    "跟槍靶變色": "Tracking target on contact",
    "準心大小": "Reticle size",
    "2D 靶心大小（畫面短邊）": "2D target size (short edge)",
    "靶心 {size}%": "Target size {size}%",
    "靶顏色": "Target color",
    "命中與跟靶音效": "Hit and contact sounds",
    "{label}請輸入 {low} 到 {high} 的整數。": "Enter a whole number from {low} to {high} for {label}.",
    "無法儲存瞄準設定。": "Could not save aim settings.",
    "測試完成": "Test complete",
    "按 Enter 或手把 START 再測一次。": "Press Enter or controller START to retry.",
    "測試完成。無法儲存這筆紀錄。": "Test complete. Could not save this result.",
    "同基準無變化": "No change from the best match",
    "同基準尚無紀錄": "No previous result with the same settings",
    "瞄準測試紀錄": "Aim Test History",
    "日期與時間": "Date & Time",
    "命中": "Hits",
    "命中率": "Accuracy",
    "耗時": "Time",
    "平均偏差": "Mean Error",
    "跟靶率": "On Target",
    "清除紀錄": "Clear History",
    "關閉": "Close",
    "百分點": "pp",
    "尚無瞄準測試紀錄。": "No aim test results yet.",
    "時限 {seconds} s": "{seconds} s limit",
    "不限時": "No time limit",
    "種子 {seed}": "Seed {seed}",
    "遠近差異 {depth}%": "Depth variation {depth}%",
    "水平 {horizontal}%／垂直 {vertical}%": "Horizontal {horizontal}% / Vertical {vertical}%",
    "準心 {color}": "Reticle {color}",
    "靶色 {color}": "Target {color}",
    "震動 {value}%": "Vibration {value}%",
    "音效開啟": "Sound on",
    "音效關閉": "Sound off",
    "與同設定最佳成績比較": "vs. Best Match",
    "沒有可顯示的差異。": "No changes to display.",
    "尚無相同設定的測試紀錄。": "No previous result with the same settings.",
    "要清除所有瞄準測試紀錄嗎？": "Clear all aim test history?",
    "無法清除瞄準測試紀錄": "Could Not Clear Aim Test History",
    "瞄準測試": "Aim Test",
    "2D 模式": "2D Mode",
    "3D 模式": "3D Mode",
    "跟槍": "Tracking",
    "點靶": "Targets",
    "限時點靶": "Timed Targets",
    "限時 · 模擬游標": "Timed · Simulated",
    "限時 · Windows 游標": "Timed · Windows",
    "全螢幕 (F11)": "Fullscreen (F11)",
    "離開全螢幕 (Esc)": "Exit Fullscreen (Esc)",
    "模擬游標": "Simulated Cursor",
    "Windows 游標": "Windows Cursor",
    "開始跟槍": "Start Tracking",
    "開始點靶": "Start Targets",
    "開始限時點靶": "Start Timed Targets",
    "D2D 提交": "D2D submits",
    "Tk 更新": "Tk updates",
    "{renderer} {fps:.0f} FPS · 輸入 {source} · 模擬 {sim:.0f} Hz":
        "{renderer} {fps:.0f} FPS · Input {source} · Sim {sim:.0f} Hz",
    "平均 {mean:.2f} ms · P95 {p95:.2f} · P99 {p99:.2f} · 超時 {late:.0f}%":
        "Mean {mean:.2f} ms · P95 {p95:.2f} · P99 {p99:.2f} · Late {late:.0f}%",
    "繪圖 {fps:.0f} FPS": "Draw {fps:.0f} FPS",
    "繪圖 {fps:.0f} FPS　更新 {hz:.0f} Hz": "Draw {fps:.0f} FPS   Update {hz:.0f} Hz",
    "測試已中斷，請重新開始。": "Test interrupted. Start a new round.",
    "用滑鼠或右搖桿轉動視角，追蹤移動球靶。": "Turn with the mouse or right stick to follow the moving target.",
    "用右搖桿轉動視角，以固定靶為地標。": "Turn with the right stick and use the fixed target as a landmark.",
    "按右鍵釋放游標。": "Right-click to release the pointer.",
    "游標已釋放。按右鍵繼續用滑鼠瞄準。": "Pointer released. Right-click to resume mouse aim.",
    "用滑鼠或右搖桿轉動視角，按左鍵、RT 或空白鍵射擊。":
        "Turn with the mouse or right stick. Left-click or press RT or Space to shoot.",
    "移動 Windows 游標，按滑鼠左鍵點靶。": "Move the Windows cursor and left-click to hit targets.",
    "2D 模式可直接用滑鼠或右搖桿移動準心，依輸入自動接手。按左鍵、RT 或空白鍵點靶。":
        "In 2D, move the reticle with either the mouse or the right stick. "
        "The active input takes over automatically. Left-click or press RT or Space to shoot.",
    "用滑鼠或右搖桿移動準心，追蹤移動球靶。": "Use the mouse or right stick to follow the moving target.",
    "用滑鼠或右搖桿瞄準，按左鍵、RT 或空白鍵點靶。":
        "Aim with the mouse or right stick. Left-click or press RT or Space to shoot.",
    "用右搖桿瞄準，追蹤移動球靶。": "Aim with the right stick to follow the moving target.",
    "用右搖桿瞄準，按 RT 或空白鍵點靶。": "Aim with the right stick. Press RT or Space to shoot.",
    "用右搖桿輸出移動游標，按 RT 或空白鍵點靶。":
        "Use right-stick output to move the cursor. Press RT or Space to shoot.",
    "剩餘 {seconds:.1f} s": "{seconds:.1f} s left",
    "耗時 {seconds:.1f}/{limit} s": "Time {seconds:.1f}/{limit} s",
    "跟靶率 {percent}　平均偏差 {error}": "On target {percent}   Mean error {error}",
    "命中 {hits}　命中率 {accuracy}　平均偏差 {error}":
        "Hits {hits}   Accuracy {accuracy}   Mean error {error}",
    "2D 和 3D 都有「限時點靶」。開場就有兩顆靶。"
    "靶會留到被擊中，命中後補新靶。倒數歸零時結算命中數，並記錄命中率與平均偏差。":
        "Timed Targets starts with two targets in both 2D and 3D. "
        "Targets stay until hit and are replaced after a hit. The round records hits, accuracy, "
        "and mean error when time runs out.",
    "命中 {hits}/{total}　點擊 {shots}　平均偏差 {error}":
        "Hits {hits}/{total}   Shots {shots}   Mean error {error}",
    "命中 {hits}/{total}　命中率 {accuracy}　耗時 {seconds:.1f} 秒　平均偏差 {error}":
        "Hits {hits}/{total}   Accuracy {accuracy}   Time {seconds:.1f} s   Mean error {error}",
    "命中 {hits}/{total}　命中率 {accuracy}　耗時 {seconds:.1f}/{limit} 秒　平均偏差 {error}":
        "Hits {hits}/{total}   Accuracy {accuracy}   Time {seconds:.1f}/{limit} s   Mean error {error}",
    "設定已儲存，但方案清單暫時無法更新。請稍後重新開啟方案選單。":
        "Your settings were saved, but the profile list could not be refreshed. Try opening the profile menu again later.",
    "ESP32 操作進行中": "ESP32 Operation in Progress",
    "ESP32 設定寫入或模式切換仍在進行，請等待完成。":
        "An ESP32 settings write or mode change is in progress. Please wait until it finishes.",
    "ESP32 操作完成前無法關閉設定視窗。":
        "Wait for the ESP32 operation to finish before closing the settings window.",
    "ESP32 韌體身分不符。": "ESP32 firmware identity does not match.",
    "ESP32 裝置序號不符。": "ESP32 device serial number does not match.",
    "ESP32 缺少可安全重連的唯一序號；請更新韌體。":
        "ESP32 has no unique serial number for safe reconnection. Update the firmware.",
    "ESP32 模式已更新": "ESP32 Mode Updated",
    "獨立 PC XInput／Auto 已取消，已改為 Android USB HID；桌面 XInput 請切回 Bridge。":
        "Standalone PC XInput / Auto have been removed and migrated to Android USB HID. "
        "Switch back to Bridge for desktop XInput.",
    "檢查更新": "Check for Updates",
    "正在檢查最新版本，請稍候。": "Checking the latest version. Please wait.",
    "無法檢查更新": "Could Not Check for Updates",
    "目前無法連線至 GitHub 檢查版本，請稍後再試。":
        "Could not connect to GitHub to check the version. Please try again later.",
    "目前已是最新版本。": "You already have the latest version.",
    "發現新版本": "New Version Available",
    "S2P-XInput-Lite 有新版本可用。":
        "A new version of S2P-XInput-Lite is available.",
    "目前版本": "Current version",
    "最新版本": "Latest version",
    "按下「開啟下載頁」後，請從官方 GitHub Release 下載並手動解壓縮更新。":
        "Select “Open Download Page” to download the update from the official "
        "GitHub Release and extract it manually.",
    "不再提醒此版本": "Do not remind me about this version again",
    "稍後": "Later",
    "開啟下載頁": "Open Download Page",
    "無法開啟下載頁": "Could Not Open Download Page",
    "自動檢查更新": "Automatically check for updates",
    "尚未檢查版本": "Version has not been checked",
    "正在檢查版本…": "Checking for updates…",
    "已有新版本：v{version}": "New version available: v{version}",
    "目前為最新版本：v{version}": "Up to date: v{version}",
    "版本檢查失敗": "Update check failed",
    "無法儲存設定": "Could Not Save Settings",
    "手把測試程式啟動中": "Starting Gamepad Tester",
    "關於": "About",
    "版本": "Version",
    "贊助開發（Ko-fi）": "Support Development (Ko-fi)",
    "授權條款": "License",
    "第三方程式": "Third-Party Software",
    "找不到授權文件。": "The license document could not be found.",
    "\u5efa\u8b70\uff1a\u6aa2\u67e5\u624b\u628a\u96fb\u91cf\u8207\u540c\u983b\u5e72\u64fe\uff1b\u50c5\u5728 RSSI \u4f4e\u65bc -75 dBm \u6642\u624d\u9700\u9760\u8fd1\u6a4b\u63a5\u5668":
        "Recommendation: check controller battery and same-band interference; only move closer when RSSI is below -75 dBm",
    "\u684c\u9762\u7aef\u8f38\u5165\u9593\u9694\uff1aP50 {p50:.2f} ms\uff1bP95 {p95:.2f} ms\uff1bP99 {p99:.2f} ms":
        "Desktop input intervals: P50 {p50:.2f} ms; P95 {p95:.2f} ms; P99 {p99:.2f} ms",
    "BLE \u539f\u59cb\u56de\u5831\u7387\uff1a\u5e73\u5747 {average:.1f} Hz\uff1bP50 {p50:.1f} Hz\uff1bP95 {p95:.1f} Hz\uff1bP99 {p99:.1f} Hz":
        "BLE raw report rate: average {average:.1f} Hz; P50 {p50:.1f} Hz; P95 {p95:.1f} Hz; P99 {p99:.1f} Hz",
    "\u8a3a\u65b7\u5224\u8b80\u6458\u8981": "Diagnostic assessment",
    "\u8a3a\u65b7\u8a73\u7d30\u72c0\u614b": "Diagnostic details",
    "\u6975\u4f73": "Excellent",
    "\u826f\u597d": "Good",
    "\u666e\u901a": "Fair",
    "\u504f\u5f31": "Weak",
    "\u5f88\u5f31": "Very weak",
    "\u6574\u9ad4\u5224\u8b80": "Overall assessment",
    "\u5075\u6e2c\u5230\u7684\u72c0\u6cc1": "Detected findings",
    "\u5efa\u8b70\u52d5\u4f5c": "Recommended action",
    "\u6b63\u5728\u6536\u96c6\u8cc7\u6599": "Collecting data",
    "\u5c1a\u7121\u8db3\u5920\u6a23\u672c\u53ef\u4f9b\u5224\u8b80": "Not enough samples to assess yet",
    "\u8acb\u7e7c\u7e8c\u64cd\u4f5c\u624b\u628a\u81f3\u8a3a\u65b7\u5b8c\u6210": "Keep using the controller until Diagnostics completes",
    "\u9700\u8981\u6ce8\u610f": "Attention needed",
    "\u5efa\u8b70\uff1a\u6e1b\u5c11 USB \u8ca0\u8f09\u4e26\u6aa2\u67e5\u7dda\u6750\u8207\u96fb\u6e90": "Recommendation: reduce USB load and check the cable and power",
    "\u5efa\u8b70\uff1a\u8acb\u9760\u8fd1\u6a4b\u63a5\u5668\u4e26\u6e1b\u5c11 2.4 GHz \u5e72\u64fe": "Recommendation: move closer to the bridge and reduce 2.4 GHz interference",
    "\u5efa\u8b70\uff1a\u532f\u51fa Log \u4ee5\u4fbf\u9032\u4e00\u6b65\u5206\u6790": "Recommendation: export the log for further analysis",
    "\u76ee\u524d\u672a\u767c\u73fe\u660e\u986f\u7570\u5e38": "No obvious issue detected so far",
    "\u8f38\u5165\u3001\u5ef6\u9072\u8207\u9707\u52d5\u672a\u51fa\u73fe\u8b66\u793a": "Input, latency, and rumble have no warnings",
    "\u53ef\u532f\u51fa Log \u4f5c\u70ba\u672c\u6b21\u8a3a\u65b7\u8a18\u9304": "You can export the log as this diagnostic record",
    "\u9023\u7dda\uff1a{connection}\uff1b\u6a21\u5f0f\uff1a{mode}": "Connection: {connection}; mode: {mode}",
    "\u6821\u6b63\uff1a{calibration}\uff1b\u611f\u6e2c\u5668\uff1a{sensor}\uff1b\u9640\u87ba\u5100\uff1a{gyro}": "Calibration: {calibration}; sensors: {sensor}; gyro: {gyro}",
    "\u9707\u52d5\uff1a{input}\uff1b{output}\uff1b{transport}": "Rumble: {input}; {output}; {transport}",
    "\u6a4b\u63a5\u5668 MAC\uff1a{mac}": "Bridge MAC: {mac}",
    "\u97cc\u9ad4\u672a\u63d0\u4f9b": "not provided by firmware",
    "\u624b\u628a CH{channel} MAC\uff1a{mac}\uff1b\u8a0a\u865f\uff1a{signal}\uff1b\u9023\u7dda\u9593\u9694\uff1a{interval:.2f} ms":
        "Controller CH{channel} MAC: {mac}; signal: {signal}; connection interval: {interval:.2f} ms",
    "\u8f38\u5165\u6642\u5e8f\uff1a\u56de\u5831\u7387\u5e73\u5747 {rate:.1f} Hz\uff1bP50 {p50:.2f} ms\uff1bP95 {p95:.2f} ms\uff1bP99 {p99:.2f} ms":
        "Input timing: average rate {rate:.1f} Hz; P50 {p50:.2f} ms; P95 {p95:.2f} ms; P99 {p99:.2f} ms",
    "診斷模式會在選擇的時間內記錄手把輸入頻率、延遲、校正狀態與震動資料。\n\n"
    "測試期間仍可繼續操作手把，也可以縮小此視窗。\n\n"
    "「匯出支援 Log」可隨時使用，會包含程式啟動紀錄；完成診斷後，"
    "還會一併包含手把診斷資料，供 AI 或支援人員分析。":
        "Diagnostics records controller input rate, latency, calibration state, and rumble data for the selected duration.\n\n"
        "You can keep using the controller and minimize this window while it runs.\n\n"
        "Export Support Log is always available and includes application startup records. "
        "After Diagnostics completes, the same TXT also includes controller diagnostic data "
        "for AI or support analysis.",
    "\u8cc7\u6599\u4f86\u6e90\uff1a\u4e3b\u7a0b\u5f0f\u6a4b\u63a5\u901a\u9053\uff08ESP32 \u5e8f\u5217\u57e0\u7531\u4e3b\u7a0b\u5f0f\u4f7f\u7528\uff09":
        "Source: desktop bridge channel (the application owns the ESP32 serial port)",
    "\u8cc7\u6599\u4f86\u6e90\uff1aESP32 \u7368\u7acb\u8a3a\u65b7\u901a\u9053":
        "Source: standalone ESP32 diagnostic channel",
    "ESP32 \u8a3a\u65b7\u901a\u9053\uff1a\u672a\u5075\u6e2c\u5230\u53ef\u7528\u88dd\u7f6e":
        "ESP32 diagnostic channel: no usable device detected",
    "\u63d0\u793a\uff1a\u82e5\u4f7f\u7528\u6a4b\u63a5\u6a21\u5f0f\uff0c\u8acb\u5148\u7531\u4e3b\u7a0b\u5f0f\u9023\u7dda\uff1b\u82e5\u662f\u820a\u97cc\u9ad4\uff0c\u8acb\u5148\u66f4\u65b0\u97cc\u9ad4\u3002":
        "Tip: connect through the desktop application for bridge mode; update older firmware first.",
    "ESP32 \u8a3a\u65b7\u901a\u9053\u7121\u6cd5\u4f7f\u7528\uff1a{error}":
        "ESP32 diagnostic channel unavailable: {error}",
    "\u7b49\u5f85\u56de\u8986\u903e\u6642": "response timed out",
    "ESP32 \u8a3a\u65b7\u901a\u9053\uff1a\u6b63\u5728\u9023\u7dda":
        "ESP32 diagnostic channel: connecting",
    "\u97cc\u9ad4\uff1a{product} {version}\uff1b\u5354\u8b70\uff1a{protocol} {protocol_version}":
        "Firmware: {product} {version}; protocol: {protocol} {protocol_version}",
    "\u97cc\u9ad4\u8f38\u5165\uff1a{reports} \u5831\u544a\uff1b\u6f0f\u5931 {gaps}\uff1b\u4f47\u5217\u4e1f\u68c4 {drops}\uff1bUSB \u7b49\u5f85\u5e73\u5747 {wait:.2f} ms":
        "Firmware input: {reports} reports; gaps {gaps}; queue drops {drops}; average USB wait {wait:.2f} ms",
    "\u97cc\u9ad4\u81ea\u6e2c\uff1a{passed} \u9805\u5df2\u56de\u8986\uff1b{failed} \u9805\u672a\u5b8c\u6210":
        "Firmware self-tests: {passed} replies; {failed} incomplete",
    "\u63d0\u793a\uff1a\u6c92\u6709\u97cc\u9ad4\u8cc7\u6599\u6642\uff0c\u4ecd\u53ef\u8a18\u9304\u624b\u628a\u8f38\u5165\u8207\u4e3b\u7a0b\u5f0f\u9707\u52d5\u8f38\u51fa\u3002":
        "Tip: controller input and desktop rumble output can still be recorded without firmware data.",
    "\u91cd\u8981\u4e8b\u4ef6\uff1a{event}": "Important event: {event}",
    "需要更新 ESP32-S3 韌體": "ESP32-S3 Firmware Update Required",
    "需要更新韌體才能使用診斷模式": "Firmware update required for Diagnostics",
    "目前 ESP32 韌體不支援診斷模式。\n\n請回到設定頁按「刷入韌體」更新韌體，完成後按 RESET / EN 或重新插拔 ESP32，再重新開啟手把測試。":
        "The current ESP32 firmware does not support Diagnostics.\n\n"
        "Return to Settings and choose Flash FW to update it. Then press "
        "RESET / EN or reconnect the ESP32, and open "
        "Gamepad Test again.",
    "診斷模式": "Diagnostics",
    "尚未開始診斷": "Diagnostics not started",
    "請先選擇要診斷的測試手把。": "Select the test controller to diagnose first.",
    "開始診斷": "Start Diagnostics",
    "停止診斷": "Stop Diagnostics",
    "匯出診斷 Log": "Export Diagnostic Log",
    "匯出支援 Log": "Export Support Log",
    "診斷時間": "Duration",
    "秒": "s",
    "即時診斷摘要": "Live Diagnostic Summary",
    "感測器": "Sensors",
    "最近狀態": "Recent Status",
    "診斷執行中": "Diagnostics running",
    "診斷完成": "Diagnostics complete",
    "診斷已停止": "Diagnostics stopped",
    "診斷已停止：測試手把已變更": "Diagnostics stopped: the test controller changed",
    "目前沒有可匯出的診斷資料。": "There is no diagnostic data to export.",
    "文字檔": "Text file",
    "無法寫入診斷 Log：{error}": "Could not write the diagnostic log: {error}",
    "診斷 Log 已匯出。": "Diagnostic log exported.",
    "無法寫入支援 Log：{error}": "Could not write the support log: {error}",
    "支援 Log 已匯出。": "Support log exported.",
    "剩餘 {seconds:.0f} 秒": "{seconds:.0f} s remaining",
    "已完成": "Complete",
    "橋接模式": "Bridge mode",
    "獨立 XInput 模式": "Standalone XInput mode",
    "獨立 HID 模式": "Standalone HID mode",
    "USB 有線模式": "Wired USB mode",
    "Windows BLE 模式": "Windows BLE mode",
    "建議保持手把靜止完成初始化": "Keep the controller still to finish initialization",
    "暫時不需要校正": "No calibration currently needed",
    "建議重新校正": "Recalibration recommended",
    "等待第一筆座標": "Waiting for the first coordinates",
    "Raw HID 實際回報": "Actual Raw HID reports",
    "S2P-XInput-Lite 啟動中…": "Starting S2P-XInput-Lite…",
    "手把測試": "Gamepad Test",
    "手把測試程式初始化中": "Starting Gamepad Test",
    "正在初始化手把測試程式，請稍候…":
        "Initializing the gamepad tester. Please wait…",
    "手把測試無法開啟": "Could Not Open Gamepad Test",
    "ESP32-S3 韌體刷寫": "ESP32-S3 Firmware Flash",
    "正在讀取 ESP32-S3 目前的韌體版本…":
        "Reading the current ESP32-S3 firmware version…",
    "約需數秒，請稍候。": "This takes a few seconds. Please wait.",
    "正在等待 ESP32-S3 進入刷機模式…":
        "Waiting for the ESP32-S3 to enter flash mode…",
    "按住 BOOT 再按一下 RESET / EN。剩餘約 {seconds} 秒。":
        "Hold BOOT, then press RESET / EN. About {seconds} s left.",
    "正在確認晶片與 Flash 容量（{port}）…":
        "Checking the chip and flash capacity ({port})…",
    "約需 5 到 20 秒，完成後會自動開始刷寫。請勿拔除 ESP32-S3。":
        "This takes 5 to 20 seconds, then flashing starts automatically. "
        "Do not unplug the ESP32-S3.",
    "正在刷寫韌體…": "Flashing firmware…",
    "刷寫進度顯示在 esptool 視窗。完成前請勿拔除 ESP32-S3。":
        "Progress is shown in the esptool window. "
        "Do not unplug the ESP32-S3 until it finishes.",
    "關閉程式": "Close Application",
    "結束程式後：\n\n• 桌面橋接模式會中斷連線。\n• ESP32 獨立模式會繼續運作。\n• 擴充工具會一併關閉。":
        "After exiting:\n\n"
        "• Desktop bridge mode will disconnect.\n"
        "• ESP32 standalone mode will continue running.\n"
        "• Extension tools will close too.",
    "以後不再提示": "Do not show this again",
    "仍要關閉": "Close Anyway",
    "無法讀取 Windows 手把介面。":
        "Could not access the Windows gamepad interface.",
    "測試手把": "Device",
    "XInput 手把 {index}": "XInput Gamepad {index}",
    "一般手把 {index}": "Generic Gamepad {index}",
    "重新整理": "Refresh",
    "輸入監看": "Input Monitor",
    "Raw HID 實際採樣": "Raw HID Actual Sampling",
    "實際採樣": "Sampling",
    "使用 Windows 收到的每筆 Raw HID 回報":
        "Use every Raw HID report delivered by Windows",
    "正在開啟 Raw HID 實際採樣...": "Opening Raw HID actual sampling...",
    "正在使用 Raw HID 實際回報": "Using actual Raw HID reports",
    "Raw HID 實際回報；緩衝區遺失 {count} 筆":
        "Actual Raw HID reports; {count} lost to buffer overwrite",
    "目前手把無法對應 Raw HID，使用 Windows 快照":
        "The selected gamepad cannot be matched to Raw HID; using Windows snapshots",
    "Raw HID 實際採樣無法啟動": "Could not start Raw HID actual sampling",
    "Raw HID 實際採樣無法停止": "Could not stop Raw HID actual sampling",
    "Raw HID 介面仍被實際採樣占用":
        "The Raw HID interface is still in use by actual sampling",
    "Raw HID 實際採樣失敗（錯誤代碼 {code}）":
        "Raw HID actual sampling failed (error {code})",
    "Raw HID 實際採樣已停止": "Raw HID actual sampling stopped",
    "震動測試": "Rumble Test",
    "高頻量測": "High-Rate Test",
    "回報率量測": "Report Rate Test",
    "量測設定": "Measurement Settings",
    "量測秒數": "Duration (s)",
    "開始量測": "Start",
    "提前停止": "Stop Early",
    "回報率量測需要先在「測試手把」選擇 Raw HID collection。XInput、WinMM 與 S2P 橋接輸出本身不能直接量測原始 HID 回報率。":
        "Select a Raw HID collection in Device before measuring report rate. XInput, WinMM, and the S2P bridge output cannot directly measure raw HID report timing.",
    "目前到達率": "Current Delivery Rate",
    "累計 reports": "Reports Collected",
    "目前回報率": "Current Report Rate",
    "HID 回報率": "HID Report Rate",
    "有效回報率": "Effective Report Rate",
    "判讀：尚未量測。": "Reading: not measured yet.",
    "判讀：量測中，完成後顯示分析結果。":
        "Reading: measuring; analysis will appear when complete.",
    "判讀：量測時請持續以中等速度，大幅繞圈轉動一支搖桿。\n完成後會同時判讀回報穩定度與有效狀態更新率。":
        "Reading: continuously rotate one stick in wide circles at a moderate "
        "speed during measurement.\nThe result will evaluate both delivery "
        "stability and effective state update rate.",
    "判讀：量測中，請持續以中等速度，大幅繞圈轉動一支搖桿。\n請避免長時間停在中心或壓住外圈不動。":
        "Reading: keep rotating one stick in wide circles at a moderate "
        "speed.\nAvoid holding it at the center or against the outer edge.",
    "判讀：量測失敗，無法分析回報穩定度與有效狀態更新率。":
        "Reading: measurement failed; delivery stability and effective state "
        "update rate could not be analyzed.",
    "回報間隔資料不足，無法判讀穩定度。":
        "There is not enough report-interval data to evaluate stability.",
    "主要回報間隔接近預期值，P95／P99 尾端也集中，回報穩定。":
        "The main report interval is near the expected value, and the P95/P99 "
        "tail is concentrated; delivery is stable.",
    "主要回報間隔接近預期值，尾端有少量跨週期回報，未見持續堆積。":
        "The main interval is near the expected value. A small tail crosses "
        "one period, with no sign of continuing backlog.",
    "主要回報間隔穩定；最大間隔約為典型間隔的 2 倍，代表少數回報跨到下一個傳輸週期。這可能是低延遲傳輸策略的預期特性，不代表平均輸入延遲加倍。":
        "The main report interval is stable. The maximum is about twice the "
        "typical interval, indicating that a small number of reports crossed "
        "into the next transport cycle. This can be an expected property of "
        "a low-latency transport strategy and does not mean that average "
        "input latency doubled.",
    "P99 與最大間隔皆接近典型間隔的 2 倍，跨週期情形並非單一極端值；可能存在較頻繁的排程等待或傳輸波動。":
        "Both P99 and the maximum interval are close to twice the typical "
        "interval, so cross-cycle delivery is not limited to one extreme "
        "sample; scheduling waits or transport variation may be occurring "
        "more frequently.",
    "回報間隔分散或偏離預期值，存在較明顯的排程波動。":
        "Report intervals are dispersed or differ from the expected value, "
        "indicating more noticeable scheduling variation.",
    "典型間隔為 {interval} ms（約 {rate} Hz）。這類手把只在狀態改變時送出資料，搖桿停頓也會拉長間隔，因此不以 P95／P99 判定連線是否穩定。":
        "The typical interval is {interval} ms (about {rate} Hz). This "
        "controller only sends data when its state changes, so pauses in stick "
        "movement also lengthen intervals. P95 and P99 are therefore not used "
        "to judge connection stability.",
    "這類手把只在狀態改變時送出資料，間隔會包含搖桿停頓的時間，因此不以顏色判定好壞。":
        "This controller only sends data when its state changes, so intervals "
        "include pauses in stick movement and are not rated by colour.",
    "無法解析標準搖桿軸，因此本次不提供有效回報率。":
        "Standard stick axes could not be parsed, so no effective report rate "
        "is available for this measurement.",
    "搖桿活動不足，請持續大幅繞圈後重新量測，避免把靜止資料判成重複回報。":
        "Stick movement was insufficient. Repeat the test with continuous wide "
        "circles so stationary data is not mistaken for repeated reports.",
    "搖桿活動量或資料量不足，本次有效回報率不具判讀條件。":
        "Stick activity or sample volume was insufficient, so the effective "
        "report rate is not valid for interpretation.",
    "偵測到規律重複狀態：每個搖桿狀態通常維持 {count} 筆；有效更新率明顯低於 HID 回報率。":
        "Regular repeated states were detected: each stick state usually lasts "
        "{count} reports; the effective update rate is well below the HID "
        "report rate.",
    "有效狀態更新率接近 HID 回報率，未發現明顯規律重複。":
        "The effective state update rate is close to the HID report rate; no "
        "clear regular repetition was detected.",
    "有效狀態更新率略低於 HID 回報率，未發現固定重複規律。":
        "The effective state update rate is slightly below the HID report rate; "
        "no fixed repetition pattern was detected.",
    "有效狀態更新率明顯較低，但未發現固定重複規律；可能受軸解析度、濾波或轉動速度影響。":
        "The effective state update rate is substantially lower, but no fixed "
        "repetition pattern was found; axis resolution, filtering, or rotation "
        "speed may be contributing.",
    "判讀：{cadence}\n{effective}": "Reading: {cadence}\n{effective}",
    "收到回報數": "Reports Received",
    "剩餘時間": "Time Remaining",
    "Report 到達間隔（ms）": "Report Arrival Intervals (ms)",
    "前後兩筆回報的時間差（ms）": "Time Between Reports (ms)",
    "綠色：接近預期": "Green: near expected",
    "橘色：稍有波動": "Orange: some variation",
    "紅色：偏差明顯": "Red: significant deviation",
    "尚無足夠資料可供判讀。": "Not enough data to evaluate this value.",
    "綠色：接近目前回報率的預期時間差，回報穩定。":
        "Green: close to the expected timing for the current report rate; "
        "delivery is stable.",
    "橘色：與預期時間差有些差距，可能存在輕微波動。":
        "Orange: somewhat different from the expected timing; minor "
        "variation may be present.",
    "紅色：與預期時間差偏差明顯，可能有集中到達或較大的抖動。":
        "Red: significantly different from the expected timing; reports may "
        "be arriving in bursts or with substantial jitter.",
    "綠色：與本次平均時間差接近，回報分佈穩定。":
        "Green: close to the mean timing in this measurement; report delivery "
        "is consistent.",
    "橘色：與本次平均時間差有些差距，可能存在輕微波動。":
        "Orange: somewhat different from the mean timing in this measurement; "
        "minor variation may be present.",
    "紅色：與本次平均時間差偏差明顯，可能有集中到達或較大的抖動。":
        "Red: significantly different from the mean timing in this "
        "measurement; reports may be arriving in bursts or with substantial "
        "jitter.",
    "平均值是本次量測的比較基準，不單獨判定好壞。":
        "The mean is the comparison baseline for this measurement and is not "
        "rated by itself.",
    "最小值與最大值是單筆極端資料，不適合單獨判定好壞。":
        "Minimum and maximum are single extreme samples and should not be "
        "rated by themselves.",
    "最小": "Minimum",
    "平均": "Mean",
    "最大": "Maximum",
    "P50／P95／P99 間隔分佈": "P50 / P95 / P99 Interval Distribution",
    "回報時間差分佈": "Time Between Reports Distribution",
    "尚未量測": "Not measured",
    "Raw HID 量測元件不可用": "Raw HID measurement component unavailable",
    "量測來源：實體 Raw HID 輸入":
        "Measurement source: physical Raw HID input",
    "目前選擇的裝置無法量測回報率，請在「測試手把」改選「{device}」。":
        "Report rate cannot be measured on the selected device. In Device, choose \"{device}\".",
    "目前選擇的裝置無法量測回報率，請在「測試手把」改選名稱含 Raw HID 的項目。":
        "Report rate cannot be measured on the selected device. In Device, choose an entry containing Raw HID.",
    "判讀：沒有收到任何回報。部分手把只在操作時送出資料，請在量測期間持續轉動搖桿。":
        "Reading: no reports were received. Some controllers only send data while in use, so keep rotating a stick during the measurement.",
    "請先選擇要量測的 Raw HID collection":
        "Select the Raw HID collection to measure first",
    "選取的 Raw HID collection 已不存在":
        "The selected Raw HID collection is no longer present",
    "可用軸：{axes}": "Available axes: {axes}",
    "無法解析：{axes}": "Unavailable: {axes}",
    "無法解析標準搖桿軸；仍可量測原始 HID reports":
        "No standard stick axes parsed; raw HID reports remain measurable",
    "虛擬": "Virtual",
    "找不到 Raw HID 遊戲手把介面":
        "No Raw HID gamepad interface found",
    "無法將目前測試手把對應至 Raw HID 介面":
        "Could not match the selected test gamepad to a Raw HID interface",
    "量測秒數必須介於 1 到 300 秒":
        "Duration must be between 1 and 300 seconds",
    "Raw HID 量測器無法啟動": "Could not start the Raw HID probe",
    "正在開啟 Raw HID 介面...": "Opening Raw HID interface...",
    "準備量測...": "Preparing measurement...",
    "{seconds:.1f} 秒後開始": "Starts in {seconds:.1f} s",
    "已取消量測": "Measurement canceled",
    "量測中": "Measuring",
    "量測完成": "Measurement complete",
    "已提前停止": "Stopped early",
    "量測失敗": "Measurement failed",
    "Raw HID 量測失敗（錯誤代碼 {code}）":
        "Raw HID measurement failed (error {code})",
    "P50：50% 的 report 間隔不超過此值":
        "P50: 50% of report intervals are at or below this value",
    "P95：95% 的 report 間隔不超過此值":
        "P95: 95% of report intervals are at or below this value",
    "P99：99% 的 report 間隔不超過此值；最適合看偶發抖動":
        "P99: 99% of report intervals are at or below this value; best for "
        "viewing occasional jitter",
    "P50｜典型間隔：50% 的 report 間隔不超過此值":
        "P50 | Typical: 50% of report intervals are at or below this value",
    "P95｜多數間隔：95% 的 report 間隔不超過此值":
        "P95 | Most: 95% of report intervals are at or below this value",
    "P99｜尾端抖動：99% 的 report 間隔不超過此值":
        "P99 | Tail jitter: 99% of report intervals are at or below this value",
    "P50｜典型間隔：50% 的間隔不超過此值　{count}／{total} 筆":
        "P50 | Typical: 50% of intervals are at or below this value  "
        "{count} / {total}",
    "P95｜多數間隔：95% 的間隔不超過此值　{count}／{total} 筆":
        "P95 | Most: 95% of intervals are at or below this value  "
        "{count} / {total}",
    "P99｜尾端抖動：99% 的間隔不超過此值　{count}／{total} 筆":
        "P99 | Tail jitter: 99% of intervals are at or below this value  "
        "{count} / {total}",
    "P50｜典型間隔：50% 的間隔不超過此值":
        "P50 | Typical: 50% of intervals are at or below this value",
    "P95｜多數間隔：95% 的間隔不超過此值":
        "P95 | Most: 95% of intervals are at or below this value",
    "P99｜尾端抖動：99% 的間隔不超過此值":
        "P99 | Tail jitter: 99% of intervals are at or below this value",
    "P50｜一般表現：一半的回報時間差不超過這個數值":
        "P50 | Typical: half of report gaps are at or below this value",
    "P95｜大多數表現：95% 的回報時間差不超過這個數值":
        "P95 | Most: 95% of report gaps are at or below this value",
    "P99｜偶發抖動：99% 的回報時間差不超過這個數值":
        "P99 | Occasional jitter: 99% of report gaps are at or below this value",
    "{count}／{total} 筆": "{count} / {total}",
    "{count}／{total} 筆資料": "{count} / {total} samples",
    "{count} 筆資料": "{count} samples",
    "判讀：數值越小、三者越接近，回報越穩定。理論間隔可用「1000 ÷ 回報率（Hz）」計算；P50 接近理論間隔，且 P99 沒有明顯升高，即屬穩定。":
        "Reading the result: lower and closer values mean more consistent "
        "delivery. Calculate the theoretical interval as 1000 divided by the "
        "report rate in Hz; delivery is stable when P50 is near that interval "
        "and P99 is not significantly higher.",
    "判讀：數值越小且三者越接近，回報越穩定。\n理論間隔（ms）＝1000 ÷ Hz；P50 接近理論值且 P99 接近 P50，即屬穩定。":
        "Reading the result: lower and closer values mean more consistent "
        "delivery.\nTheoretical interval (ms) = 1000 / Hz; delivery is stable "
        "when P50 is near that value and P99 is close to P50.",
    "判讀：三個數值越小、彼此越接近，代表回報越穩定。\n預期時間差（ms）＝1000 ÷ 回報率（Hz）；P50 接近預期值、P99 接近 P50，表示表現穩定。":
        "Reading the result: lower and closer values mean more consistent "
        "delivery.\nExpected time between reports (ms) = 1000 / report rate "
        "(Hz); performance is stable when P50 is near the expected value and "
        "P99 is close to P50.",
    "尚未開始量測\n無數據顯示":
        "Measurement not started\nNo data to display",
    "怎樣算好：數值越小、P50／P95／P99 越接近，代表回報越穩定。以 8000 Hz 為例，理想間隔約為 0.125 ms；P50 接近 0.125 ms 且 P99 沒有明顯升高，表示只有少量排程抖動。":
        "What is good: lower values and closer P50 / P95 / P99 values mean "
        "more consistent delivery. At 8000 Hz the ideal interval is about "
        "0.125 ms; a P50 near 0.125 ms with no large P99 increase indicates "
        "only minor scheduling jitter.",
    "山形代表所有已收集 report 間隔的分佈；這些數值是 Windows Raw HID 到達間隔，不是端到端輸入延遲。":
        "The mountain shape represents the distribution of all collected "
        "report intervals. These are Windows Raw HID arrival intervals, not "
        "end-to-end input latency.",
    "山形顯示量測期間前後兩筆回報時間差的分佈。數值只代表資料到達 Windows 的時間規律，不代表按下按鍵到遊戲反應的延遲。":
        "The mountain shape shows the distribution of time between reports "
        "during measurement. It describes delivery timing at Windows, not the "
        "delay from pressing a control to seeing a response in a game.",
    "山形顯示量測期間，前後兩筆回報時間差的分佈。\n這只反映資料送到 Windows 是否穩定，不代表按下按鍵到遊戲反應的延遲。":
        "The mountain shape shows the distribution of time between reports.\n"
        "It reflects delivery stability at Windows, not the delay from "
        "pressing a control to seeing a response in a game.",
    "山形顯示回報時間差分佈；僅反映資料到達 Windows 的穩定度，不代表按鍵到遊戲反應的延遲。":
        "The mountain shows report timing distribution and delivery stability "
        "at Windows, not input-to-game response latency.",
    "清除軌跡與統計": "Clear",
    "顯示輸出形狀": "Shape",
    "輸出形狀": "Shape",
    "顯示陀螺圖例": "Gyro Legend",
    "陀螺儀圖例": "Gyro",
    "採樣點": "Samples",
    "採樣點100%\n顯示目前軌跡長度內，所選Windows輸入介面實際收到的全部座標點。\n\nXInput限制\nXInput只保留最新座標，無法把兩次讀取之間已被覆蓋的中間座標還原成路徑點。\n\nRaw HID 實際採樣\n啟用後會直接使用 Windows 收到的每筆 Raw HID 回報；此時100%代表顯示緩衝區內全部實際回報點。\n\n顯示百分比\n降低百分比只會減少畫面上的路徑點，不會改變實際輸入。":
        "Sample points 100%\n"
        "Shows every coordinate point actually received through the selected "
        "Windows input interface within the current trail length.\n\n"
        "XInput limitation\n"
        "XInput only retains the latest coordinates. Intermediate coordinates "
        "overwritten between reads cannot be reconstructed as trail points."
        "\n\n"
        "Raw HID actual sampling\n"
        "When enabled, every Raw HID report delivered by Windows is used. "
        "At 100%, every actual report point retained in the buffer is shown."
        "\n\n"
        "Display percentage\n"
        "Lowering the percentage only reduces trail points on screen; it does "
        "not change the actual input.",
    "軌跡長度": "Trail",
    "軌跡": "Trail",
    "實體搖桿": "Stick",
    "陀螺儀": "Gyro",
    "合成結果": "Final",
    "實際輸入": "Input",
    "陀螺": "Gyro",
    "待命": "Ready",
    "啟用": "Active",
    "常駐": "Always",
    "無按鍵": "None",
    "線性扳機": "Triggers",
    "按鍵與映射事件": "Button Events",
    "來源按鍵": "Source",
    "狀態": "State",
    "持續時間": "Time",
    "生效映射": "Mapping",
    "震動模板": "Patterns",
    "手動震動輸出": "Manual Output",
    "LF（左馬達）": "LF Motor",
    "HF（右馬達）": "HF Motor",
    "重複播放": "Repeat",
    "重疊播放": "Overlap",
    "模板 LF（左馬達）": "LF",
    "模板 HF（右馬達）": "HF",
    "播放頻率": "Rate",
    "模板強度": "Strength",
    "還原震動預設": "Reset",
    "正在搜尋手把...": "Searching...",
    "等待輸入": "Waiting",
    "輸出形狀記錄未啟用": "Shape log off",
    "反應": "Response",
    "基礎": "Base",
    "X 0.000   Y 0.000   半徑 0.0%": "X 0.000   Y 0.000   R 0.0%",
    "X {x:+.3f}   Y {y:+.3f}   半徑 {radius:.1f}%":
        "X {x:+.3f}   Y {y:+.3f}   R {radius:.1f}%",
    "{curve}   自適死區 {adaptive:.0f}%   加速抑制 {accel:.0f}%   防晃 {freeze:.0f} ms":
        "{curve}   Adapt DZ {adaptive:.0f}%   Accel {accel:.0f}%   "
        "Guard {freeze:.0f} ms",
    "覆蓋 {coverage:.0f}%   圓度誤差 {error}   最大 {maximum:.1f}%":
        "Cov {coverage:.0f}%   Circ err {error}   Max {maximum:.1f}%",
    "區段 P{start}–P{end}   中心死區 {deadzone:.1f}%   外圈死區 {outer:.1f}%":
        "P{start}–P{end}   C-DZ {deadzone:.1f}%   O-DZ {outer:.1f}%",
    "傾斜   最大角 {maximum:.0f}°   死區 {deadzone:.2f}°":
        "Tilt   Max {maximum:.0f}°   DZ {deadzone:.2f}°",
    "回中   感度 {sensitivity:.1f}   死區 {deadzone:.2f}°/s":
        "Aim   Sens {sensitivity:.1f}   DZ {deadzone:.2f}°/s",
    "{gyro}：{active}｜{mode} {buttons}｜DZ {deadzone:.2f}｜ADZ {anti_deadzone:.0f}%":
        "{gyro}: {active} | {mode} {buttons} | "
        "DZ {deadzone:.2f} | ADZ {anti_deadzone:.0f}%",
    "搖桿中心死區 {stick_deadzone:.1f}%   外圈死區 {outer_deadzone:.1f}%   觸發 {mode}":
        "C-DZ {stick_deadzone:.1f}%   O-DZ {outer_deadzone:.1f}%   "
        "Trig {mode}",
    "實體搖桿的最終輸出": "Final stick output",
    "原始裝置輸出（無曲線／死區設定資料）":
        "Raw input (no curve/DZ data)",
    "{seconds:.1f} 秒": "{seconds:.1f} s",
    "{seconds:.2f} 秒": "{seconds:.2f} s",
    "S2P-XInput-Lite（目前橋接輸出）": "S2P-XInput-Lite (Bridge)",
    "主方案": "Main",
    "原始輸入": "Raw",
    "無": "None",
    "裝置未提供標準扳機軸": "No trigger axis",
    "搖桿": "Stick",
    "按鍵／原生扳機輸出": "Button / native trigger",
    "裝置實際輸出": "Device output",
    "持續按壓": "Held",
    "已放開": "Released",
    "心跳": "Heartbeat",
    "腳步": "Footsteps",
    "路感": "Terrain",
    "機槍": "Machine Gun",
    "旋翼": "Rotor",
    "起跑倒數": "Start Countdown",
    "繪製 — FPS": "Render — FPS",
    "繪製 {fps:.0f} FPS": "Render {fps:.0f} FPS",
    "選擇支援震動的 XInput 手把":
        "Select an XInput pad with rumble",
    "LF 脈衝": "LF Pulse",
    "HF 脈衝": "HF Pulse",
    "交替": "Alternate",
    "撞擊": "Impact",
    "漸強": "Ramp",
    "雙擊": "Double",
    "引擎": "Engine",
    "波浪": "Wave",
    "警示": "Alert",
    "停止": "Stop",
    "停止所有震動": "Stop All Rumble",
    "重設": "Reset",
    "● 已連線": "● Connected",
    "● 未連線": "● Disconnected",
    "此手把沒有可用的 XInput 震動介面":
        "No XInput rumble",
    "目前為純音訊震動模式，遊戲震動模板不會輸出":
        "Audio-only mode; patterns disabled",
    "震動會套用目前方案的 LF／HF 設定":
        "Uses current LF/HF profile",
    "寫入 ESP32": "ESP32",
    "寫入 ESP32 ▼": "ESP32 ▼",
    "寫入並啟用獨立模式": "Write and enable standalone",
    "寫入並啟用手機 USB HID 模式":
        "Write and enable mobile USB HID",
    "僅寫入設定": "Write profile only",
    "切回 ESP32 橋接模式": "Return to ESP32 bridge mode",
    "切換 ESP32 模式": "Change ESP32 Mode",
    "手機 USB HID 模式": "Mobile USB HID Mode",
    "目前畫面有尚未儲存的變更。\n\n為避免 ESP32 寫入內容與畫面不一致，必須先將目前方案儲存並套用。\n\n是否現在儲存並套用後繼續？":
        "The current screen contains unsaved changes.\n\nTo prevent the ESP32 profile from differing from the visible settings, the current profile must be saved and applied first.\n\nSave and apply now, then continue?",
    "仍偵測到尚未儲存的變更，已取消 ESP32 操作。":
        "Unsaved changes are still present. The ESP32 operation was canceled.",
    "即將寫入目前方案並切換為「{mode}」。\n\nESP32 會自動重新啟動，USB 裝置將短暫斷線並以新的身分重新連接。若裝置沒有重新出現，請拔除後重新插入。\n\n是否繼續？":
        "The current profile will be written and ESP32 will switch to “{mode}”.\n\nESP32 will restart automatically. The USB device will disconnect briefly and reconnect with a new identity. If it does not reappear, unplug and reconnect it.\n\nContinue?",
    "\n\nESP32 已自動重新啟動，USB 裝置會短暫消失。若數秒後沒有重新出現，請拔除後重新插入 ESP32。":
        "\n\nESP32 restarted automatically and the USB device will disappear briefly. If it does not reappear after a few seconds, unplug and reconnect the ESP32.",
    "即將切回 ESP32 橋接模式。\n\nESP32 會自動重新啟動，USB 裝置將短暫斷線並重新連接。若橋接裝置沒有重新出現，請拔除後重新插入 ESP32。\n\n是否繼續？":
        "ESP32 will return to bridge mode.\n\nESP32 will restart automatically and the USB device will disconnect briefly before reconnecting. If the bridge device does not reappear, unplug and reconnect the ESP32.\n\nContinue?",
    "ESP32 已切回橋接模式。": "ESP32 returned to bridge mode.",
    "ESP32 已切回橋接模式。程式將自動啟動連接並重新搜尋手把。":
        "ESP32 returned to bridge mode. The connector will start automatically and search for the controller again.",
    "\n\nESP32 已自動重新啟動，USB 裝置會短暫消失。請等待橋接裝置重新出現；若數秒後仍未出現，請拔除後重新插入 ESP32。":
        "\n\nESP32 restarted automatically and the USB device will disappear briefly. Wait for the bridge device to reappear; if it is still missing after a few seconds, unplug and reconnect the ESP32.",
    "無法建立 ESP32 設定": "Cannot build ESP32 profile",
    "獨立模式設定無法寫入 ESP32":
        "Standalone settings cannot be written to ESP32",
    "下列設定在獨立模式中會改變操作結果：":
        "These settings change behavior in standalone mode:",
    "下列 Windows 專用設定將被略過：":
        "These Windows-only settings will be ignored:",
    "其他相容設定仍可正常寫入。是否確認忽略並繼續？":
        "Other compatible settings can still be written. Ignore these items and continue?",
    "部分設定無法寫入 ESP32": "Some settings cannot be written to ESP32",
    "找不到相容的 ESP32。請確認已接上 OTG 連接埠，而且沒有其他程式占用 COM 連接埠。":
        "No compatible ESP32 was found. Check the OTG connection and make sure no other program is using the COM port.",
    "找不到相容的 ESP32。": "No compatible ESP32 was found.",
    "目前 ESP32 韌體不支援逐區方向死區，請先更新韌體。":
        "The current ESP32 firmware does not support per-direction deadzones. Update the firmware first.",
    "ESP32 已儲存設定，但無法確認是否已套用。":
        "ESP32 saved the profile, but its active settings could not be confirmed.",
    "ESP32 重新啟動後無法確認指定的 USB 模式已生效。":
        "The requested USB mode could not be confirmed after ESP32 restarted.",
    "ESP32 重新啟動後無法確認已套用寫入的設定。":
        "The written profile could not be confirmed after ESP32 restarted.",
    "ESP32 已切回橋接模式並重新啟動。":
        "ESP32 returned to bridge mode and restarted.",
    "\n\n已啟用手機 USB HID 模式。重新插入手機後，ESP32 會顯示為「S2P Mobile Gamepad」。\n此模式不提供手機遊戲震動；是否支援 Home／Capture 等額外按鍵取決於手機系統與遊戲。":
        "\n\nMobile USB HID mode is enabled. Reconnect it to the phone and the ESP32 will appear as “S2P Mobile Gamepad”.\nThis mode does not provide mobile-game rumble. Home, Capture, and other extra-button support depends on the phone OS and game.",
    "寫入完成": "Write complete",
    "ESP32 寫入失敗": "ESP32 write failed",
    "？": "?",
    "輸入錯誤": "Input Error",
    "輸入曲線控制點": "Enter Curve Point",
    "控制點": "Control Point",
    "X 座標": "X Coordinate",
    "Y 座標": "Y Coordinate",
    "允許範圍": "Allowed range",
    "X 與 Y 必須是有效數字。": "X and Y must be valid numbers.",
    "Y 必須介於 0.000 ～ 1.000。": "Y must be between 0.000 and 1.000.",
    "X 決定輸入位置，並須與相鄰控制點保持順序。\nY 決定該位置的輸出強度。輸入精度為 0.001。":
        "X sets the input position and must remain ordered between adjacent points.\nY sets the output strength at that position. Input precision is 0.001.",
    "映射未完成": "Mapping Incomplete",
    "映射層載入失敗": "Mapping Layer Load Failed",
    "映射層資料夾包含無法驗證的 S2P JSON 檔案。":
        "The mapping-layer folder contains an S2P JSON file that could not be validated.",
    "映射層檔案包含無法使用的設定。介面仍可開啟，但修正檔案前將禁止儲存/套用。":
        "A mapping-layer file contains an unusable setting. The UI will remain available, but Save/Apply is disabled until the file is corrected.",
    "映射層檔案包含無法使用的設定。介面會保留目前內容，修正檔案後將自動重新載入。":
        "A mapping-layer file contains an unusable setting. The current UI state was preserved and the file will reload automatically after it is corrected.",
    "映射層檔案仍包含無法使用的設定，修正檔案前不能儲存/套用。":
        "A mapping-layer file still contains an unusable setting. Save/Apply is disabled until the file is corrected.",
    "仍有 CUSTOM_KEYBOARD 尚未完成輸入錄製，請重新選擇並完成錄製，或改回其他映射。":
        "One or more CUSTOM_KEYBOARD mappings have not been recorded. Select them again and finish recording, or choose another mapping.",
    "發現無法連接到執行端輸出的映射設定，本次儲存已取消。":
        "A mapping target cannot reach a runtime output. Saving was canceled.",
    "不支援的映射層檔案版本。":
        "This mapping-layer file version is not supported.",
    "映射層檔案缺少必要欄位。":
        "The mapping-layer file is missing required fields.",
    "映射層必要欄位的資料類型不正確。":
        "One or more required mapping-layer fields have an invalid data type.",
    "即時套用設定失敗": "Live Settings Reload Failed",
    "已回復先前設定；請檢查設定內容或重新連線。":
        "The previous settings were restored. Check the settings or reconnect.",
    "執行中的連線未能套用新設定，目前暫時沿用先前設定。\n新設定已儲存至檔案，重新連線後將會生效。":
        "The live connection could not apply the new settings and is temporarily using the previous settings.\nThe new settings were saved and will take effect after reconnecting.",
    "MOUSE_WHEEL_LINEAR": "Linear Wheel",
    "XINPUT_LT_LINEAR": "Linear LT",
    "XINPUT_RT_LINEAR": "Linear RT",
    "輸入方向": "Input Direction",
    "滾輪速度": "Wheel Speed",
    "線性滑鼠滾輪": "Linear Mouse Wheel",
    "線性 XInput LT": "Linear XInput LT",
    "線性 XInput RT": "Linear XInput RT",
    "映射層": "Layers",
    "只在「混合」模式生效。\n\n0.00 = 只保留遊戲原生震動\n0.35 = 建議起始值（遊戲 65%、音訊 35%）\n1.00 = 只保留音訊震動":
        "Only applies in Mix mode.\n\n0.00 = game rumble only\n0.35 = recommended starting point (65% game, 35% audio)\n1.00 = audio rumble only",
    "控制音訊轉換成震動前的總靈敏度。\n\n0.60 = 建議起始值":
        "Controls overall sensitivity before audio is converted to rumble.\n\n0.60 = recommended starting point",
    "低於此音量的背景聲不會產生震動。\n\n0.015 = 建議起始值":
        "Background audio below this level will not produce rumble.\n\n0.015 = recommended starting point",
    "無法取得本機藍牙 MAC：": "Could not obtain the local Bluetooth MAC: ",
    "搖桿設定": "Stick Settings",
    " 左搖桿 ": " Left ",
    " 右搖桿 ": " Right ",
    "輸出與防抖": "Output & Stabilizer",
    "防抖": "Stab.",
    "曲線範圍": "Curve Range",
    "壓縮": "Scl.",
    "中心死區": "CTR DZ",
    "外圍死區": "OUT DZ",
    "平滑模式": "Curve Mode",
    "線性": "Lin.",
    "平滑": "Smo.",
    "形狀": "Shape",
    "圓": "R",
    "方": "S",
    "放大": "Zoom",
    "返回": "Back",
    "震動設定": "Rumble",
    "低頻震動強度": "LF Strength",
    "高頻震動強度": "HF Strength",
    "低頻輸出曲線": "LF Curve",
    "高頻輸出曲線": "HF Curve",
    "低頻補償": "HF → LF Mix",
    "高頻補償": "LF → HF Mix",
    "LF 頻率": "LF Frequency",
    "HF 頻率": "HF Frequency",
    "最大振幅": "Max Amp",
    "馬達模擬": "Motor Emulation",
    "頻率範圍": "Freq Range",
    "模擬 Xbox 傳統震動馬達的特性：震動越強，頻率越高。只影響遊戲震動。\n\n0.00 = 關閉（固定使用 LF／HF 頻率）\n1.00 = 最弱到最強的震動用滿「頻率範圍」（頻率限制在 190 ～ 350 Hz）\n中等強度的震動維持原本的頻率。\n和真的馬達一樣有轉速慣性：短促的震動從較低的頻率往上爬，停止後頻率慢慢滑落；強度仍然即時反應。\n頻率越低顆粒感越明顯：輕震動較粗糙，強震動較滑順飽滿。\n建議：一般用途 0.50 ～ 0.75；想要更多路感與顆粒感時可到 1.00；競技射擊 0.40 以下。\n獨立模式不支援此功能。":
        "Emulates classic Xbox rumble motors: the stronger the rumble, the higher the frequency. Affects game rumble only.\n\n0.00 = off (fixed LF/HF frequencies)\n1.00 = the weakest to strongest rumble spans the whole Frequency Range (frequencies stay within 190–350 Hz)\nMedium rumble keeps the configured frequency.\nLike a real motor it has spin inertia: short rumble starts lower and climbs, and the frequency glides down after it stops; strength still responds instantly.\nLower frequencies feel grainier: light rumble turns rougher and strong rumble smoother and fuller.\nSuggested: 0.50–0.75 for general use; up to 1.00 for more road feel and grain; 0.40 or lower for competitive shooters.\nNot supported in standalone mode.",
    "頻率最多可以偏離 LF／HF 設定頻率多少，單位是八度。「頻率跟隨」與「馬達模擬」決定實際用掉多少。\n\n0.20 = 約 ±15%（例如 215 Hz 在約 195 ～ 246 Hz 之間移動；越接近 190 或 350 Hz 移動得越慢，不會卡在邊界）\n0.30 = 約 ±23%\n不論怎麼設，頻率都限制在 190 ～ 350 Hz：低於 190 會突然變弱、顆粒感太重，高於 350 手感變怪、還會聽到聲音。\nLF 和 HF 會保持至少 100 Hz 的距離，太接近會互相干擾，摸起來一顆一顆的。\n頻率越高震動越有力，越低越柔和。\n建議：競技射擊 0.15；一般用途 0.20；動作遊戲 0.25；電影、音樂、賽車 0.30。":
        "How far the frequencies may move from the LF/HF frequencies, in octaves. Frequency Follow and Motor Emulation decide how much of it is used.\n\n0.20 = about ±15% (for example 215 Hz moves within about 195–246 Hz; it slows down near 190 or 350 Hz instead of sticking there)\n0.30 = about ±23%\nWhatever the setting, frequencies stay within 190–350 Hz: below 190 rumble suddenly weakens and turns grainy, and above 350 it feels odd and becomes audible.\nLF and HF stay at least 100 Hz apart; closer, they beat against each other and feel grainy.\nHigher frequencies rumble stronger, lower ones softer.\nSuggested: 0.15 for competitive shooters; 0.20 for general use; 0.25 for action games; 0.30 for movies, music and racing.",
    " 按鍵映射 ": " Buttons ",
    " 搖桿方向映射 ": " Stick Map ",
    "按鍵映射": "Button Mapping",
    "搖桿方向映射": "Stick-Direction Mapping",
    "左搖桿": "Left Stick",
    "右搖桿": "Right Stick",
    " 映射層 ": " Layers ",
    "＋ 新增": "+ Add",
    "匯入": "Import",
    "管理映射層": "Layer Mgr.",
    "尚未建立映射層。\n\n新增後可用單鍵或複合鍵，以「按住／切換」方式套用另一組映射。\n映射內容由所有方案共用；啟用狀態與排列順序會隨方案保存。\n完成編輯後按「儲存/套用」，才會寫入方案並套用至連線。":
        "No mapping layers yet.\n\nAdd one to apply alternate mappings with a single button or chord using Hold/Toggle.\nMapping contents are shared by all profiles; enabled state and order are saved per profile.\nChoose Save/Apply to save the profile and apply it to the connection.",
    "同一時間只會套用一個映射層。\n\n複合鍵數量較多者優先；按鍵數相同時，清單較上方者優先。\n「按住」需持續按住全部啟用鍵，並會暫時覆蓋「切換」層；放開後返回原切換層。\n「切換」會在啟用組合每次按下時開啟或關閉；未勾選或未設定啟用鍵的層不會觸發。":
        "Only one mapping layer is applied at a time.\n\nA chord with more buttons has priority; with equal button counts, the layer higher in the list wins.\nHold requires all activation buttons to remain held and temporarily overrides a Toggle layer; releasing it returns to the previous Toggle layer.\nToggle turns on or off on each new press of its chord; unchecked layers and layers without activation buttons never trigger.",
    "未設定": "Not Set",
    "改名": "Rename",
    "編輯": "Edit",
    "刪除": "Delete",
    "新增映射層": "Add Mapping Layer",
    "無法新增映射層": "Could Not Add Mapping Layer",
    "無法重新命名映射層": "Could Not Rename Mapping Layer",
    "同名映射層已存在，請使用其他名稱。":
        "A mapping layer with this name already exists. Choose another name.",
    "映射層名稱不可空白。": "The mapping-layer name cannot be blank.",
    "映射層名稱不可超過 64 個字元。":
        "The mapping-layer name cannot exceed 64 characters.",
    "映射層名稱不可使用句點或空白結尾。":
        "The mapping-layer name cannot end with a period or space.",
    "映射層名稱不可包含 < > : \" / \\ | ? *。":
        "The mapping-layer name cannot contain < > : \" / \\ | ? *.",
    "這個名稱是 Windows 保留名稱，請改用其他名稱。":
        "This is a reserved Windows name. Choose another name.",
    "選擇映射層檔案": "Select Mapping Layer Files",
    "映射層檔案": "Mapping Layer Files",
    "映射層匯入成功": "Mapping Layers Imported",
    "已匯入映射層：": "Imported mapping layers:",
    "映射層匯入失敗": "Mapping Layer Import Failed",
    "無法匯入映射層檔案：": "Could not import the mapping-layer file:",
    "選擇的檔案不包含可匯入的映射層設定。":
        "The selected file does not contain importable mapping-layer settings.",
    "無法讀取映射層設定檔。": "Could not read the mapping-layer file.",
    "映射層設定格式不正確。": "The mapping-layer format is invalid.",
    "無法開啟映射層資料夾": "Could Not Open Layer Folder",
    "無法開啟存放映射層的資料夾：":
        "Could not open the mapping-layer folder:",
    "映射層資料夾已變更": "Mapping Layer Folder Changed",
    "映射層檔案在儲存前已變更。請重新載入後再試。":
        "The mapping-layer files changed before saving. Reload them and try again.",
    "映射層已變更": "Mapping Layer Changed",
    "此映射層已被變更或刪除。請重新開啟此操作後再試。":
        "This mapping layer was changed or deleted. Reopen this action and try again.",
    "映射層資料夾已在外部變更，但目前有尚未儲存的映射層調整。\n\n是否重新載入資料夾內容並放棄目前調整？":
        "The mapping-layer folder changed externally, but there are unsaved layer edits.\n\nReload the folder and discard the current edits?",
    "映射層名稱：": "Layer name:",
    "重新命名映射層": "Rename Mapping Layer",
    "新名稱：": "New name:",
    "刪除映射層": "Delete Mapping Layer",
    "確定刪除映射層：": "Delete mapping layer: ",
    "啟用按鍵": "Activation Buttons",
    "可選多個實體按鍵；必須全部按下才會啟用。":
        "Select one or more physical buttons; all must be held to activate.",
    "請至少選擇一個按鍵。": "Select at least one button.",
    "編輯映射層": "Edit Mapping Layer",
    "滑鼠速度": "Mouse Speed",
    "複製主要映射": "Copy Main Mapping",
    "以目前主要映射覆蓋此層的全部內容？":
        "Replace all mappings in this layer with the current main mapping?",
    "儲存": "Save",
    "音訊震動": "Audio Haptics",
    " 進階震動 ": " Advanced Rumble ",
    "還原進階震動預設": "Reset Defaults",
    "六頻段調整": "6-Band EQ",
    "LF／HF 重心": "LF/HF Balance",
    "最終輸出": "Final Output",
    "音訊釋放": "Rel.",
    "低": "Low",
    "低中": "L-Mid",
    "中": "Mid",
    "中高": "H-Mid",
    "高": "High",
    "頻率": "Frequency",
    "餘震強度": "Tail",
    "衰減 ms": "Decay ms",
    "輸出來源": "Source",
    "遊戲": "Game",
    "音訊": "Audio",
    "混合": "Mix",
    "音訊反應": "Audio Response",
    "強度": "Lvl",
    "細節增強": "Detail",
    "頻率跟隨": "Freq",
    "人聲抑制": "Voice Cut",
    "HF 節奏": "HF Rhythm",
    "低頻削減 Hz": "Low Cut Hz",
    "讓喇叭放不出來、聽不太到的超低音震得比較輕。只影響音訊震動的 Low 頻段。\n\n數值是開始削減的頻率：在這個頻率約保留 70%，越低削得越多，低一半的頻率約剩 25%。\n0 = 不削減（原始低頻）\n50 = 預設：40 Hz 約剩一半，50 ～ 60 Hz 的大鼓保留大部分\n依喇叭能放出的最低頻率設定：\n有重低音、密封的耳機：0 ～ 30\n書架喇叭：40 ～ 50\n小型電腦喇叭、Soundbar：60 ～ 80":
        "Makes sub-bass that the speakers cannot play, and that is barely heard, rumble less. Affects only the Low band of audio rumble.\n\nThe value is where the cut starts: about 70% is kept at that frequency, less the lower it goes, about 25% at half of it.\n0 = no cut (the raw low end)\n50 = default: about half at 40 Hz, while kick drums at 50–60 Hz keep most of their weight\nSet it to the lowest frequency your speakers play:\nSubwoofer or sealed headphones: 0–30\nBookshelf speakers: 40–50\nSmall PC speakers or a soundbar: 60–80",
    "低頻": "LF",
    "高頻": "HF",
    "噪閘": "Gate",
    "分頻": "Xover",
    "啟動": "Atk",
    "釋放": "Rel",
    "混合比例": "Mix Ratio",
    "音訊強度": "Audio Strength",
    "低頻反應": "LF Response",
    "高頻反應": "HF Response",
    "噪音閘": "Noise Gate",
    "分頻 Hz": "Crossover Hz",
    "啟動 ms": "Attack ms",
    "釋放 ms": "Release ms",
    "WASAPI 系統輸出擷取：可用": "WASAPI system-output capture: ready",
    "WASAPI 系統輸出擷取：缺少 PyAudioWPatch":
        "WASAPI system-output capture: PyAudioWPatch missing",
    "● WASAPI 系統輸出擷取：可用":
        "● WASAPI system-output capture: ready",
    "● WASAPI 系統輸出擷取：缺少 PyAudioWPatch":
        "● WASAPI system-output capture: PyAudioWPatch missing",
    "● WASAPI：可用": "● WASAPI: Ready",
    "● WASAPI：缺少": "● WASAPI: Missing",
    "模式": "Mode",
    "觸發門檻": "Trigger",
    "放開門檻": "Release",
    "方向死區": "Dir. Gap",
    "觸發": "Trig",
    "放開": "Rel",
    "映射為右搖桿": "Map to R Stick",
    "映射為左搖桿": "Map to L Stick",
    "映射為滑鼠": "Mouse",
    "游標速度": "Cursor Speed",
    "紅色扇形：方向死區，延伸至目前輸出形狀外緣；藍圈：觸發門檻；虛線圈：放開門檻。\n分界內維持原方向；滑鼠模式只調整游標速度。":
        "Red sectors: direction gap extending to the current output-shape edge; blue circle: trigger; dashed circle: release.\nBoundary gaps hold the last direction; Mouse mode adjusts cursor speed only.",
    " 陀螺儀映射 ": " Gyro Map ",
    "陀螺儀感度曲線": "Gyro Sensitivity Curve",
    "感度曲線": "Sens. Curve",
    "還原陀螺儀預設": "Reset Gyro Defaults",
    "還原曲線": "Reset Curve",
    "動態": "Dyn.",
    "後段加速": "Late",
    "前段加速": "Early",
    "曲線強度": "Curve Strength",
    "基礎輸出": "Base Output",
    "曲線輸出": "Curve Output",
    "啟動方式": "Activation",
    "6 軸": "6-Axis",
    "9 軸": "9-Axis",
    "按鍵": "Button",
    "按住": "Hold",
    "切換": "Toggle",
    "選擇啟動按鍵": "Select Activation Buttons",
    "選擇額外按鍵": "Select Extra Buttons",
    "Switch 按鍵配置": "Switch Button Layout",
    "觸發條件": "Trigger Rule",
    "任一按鍵": "Any Button",
    "全部同時按下": "All Together",
    "清除": "Clear",
    "取消": "Cancel",
    "確定": "OK",
    "輸入參數": "Enter Parameter",
    "目前數值": "Current Value",
    "設定範圍": "Range",
    "拉桿可選值": "Slider Values",
    "步進": "Step",
    "說明": "Help",
    "請輸入有效數字。": "Enter a valid number.",
    "輸出目標": "Target",
    "滑鼠": "Mouse",
    "控制模式": "Control Mode",
    "回中（瞄準）": "Aim (Center)",
    "傾斜（方向盤）": "Wheel (Tilt)",
    "僅水平": "Horizontal",
    "水平＋垂直": "H + V",
    "重設中立": "Recenter",
    "自訂按鍵": "Shortcut",
    "無法重設中立": "Could Not Reset Neutral",
    "中立角度已重設": "Neutral Reset",
    "反轉 X": "Invert X",
    "反轉 Y": "Invert Y",
    "傾斜軸補償": "Tilt Axis Comp.",
    "依手把傾斜角度修正瞄準軸向，減少左右與上下串軸。\n開啟時會依手把姿勢修正軸向；關閉後使用固定 X／Z 軸。": (
        "Corrects aiming axes for the controller tilt to reduce horizontal/"
        "vertical axis mixing.\nWhen enabled, axes follow controller orientation; disable it to use fixed X/Z axes."
    ),    "手把傾斜時，自動修正左右與上下的方向，減少斜拿手把造成的串軸。\n關閉後會固定使用感測器的 X／Z 軸。":
        "Automatically corrects horizontal and vertical directions as the controller tilts, reducing axis mixing when held at an angle.\nWhen disabled, the sensor's fixed X/Z axes are used.",
    "保留原本的速度上限": "Keep the original speed cap",
    "勾選後，快速轉動時陀螺儀會停在調整前的視角速度，\n"
    "手感和調整前一致。不勾選時可用到新視角速度的全部範圍。": (
        "When checked, fast gyro turns stop at the turn speed you had before,\n"
        "so it feels the same. Unchecked, the gyro can use the full new turn speed."
    ),
    "陀螺儀反應": "Gyro Response",
    "搖桿感度": "Stick Sens",
    "滑鼠感度": "Mouse Sens",
    "最大傾角": "Max Tilt",
    "X 比例": "X Ratio",
    "Y 比例": "Y Ratio",
    "死區": "DZ",
    "反死區": "Anti-DZ",
    "傾斜死區": "Tilt DZ",
    "平滑 ms": "Smooth ms",
    "傾斜平滑": "Tilt Smooth",
    "穩定控制": "Stability",
    "加速抑制": "Accel Sup.",
    "自適死區": "Adaptive DZ",
    "防晃 ms": "Freeze ms",
    "防晃模式": "Button guard",
    "暫停輸出": "Freeze output",
    "抑制突波": "Suppress spikes",
    "額外按鍵": "Extra Key",
    "校正陀螺儀": "Calibrate Gyro",
    "校正中...": "Calibrating...",
    "感測器校正": "Sensor Calibration",
    "靜止校正中...": "Still Cal...",
    "立體翻轉": "3D Rotate",
    "無法校正感測器": "Sensor Calibration Unavailable",
    "感測器校正（1/2）": "Sensor Calibration (1/2)",
    "感測器校正（2/2）": "Sensor Calibration (2/2)",
    "感測器校正（1/3）": "Sensor Calibration (1/3)",
    "感測器校正（2/3）": "Sensor Calibration (2/3)",
    "感測器校正（3/3）": "Sensor Calibration (3/3)",
    "加速度": "Accel",
    "感測器校正完成": "Sensor Calibration Complete",
    "感測器校正失敗": "Sensor Calibration Failed",
    "無法校正陀螺儀": "Gyro Calibration Unavailable",
    "陀螺儀校正完成": "Gyro Calibration Complete",
    "陀螺儀校正失敗": "Gyro Calibration Failed",
    "還原預設": "Defaults",
    "閒置自動斷線": "Idle Disc.",
    "無有效操作時，先停止震動再中斷無線連線。": (
        "Stops rumble and disconnects wireless after no effective input."
    ),
    "{minutes} 分鐘": "{minutes} min",
    "無法安全寫入 config.ini。\n\n錯誤資訊：{error}": (
        "Could not safely write config.ini.\n\nDetails: {error}"
    ),
    "還原": "Reset",
    "校正": "Calibrate",
    "校正搖桿": "Stick Calibration",
    "刷入韌體": "Flash FW",
    "刷入內建韌體": "Flash bundled firmware",
    "刷入自訂韌體…": "Flash custom firmware…",
    "選擇自訂韌體": "Select Custom Firmware",
    "ESP32 韌體": "ESP32 firmware",
    "無法使用這個韌體": "Cannot Use This Firmware",
    "確認自訂韌體": "Confirm Custom Firmware",
    "自訂韌體：": "Custom firmware: ",
    "韌體版本：": "Firmware version: ",
    "檔案大小：": "File size: ",
    "只會替換韌體本體，bootloader 與分割表使用內建版本。":
        "Only the application image is replaced; the bundled bootloader and "
        "partition table are used.",
    "是否刷入自訂韌體？": "Flash the custom firmware?",
    "這個韌體沒有 S2P 韌體識別資訊。刷入後 S2P 可能無法連線或寫入設定，"
    "之後可以用「刷入內建韌體」還原。\n\n是否仍要使用？":
        "This firmware has no S2P firmware identity. After flashing, S2P may "
        "not connect or write profiles; use Flash bundled firmware to restore "
        "it.\n\nUse it anyway?",
    "選擇的自訂韌體檔案在確認後已變更或無法讀取，已取消刷寫。":
        "The selected custom firmware changed or became unreadable after "
        "confirmation. Flashing canceled.",
    "確認韌體版本": "Confirm Firmware Version",
    "目前韌體：": "Current firmware: ",
    "內建韌體：": "Bundled firmware: ",
    "版本未知": "version unknown",
    "目前已是相同版本。是否仍要重新刷入？":
        "The same firmware version is already installed. Reflash it anyway?",
    "是否刷入內建韌體？": "Flash the bundled firmware?",
    "未偵測到可讀取版本的相容韌體。":
        "No compatible firmware with a readable version was detected.",
    "是否仍要進入刷機流程？": "Continue to firmware flashing anyway?",
    "儲存設定": "Save",
    "重新啟動連接程式": "Restart",
    "重啟連線": "Restart",
    "目前方案": "Profile",
    "切換並重新連線": "Apply & Reconnect",
    "切換方案": "Switch Profile",
    "儲存/套用": "Save/Apply",
    "設定已成功儲存至 config.ini。\n請由方案的「儲存/套用」完成套用。":
        "Settings were saved to config.ini.\nUse the profile Save/Apply action to apply them.",
    "可調設定已恢復為預設值。\n\n方案清單與已儲存方案均已保留。\n請按「儲存/套用」，才會寫入方案並套用至連線。\nHidHide 可重新設定。":
        "Adjustable settings were restored to defaults.\n\nThe profile list and saved profiles were preserved.\nChoose Save/Apply to save the profile and apply it to the connection.\nHidHide can be configured again.",
    "另存新方案": "Save New",
    "匯入方案": "Import Profile",
    "匯入設定": "Import Settings",
    "擴充工具": "Extensions",
    "權限": "Permissions",
    "允許送出手把輸入": "Allow input",
    "允許讀取控制器狀態": "Allow reading controller state",
    "允許實體鍵鼠輸出": "Allow hardware keyboard/mouse output",
    "允許送出鍵盤／滑鼠": "Allow keyboard/mouse input",
    "選擇擴充工具": "Select Extension Tool",
    "執行檔": "Executables",
    "Python 腳本（開發用）": "Python scripts (development)",
    "工具": "Tool",
    "輸入": "Input",
    "讀取": "Read",
    "實體鍵鼠": "Hardware KB/M",
    "送出鍵鼠": "KB/M input",
    "擴充工具要求權限": "Extension Permission Request",
    "「{name}」要求以下權限：": "\"{name}\" asks for these permissions:",
    "請只允許信任的工具。之後可在「擴充工具」視窗修改。": (
        "Only allow tools you trust. You can change this later in the Extensions window."
    ),
    "允許": "Allow",
    "不允許": "Don't Allow",
    "未載入": "Not loaded",
    "新增工具...": "Add Tool...",
    "移除": "Remove",
    "啟用／停用": "Enable/Disable",
    "衝突檢查": "Conflict check",
    "未發現衝突": "No conflicts",
    "「{name}」重複加入清單": "\"{name}\" is listed more than once",
    "最多同時啟用 {count} 個工具，「{name}」不會載入": (
        "Up to {count} tools can be enabled at once; \"{name}\" will not load"
    ),
    "「{name}」沒有任何權限，無法連線": "\"{name}\" has no permission and cannot connect",
    "「{name}」要求控制{stick}被拒絕：目前由「{other}」控制": (
        "\"{name}\" was refused the {stick}: \"{other}\" controls it"
    ),
    "「{name}」要求「{permissions}」權限，但未允許": (
        "\"{name}\" needs \"{permissions}\", which is not allowed"
    ),
    "「{name}」有另一份正在執行，第二份無法連線": (
        "Another copy of \"{name}\" is running; the second copy cannot connect"
    ),
    "設定沒有衝突（連線未啟動，尚未檢查執行中的工具）": (
        "No conflicts in the settings (the connection is not running, so running "
        "tools are not checked yet)"
    ),
    "不在清單中的程式「{program}」嘗試連線，已拒絕": (
        "\"{program}\" is not in the list; its connection was refused"
    ),
    "通訊管道已被其他程式占用（可能有另一個 S2P 正在執行），工具都無法連線": (
        "The pipe is used by another program (perhaps another S2P is running); "
        "no tool can connect"
    ),
    "最多可同時啟用 {count} 個工具。請先停用其他工具。": (
        "Up to {count} tools can be enabled at once. Disable another tool first."
    ),
    "「{name}」已在清單中。": "\"{name}\" is already in the list.",
    "工具至少需要一項權限才能連線。": "A tool needs at least one permission to connect.",
    "搖桿控制衝突": "stick control conflict",
    "開啟": "Open",
    "內建": "Built-in",
    "內建工具，隨 S2P 提供": "Built-in tool, included with S2P",
    "有更新：v{latest}": "Update available: v{latest}",
    "已是最新版本": "Up to date",
    "未提供更新資訊": "No update info",
    "更新檢查失敗": "Update check failed",
    "檢查更新中…": "Checking for updates…",
    "{name}：v{current} → v{latest}": "{name}: v{current} → v{latest}",
    "{count} 個工具未提供更新資訊。": "Tools without update info: {count}.",
    "{count} 個工具無法檢查更新。": "Tools that could not be checked: {count}.",
    "以下工具有新版本：": "New versions are available:",
    "所有可檢查的工具都已是最新版本。": "All tools that could be checked are up to date.",
    "無法檢查更新。": "Could not check for updates.",
    "清單中沒有擴充工具。": "There are no extension tools in the list.",
    "要開啟下載頁面嗎？": "Open the download pages?",
    "設定已變更，等待工具重新連線": "settings changed; waiting for the tool to reconnect",
    "擴充工具注意事項：": "Notes on extension tools:",
    "擴充工具是另外安裝的獨立程式，只能依你允許的權限送出手把輸入、讀取控制器狀態或送出鍵盤／滑鼠。": (
        "Extension tools are separately installed programs that can only submit input, "
        "read controller state, or press keys with the permissions you allow."
    ),
    "請只安裝信任來源的工具。擴充工具由其開發者提供，使用後的操作與結果由使用者自行負責。": (
        "Install tools only from sources you trust. Tools are provided by their own "
        "developers, and you are responsible for how you use them."
    ),
    "部分遊戲或線上服務可能禁止外部輸入或自動化操作，使用前請先確認相關規範。": (
        "Some games and online services prohibit external input or automation; check "
        "their rules before use."
    ),
    "S2P 仍是唯一的虛擬手把輸出；同一支搖桿只能由一個工具控制，實體搖桿優先。": (
        "S2P stays the only virtual controller output; each stick can be controlled by "
        "only one tool, and the physical stick has priority."
    ),
    "工具關閉、逾時或當機時會立即清除其輸入；在清單停用工具即恢復原本操作。": (
        "Tool input is cleared immediately when a tool closes, times out or crashes; "
        "disabling a tool in the list restores normal operation."
    ),
    "未啟用": "Disabled",
    "等待連線": "Waiting for connection",
    "等待連線（連接程式未啟動）": "Waiting for connection (connector not running)",
    "已中斷（{reason}）": "Disconnected ({reason})",
    "連線失敗：{reason}": "Connection failed: {reason}",
    "已連接": "Connected",
    "已中斷": "Disconnected",
    "連線失敗": "Connection failed",
    "連接程式尚未啟動。請先在主視窗按「重啟連線」。": (
        "The connector is not running. Click Restart in the main window first."
    ),
    "工具已關閉連線": "the tool closed the connection",
    "已手動中斷": "disconnected manually",
    "未授權的程式，請確認清單中的工具": "unauthorized program; check the tool list",
    "工具的通訊協定版本不相容": "the tool uses an incompatible protocol version",
    "工具未在時限內完成連線": "the tool did not finish connecting in time",
    "工具送出無效資料": "the tool sent invalid data",
    "工具送出的資料過大": "the tool sent an oversized message",
    "通訊管道已被其他程式占用": "the pipe is already used by another program",
    "通訊管道發生錯誤": "pipe error",
    "找不到工具 EXE": "tool EXE not found",
    "無法啟動工具": "could not launch the tool",
    "工具要求的權限未開啟": "the requested permission is not allowed",
    "輸入逾時，已清除工具輸入": "input timed out and was cleared",
    "目前畫面有尚未儲存的變更。匯入會以選取安裝的設定重新載入畫面。\n\n是：先儲存目前變更\n否：放棄目前變更並匯入\n取消：返回設定畫面": (
        "The current screen has unsaved changes. Importing reloads settings from "
        "the selected installation.\n\nYes: save current changes first\n"
        "No: discard current changes and import\nCancel: return to Settings"
    ),
    "來源：\n{source}\n\n找到：\n應用程式設定\n手把校正：{calibrations}\n方案：{profiles}\n映射層：{layers}\n\n略過：\n{system_default}": (
        "Source:\n{source}\n\nFound:\nApplication settings\n"
        "Controller calibration: {calibrations}\nProfiles: {profiles}\n"
        "Mapping Layers: {layers}\n\nIgnored:\n{system_default}"
    ),
    "來源：{source}\n\n已匯入：\n應用程式設定\n手把校正：{calibrations}\n方案：{profiles}\n映射層：{layers}\n\n略過：\nSystem Default：{system_default}": (
        "Source: {source}\n\nImported:\nApplication settings\n"
        "Controller calibration: {calibrations}\nProfiles: {profiles}\n"
        "Mapping Layers: {layers}\n\nIgnored:\nSystem Default: {system_default}"
    ),
    "選擇 S2P-XInput-Lite 程式根目錄": "Choose S2P-XInput-Lite Installation Root",
    "設定匯入完成": "Settings Import Complete",
    "設定匯入失敗": "Settings Import Failed",
    "無法匯入選取安裝的設定：": "Could not import settings from the selected installation:",
    "匯入設定衝突": "Import Settings Conflicts",
    "同名方案：": "Profile name conflicts: ",
    "同名或同 ID 映射層：": "Mapping Layer name or ID conflicts: ",
    "是：覆蓋所有衝突\n否：略過所有衝突\n取消：不匯入": "Yes: overwrite all conflicts\nNo: skip all conflicts\nCancel: do not import",
    "確認後會以交易方式匯入，失敗時會還原目前設定。": "After confirmation, settings are imported transactionally. A failure restores the current settings.",
    "衝突略過：": "Skipped conflicts: ",
    "已重新整理 GUI、方案與映射層。": "The GUI, profiles, and mapping layers were refreshed.",
    "已重新整理 GUI、方案與映射層；設定將於下次連線時生效。": "The GUI, profiles, and mapping layers were refreshed; settings take effect on the next connection.",
    "System Default（系統預設）": "System Default",
    "無法開啟方案資料夾": "Could Not Open Profile Folder",
    "無法開啟存放方案的資料夾：": "Could not open the profile folder:",
    "刪除方案": "Delete Profile",
    "重新命名方案": "Rename Profile",
    "重新命名": "Rename",
    "請輸入新的方案名稱：": "Enter a new profile name:",
    "同名方案已存在，請使用其他名稱。":
        "A profile with this name already exists. Choose another name.",
    "這個名稱是舊版遷移保留名稱，請改用其他名稱。":
        "This name is reserved for legacy migration. Choose another name.",
    "無法重新命名方案": "Could Not Rename Profile",
    "還原此參數預設": "Reset This Setting",
    "還原上次儲存": "Restore Saved",
    "還原系統預設": "Restore Default",
    "目前方案有尚未儲存的變更。\n\n是否先儲存至目前方案？\n\n是：儲存後繼續\n否：放棄變更並繼續\n取消：返回設定畫面":
        "The current profile has unsaved changes.\n\nSave them to the current profile first?\n\nYes: save and continue\nNo: discard and continue\nCancel: return to settings",
    "方案切換失敗": "Profile Switch Failed",
    "無法載入所選方案：": "Could not load the selected profile:",
    "方案無法使用": "Profile Unavailable",
    "無法載入方案「{name}」，已改用「{fallback}」。\n\n原本的檔案已保留，修正後可再次選擇。": (
        "Could not load the profile \"{name}\"; using \"{fallback}\" instead.\n\n"
        "The file was kept. Fix it, then select it again."
    ),
    "暫時無法讀取方案「{name}」的檔案，已沿用上次套用的設定。": (
        "The file of the profile \"{name}\" cannot be read right now; "
        "using the settings last applied from it."
    ),
    "檔案不是 UTF-8 文字檔，請以 UTF-8 重新儲存。": "The file is not UTF-8 text. Save it again as UTF-8.",
    "檔案內容不是有效的設定格式：": "The file does not have a valid settings format:",
    "方案切換成功": "Profile Switched",
    "已切換至方案：": "Switched to profile: ",
    "目前方案已由外部修改": "Active Profile Changed Externally",
    "目前方案檔案已由其他程式修改。\n\n是：重新載入外部版本並套用\n否：以目前畫面覆蓋外部版本\n取消：返回設定畫面":
        "The active profile file was changed by another program.\n\nYes: reload and apply the external version\nNo: overwrite it with the current UI values\nCancel: return to settings",
    "外部方案已重新載入": "External Profile Reloaded",
    "已重新載入並套用外部方案：":
        "Reloaded and applied the external profile: ",
    "外部方案載入失敗": "Could Not Reload External Profile",
    "方案檔案在儲存前再次變更，請重新操作。":
        "The profile file changed again before saving. Please try again.",
    "方案檔案在儲存期間再次變更，已取消儲存。":
        "The profile file changed while saving, so the save was canceled.",
    "系統預設不可修改": "System Default Is Read-only",
    "系統預設是唯讀方案；請使用「另存新方案」。":
        "System Default is read-only. Use Save New Profile instead.",
    "系統預設是唯讀方案，不能刪除。":
        "System Default is read-only and cannot be deleted.",
    "系統預設是唯讀方案，不能重新命名。":
        "System Default is read-only and cannot be renamed.",
    "系統預設有尚未儲存的調整。\n\n是否另存為新方案？\n\n是：另存後繼續\n否：放棄調整並繼續\n取消：返回設定畫面":
        "System Default has unsaved adjustments.\n\nSave them as a new profile?\n\nYes: save as new and continue\nNo: discard and continue\nCancel: return to settings",
    "方案已儲存": "Profile Saved",
    "完整設定已儲存至方案：": "The full configuration was saved to profile: ",
    "完整設定已儲存並套用至方案：":
        "The full configuration was saved and applied to profile: ",
    "完整設定已儲存，正在套用至連線：":
        "The full configuration was saved and is being applied to the connection: ",
    "完整設定已儲存，將於下次連線時生效：":
        "The full configuration was saved and will take effect on the next connection: ",
    "方案儲存失敗": "Profile Save Failed",
    "無法儲存目前方案：": "Could not save the current profile:",
    "還原預設值": "Reset to Defaults",
    "系統預設是唯讀方案，沒有儲存紀錄。":
        "System Default is read-only and keeps no saved versions.",
    "「{profile}」還沒有之前儲存的版本。":
        "No earlier saved versions of “{profile}” yet.",
    "「{profile}」之前儲存的版本：": "Earlier saved versions of “{profile}”:",
    "還原到 {time} 儲存的版本": "Restore the version saved {time}",
    "（較新）": " (newer)",
    "要把方案「{profile}」還原到 {time} 儲存的版本並套用嗎？\n\n目前的版本會留在還原選單中，之後仍可還原回來。":
        "Restore profile “{profile}” to the version saved {time} and apply it?\n\nThe current version stays in the Restore menu, so you can restore it again later.",
    "畫面上尚未儲存的變更會被捨棄。": "Unsaved changes on screen will be discarded.",
    "還原之前儲存的版本": "Restore Earlier Version",
    "無法還原方案": "Could Not Restore Profile",
    "無法還原到之前儲存的版本：": "Could not restore the earlier saved version:",
    "方案已還原": "Profile Restored",
    "已還原到 {time} 儲存的版本，正在套用至連線：":
        "Restored the version saved {time}; it is being applied to the connection: ",
    "已還原到 {time} 儲存的版本，將於下次連線時生效：":
        "Restored the version saved {time}; it will take effect on the next connection: ",
    "請輸入新方案名稱：": "Enter a name for the new profile:",
    "覆蓋方案": "Replace Profile",
    "同名方案已存在，確定要覆蓋嗎？":
        "A profile with this name already exists. Replace it?",
    "方案已建立": "Profile Created",
    "已建立並切換至方案：": "Created and switched to profile: ",
    "已建立、套用並切換至方案：": "Created, applied, and switched to profile: ",
    "已建立並切換方案，正在套用：":
        "Created and switched profile; applying it now: ",
    "已建立並切換方案，將於下次連線時生效：":
        "Created and switched profile; it will take effect on the next connection: ",
    "System Default 是保留名稱，不能覆寫。":
        "System Default is a reserved name and cannot be overwritten.",
    "無法建立方案": "Could Not Create Profile",
    "選擇方案檔": "Select Profile File",
    "方案檔案": "Profile Files",
    "所有檔案": "All Files",
    "請輸入匯入後的方案名稱：": "Enter a name for the imported profile:",
    "方案匯入成功": "Profile Imported",
    "已匯入方案：": "Imported profile: ",
    "方案匯入失敗": "Profile Import Failed",
    "無法匯入方案檔：": "Could not import the profile file:",
    "選擇的檔案不包含可匯入的方案設定。":
        "The selected file does not contain importable profile settings.",
    "系統預設是保留名稱，請使用其他方案名稱。":
        "System Default is a reserved name. Choose another profile name.",
    "無法覆蓋目前方案": "Could Not Replace Active Profile",
    "目前使用中的方案不能由匯入功能覆蓋；請使用其他方案名稱。":
        "The active profile cannot be replaced by Import Profile. Choose another name.",
    "同名方案已存在，確定要以匯入檔覆蓋嗎？":
        "A profile with this name already exists. Replace it with the imported file?",
    "無法刪除方案": "Could Not Delete Profile",
    "目前正在使用這個方案；請先切換至其他方案。":
        "This profile is currently active. Switch to another profile first.",
    "至少必須保留一個方案。": "At least one profile must be kept.",
    "確定要刪除這個方案嗎？": "Delete this profile?",
    "自訂鍵盤映射": "Custom Key Map",
    "自訂輸入映射": "Custom Input Map",
    "選擇「自訂按鍵」後，按下要映射的輸入。\n\n支援鍵盤單鍵、Ctrl／Shift／Alt／Win 複合鍵，以及滑鼠左鍵、右鍵與中鍵。\n例如：F12、Ctrl + S、Win + D。\n\n選擇「自訂手把組合」可讓一個按鍵同時按下 2 到 4 個 XInput 按鍵，例如 X + Y。":
        "Choose Shortcut, then press the input to map.\n\nSupports single keys; Ctrl/Shift/Alt/Win combinations; and left, right, or middle mouse buttons.\nExamples: F12, Ctrl + S, Win + D.\n\nChoose Gamepad Combo to have one button press 2 to 4 XInput buttons together, such as X + Y.",
    "等待按鍵...": "Press a key...",
    "自訂手把組合": "Gamepad Combo",
    "手把組合鍵": "Gamepad Combo",
    "勾選要同時按下的 XInput 按鍵（{low} 到 {high} 個）。":
        "Select the XInput buttons to press together ({low} to {high}).",
    "尚未選擇按鍵": "No buttons selected",
    "組合內的按鍵會在同一幀一起按下、一起放開，不含延遲、順序或連發。\n部分遊戲或比賽規則禁止一鍵觸發多個動作，使用前請自行確認。":
        "The buttons press and release together in the same report, with no delay, order, or repeat.\nSome games and tournament rules forbid one input triggering several actions. Check before you use it.",
    "請按下要映射的鍵盤按鍵或複合按鍵。\n\n例如：F12、Ctrl + S、Ctrl + Shift + S":
        "Press a key or key combination to map.\n\nExamples: F12, Ctrl + S, Ctrl + Shift + S",
    "請按下要映射的鍵盤按鍵、複合按鍵或滑鼠按鍵。\n\n可使用滑鼠左鍵、右鍵及中鍵（滾輪按下）。":
        "Press a key, key combination, or mouse button.\n\nLeft, right, and middle (wheel click) are supported.",
    "請按下要映射的鍵盤按鍵或複合按鍵，\n也可以向上或向下滾動滑鼠滾輪。":
        "Press a key or key combination,\nor scroll the mouse wheel up or down.",
    "錯誤": "Error",
    "設定錯誤": "Invalid Settings",
    "儲存完成": "Saved",
    "儲存失敗": "Save Failed",
    "還原完成": "Defaults Restored",
    "確定要將所有可調設定恢復為預設值嗎？\n\n搖桿校正資料不會被修改。\n方案清單與已儲存方案不會被修改。\n映射層內容會保留，但所有映射層將取消啟用。\nHidHide 隱藏設定也會取消。":
        "Restore all adjustable settings to their defaults?\n\nStick calibration data will not be changed.\nThe profile list and saved profiles will not be changed.\nMapping Layer contents will be kept, but all layers will be disabled.\nThis app's HidHide entries will also be removed.",
    "校正已啟動": "Calibration Started",
    "缺少 ViGEmBus": "ViGEmBus Missing",
    "安裝 ViGEmBus": "Install ViGEmBus",
    "ViGEmBus 安裝中": "ViGEmBus Installation",
    "ViGEmBus 安裝完成": "ViGEmBus Installed",
    "ViGEmBus 安裝未完成": "ViGEmBus Installation Incomplete",
    "找不到安裝程式": "Installer Not Found",
    "無法啟動安裝程式": "Could Not Start Installer",
    "ViGEmBus 安裝程式已在執行，請先在安裝視窗完成操作。":
        "The ViGEmBus installer is already running. Complete it in the installer window.",
    "未偵測到 ViGEmBus 驅動程式。\n\nXInput 輸出需要此驅動。\n\n安裝程式會從官方來源下載 ViGEmBus，需要網路連線及系統管理員權限。\n\n是否立即執行隨附的安裝程式？":
        "ViGEmBus was not detected.\n\nThe XInput output requires this driver.\n\nThe installer downloads ViGEmBus from the official source and requires internet access and administrator permission.\n\nRun the bundled installer now?",
    "找不到 Install-ViGEmBus.bat。\n\n請確認發佈包內容完整。":
        "Install-ViGEmBus.bat was not found.\n\nMake sure the release package is complete.",
    "無法啟動 ViGEmBus 安裝程式：": "Could not start the ViGEmBus installer:",
    "已偵測到 ViGEmBus，現在將啟動手把連接程式。":
        "ViGEmBus was detected. The controller connector will now start.",
    "ViGEmBus 已安裝，但 Windows 必須重新啟動後才能使用。":
        "ViGEmBus was installed, but Windows must be restarted before it can be used.",
    "仍未偵測到 ViGEmBus。安裝可能已取消、失敗，或需要重新啟動 Windows。":
        "ViGEmBus is still unavailable. Installation may have been canceled, failed, or Windows may need to restart.",
    "安裝程式結束代碼：": "Installer exit code: ",
    "缺少刷機檔案": "Firmware Files Missing",
    "刷機失敗": "Flash Failed",
    "進入刷機模式": "Enter Flash Mode",
    "偵測到刷機連接埠": "Flash Port Found",
    "未偵測到刷機連接埠": "Flash Port Not Found",
    "Pin 失敗": "Pin Failed",
    "尚未儲存": "Unsaved Changes",
    "尚未儲存設定": "Unsaved Settings",
    "目前方案有尚未儲存的變更。": "The current profile has unsaved changes.",
    "目前使用唯讀的系統預設，有尚未儲存的變更。":
        "The read-only System Default has unsaved changes.",
    "目前方案有尚未儲存的變更，切換方案前要怎麼處理？":
        "The current profile has unsaved changes. What should happen to them before switching profiles?",
    "系統預設有尚未儲存的調整，切換方案前要怎麼處理？":
        "The System Default has unsaved changes. What should happen to them before switching profiles?",
    "目前方案有尚未儲存的變更，關閉前要怎麼處理？":
        "The current profile has unsaved changes. What should happen to them before closing?",
    "系統預設有尚未儲存的調整，關閉前要怎麼處理？":
        "The System Default has unsaved changes. What should happen to them before closing?",
    "系統預設有尚未儲存的調整，重新啟動連接程式前要怎麼處理？":
        "The System Default has unsaved changes. What should happen to them before restarting the connection?",
    "目前方案有尚未儲存的變更，重新啟動連接程式前要怎麼處理？":
        "The current profile has unsaved changes. What should happen to them before restarting the connection?",
    "變更內容：": "Changes:",
    "無法列出變更內容。": "The changes could not be listed.",
    "映射層檔案有錯誤，修正後才能儲存。": "A mapping layer file has an error. Fix it before saving.",
    "映射層資料夾已在外部變更，尚未套用。":
        "The mapping layer folder was changed outside S2P and is not applied yet.",
    "有欄位的數值無效或尚未輸入完成。": "A field has an invalid or unfinished value.",
    "儲存並套用": "Save/Apply",
    "正在啟動": "Starting",
    "正在搜尋手把": "Searching for controller",
    "已連線": "Connected",
    "已斷線，正在重新搜尋": "Disconnected; searching again",
    "連接程式未啟動": "Connector not running",
    "狀態未知": "Unknown state",
    "● ViGEmBus 驅動程式：已安裝": "● ViGEmBus driver: installed",
    "● 未偵測到 ViGEmBus 驅動程式，目前無法建立 XInput 虛擬控制器。":
        "● ViGEmBus driver not found; XInput virtual controller unavailable.",
    "● ViGEm：正常": "● ViGEm: Ready",
    "● ViGEm：缺少": "● ViGEm: Missing",
    "● HidHide：正常": "● HidHide: Ready",
    "● HidHide：關閉": "● HidHide: Off",
    "● HidHide：設定": "● HidHide: Setup",
    "● HidHide：待用": "● HidHide: Idle",
    "● HidHide：缺少": "● HidHide: Missing",
    "● HidHide：錯誤": "● HidHide: Error",
    "HidHide 狀態錯誤": "HidHide Status Error",
    "尚未安裝 HidHide": "HidHide Not Installed",
    "未偵測到 HidHide。USB 有線模式仍可使用，但遊戲可能同時收到實體手把與虛擬 XInput 手把。\n\n是否前往 HidHide 官方下載頁面？":
        "HidHide was not detected. Wired USB mode can still be used, but games may receive both the physical controller and virtual XInput controller.\n\nOpen the official HidHide download page?",
    "未偵測到 HidHide。USB 有線模式仍可使用，但遊戲可能同時收到實體手把與虛擬 XInput 手把。\n\n是否前往 HidHide 官方下載頁面？\n\n選擇「否」後不再自動提醒；需要時可點擊視窗下方的「HidHide：缺少」。":
        "HidHide was not detected. Wired USB mode can still be used, but games may receive both the physical controller and virtual XInput controller.\n\nOpen the official HidHide download page?\n\nChoose No to stop automatic reminders. You can open the download page later by clicking HidHide: Missing at the bottom of the window.",
    "無法開啟下載頁面": "Could Not Open Download Page",
    "請手動開啟以下網址：": "Open this URL manually:",
    "設定 HidHide": "Set Up HidHide",
    "HidHide 設定完成": "HidHide Setup Complete",
    "HidHide 設定失敗": "HidHide Setup Failed",
    "HidHide 還原失敗": "HidHide Reset Failed",
    "可調設定已還原，但無法取消 HidHide 隱藏。請先關閉 HidHide Configuration Client 後再試。":
        "Adjustable settings were reset, but HidHide could not be disabled. Close HidHide Configuration Client and try again.",
    "無法讀取 HidHide 設定。請先關閉 HidHide Configuration Client，再重新啟動連接程式。":
        "Could not read HidHide settings. Close HidHide Configuration Client, then restart the connector.",
    "偵測到 USB 有線手把。為避免遊戲同時收到實體 HID 與虛擬 XInput 手把，程式可以將實體手把加入 HidHide 隱藏清單，並允許攜帶版 Python 與 Raw HID 量測器繼續讀取。":
        "A wired USB controller was detected. To prevent games from receiving "
        "both the physical HID and virtual XInput controller, the app can hide "
        "the physical device while allowing the portable Python runtime and "
        "Raw HID probe to read it.",
    "HidHide 全域隱藏目前關閉；繼續將會開啟它。":
        "Global HidHide cloaking is off; continuing will enable it.",
    "HidHide 清單內另有其他隱藏裝置；開啟後也會套用到它們。":
        "Other devices are already in the HidHide list; enabling cloaking will affect them too.",
    "是否立即完成 HidHide 設定？": "Set up HidHide now?",
    "選擇「否」後不再自動提醒；需要時可點擊視窗下方的 HidHide 狀態。":
        "Choose No to stop automatic reminders. Click the HidHide status at the bottom of the window to set it up later.",
    "實體 USB 手把已加入隱藏清單。若已開啟 Steam 或遊戲，請完全關閉後重新開啟；若仍看到原始手把，請重新插拔 USB。":
        "The physical USB controller was added to the hidden list. Restart Steam or the game if it is already open; reconnect USB if the original controller is still visible.",
    "無法完成 HidHide 設定。請確認 HidHide Configuration Client 已關閉。":
        "Could not complete HidHide setup. Make sure HidHide Configuration Client is closed.",
    "● 手把：未啟動": "● Pad: Off",
    "● 手把連線：連接程式未啟動": "● Controller: connector not running",
    "● 手把連線：": "● Controller: ",
    " · 電量 ": " · Battery ",
    "（充電中）": " (charging)",
    "找不到 calibration.py。": "calibration.py was not found.",
    "找不到 main.py。": "main.py was not found.",
    "搖桿校正程式正在啟動或已經在執行。":
        "Stick calibration is starting or already running.",
    "可調設定已恢復為預設值。\n\n請按「儲存設定」套用變更。":
        "Adjustable settings were restored.\n\nSelect Save to apply them.",
    "可調設定已恢復為預設值。\n\n請按「儲存設定」套用變更。\n下次啟動連線時可重新設定 HidHide。":
        "Adjustable settings were restored.\n\nSelect Save to apply them.\nHidHide can be configured again the next time the connector starts.",
    "確定要將所有可調設定恢復為預設值嗎？\n\n搖桿校正資料不會被修改。":
        "Restore all adjustable settings?\n\nStick calibration data will be kept.",
    "確定要將所有可調設定恢復為預設值嗎？\n\n搖桿校正資料不會被修改。\nHidHide 對本程式的隱藏設定也會取消。":
        "Restore all adjustable settings?\n\nStick calibration data will be kept.\nThis application's HidHide configuration will also be removed.",
    "目前有尚未儲存的設定。\n\n確定要放棄變更並關閉嗎？":
        "There are unsaved settings.\n\nDiscard them and close?",
    "設定已成功儲存至 config.ini。\n重新啟動主程式後生效。":
        "Settings were saved to config.ini.\nThey take effect after restarting the connector.",
    "輸入的數值格式不正確。\n\n請確認所有數值欄位只包含有效的數字。":
        "Invalid number format.\n\nMake sure every numeric field contains a valid number.",
    "輸入的整數格式不正確。\n\n請確認 LF／HF 頻率與最大振幅只包含有效的整數。":
        "Invalid integer format.\n\nLF/HF frequencies and max amplitude must be integers.",
    "線性：控制點之間使用直線。\n\n平滑：使用單調三次插值，平滑通過所有控制點，並避免反向與超調。":
        "Linear: straight segments between control points.\n\nSmooth: monotonic cubic interpolation through every point, without reversal or overshoot.",
    "輸出形狀會在圓形與方形之間分成 10 段。灰色圓：圓形基準；虛線方框：方形極限；藍線：目前設定的最大輸出範圍。\n\n對角方向每軸約為：\n0 = 0.707　2 = 0.766　5 = 0.854\n8 = 0.941　10 = 1.000\n\n數值越高，對角方向可輸出的範圍越大。拉桿後方百分比是預估圓周誤差；實際結果會受校正與取樣影響。":
        "Output shape is divided into 10 steps between round and square. "
        "Gray circle: round reference; dashed box: square limit; blue line: "
        "the current maximum output range.\n\n"
        "Approx. diagonal output per axis:\n"
        "0 = 0.707   2 = 0.766   5 = 0.854\n"
        "8 = 0.941   10 = 1.000\n\n"
        "Higher values allow more diagonal output. The percentage after the "
        "slider is an estimated circularity error; calibration and sampling "
        "affect actual results.",
    "防抖\n\n根據位移曲線目前區段的放大倍率，自動增加防抖強度。\n\n設定範圍：0.0 ～ 3.0\n\n0.0：關閉防抖補償。\n1.0：標準補償，曲線放大幾倍，就按相同倍率增加防抖。\n2.0：加強補償。\n3.0：更強的補償。\n\n僅在曲線斜率大於 1:1 的區域生效。\n平滑使用實際時間計算，不會因 BLE 或 ESP32 更新頻率不同而改變手感。\n數值越高，輸出越穩定，但也可能產生較明顯的平滑感。":
        "Stabilizer\n\nAutomatically increases stabilization where the response curve amplifies motion.\n\nRange: 0.0–3.0\n\n0.0: off\n1.0: standard slope-based compensation\n2.0: stronger\n3.0: strongest\n\nOnly applies where curve slope exceeds 1:1. Time-based smoothing keeps the feel consistent across BLE/ESP32 update rates. Higher values are steadier but feel smoother.",
    "用來消除左搖桿放開後的輕微飄移。\n\n設定範圍：0.00 ～ 0.99\n中心死區與外圍死區總和必須小於 1.00。\n0.00 = 無死區\n0.03 = 在 3% 範圍內忽略輸入\n\n數值越大，搖桿中心附近越不敏感。\n\n勾選「壓縮」後，曲線的 0% 起點會移到中心死區邊界，並將完整曲線重新分布到剩餘行程。\n\n曲線圖左側的灰色區域代表中心死區範圍。":
        "Removes slight left-stick drift after release.\n\nRange: 0.00–0.99\nCenter and outer deadzones must total less than 1.00.\n0.00 = no deadzone\n0.03 = ignore input within 3%\n\nHigher values reduce center sensitivity.\n\nScale moves the curve's 0% point to the deadzone edge and redistributes the full curve over the remaining travel.\n\nThe left gray area shows the center deadzone.",
    "用來消除右搖桿放開後的輕微飄移。\n\n設定範圍：0.00 ～ 0.99\n中心死區與外圍死區總和必須小於 1.00。\n0.00 = 無死區\n0.03 = 在 3% 範圍內忽略輸入\n\n數值越大，搖桿中心附近越不敏感。\n\n勾選「壓縮」後，曲線的 0% 起點會移到中心死區邊界，並將完整曲線重新分布到剩餘行程。\n\n曲線圖左側的灰色區域代表中心死區範圍。":
        "Removes slight right-stick drift after release.\n\nRange: 0.00–0.99\nCenter and outer deadzones must total less than 1.00.\n0.00 = no deadzone\n0.03 = ignore input within 3%\n\nHigher values reduce center sensitivity.\n\nScale moves the curve's 0% point to the deadzone edge and redistributes the full curve over the remaining travel.\n\nThe left gray area shows the center deadzone.",
    "設定左搖桿接近外圈時，提前輸出最大值。\n\n設定範圍：0.00 ～ 0.99\n中心死區與外圍死區總和必須小於 1.00。\n0.03 = 到達 97% 時輸出 100%\n\n勾選「壓縮」後，曲線的 100% 終點會移到外圍死區邊界，並將完整曲線重新分布到剩餘行程。\n\n曲線圖右側的灰色區域代表外圍死區範圍。":
        "Reaches maximum left-stick output before the physical edge.\n\nRange: 0.00–0.99\nCenter and outer deadzones must total less than 1.00.\n0.03 = 100% output at 97% travel\n\nScale moves the curve's 100% point to the outer-deadzone edge and redistributes the curve.\n\nThe right gray area shows the outer deadzone.",
    "設定右搖桿接近外圈時，提前輸出最大值。\n\n設定範圍：0.00 ～ 0.99\n中心死區與外圍死區總和必須小於 1.00。\n0.03 = 到達 97% 時輸出 100%\n\n勾選「壓縮」後，曲線的 100% 終點會移到外圍死區邊界，並將完整曲線重新分布到剩餘行程。\n\n曲線圖右側的灰色區域代表外圍死區範圍。":
        "Reaches maximum right-stick output before the physical edge.\n\nRange: 0.00–0.99\nCenter and outer deadzones must total less than 1.00.\n0.03 = 100% output at 97% travel\n\nScale moves the curve's 100% point to the outer-deadzone edge and redistributes the curve.\n\nThe right gray area shows the outer deadzone.",
    "調整沉重震動的力道，例如爆炸、撞擊、引擎與地面震動。\n\n設定範圍：0.00 ～ 1.00\n0.00 = 關閉低頻震動\n1.00 = 使用完整低頻強度\n建議：一般用途 0.80 ～ 0.90；強調衝擊 0.90 ～ 0.95。":
        "Adjusts heavy rumble such as explosions, impacts, engines, and ground vibration.\n\nRange: 0.00–1.00\n0.00 = disable LF rumble\n1.00 = full LF strength\nSuggested: 0.80–0.90 for general use; 0.90–0.95 for stronger impacts.",
    "調整較細、較俐落的震動力道，例如槍械、碰撞邊緣、路面與提示回饋。\n\n設定範圍：0.00 ～ 1.00\n0.00 = 關閉高頻震動\n1.00 = 使用完整高頻強度\n建議：一般用途 0.35 ～ 0.50；需要銳利細節時最高約 0.55。":
        "Adjusts finer, sharper rumble such as weapon feedback, impact edges, road texture, and alerts.\n\nRange: 0.00–1.00\n0.00 = disable HF rumble\n1.00 = full HF strength\nSuggested: 0.35–0.50 for general use; up to about 0.55 for sharper detail.",
    "以指數曲線決定低頻的小震動要保留多少；數值變化不是線性比例。\n\n設定範圍：0.10 ～ 5.00\n1.00 = 按遊戲原本比例輸出\n小於 1.00 = 小震動更明顯\n大於 1.00 = 小震動更弱，強震動仍保留\n建議：0.90 ～ 1.10；超出此區間時變化會很明顯。":
        "Uses an exponent curve to control weak LF rumble; changes are not linear.\n\nRange: 0.10–5.00\n1.00 = preserve the game's original proportion\nBelow 1.00 = weak rumble becomes more noticeable\nAbove 1.00 = weak rumble is reduced while strong rumble remains\nSuggested: 0.90–1.10; changes become pronounced outside this range.",
    "以指數曲線決定高頻的小震動要保留多少；數值變化不是線性比例。\n\n設定範圍：0.10 ～ 5.00\n1.00 = 按遊戲原本比例輸出\n小於 1.00 = 細小回饋更明顯\n大於 1.00 = 減少持續的細碎震動\n建議：一般用途 1.10 ～ 1.20；需要更直接的細節時可降至 0.95 ～ 1.05。":
        "Uses an exponent curve to control weak HF rumble; changes are not linear.\n\nRange: 0.10–5.00\n1.00 = preserve the game's original proportion\nBelow 1.00 = fine feedback becomes more noticeable\nAbove 1.00 = reduces continuous fine buzzing\nSuggested: 1.10–1.20 for general use; use 0.95–1.05 for more immediate detail.",
    "把一部分高頻訊號補到低頻，讓原本偏細的震動多一點重量。\n\n設定範圍：0.00 ～ 1.00\n0.00 = 不補充\n0.50 = 將高頻原始訊號的 50% 補到低頻\n建議：0.00 ～ 0.05；過高容易使兩種震動失去區別。":
        "Adds part of the HF signal to LF so fine rumble gains more weight.\n\nRange: 0.00–1.00\n0.00 = no added signal\n0.50 = add 50% of the raw HF signal to LF\nSuggested: 0.00–0.05; higher values blur the distinction between both components.",
    "把一部分低頻訊號補到高頻，讓沉重震動多一點清楚的邊緣感。\n\n設定範圍：0.00 ～ 1.00\n0.00 = 不補充\n0.50 = 將低頻原始訊號的 50% 補到高頻\n建議：一般用途維持 0.00；只有需要額外邊緣感時才提高到 0.01 ～ 0.03。":
        "Adds part of the LF signal to HF so heavy rumble has a clearer edge.\n\nRange: 0.00–1.00\n0.00 = no added signal\n0.50 = add 50% of the raw LF signal to HF\nSuggested: keep 0.00 for general use; use 0.01–0.03 only when extra edge definition is needed.",
    "設定低頻震動成分的頻率；此 9-bit 數值可近似以 Hz 理解，例如 215 約代表 215 Hz。\n\n設定範圍：0 ～ 511\n建議：一般用途 205 ～ 220；較柔和可用 190 ～ 205。\n實際觸感仍會受控制器韌體、致動器與外殼共振影響；在部分控制器上，低於約 180 的差異可能不明顯。":
        "Sets the LF rumble component frequency. This 9-bit value can be interpreted approximately in Hz; for example, 215 is about 215 Hz.\n\nRange: 0–511\nSuggested: 205–220 for general use; 190–205 for a softer feel.\nActual feel also depends on controller firmware, the actuator, and enclosure resonance; on some controllers, differences below about 180 may be difficult to feel.",
    "設定高頻震動成分的頻率；此 9-bit 數值可近似以 Hz 理解，例如 330 約代表 330 Hz。\n\n設定範圍：0 ～ 511\n建議：一般用途 315 ～ 325；較銳利可用 325 ～ 335。\n實際觸感仍會受控制器韌體、致動器與外殼共振影響；高於約 350 時較容易出現尖銳感、異音或不自然共振。":
        "Sets the HF rumble component frequency. This 9-bit value can be interpreted approximately in Hz; for example, 330 is about 330 Hz.\n\nRange: 0–511\nSuggested: 315–325 for general use; 325–335 for a sharper feel.\nActual feel also depends on controller firmware, the actuator, and enclosure resonance; above about 350, sharpness, audible noise, or unnatural resonance becomes more likely.",
    "限制低頻與高頻最多能震多強，相當於整體震動的安全上限。\n\n設定範圍：0 ～ 1023\n目前內建方案以 500 為上限；需要更強回饋時可逐步提高。\n數值越高，最強震動越大；接近 1023 時可能增加異音、共振與硬體負擔。":
        "Limits how strong LF and HF rumble can become, acting as the overall output ceiling.\n\nRange: 0–1023\nBundled profiles currently use 500; increase it gradually if stronger feedback is needed.\nHigher values allow stronger peaks; values near 1023 may increase noise, resonance, and hardware load.",
    "即將刷入相容的 ESP32-S3 韌體。\n\n程式將自動偵測 ESP32-S3 的刷機連接埠。\n\n是否繼續？":
        "Compatible ESP32-S3 firmware will be flashed.\n\nThe flash port will be detected automatically.\n\nContinue?",
    "請讓 ESP32-S3 進入刷機模式：\n\n1. 連接 ESP32-S3 的 OTG 連接埠\n2. 按住 BOOT 按鈕\n3. 按一下 RESET / EN 按鈕\n4. 放開 RESET / EN\n5. 再放開 BOOT\n\n按「確定」後程式才開始偵測刷機連接埠（最多 30 秒），\n可以先按「確定」再操作。":
        "Put the ESP32-S3 into flash mode:\n\n1. Connect its OTG port\n2. Hold BOOT\n3. Press RESET / EN\n4. Release RESET / EN\n5. Release BOOT\n\nThe flash port is detected for up to 30 seconds after you click OK,\nso you can click OK first and then do these steps.",
    "30 秒內未偵測到新的 COM Port。\n\n請確認 ESP32-S3 已正確進入刷機模式，然後重新嘗試。":
        "No new COM port was found within 30 seconds.\n\nConfirm that the ESP32-S3 is in flash mode and try again.",
    "韌體刷寫中": "Firmware flashing",
    "ESP32-S3 韌體偵測或刷寫仍在進行，請等待完成。":
        "ESP32-S3 detection or flashing is still in progress. Please wait.",
    "韌體刷寫完成前無法關閉設定視窗。":
        "The settings window cannot close until firmware flashing finishes.",
    "韌體刷寫完成": "Firmware flashing completed",
    "ESP32-S3 韌體已刷寫完成並切回橋接模式。\n\n程式將自動啟動連接並重新搜尋手把。若數秒後橋接裝置仍未出現，請按一下 RESET / EN，或拔除後重新插入 ESP32-S3。":
        "ESP32-S3 firmware was flashed successfully and returned to bridge mode.\n\n"
        "The connector will start automatically and search for the controller again. "
        "If the bridge device does not appear after a few seconds, press RESET / EN, "
        "or unplug and reconnect the ESP32-S3.",
    "韌體刷寫失敗": "Firmware flashing failed",
    "韌體刷寫已取消": "Firmware flashing canceled",
    "是": "Yes",
    "否": "No",
    "esptool 刷寫失敗，結束代碼：":
        "esptool flashing failed. Exit code: ",
    "偵測到尚未儲存的設定變更。\n\n是否先儲存設定，再重新啟動連接程式？\n\n是：儲存後重新啟動\n否：不儲存，直接重新啟動\n取消：返回設定畫面":
        "Unsaved changes were detected.\n\nSave before restarting the connector?\n\nYes: save and restart\nNo: restart without saving\nCancel: return to settings",
    "未偵測到 ViGEmBus 驅動程式。\n\n目前無法啟動 XInput 虛擬控制器。":
        "ViGEmBus was not found.\n\nThe XInput virtual controller cannot start.",
    "找不到 config.ini。\n請將 config_gui.py 放在主程式相同資料夾。":
        "config.ini was not found.\nPlace config_gui.py in the application folder.",
    "左搖桿中心死區必須介於 0.00 ～ 1.00": "Left center DZ must be 0.00–1.00.",
    "左搖桿外圍死區必須介於 0.00 ～ 1.00": "Left outer DZ must be 0.00–1.00.",
    "右搖桿中心死區必須介於 0.00 ～ 1.00": "Right center DZ must be 0.00–1.00.",
    "右搖桿外圍死區必須介於 0.00 ～ 1.00": "Right outer DZ must be 0.00–1.00.",
    "左搖桿中心死區與外圍死區總和必須小於 1.00。":
        "Left center and outer deadzones must total less than 1.00.",
    "右搖桿中心死區與外圍死區總和必須小於 1.00。":
        "Right center and outer deadzones must total less than 1.00.",
    "LF 強度必須介於 0.00 ～ 1.00。": "LF strength must be 0.00–1.00.",
    "HF 強度必須介於 0.00 ～ 1.00。": "HF strength must be 0.00–1.00.",
    "LF 曲線必須介於 0.10 ～ 5.00。": "LF curve must be 0.10–5.00.",
    "HF 曲線必須介於 0.10 ～ 5.00。": "HF curve must be 0.10–5.00.",
    "LF → HF 補償必須介於 0.00 ～ 1.00。": "LF → HF mix must be 0.00–1.00.",
    "HF → LF 補償必須介於 0.00 ～ 1.00。": "HF → LF mix must be 0.00–1.00.",
    "LF 頻率必須介於 0 ～ 511。": "LF frequency must be 0–511.",
    "HF 頻率必須介於 0 ～ 511。": "HF frequency must be 0–511.",
    "最大振幅必須介於 0 ～ 1023。": "Max amplitude must be 0–1023.",
    "音訊震動模式無效。": "Invalid audio-haptics mode.",
    "游標速度必須介於 100 ～ 3000。": "Cursor speed must be 100–3000.",
    "左搖桿觸發門檻必須介於 10% ～ 100%。":
        "Left stick trigger must be 10–100%.",
    "右搖桿觸發門檻必須介於 10% ～ 100%。":
        "Right stick trigger must be 10–100%.",
    "左搖桿放開門檻必須介於 0% ～ 97%。":
        "Left stick release must be 0–97%.",
    "右搖桿放開門檻必須介於 0% ～ 97%。":
        "Right stick release must be 0–97%.",
    "左搖桿放開門檻必須至少比觸發門檻低 3%。":
        "Left stick release must be at least 3% below trigger.",
    "右搖桿放開門檻必須至少比觸發門檻低 3%。":
        "Right stick release must be at least 3% below trigger.",
    "左搖桿方向死區必須介於 0° ～ 20°。":
        "Left stick direction gap must be 0°–20°.",
    "右搖桿方向死區必須介於 0° ～ 20°。":
        "Right stick direction gap must be 0°–20°.",
    "左搖桿游標速度必須介於 100 ～ 3000。":
        "Left stick cursor speed must be 100–3000.",
    "右搖桿游標速度必須介於 100 ～ 3000。":
        "Right stick cursor speed must be 100–3000.",
    "陀螺儀啟動方式無效。": "Invalid gyro activation mode.",
    "陀螺儀啟動條件無效。": "Invalid gyro activation rule.",
    "至少選擇一個啟動按鍵。": "Select at least one activation button.",
    "陀螺儀啟動按鍵無效。": "Invalid gyro activation button.",
    "陀螺儀輸出目標無效。": "Invalid gyro output target.",
    "陀螺儀控制模式無效。": "Invalid gyro control mode.",
    "陀螺儀感度曲線無效。": "Invalid gyro sensitivity curve.",
    "陀螺儀曲線強度必須介於 0 ～ 10。": "Gyro curve strength must be 0–10.",
    "線性：維持原始輸出。\n\n後段加速：壓低慢速區、提高快速區，適合精細修正後快速轉向。\n\n前段加速：提高慢速區、壓縮後段，適合覺得中心反應不足時使用。\n\n僅作用於回中模式的搖桿輸出。":
        "Linear: preserves the original output.\n\nLate Boost: lowers slow output and raises fast output for precise correction followed by quick turns.\n\nEarly Boost: raises slow output and compresses the later range when center response feels weak.\n\nApplies only to Center-mode stick output.",
    "控制前段／後段曲線偏離線性的程度。\n\n0：等同線性。\n5：中等效果。\n10：最大效果。\n\n不會改變 0% 與 100% 終點；線性模式下此設定不生效。":
        "Controls how far Early/Late Boost bends away from linear.\n\n0: linear-equivalent.\n5: medium effect.\n10: maximum effect.\n\nThe 0% and 100% endpoints remain unchanged; this setting has no effect in Linear mode.",
    "傾斜模式僅支援左右搖桿輸出。": "Tilt mode supports stick output only.",
    "傾斜軸向無效。": "Invalid tilt axis.",
    "重設中立按鍵無效。": "Invalid recenter button.",
    "陀螺儀防晃按鍵無效。": "Invalid gyro freeze button.",
    "傾斜死區必須小於最大傾斜角。": "Tilt DZ must be below Max Tilt.",
    "最大傾斜角 必須介於 10 ～ 60。": "Max Tilt must be 10–60.",
    "傾斜死區 必須介於 0 ～ 5。": "Tilt DZ must be 0–5.",
    "傾斜平滑 ms 必須介於 0 ～ 150。": "Tilt smoothing must be 0–150 ms.",
    "陀螺儀搖桿感度 必須介於 0.1 ～ 10。": "Gyro stick sensitivity must be 0.1–10.",
    "陀螺儀滑鼠感度 必須介於 0.5 ～ 30。": "Gyro mouse sensitivity must be 0.5–30.",
    "陀螺儀 X 比例必須介於 0.1 ～ 2。": "Gyro X ratio must be 0.10–2.00.",
    "陀螺儀 Y 比例必須介於 0.1 ～ 2。": "Gyro Y ratio must be 0.10–2.00.",
    "陀螺儀死區 必須介於 0 ～ 5。": "Gyro DZ must be 0–5.",
    "陀螺儀平滑 ms 必須介於 0 ～ 100。": "Gyro smoothing must be 0–100 ms.",
    "加速度抑制 必須介於 0 ～ 100。": "Accel suppression must be 0–100.",
    "自適應死區 必須介於 0 ～ 100。": "Adaptive DZ must be 0–100.",
    "按鍵防晃 ms 必須介於 0 ～ 120。": "Button freeze must be 0–120 ms.",
    "按住：只有保持指定手把按鍵時啟用陀螺儀。\n\n切換：按一下啟用，再按一下關閉。\n\n啟動鍵原本的 XInput／鍵盤映射仍會保留。":
        "Hold: gyro is active only while the selected controller button is held.\n\nToggle: press once to enable and again to disable.\n\nThe button's original XInput/keyboard mapping is preserved.",
    "關閉：不產生任何陀螺儀映射輸出。\n\n按住：只有保持指定手把按鍵時啟用陀螺儀。\n\n切換：按一下啟用，再按一下關閉。\n\n啟動鍵原本的 XInput／鍵盤映射仍會保留。":
        "Off: no gyro-mapping output is produced.\n\nHold: gyro is active only while the selected controller button is held.\n\nToggle: press once to enable and again to disable.\n\nThe button's original XInput/keyboard mapping is preserved.",
    "關閉：不產生任何陀螺儀映射輸出。\n\n按住：選定按鍵符合任一／全部條件時啟用。\n\n切換：條件由未成立變成成立時切換一次。\n\n可選多顆按鍵；原本的 XInput／鍵盤映射仍會保留。":
        "Off: no gyro output.\n\nHold: active while the selected Any/All rule is satisfied.\n\nToggle: switches once when the rule changes from false to true.\n\nMultiple buttons are supported and their original mappings remain active.",    "回中：依陀螺儀角速度輸出，停止轉動便自動回中，適合瞄準。\n\n傾斜：以手把相對於啟用瞬間的傾斜角度控制搖桿，適合方向盤；僅支援左右搖桿輸出。\n\n自訂重設按鍵會專門用於重設中立，不再送出原本的遊戲映射。":
        "Center maps angular speed and recenters when rotation stops.\n\nTilt maps angle relative to activation and supports stick output only.\n\nThe custom recenter button is intercepted and no longer sends its game mapping.",
    "回中模式：陀螺儀角速度轉成搖桿偏移的倍率。\n僅用於回中模式。":
        "Center-mode multiplier from angular speed to stick deflection.",
    "傾斜到此角度時輸出滿值。\n數值越小，較小的傾斜就能達到滿輸出。":
        "Tilt angle that reaches full output.\nLower values reach full output with less tilt.",
    "每轉動一度對應的游標像素倍率。\n數值越高，游標移動越快。":
        "Cursor-pixel multiplier per degree of rotation.\nHigher values move the cursor faster.",
    "水平陀螺儀感度相對倍率。1.00 = 不改變。\n"
    "數值越高，左右轉動時的輸出越大。":
        "Relative horizontal gyro sensitivity. 1.00 = unchanged.\n"
        "Higher values give more output when turning left or right.",
    "垂直陀螺儀感度相對倍率。1.00 = 不改變。\n"
    "數值越高，上下轉動時的輸出越大。":
        "Relative vertical gyro sensitivity. 1.00 = unchanged.\n"
        "Higher values give more output when tilting up or down.",
    "以水平與垂直的合成角速度判斷死區，保留斜向轉動的方向。單位：度／秒。\n自適應功能會在明確轉動時縮小死區。\n數值越高，需要更明顯的轉動才會開始輸出。":
        "Uses the combined horizontal and vertical angular speed in degrees per second to preserve the direction of diagonal motion.\nAdaptive mode reduces the deadzone during intentional motion.\nHigher values require more intentional motion before output begins.",
    "補償遊戲內建搖桿死區；只作用於回中搖桿輸出，不改變實體搖桿。\n0 = 不補償；數值越高，越容易跨過遊戲內建的搖桿死區。":
        "Compensates for the game's built-in stick deadzone. Only affects Center stick gyro output and does not alter the physical stick.\n0 = no compensation; higher values cross the game's built-in deadzone more easily.",
    "忽略中立角度附近的小幅傾斜。單位：度。\n數值越高，中立附近越不容易誤觸。":
        "Ignores small tilt near neutral, in degrees.\nHigher values reduce accidental movement near neutral.",
    "回中模式的速度自適應平滑：慢速使用設定值，快速轉動會降至約 5 ms。\n0 = 關閉；數值越高，慢速瞄準越穩但反應越柔和。":
        "Speed-adaptive Center smoothing: uses the set value for slow aim and drops to about 5 ms during fast turns.\n0 = off; higher values steady slow aim but soften response.",
    "傾斜模式的時間制低通平滑。0 = 關閉。\n數值越高，傾斜輸出越平穩但反應越慢。":
        "Time-based Tilt smoothing. 0 = off.\nHigher values are steadier but respond more slowly.",
    "以實際時間計算的低通平滑。0 = 關閉。\n數值越高，輸出越平穩但延遲感越明顯。":
        "Time-based low-pass smoothing. 0 = off.\nHigher values are steadier but add more delay.",
    "九軸或傾斜軸補償快速轉動、震動時，降低加速度計對姿態的拉動。\n0 = 關閉；數值越高，快速移動時越不容易被加速度拉偏。":
        "Reduces accelerometer pull during fast motion or vibration in 9-axis and Tilt Axis Compensation modes.\n0 = off; higher values reduce accelerometer pull during fast motion.",
    "回中模式靜止時保留死區，明確轉動時自動縮小。\n0 = 固定死區；數值越高，明確轉動時死區縮小得越多。":
        "Keeps Center DZ at rest and reduces it during intentional motion.\n0 = fixed DZ; higher values reduce the deadzone more during intentional motion.",
    "設定額外按鍵按下或放開後的防晃時間。\n0 = 關閉；抑制突波可先試 20 ms。":
        "Sets how long gyro protection lasts after an extra button is pressed or released.\n0 = off. Try 20 ms for spike suppression.",
    "選擇射擊鍵等容易造成手把晃動的按鍵。\n只暫停陀螺儀，不會取消該按鍵原本的遊戲映射。":
        "Select a fire key or another button that tends to shake the controller.\nOnly gyro is frozen; the original game mapping remains active.",
    "可選多顆容易造成手把晃動的按鍵。\n任一按鍵按下或放開都會觸發防晃，原映射仍保留。":
        "Select multiple buttons that tend to shake the controller.\nPressing or releasing any selected button triggers gyro protection and preserves its original mapping.",
    "目前 ESP32 韌體的陀螺儀比例下限為 0.50。若要使用低於 0.50 的比例，請先更新韌體。":
        "This ESP32 firmware has a gyro ratio minimum of 0.50. Update the firmware to use a lower ratio.",
    "目前 ESP32 韌體不支援陀螺儀輸出補償，請先更新韌體。":
        "Update the ESP32 firmware to use gyro output compensation.",
    "目前 ESP32 韌體不支援「保留原本的速度上限」，請先更新韌體。":
        "Update the ESP32 firmware to keep the speed limit when compensating.",
    "目前 ESP32 韌體不支援陀螺儀突波抑制，請先更新韌體。":
        "The current ESP32 firmware does not support gyro spike suppression. Update the firmware first.",
    "只有搖桿模式選擇「映射為滑鼠」時生效。\n\n代表搖桿推到最外圈時每秒移動的游標像素數。\n設定範圍：100 ～ 3000；數值越高，游標移動越快。":
        "Used only when a stick mode is Mouse.\n\nPixels per second at full stick deflection.\nRange: 100–3000; higher values move the cursor faster.",
    "手把尚未連線":
        "Controller Not Connected",
    "感測器校正需要先連線手把。\n\n連接程式已在執行。請依連接程式視窗的提示喚醒或配對手把，手把連線後會自動繼續感測器校正。":
        "Sensor calibration needs a connected controller.\n\n"
        "The connector is already running. Wake or pair the controller as the connector window shows; "
        "sensor calibration continues by itself once the controller connects.",
    "感測器校正需要先連線手把。\n\n按下「確定」後會自動啟動連線並開啟連接程式視窗。請依視窗中的提示喚醒或配對手把，手把連線後會自動繼續感測器校正。":
        "Sensor calibration needs a connected controller.\n\n"
        "Select OK to start the connection and open the connector window. Wake or pair the controller as the window shows; "
        "sensor calibration continues by itself once the controller connects.",
    "等待手把連線...":
        "Waiting for controller...",
    "連接程式已結束，手把未連線。請重新開始感測器校正。":
        "The connector exited before the controller connected. Start sensor calibration again.",
    "連接程式已停止，手把未連線。請查看連接程式視窗中的訊息，排除問題後再重新開始感測器校正。":
        "The connector stopped before the controller connected. Read the message in the connector window, fix the problem, and start sensor calibration again.",
    "等待手把連線逾時。手把連線後請再選擇「感測器校正」。":
        "Timed out waiting for the controller. Once it connects, choose Sensor Calibration again.",
    "請先啟動連接程式並確認手把已連線。":
        "Start the connector and make sure the controller is connected first.",
    "連接程式沒有回覆重設指令，請確認程式仍在執行。":
        "The connector did not acknowledge the reset command. Confirm it is still running.",
    "已重設；若傾斜映射尚未啟用，將在下次啟用時取得中立角度。":
        "Reset accepted. If Tilt is inactive, neutral will be captured on the next activation.",
    "連接程式目前未使用傾斜模式。請先儲存設定並重新啟動連接程式。":
        "The connector is not running Tilt mode. Save settings and restart the connector first.",
    "請將手把平放在穩固且不會晃動的平面上。\n\n按下「確定」後請勿碰觸手把、按鍵或桌面，直到顯示校正完成。穩定採樣約需 1 秒；若偵測到移動，計時會重新開始。":
        "Place the controller flat on a firm, stable surface.\n\nAfter selecting OK, do not touch the controller, its buttons, or the desk until calibration completes. Stable sampling takes about one second; movement restarts the timer.",
    "請將手把平放在穩固且不會晃動的平面上。\n\n按下「確定」後請勿碰觸手把、按鍵或桌面，直到顯示校正完成。穩定採樣約需 5 秒；若偵測到移動，計時會重新開始。":
        "Place the controller flat on a firm, stable surface.\n\nAfter selecting OK, do not touch the controller, its buttons, or the desk until calibration completes. Stable sampling takes about five seconds; movement restarts the timer.",
    "三軸零點偏移已校正，並依目前這支控制器分開儲存。":
        "The three-axis zero bias was calibrated and saved for this controller.",
    "校正逾時。請確認手把保持連線並放在穩固平面後重試。":
        "Calibration timed out. Keep the controller connected on a stable surface and try again.",
    "校正期間手把已斷線，請重新連線後再試。":
        "The controller disconnected during calibration. Reconnect and try again.",
    "連接程式忙碌中，陀螺儀校正未開始，請稍後再試。":
        "The connector was busy, so gyro calibration did not start. Try again shortly.",
    "連接程式忙碌中，加速度計校正未開始，請稍後再試。":
        "The connector was busy, so accelerometer calibration did not start. Try again shortly.",
    "連接程式忙碌中，校正未開始；原有磁力計資料未被修改，請稍後再試。":
        "The connector was busy, so calibration did not start. Existing magnetometer data was not changed. "
        "Try again shortly.",
    "校正期間手把連線已變更。請確認手把後重新開始感測器校正。":
        "The controller connection changed during calibration. Check your controller and restart sensor calibration.",
    "無法確認手把連線。請確認手把後重新開始感測器校正。":
        "The controller connection could not be verified. Check your controller and restart sensor calibration.",
    "陀螺儀校正已完成並儲存。加速度計沿用原有資料，磁力計也沿用原有資料。":
        "Gyro calibration was saved. The accelerometer and magnetometer keep their existing calibration data.",
    "校正完成，但無法安全寫入 config.ini。":
        "Calibration completed, but config.ini could not be written safely.",
    "校正已儲存。請重新連線以套用新校正。":
        "Calibration was saved. Reconnect the controller to apply it.",
    "三軸數值變動過大。請勿碰觸手把或桌面後重試。":
        "The three-axis readings varied too much. Do not touch the controller or desk, then try again.",
    "持續偵測到移動，無法取得一秒穩定資料。":
        "Movement continued, so one second of stable data could not be collected.",
    "陀螺儀校正未完成。": "Gyro calibration did not complete.",
    "陀螺儀零偏已完成並儲存。\n\n請先遠離喇叭、磁鐵、大型金屬與通電設備。按下「確定」後，拿起手把並持續做立體 8 字翻轉：左右、前後及上下三個方向都要轉到。\n請至少讓 CMD 的磁力 3D 覆蓋達到 18/26。\n\n約需 8～30 秒。若取消，已完成的陀螺儀校正仍會保留，原有磁力計資料不會被修改。":
        "Gyro bias is complete and saved.\n\nMove away from speakers, magnets, large metal objects, and powered equipment. Select OK, then pick up the controller and continuously tumble it in a 3D figure-eight, covering left/right, forward/back, and up/down orientations.\nReach at least 18/26 Mag 3D coverage in CMD.\n\nThis takes about 8–30 seconds. If canceled, the gyro calibration remains saved and existing magnetometer data is unchanged.",
    "陀螺儀零偏已儲存；磁力計校正已略過，原資料保持不變。":
        "Gyro bias was saved. Magnetometer calibration was skipped and its existing data is unchanged.",
    "磁力計校正逾時。原有磁力計資料未被修改，請遠離磁性物體後重試。":
        "Magnetometer calibration timed out. Existing data was not changed. Move away from magnetic objects and try again.",
    "陀螺儀零偏與磁力計三軸偏移／縮放已依目前這支手把分開儲存，並已立即重設姿態融合；不需要重新連線。":
        "Gyro bias and three-axis magnetometer offset/scale were saved for this controller. Sensor fusion was reset immediately; reconnecting is not required.",
    "校正期間手把已斷線；原有磁力計資料未被修改。":
        "The controller disconnected during calibration. Existing magnetometer data was not changed.",
    "磁力方向覆蓋不足（至少 18/26）。請讓手把各面都朝向不同方向，完整做立體 8 字翻轉後重試；原有資料未被修改。":
        "Magnetic orientation coverage was insufficient (minimum 18/26). Point every face of the controller in different directions while making a full 3D figure-eight, then try again. Existing data was not changed.",
    "偵測到磁場形狀嚴重失真。請遠離喇叭、磁鐵、金屬桌架或通電設備後重試；原有資料未被修改。":
        "The magnetic field was severely distorted. Move away from speakers, magnets, metal desk frames, or powered equipment and try again. Existing data was not changed.",
    "磁力計校正未完成。": "Magnetometer calibration did not complete.",
    "靜止陀螺儀校正未完成。": "Stationary gyro calibration did not complete.",
    "陀螺儀與加速度計校正已完成並儲存。\n\n請先遠離喇叭、磁鐵、大型金屬與通電設備。按下「確定」後，拿起手把並持續做立體 8 字翻轉：左右、前後及上下三個方向都要轉到。\n請至少讓 CMD 的磁力 3D 覆蓋達到 18/26。\n\n約需 12～30 秒。若取消，已完成的其他校正仍會保留，原有磁力計資料不會被修改。":
        "Gyro and accelerometer calibration are complete and saved.\n\nMove away from speakers, magnets, large metal objects, and powered equipment. Select OK, then continuously tumble the controller in a 3D figure-eight through left/right, forward/back, and up/down orientations.\nReach at least 18/26 Mag 3D coverage in CMD.\n\nThis takes about 12–30 seconds. If canceled, completed calibrations remain saved and existing magnetometer data is unchanged.",
    # The same prompt when the accelerometer step was skipped.
    "陀螺儀校正已完成；加速度計沿用原有資料。\n\n請先遠離喇叭、磁鐵、大型金屬與通電設備。按下「確定」後，拿起手把並持續做立體 8 字翻轉：左右、前後及上下三個方向都要轉到。\n請至少讓 CMD 的磁力 3D 覆蓋達到 18/26。\n\n約需 12～30 秒。若取消，已完成的其他校正仍會保留，原有磁力計資料不會被修改。":
        "Gyro calibration is complete; existing accelerometer data was retained.\n\nMove away from speakers, magnets, large metal objects, and powered equipment. Select OK, then continuously tumble the controller in a 3D figure-eight through left/right, forward/back, and up/down orientations.\nReach at least 18/26 Mag 3D coverage in CMD.\n\nThis takes about 12–30 seconds. If canceled, completed calibrations remain saved and existing magnetometer data is unchanged.",
    "陀螺儀與加速度計校正已儲存；磁力計校正已略過，原資料保持不變。":
        "Gyro and accelerometer calibration were saved. Magnetometer calibration was skipped and existing data is unchanged.",
    "樣本無法形成有效的三維磁場橢球。請完整翻轉所有方向後重試。":
        "The samples did not form a valid 3D magnetic ellipsoid. Cover every orientation and try again.",
    "磁場變化不穩定或離群值過多，請更換位置後重試。":
        "The magnetic field was unstable or contained too many outliers. Move to another location and try again.",
    "磁力計橢球擬合殘差過大，請更換位置並完整翻轉後重試。":
        "The magnetic ellipsoid fit residual was too high. Move to another location, cover all orientations, and try again.",
    "加速度計姿勢採樣逾時。請保持手把完全靜止後重試。":
        "Accelerometer pose sampling timed out. Keep the controller completely still and try again.",
    "校正期間手把已斷線。": "The controller disconnected during calibration.",
    "加速度計校正完成，但無法安全寫入 config.ini。":
        "Accelerometer calibration completed, but config.ini could not be written safely.",
    "採樣期間手把晃動過大，請固定後重試。":
        "The controller moved too much during sampling. Stabilize it and try again.",
    "持續偵測到移動，無法取得穩定加速度資料。":
        "Movement continued, so stable accelerometer data could not be collected.",
    "加速度計校正未完成。": "Accelerometer calibration did not complete.",
    "接下來校正加速度計，約需 18～40 秒。\n\n請非常緩慢地讓手把朝向所有方向，並每隔一小段角度停住約半秒。不要快速甩動；程式只會收集低角速度、接近 1g 且方向不重複的樣本。\n\n務必包含正面、背面、左右側、USB 端及握把端，並加入一些斜向姿勢；至少讓 CMD 的加速 3D 覆蓋達到 14/26。若取消，會保留原有資料並直接進入磁力計校正。":
        "Accelerometer calibration takes about 18–40 seconds.\n\nVery slowly orient the controller in every direction, pausing for about half a second after each small angle. Do not swing it quickly; only low-angular-speed, near-1g, non-duplicate directions are collected.\n\nInclude the front, back, both sides, USB edge, grip edge, and several diagonal poses; reach at least 14/26 Accel 3D coverage in CMD. If canceled, existing data is retained and magnetometer calibration starts next.",
    "加速度計多姿態採樣逾時，請更慢地涵蓋所有方向後重試。":
        "Multi-pose accelerometer sampling timed out. Move more slowly through every orientation and try again.",
    "加速度計方向覆蓋不足（至少 14/26），請包含六個主要方向及更多斜向姿勢。":
        "Accelerometer coverage was insufficient (minimum 14/26). Include all six principal directions and more diagonal poses.",
    "加速度資料失真過大，請避免快速移動並重新校正。":
        "Accelerometer distortion was excessive. Avoid fast motion and calibrate again.",
    "重力橢球殘差過大，請放慢動作並在更多方向短暫停住。":
        "Gravity ellipsoid residual was too high. Move more slowly and pause briefly in more orientations.",
    "有效重力樣本不足或離群值過多，請放慢動作後重試。":
        "There were too few valid gravity samples or too many outliers. Move more slowly and try again.",
    "混合比例 必須介於 0 ～ 1。": "Mix ratio must be 0–1.",
    "音訊強度 必須介於 0 ～ 1。": "Audio strength must be 0–1.",
    "低頻反應 必須介於 0 ～ 2。": "LF response must be 0–2.",
    "高頻反應 必須介於 0 ～ 2。": "HF response must be 0–2.",
    "噪音閘 必須介於 0 ～ 0.25。": "Noise gate must be 0–0.25.",
    "分頻 Hz 必須介於 40 ～ 1000。": "Crossover must be 40–1000 Hz.",
    "啟動 ms 必須介於 1 ～ 500。": "Attack must be 1–500 ms.",
    "釋放 ms 必須介於 5 ～ 2000。": "Release must be 5–2000 ms.",
    "遊戲：只輸出遊戲原生震動。\n\n音訊：只將 Windows 預設輸出裝置的聲音轉成震動。\n\n混合：以柔和飽和方式合併遊戲與音訊震動，避免直接相加造成削波。\n\n來源：選擇哪些程式的聲音會產生音訊震動，預設全部。取消勾選的程式照常播放聲音，只是不會震動。依程式選擇需要 Windows 11，較舊的 Windows 會使用全部聲音。":
        "Game: use only native game rumble.\n\nAudio: convert the Windows default output into rumble.\n\nMix: softly combine game and audio rumble without hard clipping.\n\nApps: choose which applications' sound makes audio rumble; all by default. An application you turn off still plays its sound, it just does not rumble. Picking applications needs Windows 11; older versions of Windows use all sound.",
    "來源：全部 ▼": "Apps: All ▼",
    "來源：排除 {count} ▼": "Apps: {count} off ▼",
    "聲音來源": "Sound Sources",
    "勾選的程式會產生音訊震動。取消勾選的程式照常播放聲音，只是不會震動。之後才開始播放的程式預設會一起震動。":
        "Checked applications make audio rumble. An unchecked application still plays its sound, it just does not rumble. Applications that start playing later rumble by default.",
    "這個 Windows 版本不支援依程式選擇聲音來源（需要 Windows 11），目前會聽全部聲音。":
        "This version of Windows cannot pick sound sources by application (Windows 11 is needed), so all sound is used.",
    "全部": "All",
    "（播放中）": " (playing)",
    "目前沒有程式在播放聲音。": "No application is playing sound right now.",
    "遊戲 ←→ 音訊的混合比例。0.00 = 全部遊戲，1.00 = 全部音訊。":
        "Game-to-audio mix ratio. 0.00 = game only; 1.00 = audio only.",
    "只在「混合」模式生效。\n\n0.00 = 只保留遊戲原生震動\n數值越高，音訊震動所占比例越多\n1.00 = 只保留音訊震動\n\n這個項目控制兩種來源的比例；音訊本身的靈敏度請用「音訊強度」調整。":
        "Used only in Mix mode.\n\n0.00 = native game rumble only\nHigher values give audio rumble a larger share\n1.00 = audio rumble only\n\nThis controls source balance. Use Audio Strength to adjust audio sensitivity.",
    "讓 HD Rumble 的頻率跟著聲音的音色與動態移動，只影響音訊震動。\n\n0.00 = 關閉（固定使用進階震動的 LF／HF 頻率）\n提高：短促的擊打讓頻率往上（較清脆）；聲音衰減或比周圍小聲時往下（較低沉）；低沉的聲音往下（顆粒感更明顯），明亮的聲音往上（較滑順）\n連續的節拍（例如每拍都彈的 bass、鼓點）會讓頻率穩住，不會每一下都跳\n最多能移動多遠由「頻率範圍」決定，1.00 會用滿；頻率不會低於 190 Hz 或高於 350 Hz。\n建議：想要更有質感的變化時試 0.50 ～ 0.80。":
        "Lets the HD Rumble frequencies follow the tone and movement of the sound. Affects audio rumble only.\n\n0.00 = off (uses the fixed LF/HF frequencies from Advanced Rumble)\nHigher: sharp hits raise the frequency (crisper); decaying sound, or sound quieter than its surroundings, lowers it (deeper); deeper sounds lower it (grainier) and brighter sounds raise it (smoother)\nA steady run of hits, such as a bass line or a drum pattern, holds the frequency steady instead of moving it on every hit\nHow far it can move is set by Frequency Range, and 1.00 uses all of it; frequencies never go below 190 Hz or above 350 Hz.\nSuggested: try 0.50–0.80 for more textured variation.",
    "讓中小音量的聲音震得更明顯，只影響音訊震動。\n\n0.00 = 不增強（原本的手感）\n提高：細小的聲音更容易感覺到；最大強度不變，噪音閘附近的背景聲也不會被放大\n建議：從 0.10 開始，覺得太雜就調低。":
        "Makes quieter sounds easier to feel. Affects audio rumble only.\n\n0.00 = no boost (the original feel)\nHigher: small sounds become easier to feel; maximum strength is unchanged, and background sound near the noise gate is not amplified\nSuggested: start at 0.10 and lower it if rumble feels busy.",
    "只在「混合」模式生效。\n\n0.00 = 只保留遊戲原生震動\n0.00 ～ 0.50：遊戲震動維持完整強度，音訊震動依比例加入\n0.50 ～ 1.00：音訊比例繼續增加，遊戲震動逐步減弱\n1.00 = 只保留音訊震動":
        "Used only in Mix mode.\n\n0.00 = native game rumble only\n0.00–0.50: game rumble stays at full strength while audio is added in proportion\n0.50–1.00: audio keeps growing while game rumble fades out\n1.00 = audio rumble only",
    "音訊轉震動的總強度。設定範圍：0.00 ～ 1.00。":
        "Overall audio-to-rumble strength. Range: 0.00–1.00.",
    "控制音訊轉換成震動前的總靈敏度。\n\n降低：整體音訊震動較弱\n提高：較小的聲音也會產生明顯震動\n聲音一出現就太強：降低此值\n只有很大的聲音才有反應：提高此值\n\n此項與混合比例不同；即使混合比例不變，也能單獨控制音訊震動的強弱。":
        "Controls overall audio-to-rumble sensitivity.\n\nLower: weaker overall audio rumble\nHigher: smaller sounds produce more rumble\nToo strong as soon as sound begins: lower it\nOnly loud sounds respond: raise it\n\nUnlike Mix Ratio, this independently adjusts the audio path's strength.",
    "控制音訊轉換成震動前的總靈敏度。\n\n降低：整體音訊震動較弱\n提高：較小的聲音也會產生明顯震動":
        "Controls overall audio-to-rumble sensitivity.\n\nLower: weaker overall audio rumble\nHigher: smaller sounds produce more rumble",
    "低頻音訊轉 LF 震動的倍率。設定範圍：0.00 ～ 2.00。":
        "Low-frequency audio to LF-rumble gain. Range: 0.00–2.00.",
    "調整低音、爆炸與引擎聲轉成 LF 震動的倍率。\n\n降低：減少此頻段的震動\n提高：加強此頻段的震動\n低音震動太重：降低此值\n爆炸感不足：提高此值":
        "Adjusts bass, explosions, and engine sounds converted to LF rumble.\n\nLower: reduce rumble from this band\nHigher: increase rumble from this band\nBass feels too heavy: lower it\nExplosions feel weak: raise it",
    "高頻音訊轉 HF 震動的倍率。設定範圍：0.00 ～ 2.00。":
        "High-frequency audio to HF-rumble gain. Range: 0.00–2.00.",
    "調整槍聲、碰撞、金屬聲及較尖銳聲音轉成 HF 震動的倍率。\n\n1.00 = 不額外放大或縮小\n持續出現細碎震動：降低此值\n短促細節不足：提高此值":
        "Adjusts gunshots, impacts, metallic sounds, and sharper audio converted to HF rumble.\n\n1.00 = no extra boost or reduction\nContinuous fine buzzing: lower it\nShort details feel weak: raise it",
    "低於此 RMS 強度的背景聲不產生震動。設定範圍：0.000 ～ 0.250。":
        "Background audio below this RMS level produces no rumble. Range: 0.000–0.250.",
    "低於此音量的背景聲不會產生震動。\n\n提高：過濾更多背景聲\n降低：較小的聲音也能觸發震動\n安靜時仍持續細震：提高此值\n較小的音效沒有反應：降低此值":
        "Background audio below this level produces no rumble.\n\nHigher: filter more background sound\nLower: smaller sounds can trigger rumble\nFine buzzing during quiet parts: raise it\nSmall effects do not respond: lower it",
    "低於此音量的背景聲不會產生震動。\n\n提高：過濾更多背景聲\n降低：較小的聲音也能觸發震動":
        "Background audio below this level produces no rumble.\n\nHigher: filter more background sound\nLower: smaller sounds can trigger rumble",
    "低頻與高頻震動的分界頻率。設定範圍：40 ～ 1000 Hz。":
        "LF/HF rumble crossover frequency. Range: 40–1000 Hz.",
    "決定哪些聲音分配到 LF 或 HF 震動。\n\n提高：更多聲音分配到 LF\n降低：更多聲音分配到 HF\n提高：更多聲音分配到 LF\n降低：更多聲音分配到 HF":
        "Determines which audio is routed to LF or HF rumble.\n\nHigher: route more audio to LF\nLower: route more audio to HF\nHigher: more audio goes to LF\nLower: more audio goes to HF",
    "震動追上音訊的速度。設定範圍：1 ～ 500 ms。":
        "How quickly rumble follows rising audio. Range: 1–500 ms.",
    "聲音出現後，震動升起所需的反應時間。\n\n降低：反應更快、更銳利\n提高：較平順，但可能弱化短促音效\n建議：一般用途 3 ～ 6 ms；節奏用途 1 ～ 3 ms。\n拉桿在常用低延遲區較密，之後逐步加大間距。":
        "Time for rumble to rise after sound begins.\n\nLower: faster and sharper\nHigher: smoother, but may weaken short effects\nRecommended: 3–6 ms for general use; 1–3 ms for rhythm use.\nThe slider is denser in the commonly used low-latency range, then increases in wider steps.",
    "聲音停止後震動衰減的速度。設定範圍：5 ～ 2000 ms。":
        "How quickly rumble fades after audio stops. Range: 5–2000 ms.",
    "只平滑音訊分析結果的下降速度。\n\n降低：停止更乾脆\n提高：下降更平順，但會拖得較久。\n建議：節奏用途 35 ～ 75 ms；一般用途 100 ～ 150 ms。\n拉桿採非線性刻度，例如 5 → 10 → 20 → 35 ms。":
        "Smooths only the falling audio-analysis envelope.\n\nLower: stops more cleanly\nHigher: falls more smoothly but lingers longer.\nRecommended: 35–75 ms for rhythm use; 100–150 ms for general use.\nThe slider uses a nonlinear scale, for example 5 → 10 → 20 → 35 ms.",
    "只調整音訊轉震動前的六個頻段。\n\n第五、六段分別控制 2000 ～ 4000 Hz 與 4000 ～ 8000 Hz，可用來降低人聲摩擦感或高頻提示音。\n1.00 = 原始增益；不影響純遊戲震動。":
        "Adjusts six bands before audio is converted to rumble.\n\nBands five and six control 2000–4000 Hz and 4000–8000 Hz, useful for reducing vocal friction or high-frequency notification sounds.\n1.00 = neutral gain; game-only rumble is unaffected.",

    "六個控制點的實際頻率範圍：\n\n低：20 ～ 120 Hz\n低中：120 ～ 300 Hz\n中：300 ～ 700 Hz\n中高：700 ～ 2000 Hz\n高：2000 ～ 4000 Hz\n極高：4000 ～ 8000 Hz\n\n拖曳控制點調整增益；雙擊控制點可還原該頻段預設。":
        "Frequency ranges for the six control points:\n\nLow: 20–120 Hz\nLow-mid: 120–300 Hz\nMid: 300–700 Hz\nHigh-mid: 700–2000 Hz\nHigh: 2000–4000 Hz\nUltra-high: 4000–8000 Hz\n\nDrag a point to adjust gain; double-click it to restore that band's default.",
    "看電影、聽音樂時，讓講話和歌聲不再一直震動，只影響音訊震動。\n\n0.00 = 關閉（原本的手感）\n提高：辨識到人聲時，壓低左右聲道正中央、人聲所在頻段的震動；擺在兩側的樂器與低音照常震動\n爆炸、槍聲、拳腳、刀劍等撞擊聲不會被壓低，疊在對白上時也會照常震動。\n單聲道的聲音沒有左右之分，中央的樂器會跟著人聲一起被壓低。\n建議：看電影 0.80 ～ 1.00；聽音樂覺得歌聲的震動不自然時從 0.50 開始，不夠再提高。":
        "Stops dialogue and singing from rumbling constantly in films and music. Affects audio rumble only.\n\n0.00 = off (the original feel)\nHigher: when a voice is recognized, rumble from the center of the stereo image in the bands the voice occupies is cut; instruments panned to the sides and the bass keep their rumble\nExplosions, gunshots, punches, blades and other impacts are not cut, even when they land over dialogue.\nMono sound has no sides, so instruments in the center are cut along with the voice.\nSuggested: 0.80–1.00 for films; for music, start at 0.50 when sung vocals rumble unnaturally and raise it only if needed.",
    "中高頻出現急促的起音時，加一下短促的 HF 震動，即使它比低音小聲很多。只影響音訊震動。\n\n0.00 = 關閉（原本的手感）\n提高：刷弦、撥弦、鼓點這類 20 ms 內就響起的聲音，每一下會讓 HF 跳一下；數值就是每一下的強度，也會跟著音量和「強度」變化\n長音漸強、顫音、旋律換音不會觸發；管樂每句的第一個音可能會跳一下。低音的 LF 震動不受影響。\n想讓長音也有輕輕麻麻的感覺，請提高六頻段的 H-Mid、High。\n建議：聽音樂 0.40 左右（0.25 ～ 0.75）。":
        "Adds a short HF pulse on each sharp attack in the mid and high bands, even when it is much quieter than the bass. Affects audio rumble only.\n\n0.00 = off (the original feel)\nHigher: sounds that start within 20 ms, such as strums, plucks and drums, each make HF pulse once; the value is the strength of each pulse, and it also follows the volume and Strength\nSwelling held notes, vibrato and note changes in a melody do not trigger it; the first note of a wind phrase may. LF rumble from the bass is unchanged.\nFor a light buzz on held notes too, raise the H-Mid and High bands.\nSuggested: about 0.40 for music (0.25–0.75).",
    "六頻段與 LF／HF 重心完整說明\n\n圖表標籤與頻率對照：\nLow：20 ～ 120 Hz（低沉衝擊與重低音）\nL-Mid：120 ～ 300 Hz（低頻厚度）\nMid：300 ～ 700 Hz（中低頻細節）\nH-Mid：700 ～ 2000 Hz（中高頻細節）\nHigh：2000 ～ 4000 Hz（高頻摩擦與人聲邊緣）\nUltra：4000 ～ 8000 Hz（尖銳提示音與極高頻細節）\n\n拖曳控制點調整增益；雙擊控制點還原該頻段預設。\n滑鼠移到頻段上滾動滾輪也能調整：每格 0.05，按住 Shift 為 0.01。\n1.00 代表原始增益。\n\nLF／HF 重心只改變中間頻段的輸出分配，不改變六段增益：\n-1.00 偏向 LF；0.00 平衡；+1.00 偏向 HF。\n建議先在 -0.15 ～ +0.15 內調整。\n\n本區只影響音訊與混合模式，不影響純遊戲震動。":
        "Complete 6-band and LF/HF balance guide\n\nChart labels and frequency ranges:\nLow: 20–120 Hz (deep impacts and sub-bass)\nL-Mid: 120–300 Hz (low-frequency body)\nMid: 300–700 Hz (low-mid detail)\nH-Mid: 700–2000 Hz (high-mid detail)\nHigh: 2000–4000 Hz (friction and vocal edges)\nUltra: 4000–8000 Hz (sharp alerts and ultra-high detail)\n\nDrag a point to adjust gain; double-click it to reset that band. With the pointer over a band, the mouse wheel also adjusts it: 0.05 a notch, 0.01 while holding Shift. 1.00 is neutral gain.\n\nLF/HF Balance changes only the routing of middle bands, not the six gains:\n-1.00 favors LF; 0.00 is balanced; +1.00 favors HF.\nStart within -0.15 to +0.15.\n\nThis section affects only Audio and Mix modes, not game-only rumble.",
    "餘震是震動訊號減弱或停止時，暫時保留一部分剛才的震動，再依「衰減 ms」逐漸降到 0，讓停止感較柔和。\n\n0.00 = 關閉，立即跟隨原始訊號\n0.50 = 保留約一半的下降落差\n1.00 = 完整保留後再逐漸衰減\n\n套用於遊戲與音訊混合後的最終輸出；不會產生新的重複震動。":
        "Tail temporarily retains part of the previous rumble when the signal falls or stops, then fades it to zero according to Decay ms for a softer stop.\n\n0.00 = off; follow the source immediately\n0.50 = retain about half of the drop\n1.00 = retain the full drop, then fade\n\nApplied after game and audio rumble are mixed; it does not create repeated vibration pulses.",
    "控制餘震逐漸消失的時間。\n\n只在餘震強度大於 0 時生效；數值越高，震動消失得越慢。\n建議：100 ～ 225 ms；拉桿在常用區較密，之後逐步加大間距。":
        "Controls how long the final tail takes to fade.\n\nActive only when Tail is above 0; higher values fade more slowly.\nRecommended: 100–225 ms. The slider is denser in the common range, then increases in wider steps.",
    "方向邊界兩側不觸發按鍵的角度範圍。\n\n設定範圍：0 ～ 20°；建議 3 ～ 8°。\n提高可減少方向交界處誤觸，但會增加沒有方向輸出的區域。":
        "Angular range on both sides of a direction boundary where no key is triggered.\n\nRange: 0–20°; recommended: 3–8°.\nHigher values reduce accidental activation near boundaries but enlarge the area with no directional output.",
    "搖桿超過此行程比例後，才會觸發方向按鍵。\n\n設定範圍：0.10 ～ 1.00；建議 0.55 ～ 0.70。\n觸發值必須至少比放開值高 0.03。":
        "The direction key is triggered only after the stick exceeds this travel ratio.\n\nRange: 0.10–1.00; recommended: 0.55–0.70.\nTrigger must be at least 0.03 higher than Release.",
    "方向按鍵觸發後，搖桿回到此行程比例以下時放開。\n\n設定範圍：0.00 ～ 0.97；建議 0.45 ～ 0.60。\n必須至少比觸發值低 0.03，避免在邊界反覆切換。":
        "After a direction key is triggered, it is released when the stick falls below this travel ratio.\n\nRange: 0.00–0.97; recommended: 0.45–0.60.\nIt must be at least 0.03 below Trigger to prevent rapid toggling at the boundary.",
    "控制搖桿映射為滑鼠或滾輪時的移動速度。\n\n設定範圍：100 ～ 3000，步進 50。\n數值越高，游標或滾動速度越快。":
        "Controls movement speed when the stick is mapped to a mouse or wheel.\n\nRange: 100–3000, step 50.\nHigher values move the pointer or scroll faster.",
    "忽略搖桿中心附近的微小輸入，避免游標自行漂移。\n\n設定範圍：0.00 ～ 0.30，步進 0.01；建議 0.03 ～ 0.08。\n數值越高，開始移動所需的搖桿行程越大。":
        "Ignores small inputs near the stick center to prevent pointer drift.\n\nRange: 0.00–0.30, step 0.01; recommended: 0.03–0.08.\nHigher values require more stick travel before movement begins.",
    "聲音減弱後，震動完全消退所需的時間。\n\n降低：停止更乾脆\n提高：震動更平滑，但會拖尾":
        "Time for rumble to fade after sound falls.\n\nLower: stops more cleanly\nHigher: smoother, but lingers",
    "設定需先儲存，再重新啟動連接程式才會生效；擷取的是 Windows 預設輸出裝置的所有聲音。\n若安靜時仍細震，先提高噪音閘；整體太強則降低音訊強度。":
        "Save and restart the connector to apply changes. Capture includes all audio from the Windows default output device.\nIf quiet parts still buzz, raise Noise Gate. If everything is too strong, lower Audio Strength.",
    "\n\n即將開始刷入韌體。": "\n\nFirmware flashing will now begin.",
    "已偵測到刷機連接埠：": "Flash port found: ",
    "找不到以下檔案：\n\n": "The following files were not found:\n\n",
    "無法啟動校正程序：\n": "Could not start calibration:\n",
    "無法啟動連接程式：\n": "Could not start connector:\n",
    "無法啟動韌體刷入程序：\n": "Could not start firmware flasher:\n",
    "無法安全寫入 config.ini。\n\n錯誤資訊：": "Could not safely write config.ini.\n\nDetails: ",
    # Errors raised by the profile, import, mapping and ESP32 modules.
    "方案名稱不可空白。": "The profile name cannot be blank.",
    "方案名稱不可超過 64 個字元。": "The profile name cannot exceed 64 characters.",
    "方案名稱不可使用句點結尾。": "The profile name cannot end with a period.",
    "方案名稱不可包含 < > : \" / \\ | ? *。":
        "The profile name cannot contain < > : \" / \\ | ? *.",
    "System Default 是唯讀方案，不能覆寫。":
        "System Default is read-only and cannot be overwritten.",
    "System Default 是唯讀方案，不能重新命名。":
        "System Default is read-only and cannot be renamed.",
    "System Default 是唯讀方案，不能還原。":
        "System Default is read-only and cannot be restored to an earlier version.",
    "System Default 是保留名稱。": "System Default is a reserved name.",
    "找不到有效的 S2P-XInput-Lite 設定資料。請選擇 S2P-XInput-Lite 的程式根目錄。":
        "No valid S2P-XInput-Lite settings were found. Select the S2P-XInput-Lite program folder.",
    "舊版映射層資料無法驗證。": "The older mapping-layer data could not be validated.",
    "映射層資料無法驗證。": "The mapping-layer data could not be validated.",
    "不支援的搖桿側別": "Unsupported stick side",
    "不是鍵盤映射": "Not a keyboard mapping",
    "不是手把組合": "Not a gamepad combo",
    "未命名映射層": "Unnamed layer",
    "陀螺儀映射": "Gyro mapping",
    "陀螺儀滑鼠": "Gyro mouse",
    "陀螺儀啟用按鍵": "Gyro activation buttons",
    "按鍵 Windows 輸出": "Windows output on a button",
    "搖桿 Windows 輸出": "Windows output on a stick",
    "映射層數量": "Number of mapping layers",
    "映射層啟用按鍵": "Layer activation buttons",
    "映射層 Windows 輸出": "Windows output in a mapping layer",
    "映射層方向輸出": "Stick-direction output in a mapping layer",
    "Standalone schema 1 尚未執行陀螺儀映射。":
        "Standalone schema 1 does not run gyro mapping.",
    "ESP32 不支援 Windows 滑鼠輸出；請改為左或右搖桿。":
        "The ESP32 cannot send Windows mouse output. Use the left or right stick instead.",
    "ESP32 回應逾時。": "The ESP32 did not respond in time.",
    "ESP32 提交後的設定長度或 CRC 不一致。":
        "The settings length or CRC on the ESP32 does not match what was written.",
    "ESP32 設定分段位置不一致。":
        "The ESP32 reported a different position while receiving the settings.",
    "ESP32 不支援目前的設定格式版本。":
        "The ESP32 does not support this settings format version.",
    "目前 ESP32 韌體不支援獨立模式設定寫入。":
        "The current ESP32 firmware cannot store standalone settings.",
    "目前 ESP32 韌體只能儲存設定，不能完整套用；請先更新獨立模式韌體。":
        "The current ESP32 firmware can store settings but not fully apply them. Update the firmware first.",
    "目前 ESP32 韌體不支援手把組合鍵，請先更新韌體。":
        "The current ESP32 firmware does not support gamepad combos. Update the firmware first.",
    "目前 ESP32 韌體不支援手機 USB HID 模式，請先更新韌體。":
        "The current ESP32 firmware does not support Mobile USB HID mode. Update the firmware first.",
    "目前 ESP32 韌體不支援獨立 USB 手把模式。":
        "The current ESP32 firmware does not support standalone USB gamepad mode.",
    # Effective mappings shown by Gamepad Test.
    "滑鼠左鍵": "Mouse Left",
    "滑鼠右鍵": "Mouse Right",
    "滑鼠中鍵": "Mouse Middle",
    "滑鼠滾輪 ↑": "Wheel ↑",
    "滑鼠滾輪 ↓": "Wheel ↓",
    "滑鼠移動": "Mouse Move",
    "滑鼠滾輪（線性）": "Wheel (Linear)",
    "XInput LT（線性）": "XInput LT (Linear)",
    "XInput RT（線性）": "XInput RT (Linear)",
}


PHRASES = (
    # Errors from audio_sources, printed after a translated prefix.
    ("列出聲音來源逾時", "listing the sound sources timed out"),
    ("Windows 沒有傳回程式清單", "Windows returned no process list"),
    ("<空白>", "<blank>"),
    ("主要映射", "Main Mapping"),
    ("左搖桿", "Left Stick"),
    ("右搖桿", "Right Stick"),
    ("控制器按鍵來源不可空白", "Controller button source cannot be blank"),
    ("不支援的控制器按鍵來源", "Unsupported controller button source"),
    ("搖桿設定欄位不可空白", "Stick setting field cannot be blank"),
    ("不支援的搖桿設定欄位", "Unsupported stick setting field"),
    ("搖桿模式不可空白", "Stick mode cannot be blank"),
    ("不支援或方向接反的搖桿模式", "Unsupported or side-reversed stick mode"),
    ("線性輸入方向不可空白", "Linear-input direction cannot be blank"),
    ("不支援的線性輸入方向", "Unsupported linear-input direction"),
    ("按鍵映射目標不可空白", "Button mapping target cannot be blank"),
    ("搖桿方向映射目標不可空白", "Stick-direction target cannot be blank"),
    ("不支援的按鍵映射目標", "Unsupported button mapping target"),
    ("不支援的搖桿方向映射目標", "Unsupported stick-direction mapping target"),
    ("CUSTOM_KEYBOARD 尚未完成輸入錄製", "CUSTOM_KEYBOARD recording is incomplete"),
    ("鍵盤按鍵不可空白", "Keyboard key cannot be blank"),
    ("鍵盤組合包含空白按鍵", "Keyboard combination contains a blank key"),
    ("不支援的鍵盤按鍵：", "Unsupported keyboard key: "),
    ("手把組合尚未完成選擇", "Gamepad combo has no buttons selected"),
    ("手把組合包含空白按鍵", "Gamepad combo contains a blank button"),
    ("不支援的手把組合按鍵：", "Unsupported gamepad combo button: "),
    ("手把組合不可重複同一個按鍵", "Gamepad combo cannot repeat a button"),
    ("手把組合須包含 2 到 4 個按鍵", "Gamepad combo needs 2 to 4 buttons"),
    ("按鍵映射資料類型不正確", "Button mapping data has an invalid type"),
    ("搖桿設定資料類型不正確", "Stick settings have an invalid type"),
    (
        "映射層檔案包含重複 ID；請刪除重複檔案或重新匯入，本次儲存已取消：",
        "Mapping-layer files contain duplicate IDs. Delete the duplicate files or import them again. Saving was canceled:",
    ),
    (
        "映射層資料夾已存在同名的非 S2P JSON；請改用其他名稱：",
        "The mapping-layer folder already contains a non-S2P JSON with the same name. Choose another layer name:",
    ),
    (
        "映射層資料夾包含無法解析的 JSON；為避免資料遺失，本次儲存已取消：",
        "The mapping-layer folder contains invalid JSON. Saving was canceled to prevent data loss:",
    ),
    ("USB 供電", "USB powered"),
    ("基本模式", "Basic mode"),
    ("九軸", "9-axis"),
    ("六軸", "6-axis"),
    ("USB 有線", "Wired USB"),
    ("無法送出磁力計校正指令：", "Could not send the magnetometer calibration command: "),
    ("無法送出加速度計校正指令：", "Could not send the accelerometer calibration command: "),
    ("無法送出校正指令：", "Could not send the calibration command: "),
    ("持續偵測到移動，無法取得五秒穩定資料。", "Continuous movement prevented five seconds of stable data collection."),
    ("陀螺儀與加速度計校正已完成並儲存。", "Gyro and accelerometer calibration are complete and saved."),
    ("陀螺儀校正已完成；加速度計沿用原有資料。", "Gyro calibration is complete; existing accelerometer data was retained."),
    ("請先遠離喇叭、磁鐵、大型金屬與通電設備。", "Move away from speakers, magnets, large metal objects, and powered equipment."),
    ("按下「確定」後，拿起手把並持續做立體 8 字翻轉：左右、前後及上下三個方向都要轉到。", "Select OK, then continuously tumble the controller in a 3D figure-eight through left/right, forward/back, and up/down orientations."),
    ("約需 12～30 秒。若取消，已完成的其他校正仍會保留，原有磁力計資料不會被修改。", "This takes about 12–30 seconds. If canceled, completed calibrations remain saved and existing magnetometer data is unchanged."),
    ("陀螺儀、多姿態加速度計與磁力計完整橢球校正已依目前這支手把分開儲存，", "Gyro, multi-pose accelerometer, and full magnetic ellipsoid calibration were saved for this controller, "),
    ("陀螺儀與磁力計完整橢球校正已儲存；加速度計沿用原有資料，", "Gyro and full magnetic ellipsoid calibration were saved; existing accelerometer data was retained, "),
    ("並已立即重設姿態融合；不需要重新連線。", "and sensor fusion was reset immediately; reconnecting is not required."),
    ("陀螺儀搖桿感度", "Gyro stick sensitivity"),
    ("陀螺儀滑鼠感度", "Gyro mouse sensitivity"),
    ("陀螺儀 X 比例", "Gyro X ratio"),
    ("陀螺儀 Y 比例", "Gyro Y ratio"),
    ("陀螺儀死區", "Gyro deadzone"),
    ("陀螺儀反死區", "Gyro anti-deadzone"),
    ("陀螺儀平滑 ms", "Gyro smoothing ms"),
    ("最大傾斜角", "Maximum tilt angle"),
    ("傾斜平滑 ms", "Tilt smoothing ms"),
    ("加速度抑制", "Acceleration suppression"),
    ("自適應死區", "Adaptive deadzone"),
    ("按鍵防晃 ms", "Button freeze ms"),
    (" 必須介於 ", " must be between "),
    ("處理控制器指令失敗：", "Controller command processing failed: "),
    ("音訊震動無法啟動：缺少 PyAudioWPatch；遊戲震動仍可正常使用。", "Audio haptics unavailable: PyAudioWPatch is missing; game rumble still works."),
    ("音訊震動已啟動：", "Audio haptics started: "),
    ("音訊震動擷取失敗：", "Audio haptics capture failed: "),
    ("ESP32 狀態連續三次無回應，判定橋接已中斷。", "ESP32 status missed three times; bridge disconnected."),
    ("無法配對：控制器尚未連線。", "Pairing failed: controller is not connected."),
    ("無法配對：尚未取得 ESP32 BLE MAC。", "Pairing failed: ESP32 BLE MAC is unavailable."),
    ("正在將控制器配對到 ESP32：", "Pairing controller with ESP32: "),
    ("ESP32 配對資料已送出。", "ESP32 pairing data sent."),
    ("控制器功能初始化完成（含陀螺儀）。", "Controller features initialized, including gyro."),
    ("控制器功能命令初始化完成，陀螺儀資料串流已啟用。", "Controller feature commands initialized; the gyro data stream is enabled."),
    ("控制器連線與基本輸入已準備完成。", "Controller connection and basic input are ready."),
    ("已送出 Player 1 LED 設定。", "Player 1 LED setting sent."),
    ("控制器初始化命令未收到回應：", "Controller initialization command timed out: "),
    ("控制器準備完成回呼錯誤：", "Controller-ready callback error: "),
    ("ESP32 已中斷連線。", "ESP32 disconnected."),
    ("正在重新搜尋控制器...", "Searching for controller again..."),
    ("ESP32 狀態連續三次未包含控制器通道。", "ESP32 status omitted the controller channel three times."),
    ("控制器斷線回呼錯誤：", "Controller-disconnected callback error: "),
    ("控制器 reconnect_mac：", "Controller reconnect_mac: "),
    ("無法解析", "unavailable"),
    ("目前 ESP32 BLE MAC：", "Current ESP32 BLE MAC: "),
    ("尚未取得 ESP32 BLE MAC，暫時使用一般連線模式。", "ESP32 BLE MAC is unavailable; using normal connection mode."),
    ("偵測到 SYNC 配對連線，開始寫入 ESP32 配對資料...", "SYNC pairing connection detected; writing ESP32 pairing data..."),
    ("控制器功能初始化失敗，陀螺儀資料可能無法使用。", "Controller feature initialization failed; gyro data may be unavailable."),
    ("控制器連線回呼錯誤：", "Controller-connected callback error: "),
    ("ESP32 連接錯誤：", "ESP32 connection error: "),
    ("無法取得 WinRT BLE 裝置，略過連線間隔最佳化。", "Could not obtain the WinRT BLE device; connection-interval optimization skipped."),
    ("目前 Windows/Bleak 不支援連線間隔最佳化。", "Connection-interval optimization is unavailable on this Windows/Bleak setup."),
    ("BLE 通知訂閱失敗，正在重試 ", "BLE notification subscription failed; retrying "),
    ("藍牙停止回呼錯誤：", "Bluetooth stop callback error: "),
    ("正在搜尋 Switch 2 Pro Controller...", "Searching for Switch 2 Pro Controller..."),
    ("已配對的手把請按任意按鍵喚醒；第一次配對請按住 SYNC。", "Press any button to wake a paired controller; hold SYNC for first-time pairing."),
    ("找不到 Switch 2 BLE Service。", "Switch 2 BLE service not found."),
    ("找不到 Switch 2 Pro Controller。", "Switch 2 Pro Controller not found."),
    ("正在使用 Windows 原生藍牙連線...", "Connecting through Windows native Bluetooth..."),
    ("Switch 2 Pro Controller BLE 連線已建立，正在初始化。", "Switch 2 Pro Controller BLE connected; initializing."),
    ("設定 BLE 高吞吐量參數失敗：", "Could not configure BLE high-throughput parameters: "),
    ("原生藍牙連線成功，輸入已啟動。", "Native Bluetooth connected; input is active."),
    ("Windows 藍牙已關閉。", "Windows Bluetooth is turned off."),
    ("請開啟藍牙後再重新進入原生藍牙模式。", "Turn on Bluetooth, then start native Bluetooth mode again."),
    ("BLE 在初始化期間中斷，Windows 已取消待處理操作。", "BLE disconnected during initialization; Windows canceled the pending operation."),
    ("這是可自動恢復的暫時斷線。", "This is a temporary disconnect and recovery will be attempted automatically."),
    ("原生藍牙連線失敗：", "Native Bluetooth connection failed: "),
    ("原生藍牙主流程錯誤：", "Native Bluetooth main-loop error: "),
    ("本機藍牙 MAC：", "Local Bluetooth MAC: "),
    ("無法取得本機藍牙 MAC：", "Could not obtain the local Bluetooth MAC: "),
    ("找到 Switch 2 Pro Controller：", "Switch 2 Pro Controller found: "),
    ("辨識為已配對手把，將直接重新連線。", "Paired controller detected; reconnecting directly."),
    ("辨識為第一次配對模式。", "First-time pairing mode detected."),
    ("尚未偵測到可連線的手把，搜尋中...", "No connectable controller detected yet; searching..."),
    ("正在將 Switch 2 Pro Controller 配對到這台電腦...", "Pairing Switch 2 Pro Controller with this PC..."),
    ("配對資料已寫入手把；之後按任意按鍵即可喚醒重連。", "Pairing data was written to the controller; press any button later to wake and reconnect."),
    ("正在準備控制器...", "Preparing controller..."),
    ("初始化命令失敗：", "Initialization command failed: "),
    ("控制器已準備完成，可以開始使用。", "Controller ready."),
    ("提醒：連線期間請勿關閉此視窗。", "Keep this window open while connected."),
    ("若需要中斷連線，請關閉此視窗。", "Close this window to disconnect."),
    ("如需校正搖桿，請先關閉本程式，再按下「校正」並選擇「校正搖桿」。", "To calibrate sticks, close this program, click Calibrate, and choose Stick Calibration."),
    ("接著依照校正程序的畫面提示操作即可。", "Then follow the calibration prompts."),
    ("Switch 2 Pro Controller 原生藍牙已中斷。", "Switch 2 Pro Controller native Bluetooth disconnected."),
    ("震動傳送失敗：", "Rumble transmission failed: "),
    ("未儲存設定：", "Unsaved setting: "),
    ("未儲存震動設定：", "Unsaved rumble setting: "),
    ("● 手把連線：", "● Controller: "),
    ("● 手把：", "● Pad: "),
    ("啟動中", "Starting"),
    ("搜尋中", "Searching"),
    ("重連中", "Reconnecting"),
    ("閒置斷線，按任意鍵喚醒", "Idle; press any button to wake"),
    ("連接程式未啟動", "Connector not running"),
    ("未啟動", "Off"),
    ("正在搜尋手把", "Searching for controller"),
    ("已斷線，正在重新搜尋", "Disconnected; searching again"),
    ("正在啟動", "Starting"),
    ("已連線", "Connected"),
    ("狀態未知", "Unknown state"),
    (" · 電量 高", " · Battery High"),
    (" · 電量 中高", " · Battery Mid-High"),
    (" · 電量 中低", " · Battery Mid-Low"),
    (" · 電量 中", " · Battery Medium"),
    (" · 電量 低", " · Battery Low"),
    (" · 電量高", " · Bat High"),
    (" · 電量中高", " · Bat Mid-High"),
    (" · 電量中低", " · Bat Mid-Low"),
    (" · 電量中", " · Bat Med"),
    (" · 電量低", " · Bat Low"),
    (" · 供電", " · Powered"),
    (" · 基本", " · Basic"),
    ("（充電中）", " (charging)"),
    ("用來消除左搖桿放開後的輕微飄移。", "Removes slight left-stick drift after release."),
    ("用來消除右搖桿放開後的輕微飄移。", "Removes slight right-stick drift after release."),
    ("設定範圍：", "Range: "),
    ("常用數值", "common value"),
    ("數值越大，搖桿中心附近越不敏感。", "Higher values reduce sensitivity near center."),
    ("曲線圖左側的灰色區域代表中心死區範圍。", "The gray area on the left is the center deadzone."),
    ("曲線圖右側的灰色區域代表外圍死區範圍。", "The gray area on the right is the outer deadzone."),
    ("勾選「壓縮」後", "When Scale is enabled"),
    ("無死區", "no deadzone"),
    ("關閉", "off"),
    ("預設", "Default"),
    ("錯誤資訊：", "Details: "),
    ("無法啟動", "Could not start "),
    ("無法呼叫手把", "Could not call controller"),
    ("找不到", "Not found: "),
    ("品質結果：", "Quality results:"),
    ("陀螺儀噪音：", "Gyro noise: "),
    ("加速度重力誤差：", "Accelerometer gravity error: "),
    ("加速度重力 RMS：", "Accelerometer gravity RMS: "),
    ("磁力橢球殘差：", "Magnetic ellipsoid residual: "),
    ("磁力三維覆蓋：", "Magnetic 3D coverage: "),
    ("磁力方向：", "Magnetic octants: "),
    ("磁場參考強度：", "Magnetic reference strength: "),
    ("陀螺儀、多姿態加速度計與磁力計完整橢球校正已依目前這支手把分開儲存，並已立即重設姿態融合；不需要重新連線。", "Gyro, multi-pose accelerometer, and full magnetic ellipsoid calibration were saved for this controller. Sensor fusion was reset immediately; reconnecting is not required."),
    ("陀螺儀與磁力計完整橢球校正已儲存；加速度計沿用原有資料，並已立即重設姿態融合；不需要重新連線。", "Gyro and full magnetic ellipsoid calibration were saved. Existing accelerometer data was retained. Sensor fusion was reset immediately; reconnecting is not required."),
)


# Keys for Chinese words that need a different English word in another
# context. The text before "|" is the Chinese shown in the UI.
CONTEXT_TEXT = {
    "關閉|off": "Off",
    "還原|unsaved": "Revert",
    "還原|footer": "Restore",
}


# Messages built around a value, such as a file name or a button.  "{x}" keeps
# the value as it is, "{x:tr}" translates it, "{x:id}" matches only an
# upper-case code, "{x:name}" matches one line without quotes (so the English
# form, where the name is quoted, does not match again), and "{x:names}"
# quotes each name of a ", " list.  The first
# match wins, so a longer form precedes the shorter form it contains.  A kept
# name is quoted in English, so that translating the English message again
# (message boxes do) leaves the name alone.
TEMPLATES = (
    ("無法呼叫手把：\n{error}", "Could not call the controller:\n{error}"),
    ("ESP32 BLE MAC：{mac}", "ESP32 BLE MAC: {mac}"),
    (
        "BLE 通知訂閱失敗，正在重試 ({count})：{error}",
        "BLE notification subscription failed; retrying ({count}): {error}",
    ),
    ("無法啟動校正程序：\n{error}", "Could not start calibration:\n{error}"),
    ("無法載入程式圖示：{error}", "Could not load the program icon: {error}"),
    ("無法啟動連接程式：\n{error}", "Could not start the connector:\n{error}"),
    (
        "無法安全寫入 config.ini。\n\n錯誤資訊：{error}",
        "Could not safely write config.ini.\n\nDetails: {error}",
    ),
    ("設定檔缺少方案區段：{names}", "The settings file is missing profile sections: {names}"),
    ("預設設定缺少方案區段：{name}", "The default settings are missing the profile section: {name}"),
    ("System Default.ini 缺少方案區段：{name}", "System Default.ini is missing the profile section: {name}"),
    ("System Default.ini 缺少設定區段：{name}", "System Default.ini is missing the settings section: {name}"),
    ("方案檔缺少區段：{names}", "The profile file is missing sections: {names}"),
    ("無法讀取設定檔：{name}", "Could not read the settings file: \"{name}\""),
    ("匯入設定無效：{detail}", "Invalid setting in the import: {detail}"),
    ("手把校正資料不完整：{name}", "Incomplete controller calibration data: {name}"),
    ("加速度計校正資料不完整：{name}", "Incomplete accelerometer calibration data: {name}"),
    ("方案名稱無效：{name}", "Invalid profile name: \"{name}\""),
    ("方案檔無法匯入：{name}", "Could not import the profile file: \"{name}\""),
    (
        "映射層「{layer}」按鍵 {button:id} 無效：{error:tr}",
        "Mapping layer \"{layer}\", button {button}: {error}",
    ),
    (
        "映射層「{layer}」左搖桿設定無效：{error:tr}",
        "Mapping layer \"{layer}\", left stick settings: {error}",
    ),
    (
        "映射層「{layer}」右搖桿設定無效：{error:tr}",
        "Mapping layer \"{layer}\", right stick settings: {error}",
    ),
    (
        "映射層「{layer}」左搖桿 {direction:id} 無效：{error:tr}",
        "Mapping layer \"{layer}\", left stick {direction}: {error}",
    ),
    (
        "映射層「{layer}」右搖桿 {direction:id} 無效：{error:tr}",
        "Mapping layer \"{layer}\", right stick {direction}: {error}",
    ),
    (
        "映射層「{layer}」{side:id} 搖桿欄位無效：{error:tr}",
        "Mapping layer \"{layer}\", {side} stick field: {error}",
    ),
    (
        "映射層「{layer}」{side:id} 逐區方向死區格式無效。",
        "Mapping layer \"{layer}\": the {side} stick's per-direction deadzones are invalid.",
    ),
    ("手把組合須包含 {low} 到 {high} 個按鍵", "A gamepad combo needs {low} to {high} buttons"),
    (
        "{mode:id} 模式需要 Windows 音訊擷取，獨立模式將使用 GAME。",
        "{mode} mode needs Windows audio capture; standalone mode will use GAME.",
    ),
    (
        "{mode:id} 需要 Windows 音訊來源；獨立模式將使用 GAME。",
        "{mode} needs a Windows audio source; standalone mode will use GAME.",
    ),
    (
        "Standalone schema 1 尚未支援：{names:names}",
        "Standalone schema 1 does not support: {names}",
    ),
    (
        "ESP32 獨立模式目前最多支援 8 個啟用層；目前為 {count} 個。",
        "ESP32 standalone mode supports up to 8 enabled layers; {count} are enabled.",
    ),
    (
        "{layer:name}：{chord:id} 是 ESP32 的 USB 模式救援組合鍵。",
        "Mapping layer \"{layer}\": {chord} is the ESP32's USB-mode recovery chord.",
    ),
    (
        "{chord:id} 是 ESP32 的 USB 模式救援組合鍵。",
        "{chord} is the ESP32's USB-mode recovery chord.",
    ),
    (
        "{layer:name}：ESP32 不支援 {names}。",
        "Mapping layer \"{layer}\": the ESP32 does not support {names}.",
    ),
    (
        "{layer:name}: {side:id} 使用 {mode:tr}。",
        "Mapping layer \"{layer}\": {side} uses {mode}.",
    ),
    ("{side:id} 使用 {mode:tr}。", "{side} uses {mode}."),
    (
        "{layer:name}: {side:id} {direction:id} → {target:tr}",
        "Mapping layer \"{layer}\": {side} {direction} → {target}",
    ),
    (
        "{layer:name}: {button:id} → {target:tr}",
        "Mapping layer \"{layer}\": {button} → {target}",
    ),
    (
        "ESP32 設定資料為 {size} bytes，超過上限 {limit} bytes。",
        "The ESP32 settings are {size} bytes, over the {limit}-byte limit.",
    ),
    ("ESP32 拒絕設定：{error}", "The ESP32 rejected the settings: {error}"),
    (
        "ESP32 提交後無法重新確認設定：{error:tr}",
        "The settings on the ESP32 could not be confirmed after writing: {error}",
    ),
    ("鍵盤 {key}", "Key {key}"),
    ("滑鼠 {button:id}", "Mouse {button}"),
)

_PLACEHOLDER = re.compile(r"\{(\w+)(?::(\w+))?\}")
_QUOTED = re.compile(r'("[^"\n]*")')


def _compile_template(source, target):
    pattern, position, kinds = "", 0, {}
    for match in _PLACEHOLDER.finditer(source):
        name, kind = match.groups()
        kinds[name] = kind
        body = {"id": r"[A-Z0-9_+]+", "name": r'[^"\n]+'}.get(kind, ".+")
        pattern += re.escape(source[position:match.start()]) + f"(?P<{name}>{body})"
        position = match.end()
    pattern += re.escape(source[position:])
    return re.compile(pattern, re.DOTALL), target, kinds


def _template_value(value, kind):
    if kind == "tr":
        return translate_text(value, "en")
    if kind == "names":
        return ", ".join(f'"{name}"' for name in value.split(", "))
    return value


_COMPILED_TEMPLATES = tuple(_compile_template(*item) for item in TEMPLATES)


@lru_cache(maxsize=512)
def _translate_template(text):
    """English for a message in TEMPLATES, or None when no template fits."""
    for pattern, target, kinds in _COMPILED_TEMPLATES:
        match = pattern.fullmatch(text)
        if match is not None:
            return target.format(**{
                name: _template_value(value, kinds[name])
                for name, value in match.groupdict().items()
            })
    return None


def translate_text(text, language):
    if isinstance(text, str) and text in CONTEXT_TEXT:
        return CONTEXT_TEXT[text] if language == "en" else text.split("|", 1)[0]
    if language != "en" or not isinstance(text, str):
        return text
    translated = EN_TEXT.get(text)
    if translated is not None:
        return translated
    translated = _translate_template(text)
    if translated is not None:
        return translated
    # A name quoted in an English message (see TEMPLATES) is the user's own
    # text; only what lies outside the quotes is translated.
    parts = _QUOTED.split(text)
    for index in range(0, len(parts), 2):
        for source, target in PHRASES:
            parts[index] = parts[index].replace(source, target)
    return "".join(parts)
