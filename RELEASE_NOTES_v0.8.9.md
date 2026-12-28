# v0.8.9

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

v0.8.9 bundles new ESP32-S3 firmware, S2P-FW `1.0.13`. If you use an ESP32, open
**Flash FW ▼ > Flash bundled firmware** in the main window to update it.
`1.0.10` to `1.0.12` keep working, without the standalone mode fix below. See the
[flashing instructions](manual/USER_GUIDE.md#flash-esp32-s3).

### What's new

**Gamepad Tester**

- **Report Rate Test** now works with Xbox controllers connected over Bluetooth, and with controllers that use an Xbox Bluetooth identity. Before, no reports arrived.
- When **Start** is grayed out, the reason appears below it. If only one interface can be measured, its name is shown.
- If a measurement receives no reports, the tester asks you to keep rotating a stick.
- For controllers that only send data when something changes, pauses in stick movement are no longer reported as scheduling variation.

**Mapping layers and buttons**

- Switching a mapping layer no longer releases and presses held keys and mouse buttons again, which games could read as a double tap or a second shot.
- Keyboard combos are released and pressed correctly when stick direction keys change.
- A layer's release threshold always stays below its trigger threshold.
- The analog direction shown after copying or restoring a layer is correct, and the layer list stays in step when a profile switch fails.

**Profiles and settings**

- S2P opens even if a profile file is damaged, and a profile that another program holds open for a moment no longer makes it switch to a different one.
- Importing settings applies the language and idle disconnect time at once, accepts older settings with retired accelerometer data, and no longer reports unsaved changes right afterward.
- Switching the language keeps the current slider values on the labels and translates every text.
- Bundled profile values now match the steps the sliders offer, so you can set them again after changing them.
- Applying settings while connected no longer overrides newer game rumble.

**Calibration**

- Stick calibration captures the center again if a stick moves during the capture, and does not save a center far from the middle of the travel.
- Writing to the ESP32 uses the latest saved calibration instead of the one loaded when the window opened.
- The learned gyro bias is kept when settings are applied.

**ESP32 firmware 1.0.13**

- In standalone mode, stick directions no longer stay on an old value between the release and trigger thresholds, or after switching layers.

**ESP32 connection**

- A seventh key held on the ESP32 keyboard is sent once another key is released.
- The connection resumes if you cancel a firmware flash before anything is written.

**Windows and Extensions**

- Restoring the settings window from the taskbar no longer flashes its old contents.
- An extension tool you enable again while it is closing starts again, and a disabled tool is no longer shown as waiting to reconnect.
- A malformed address in one tool's update information no longer stops the update check for the others.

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

v0.8.9 隨附新版 ESP32-S3 韌體 S2P-FW `1.0.13`。使用 ESP32 時，請在主視窗按 **刷入韌體 ▼ → 刷入內建韌體** 更新。
`1.0.10` 到 `1.0.12` 仍可使用，但沒有下列獨立模式的修正。詳見[刷寫說明](manual/USER_GUIDE_zh-TW.md#flash-esp32-s3)。

### 更新內容

**手把測試**

- **回報率量測** 現在支援以藍牙連線的 Xbox 手把，以及使用 Xbox 藍牙身分的手把；以前完全收不到資料。
- **開始量測** 呈灰色時，按鈕下方會說明原因；只有一個可用介面時會直接列出名稱。
- 量測時若沒有收到任何回報，會提醒你持續轉動搖桿。
- 有些手把只在狀態改變時送出資料，搖桿停頓不會再被判讀成排程波動。

**映射層與按鍵**

- 切換映射層時，按住的鍵盤按鍵與滑鼠按鍵不會再放開後重新按下；以前遊戲可能當成連按兩下或多開一槍。
- 搖桿方向對應的按鍵改變時，鍵盤組合鍵會正確放開與按下。
- 映射層的放開閾值一定會低於觸發閾值。
- 複製或還原映射層後會顯示正確的類比方向；切換方案失敗時，映射層清單也會和實際資料一致。

**方案與設定**

- 方案檔案損壞時仍可開啟 S2P；方案檔案暫時被其他程式占用時，也不會再切換到別的方案。
- 匯入設定後，語言與閒置自動斷線時間會立即生效；含有已停用加速度計資料的舊設定可以匯入，匯入後也不會再誤報有未儲存的變更。
- 切換語言時，滑桿標籤會保留目前的數值，所有文字也都會翻譯。
- 內建方案的數值改為符合滑桿的刻度，調整後可以再設回原值。
- 連線中套用設定時，不會再蓋掉較新的遊戲震動。

**校正**

- 搖桿校正擷取中心點時若搖桿有移動，會重新擷取；中心點離行程中央太遠時不會儲存。
- 寫入 ESP32 時會使用最新儲存的校正資料，不再使用開啟視窗時讀到的舊資料。
- 套用設定時會保留已學習的陀螺儀偏差。

**ESP32 韌體 1.0.13**

- 獨立模式的搖桿方向，在放開閾值與觸發閾值之間或切換映射層後，不會再停留在舊的方向。

**ESP32 連線**

- 使用 ESP32 鍵盤同時按住第七個按鍵時，其他按鍵放開後就會補送。
- 刷寫韌體前取消時，會自動恢復原本的連線。

**視窗與擴充工具**

- 從工作列還原設定視窗時，不會再閃過舊畫面。
- 工具關閉途中重新啟用時會再次啟動；已停用的工具不會再顯示為等待重新連線。
- 某個工具的更新資訊含有錯誤網址時，不會再影響其他工具檢查更新。
