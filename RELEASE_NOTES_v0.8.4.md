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
