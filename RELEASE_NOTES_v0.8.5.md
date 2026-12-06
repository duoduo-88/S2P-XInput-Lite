# v0.8.5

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

v0.8.5 bundles the same ESP32-S3 firmware as v0.8.4, S2P-FW `1.0.10`. If you
use the ESP32-S3 bridge and already flashed it for v0.8.4, there is nothing to
update; from an earlier version, open **Flash FW ▼ > Flash bundled firmware**.

### What's new

- **Rumble frequency follows how a sound feels.** With **Freq** (Frequency Follow) on, a sharp hit raises the HD Rumble frequency for a crisper hit, while a ring-out, a fading sound or a sound quieter than the rest of the scene lowers it, the way a struck object or an explosion tail turns duller. Long steady sounds such as an engine or rain keep their pitch. Loudness is judged against the scene, so the Windows volume or a quiet scene does not lower everything. A lowered frequency gets a little strength back, so it stays easy to feel.
- **Motor Emulation has spin inertia.** Like a real motor, a short pulse starts at a lower frequency and climbs, and the frequency glides down after the rumble stops. Strength still responds at once, so game rumble gains no delay.
- **New Freq Range setting** under **Advanced Rumble > Final Output**. It sets how far **Freq** and **Motor Emulation** may move the frequencies away from LF/HF Frequency, from `0.10` to `0.30` octaves (`0.20`, about ±15%, by default). Each bundled profile has a value that suits its use; profiles from an earlier version use `0.20`. See [Final Output](manual/USER_GUIDE.md#rumble-game).
- **Rumble frequencies stay within 190–350 Hz.** Tested on the controller: below 190 Hz rumble suddenly weakens and turns grainy, and above 350 Hz it feels odd and becomes audible. Near those limits the frequency slows down instead of sticking at the edge.
- **LF stays at least 100 Hz below HF** in every mode. Closer frequencies beat against each other and feel grainy: 260/280 Hz and 220/300 Hz did, while the default 215/320 Hz is smooth.
- The **Movie** profile's **Freq** is now `0.50` (was `0.40`), so explosion ring-outs come through. Profiles imported from an earlier version keep their own values.
- **Lower input delay.** The threads that read the controller and pass its input to the virtual controller now really run at high priority. Windows had been refusing the priority change, so on an idle desktop a controller report could wait up to about 8 ms before reaching the game; it now waits about 0.1 ms. This applies to wired USB, the ESP32-S3 bridge and native BLE, and the rumble writers for wired USB and the ESP32 also run at a raised priority.
- When LF is moved down to stay 100 Hz below HF, audio rumble now gives back the same strength it does when **Freq** lowers the frequency.
- Selecting **Save/Apply** while the controller rumbles no longer makes a spinning motor's pitch jump in **Motor Emulation**, and rumble diagnostics now show the frequency actually sent to the controller.
- Fixed right-clicking a profile in the open profile list: **Delete Profile** sometimes did nothing, or the menu closed at once. The menu now opens beside the list, the list stays open, and both close together.
- Fixed an error when the window was minimized, hidden to the notification area or left for another app while a dropdown list was open. The same applied to the Aim Test shortcut and the Gamepad Tester's language button.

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

v0.8.5 隨附的 ESP32-S3 韌體和 v0.8.4 相同，都是 S2P-FW `1.0.10`。使用 ESP32-S3 橋接且已在 v0.8.4 刷過的話不需要更新；
從更早的版本升級，請在主視窗按 **刷入韌體 ▼ > 刷入內建韌體**。

### 更新內容

- **震動頻率跟著聲音的感覺變化**：開啟 **Freq**（頻率跟隨）時，短促的擊打會讓 HD Rumble 頻率往上，打擊更清脆；聲音餘韻、逐漸衰減，或比周圍小聲時，頻率往下，就像物體被敲擊後或爆炸尾音變得低沉。引擎、雨聲這類持續的聲音維持原本的音高。音量以當下場景為基準判斷，所以 Windows 音量或整段安靜的場景不會讓頻率全部往下。頻率降低時會稍微補回強度，仍然容易感覺到。
- **馬達模擬加入轉速慣性**：和真的馬達一樣，短促的震動從較低的頻率往上爬，停止後頻率慢慢滑落。強度仍然即時反應，遊戲震動不會因此延遲。
- **新增「頻率範圍」設定**，位於 **Advanced Rumble → Final Output**（進階震動 → 最終輸出）。決定 **Freq** 與 **Motor Emulation**（馬達模擬）最多能讓頻率偏離 LF／HF 設定頻率多少，範圍 `0.10` ～ `0.30` 八度（預設 `0.20`，約 ±15%）。各內建方案都設了適合用途的值；舊版的方案使用 `0.20`。詳見[最終輸出](manual/USER_GUIDE_zh-TW.md#rumble-game)。
- **震動頻率限制在 190 ～ 350 Hz**：實機測試，低於 190 Hz 震動會突然變弱、顆粒感太重，高於 350 Hz 手感變怪、還會聽到聲音。接近這兩個邊界時頻率移動得越來越慢，不會卡在邊界。
- **LF 在所有模式下都保持比 HF 低至少 100 Hz**：兩個頻率太接近會互相干擾，摸起來一顆一顆的。260／280 Hz 與 220／300 Hz 都有這個問題，預設的 215／320 Hz 則很滑順。
- **Movie**（電影）方案的 **Freq** 改為 `0.50`（原本 `0.40`），讓爆炸的餘韻更明顯。從舊版匯入的方案維持原本的數值。
- **降低輸入延遲**：讀取手把並把輸入送到虛擬手把的執行緒，現在真正以高優先權執行。先前 Windows 一直拒絕調整優先權，桌面閒置時手把回報最多要等約 8 ms 才送到遊戲，現在約 0.1 ms。USB 有線、ESP32-S3 橋接器與原生 BLE 都適用；USB 有線與 ESP32 的震動寫入也提高了優先權。
- LF 為了和 HF 保持 100 Hz 差距而往下移時，音訊震動現在會補回和 **Freq** 降低頻率時相同的強度。
- 手把震動中按 **儲存/套用**，**Motor Emulation**（馬達模擬）正在轉動的頻率不再突然跳動；震動診斷資訊改為顯示實際送到手把的頻率。
- 修正在展開的方案清單中按右鍵時，「刪除方案」有時沒有反應，或選單一出現就消失。現在選單會出現在清單旁邊，清單保持展開，兩者一起關閉。
- 修正下拉清單展開時，最小化視窗、縮到系統匣或切換到其他程式會發生錯誤；瞄準測試的快捷鍵與手把測試程式的語言按鈕也有同樣問題。
