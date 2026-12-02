# v0.8.4

**[Download the latest Windows release](https://github.com/duoduo-88/S2P-XInput-Lite/releases/latest)** · **[Support the project on Ko-fi](https://ko-fi.com/duoduo88)**

## English

### Quick start

1. Download the release ZIP and extract **all** of it to a new folder.
2. If ViGEmBus is not installed, run `app\driver\Install-ViGEmBus.bat`.
3. For wired USB, optionally install [HidHide](https://github.com/nefarius/HidHide/releases/latest)
   so games see only the virtual controller.
4. Connect the controller before opening Steam or another controller tool.
   For native BLE, turn Bluetooth on and hold the controller's **SYNC** button
   after starting the program. **Do not pair it in Windows Bluetooth settings.**
5. Run **S2P-XInput-Lite.exe**, choose a profile, and select **Save/Apply**.

To upgrade, extract the new version to a new folder and use **Import Settings**
to bring over your profiles, layers, and calibration. The
[User Guide](manual/USER_GUIDE.md) covers every setting step by step.

v0.8.4 bundles new ESP32-S3 firmware, S2P-FW `1.0.10`. It adds a USB keyboard
and mouse to Bridge mode. If you use the ESP32-S3 bridge, open **Flash FW ▼ >
Flash bundled firmware** to update it.

### What's new

- **ESP32 USB keyboard and mouse.** With S2P-FW `1.0.10`, Bridge mode also shows up as a standard USB keyboard and mouse under the same device. It stays idle until a tool such as [S2P-Sim-Hardware](https://github.com/duoduo-88/S2P-Extensions) switches S2P's keyboard and mouse mappings to it. The keys then come from a real USB device instead of software input, so Windows repeats a held key by itself. Media and volume keys stay as software input. Held keys are released when the connection stops or the PC stops answering for half a second.
- **Permission prompt for extension tools.** When a running tool asks for a permission you have not decided on, S2P asks once in a small window. Every permission it asks for is ticked; untick any you do not want and select **Allow**, or select **Don't Allow**. S2P remembers the answer, and you can change it in the Extensions window at any time. Closing the window without answering asks again the next time S2P starts. The prompt replaces the **Allow everything the tool asks for** button.
- Disabling or removing a tool in the Extensions window now closes it. The S2P-Extensions tools no longer put their own icon in the notification area: X closes only their window, and S2P's notification area menu or **Open** shows it again.
- Two new extension permissions: **Allow hardware keyboard/mouse output** lets a tool switch S2P's keyboard and mouse output to the ESP32, and **Allow keyboard/mouse input** lets a tool press keys and mouse buttons through S2P, for example [S2P-KBM-Macro](https://github.com/duoduo-88/S2P-Extensions). Keys a tool presses also leave the ESP32 while hardware output is on, and are released when the tool stops, closes, or goes silent. Both permissions are off until you allow them.
- Extension tools can read the controller's raw buttons before mapping, so a tool can react to a physical button whatever it is mapped to.
- Fixed hardware keyboard and mouse output falling back to software input after a live settings change such as switching a mapping layer. Holding a mapped button typed the key once instead of repeating it.
- Fixed a late ESP32 keyboard/mouse status reply being taken as the answer to the next question.
- A tool that only has the hardware or keyboard/mouse permission is no longer reported as having no permission, and the Extensions window names a refused hardware permission instead of showing `?`.
- The Extensions window's Permissions column is now wide enough for all four permissions, so English names are no longer cut off.
- **Fixed wired rumble stopping until the controller was replugged.** Over USB the controller is also a sound device, and Windows often makes it the default playback device. Sound playing through it while it rumbles makes the controller refuse every rumble report until the cable is replugged. The connector now disables the controller's headphone and microphone in Windows Sound settings each time it connects. See [USB rumble times out](manual/USER_GUIDE.md#rumble-write-timeout).
- **Wired rumble no longer drops the connection when the controller refuses it.** A rumble write that times out after 1000 ms now pauses rumble for a few seconds instead of reopening the connection, so the gyro is not recalibrated over and over. The connector explains the likely causes. At startup it also lists programs that may also control the physical controller, such as Steam or a controller tool, and warns when HidHide does not hide the physical controller. See [USB rumble times out](manual/USER_GUIDE.md#rumble-write-timeout).
- Fixed a false "Native WinUSB initialization failed" (error 5) when the controller reconnected quickly: two USB startups overlapped and blocked each other.
- The connector window no longer prints the USB path and driver details on every connection. They go into the exported support log instead, and the window only names an external USB hub. The User Guide lists each wired USB message and what to do about it. See [Wired USB messages](manual/USER_GUIDE.md#usb-messages).
- Fixed the **Racing** profile having no steering: gyro tilt steering is now on **C** (Toggle). Profiles created by an earlier version are not changed; set **Gyro Map > Activation** to **Toggle** with **C** yourself.
- The User Guide now explains each bundled profile: what it is for and why it is set up that way. See [Bundled profiles](manual/USER_GUIDE.md#bundled-profiles).

## 繁體中文

**[下載最新 Windows 版本](https://github.com/duoduo-88/S2P-XInput-Lite/releases/latest)** · **[在 Ko-fi 贊助本專案](https://ko-fi.com/duoduo88)**

### 快速開始

1. 下載發佈 ZIP，**完整**解壓縮到新的資料夾。
2. 若尚未安裝 ViGEmBus，執行 `app\driver\Install-ViGEmBus.bat`。
3. USB 有線模式可另外安裝 [HidHide](https://github.com/nefarius/HidHide/releases/latest)，讓遊戲只看到虛擬手把。
4. 先連接手把，再開啟 Steam 或其他手把工具。原生 BLE 請開啟藍牙，啟動程式後按住手把的 **SYNC** 鍵；
   **不要在 Windows 藍牙設定中手動配對。**
5. 執行 **S2P-XInput-Lite.exe**，選擇方案後按 **儲存/套用**。

更新時請將新版解壓縮到新資料夾，再用 **匯入設定** 帶入舊版的方案、映射層與校正資料。
[使用手冊](manual/USER_GUIDE_zh-TW.md) 附截圖逐步說明每項設定。

v0.8.4 隨附新的 ESP32-S3 韌體 S2P-FW `1.0.10`，為橋接模式加入 USB 鍵盤與滑鼠。使用 ESP32-S3 橋接的話，
請在主視窗按 **刷入韌體 ▼ > 刷入內建韌體** 更新。

### 更新內容

- **ESP32 USB 鍵盤與滑鼠**：刷入 S2P-FW `1.0.10` 後，橋接模式的同一個裝置也會出現標準 USB 鍵盤與滑鼠。平常閒置不動，要由 [S2P-Sim-Hardware](https://github.com/duoduo-88/S2P-Extensions) 等工具把 S2P 的鍵盤與滑鼠映射切換過去。切換後按鍵由真正的 USB 裝置送出，不再是軟體模擬，按住不放時由 Windows 自己重複輸入。媒體鍵與音量鍵仍以軟體送出。連線停止，或電腦超過半秒沒有回應時，會放開所有按住的按鍵。
- **擴充工具權限詢問視窗**：執行中的工具要求你還沒決定過的權限時，S2P 會跳出小視窗詢問一次。要求的權限預設全部勾選，取消不想給的再按「允許」，或直接按「不允許」。S2P 會記住你的選擇，之後隨時可以在「擴充工具」視窗修改；沒有回答就關閉視窗的話，下次啟動 S2P 會再問。這個視窗取代了原本的「一次允許工具要求的權限」按鈕。
- 在「擴充工具」視窗停用或移除工具時，會一併關閉該工具。S2P-Extensions 的工具不再在系統匣放自己的圖示：按 X 只關閉視窗，可從 S2P 的系統匣選單或「開啟」再叫出來。
- 擴充工具新增兩項權限：「允許實體鍵鼠輸出」讓工具把 S2P 的鍵盤與滑鼠輸出切換到 ESP32；「允許送出鍵盤／滑鼠」讓工具透過 S2P 按下鍵盤按鍵與滑鼠按鍵，例如 [S2P-KBM-Macro](https://github.com/duoduo-88/S2P-Extensions)。實體鍵鼠輸出開啟時，工具按下的按鍵也會從 ESP32 送出；工具停止、關閉或沒有回應時會自動放開。這兩項權限都要你允許後才會開啟。
- 擴充工具可以讀取映射前的手把原始按鍵，不論那顆鍵被映射成什麼，工具都能依實體按鍵動作。
- 修正即時套用設定（例如切換映射層）後，實體鍵鼠輸出會退回軟體模擬，導致按住映射按鍵只輸入一次、不會連續輸入。
- 修正 ESP32 鍵鼠狀態的延遲回覆被當成下一個查詢的答案。
- 只有實體鍵鼠或送出鍵鼠權限的工具，不再被誤判為沒有任何權限；被拒絕的實體鍵鼠權限在「擴充工具」視窗會顯示名稱，不再顯示 `?`。
- 「擴充工具」視窗的權限欄寬度足以列出全部四項權限，英文名稱不再被截斷。
- **修正有線震動停止、要拔插手把才恢復**：用 USB 連接時，手把同時也是音效裝置，Windows 常把它設成預設播放裝置。手把震動時同時經由它播放聲音，手把就會一直拒收震動，直到拔插 USB 線。連接程式現在每次連上手把時，都會在 Windows 音效設定停用手把的耳機與麥克風。詳見[USB 震動寫入逾時](manual/USER_GUIDE_zh-TW.md#rumble-write-timeout)。
- **有線震動被手把拒收時不再斷線重連**：震動寫入逾時（1000 ms）後會暫停震動幾秒，不再重開連線，陀螺儀也不會一直重新校正。連接程式會說明可能原因。啟動時也會列出可能同時控制實體手把的程式（例如 Steam 或其他手把工具），並在 HidHide 沒有隱藏實體手把時提醒。詳見[USB 震動寫入逾時](manual/USER_GUIDE_zh-TW.md#rumble-write-timeout)。
- 修正手把快速重新連線時，誤報「USB 原生初始化失敗」（錯誤 5）：兩次 USB 啟動重疊，互相卡住。
- 連接程式視窗不再於每次連線時列出 USB 連接路徑與驅動程式細節，改為寫入匯出的支援 Log，視窗只會提示外接 USB 集線器。使用手冊新增各個 USB 有線訊息的意思與處理方式，詳見[USB 有線訊息](manual/USER_GUIDE_zh-TW.md#usb-messages)。
- 修正 **Racing**（賽車）方案沒有轉向：陀螺儀傾斜方向盤改為按 **C** 切換（Toggle）。舊版建立的方案不會被修改，請自行把 **Gyro Map → Activation** 改成 **Toggle**，按鍵設為 **C**。
- 使用手冊新增各內建方案的說明，包括適合的情境與這樣設計的原因，詳見[內建方案](manual/USER_GUIDE_zh-TW.md#bundled-profiles)。
