# v0.8.6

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

v0.8.6 bundles new ESP32-S3 firmware, S2P-FW `1.0.11`. If you use the ESP32-S3
bridge, open **Flash FW ▼ > Flash bundled firmware** to update. Firmware
`1.0.10` keeps working with v0.8.6, so you can update when convenient.

### What's new

**Audio rumble**

- **Pick which applications rumble.** **Apps ▼**, next to Game/Audio/Mix, lists the applications playing sound. All are on by default; an application you turn off still plays its sound but no longer rumbles, so voice chat or background music can stay quiet in your hands. The choice is saved per profile, and applications that start later rumble unless turned off. Needs Windows 11. See [Apps](manual/USER_GUIDE.md#audio-sources).
- **New HF Rhythm setting.** It adds a short HF pulse on each sharp strum, pluck or hit, so the rhythm under a loud bass comes through. Swells, vibrato and melody note changes do not trigger it. The **Audio** profile uses `0.40` and **Rhythm** `0.50`. See [HF Rhythm](manual/USER_GUIDE.md#hf-rhythm).
- **New Low Cut Hz setting** (`0`–`80` Hz, `50` by default). Sub-bass that most speakers cannot play rumbles less, while bass notes and kick drums keep their weight. **Audio** uses `60` and **Movie** `40`, which keeps more of the film explosions and LFE channel. Set it to `0` with a subwoofer or sealed headphones. See [Low Cut Hz](manual/USER_GUIDE.md#low-cut).
- **Voice Cut leaves the bass and side instruments alone.** It now cuts only the sound mixed into the centre of both channels, so in a song the bass and the guitars panned to the sides keep rumbling while the singer is cut. Mono sound is cut as before. The **Audio** profile turns **Voice Cut** on at `1.00`.
- **Steadier bass rumble.** A steady bass note used to swing 15–30% in strength and feel grainy; it now swings 3–9%. A steady bass line or drum pattern also keeps the **Freq** pitch steady instead of flicking it on every hit; a lone hit still flicks high and rings down.
- **Faster response to a new sound.** A sound that has just started used to read at a third to half of its level for the first few milliseconds, and a short hit reached full strength about 15 ms late. It now rumbles at its level from the first 5 ms. Steady sound is unchanged.
- **In Mix, audio rumble steps back under strong game rumble**, so an explosion the game already rumbles for is not felt twice. Audio-only moments are unchanged.
- **Audio rumble recovers by itself.** When the Windows default playback device changes, or another app or a driver reset stops the capture, it starts again on its own; audio software opened after S2P no longer needs a controller reconnect.
- With quad, 4.1/5.0 or 6.1 speaker setups, a sound panned to the rear left or right now rumbles on its own side instead of being mixed toward the centre or one side. Stereo, 5.1 and 7.1 are unchanged.
- The mouse wheel adjusts the EQ band under the pointer (hold **Shift** for steps of `0.01`).

**Game rumble**

- LF/HF cross compensation is mixed softly instead of being added and clipped, so two strong channels keep their differences.
- Fixed Mix mode occasionally leaving an old audio strength playing after game rumble stopped.

**Profiles and window**

- **Undo a save.** **Restore ▼** now lists the current profile's earlier saved versions, each with the time it was saved, and restores one after a confirmation. See [Profiles](manual/USER_GUIDE.md#23-profiles).
- **The unsaved-changes prompt lists what changed**, for example "Rumble · LF strength: 0.90 → 0.44", including mappings, gyro buttons and mapping layers. It offers **Revert**, **Save/Apply** or **Cancel**, and is used when switching profiles, switching to another app, restarting the connection and closing the window.
- Switching tabs in the settings window is about a third faster: the pages stay in place and a switch only brings one to the front instead of hiding and showing every control.
- The right column of the settings window is back to its v0.8.2 width in both languages, and the Advanced Rumble sliders line up again.
- Switching the output source no longer makes the Advanced Rumble tab taller and pushes the status rows down; the **MIX** row stays in place and is greyed out unless **MIX** is chosen.
- After a full-screen game lowers the desktop resolution for a while, the window lays itself out again when the resolution comes back instead of keeping a scrollbar.
- Fixed the program sometimes ending with error `0x80000003` when its window closed.
- Fixed a mapping layer with a repeated name being able to overwrite a JSON file that S2P did not create.

**ESP32-S3**

- Firmware 1.0.11 rejects a command longer than 255 characters whole instead of cutting it short and running it anyway.
- Firmware 1.0.11 no longer sends or stores rumble and profile data that is incomplete or not valid hexadecimal; a two-sided rumble write is sent only when both sides are valid.
- The bridge keyboard and mouse switch no longer takes a late reply to an earlier request as its answer.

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

v0.8.6 隨附新的 ESP32-S3 韌體 S2P-FW `1.0.11`。使用 ESP32-S3 橋接器時，請在主視窗按 **刷入韌體 ▼ > 刷入內建韌體** 更新。
`1.0.10` 搭配 v0.8.6 仍可正常使用，方便時再更新即可。

### 更新內容

**音訊震動**

- **可以選擇哪些程式的聲音會震動**：遊戲／音訊／混合旁的 **來源 ▼** 會列出正在發聲的程式，預設全部開啟；取消勾選的程式照常播放聲音，只是不再震動，語音通話或背景音樂就不會在手上震。選擇存在各方案裡，之後才開的程式預設會震動。需要 Windows 11。詳見[來源](manual/USER_GUIDE_zh-TW.md#audio-sources)。
- **新增 HF Rhythm（HF 節奏）**：每一下明顯的刷弦、撥弦或敲擊，會在 HF 加一下短促的震動，被大聲低音蓋住的節奏也感覺得到。漸強、顫音和旋律換音不會觸發。**Audio** 方案設為 `0.40`，**Rhythm** 設為 `0.50`。詳見 [HF Rhythm](manual/USER_GUIDE_zh-TW.md#hf-rhythm)。
- **新增 Low Cut Hz（低頻削減）**，範圍 `0` ～ `80` Hz，預設 `50`：多數喇叭放不出的超低音震得少一些，貝斯和大鼓的力道仍保留。**Audio** 設為 `60`，**Movie** 設為 `40`，保留較多電影爆炸與重低音聲道（LFE）。使用重低音喇叭或密閉式耳機時可設為 `0`。詳見 [Low Cut Hz](manual/USER_GUIDE_zh-TW.md#low-cut)。
- **Voice Cut（人聲抑制）不再壓低低音與兩側的樂器**：現在只削減左右聲道相同、位於正中央的聲音，所以歌聲被抑制時，貝斯和擺在兩側的吉他照常震動。單聲道的聲音維持原本的處理。**Audio** 方案把 **Voice Cut** 開到 `1.00`。
- **低音震動更穩定**：持續的低音原本強度會晃動 15 ～ 30%，摸起來有顆粒感，現在只晃動 3 ～ 9%。穩定的貝斯線或鼓點也會讓 **Freq** 的音高保持穩定，不會每一下都跳動；單獨一下的撞擊仍會往上跳再慢慢落下。
- **新聲音反應更快**：剛出現的聲音，前幾毫秒原本只讀到實際大小的三分之一到一半，短促的撞擊大約晚 15 ms 才達到完整強度。現在從最初的 5 ms 就以實際強度震動。持續的聲音不受影響。
- **Mix 模式下，遊戲震動很強時音訊震動會讓一步**，遊戲已經在震的爆炸不會被重複感覺兩次。只有音訊的時候不受影響。
- **音訊震動會自己恢復**：Windows 預設播放裝置變更，或其他程式、驅動程式重設讓擷取中斷時，會自動重新開始；在 S2P 之後才開啟的音訊軟體，不必再重新連接手把。
- 使用四聲道、4.1／5.0 或 6.1 喇叭配置時，擺在左後或右後的聲音現在會在同一側震動，不會被混到中間或另一側。立體聲、5.1 與 7.1 不受影響。
- 滑鼠滾輪可直接調整游標下方的 EQ 頻段（按住 **Shift** 每次調整 `0.01`）。

**遊戲震動**

- LF／HF 交叉補償改為柔和疊加，不再相加後削頂，兩個聲道都很強時仍保有差異。
- 修正 Mix 模式偶爾在遊戲震動停止後，仍持續播放舊的音訊震動強度。

**方案與視窗**

- **可以復原儲存**：**Restore ▼**（還原）會列出目前方案之前儲存的版本與儲存時間，確認後即可還原。詳見[方案操作](manual/USER_GUIDE_zh-TW.md#23-方案操作)。
- **尚未儲存的提示會列出變更內容**，例如「震動 · LF 強度：0.90 → 0.44」，包含按鍵映射、陀螺儀按鍵與映射層。可選 **Revert**（還原）、**Save/Apply**（儲存/套用）或 **Cancel**（取消）；切換方案、切換到其他程式、重新啟動連接程式與關閉視窗時都會使用。
- 設定視窗切換分頁快了約三分之一：各分頁保持在原位，切換時只把選到的那頁移到最上層，不再把每個控制項隱藏再顯示。
- 設定視窗右欄在中英文介面都恢復成 v0.8.2 的寬度，Advanced Rumble 的滑桿也重新對齊。
- 切換輸出來源不再讓 Advanced Rumble 分頁變高、把狀態列往下推；**MIX** 列固定在原位，沒有選 **MIX** 時呈灰色。
- 全螢幕遊戲暫時降低桌面解析度後，解析度恢復時視窗會重新排版，不再一直留著捲軸。
- 修正關閉視窗時，程式偶爾以錯誤 `0x80000003` 結束。
- 修正名稱重複的映射層可能覆蓋不是 S2P 建立的 JSON 檔。

**ESP32-S3**

- 韌體 1.0.11 會整行拒絕超過 255 字元的指令，不再截斷後照樣執行。
- 韌體 1.0.11 不再送出或寫入不完整、不是有效十六進位的震動與方案資料；左右兩側一起寫入的震動，必須兩側都正確才會送出。
- 橋接模式的鍵盤與滑鼠開關，不會再把前一次請求遲到的回覆當成這次的結果。
