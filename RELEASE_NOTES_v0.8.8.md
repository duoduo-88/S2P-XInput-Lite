# v0.8.8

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

v0.8.8 bundles new ESP32-S3 firmware, S2P-FW `1.0.12`. If you use an ESP32, open
**Flash FW ▼ > Flash bundled firmware** in the main window to update it.
`1.0.10` and `1.0.11` keep working, without the connection fixes below. See the
[flashing instructions](manual/USER_GUIDE.md#flash-esp32-s3).

### What's new

**ESP32 firmware 1.0.12**

- A controller that disconnects while its last input is still being processed no longer leaves buttons held in mobile HID mode.
- Automatic connection no longer starts a second connection to the same controller when it announces itself repeatedly.
- The late result of a connection attempt that already timed out no longer disturbs another controller using the same slot.

**Settings window**

- Restoring the window after minimizing it no longer shows a mostly black window, and opening it from the notification area no longer flashes its old contents.
- Double-clicking a stick curve point keeps it between its neighbors. Before, restoring the default could put the points in the wrong order if you had moved the others.
- The curve coordinate editor and the profile list open on the same monitor as their window.
- Closing the window can no longer interrupt a firmware flash that starts while the close prompt is open.
- Canceling the restart during calibration no longer leaves the calibration button disabled for up to two minutes.
- Profile names and tool paths containing `%` can be saved.
- A damaged `config.ini` is reported when you switch language, change **Idle Disc.**, save extension settings, or rename a profile.

**Gamepad Tester**

- **Aim Test** responds right away after a Raw HID measurement.
- The stick position dot no longer jumps to the corner when display settings change while the stick is still.
- The BLE report rate in **Diagnostics** is measured correctly; it could show 125 Hz for a controller sending about 250 Hz.
- A failed diagnostic request no longer stops the display from updating, and closing the tester stops a diagnosis that is still running.
- The reading text no longer stays on "measuring" after a Raw HID measurement is canceled or fails.
- The value editor and tooltips stay on the monitor of their window.

**Extensions**

- A tool that keeps sending data can now be disconnected and disabled, and Extensions can be turned on again afterward.
- A tool that released its input and then went quiet is no longer reported as an input timeout.
- A malformed message ends only the tool that sent it.
- Permissions you change while a tool is connecting take effect at once.
- A key a tool presses while settings are being applied is no longer left held.

**Rumble and shutdown**

- Audio rumble and wired rumble no longer start again while the program is closing.
- Invalid samples from an audio device are treated as silence instead of disturbing audio rumble until the next start.
- Closing the ESP32 connection no longer prints a reader error to the console.

**English interface**

- More connection, calibration, and console messages are translated, and English messages use English punctuation.
- Slider labels are no longer cut off on English Windows.
- Gamepad Tester status messages change language together with the rest of the window.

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

v0.8.8 隨附新版 ESP32-S3 韌體 S2P-FW `1.0.12`。使用 ESP32 時，請在主視窗按 **刷入韌體 ▼ → 刷入內建韌體** 更新。
`1.0.10` 與 `1.0.11` 仍可使用，但沒有下列連線修正。詳見[刷寫說明](manual/USER_GUIDE_zh-TW.md#flash-esp32-s3)。

### 更新內容

**ESP32 韌體 1.0.12**

- 手把斷線時若最後一筆輸入還在處理，手機 HID 模式不會再有按鍵卡在按住的狀態。
- 手把重複發出連線廣播時，自動連線不會再對同一支手把建立第二個連線。
- 已逾時的連線若較晚才回報結果，不會再影響使用同一個位置的其他手把。

**設定視窗**

- 最小化後還原時不再出現大半全黑的視窗；從系統匣開啟時，也不會先閃過舊畫面。
- 雙擊搖桿曲線的控制點時，還原後的位置會保持在相鄰兩點之間。以前若移動過其他控制點，還原預設值可能讓順序顛倒。
- 曲線座標輸入視窗與方案清單會開在所屬視窗的同一個螢幕上。
- 關閉確認視窗開著時若開始刷寫韌體，按確定不會再中斷刷寫。
- 校正時取消重新啟動，校正按鈕不會再停用最多兩分鐘。
- 方案名稱與工具路徑含有 `%` 時可以正常儲存。
- `config.ini` 損壞時，切換語言、變更 **閒置自動斷線**、儲存擴充工具設定或重新命名方案都會顯示錯誤訊息。

**手把測試**

- Raw HID 量測後，**瞄準測試** 會立刻有反應。
- 搖桿不動時變更顯示設定，位置圓點不會再跳到角落。
- **診斷模式** 的 BLE 回報率改為正確計算；以前約 250 Hz 的手把可能顯示成 125 Hz。
- 診斷要求失敗時畫面會繼續更新；關閉手把測試時，也會停止還在執行的診斷。
- Raw HID 量測取消或失敗後，判讀文字不會再停在「量測中」。
- 數值輸入視窗與說明提示會留在所屬視窗的螢幕上。

**擴充工具**

- 持續傳送資料的工具現在可以中斷連線與停用，之後也能重新啟用擴充工具功能。
- 工具放開輸入後沒有再傳送資料時，不會再被誤判為輸入逾時。
- 格式異常的訊息只會中斷送出它的工具。
- 工具連線途中變更權限會立即生效。
- 套用設定時工具剛好按下的按鍵，不會再卡在按住的狀態。

**震動與關閉程式**

- 關閉程式時，音訊震動與有線震動不會再重新啟動。
- 音訊裝置送出無效的取樣值時會當成靜音，不再影響音訊震動直到下次啟動。
- 關閉 ESP32 連線時，console 不會再出現讀取錯誤。

**英文介面**

- 補上更多連線、校正與 console 訊息的英文翻譯，英文訊息也改用英文標點。
- 英文版 Windows 的滑桿標籤不再被截斷。
- 切換語言時，手把測試的狀態訊息會一起更新。
