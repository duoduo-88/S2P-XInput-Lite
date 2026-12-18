# v0.8.7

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

v0.8.7 bundles the same ESP32-S3 firmware as v0.8.6, S2P-FW `1.0.11`. If you
already updated it, there is nothing to flash; `1.0.10` also keeps working.

### What's new

**Choosing which applications rumble (Apps ▼)**

- **Your choice is kept.** In v0.8.6, applications you turned off in the **Apps** list were turned back on when you pressed **OK**, so every application kept rumbling. They now stay off and are saved with the profile.
- **Turning off a game started by Steam or another launcher now works.** Windows captures an application together with the programs it starts, so capturing the launcher also heard the game. While a turned-off application runs, the program that started it no longer rumbles, even if the game plays to another playback device. See [Apps](manual/USER_GUIDE.md#audio-sources).
- **Applications that play from several processes**, such as some browsers and launchers, now rumble while other applications are turned off; before, they were left out.
- An application that starts playing joins the rumble within a fraction of a second, and opening its capture no longer pauses the others. When a launcher and its game take over from each other, the sound is no longer missing or doubled for a moment.
- If capture by application fails for a moment, for example while the playback device changes, audio rumble retries and keeps your turned-off applications off, instead of hearing all sound until the next start. Only a Windows version that cannot pick by application falls back to all sound.
- If the list of applications cannot be updated, rumble keeps going with the current list, the console says so once, and capture starts over after 10 seconds.
- An application that refuses to be captured is tried again every 15 seconds instead of only after it restarts.
- Applications whose names contain `%`, `,` or `;` can be turned off.
- Fixed a rare crash when Windows took longer than usual to open an application's capture.
- With no application listed, **All** is shown ticked.

**Audio profile retuned for music**

- **Voice Cut** `1.00` → `0.50`. Sung vocals still rumble much less, and less of the snare and bass mixed to the center is cut. Scored against 141 songs, `0.50` followed the instruments better than `1.00`. See [Voice Cut](manual/USER_GUIDE.md#voice-cut).
- **Gate** `0.020` → `0.010` and **Lvl** `0.55` → `0.48`. A bass line coming in now swells into the rumble instead of jumping from nothing to full, and the strongest rumble stays as before. Quiet passages rumble a little more often; raise **Gate** if it feels busy.
- If you use the **Audio** profile for games without native rumble, turn **Voice Cut** off: it delays rumble by about 15 ms and also cuts centered game sounds while a character speaks.
- A profile imported from an earlier version over the bundled one keeps its own values.

**Settings window**

- **Shift+Tab** now moves backward past the controls of hidden tabs instead of bouncing back to the control it left.
- The window no longer changes size when the remaining tabs finish loading after start.

**English interface and wording**

- Profile-name, settings-import, mapping-layer and ESP32 standalone error messages are now in English. Your profile, file and layer names are shown as you wrote them.
- The ESP32 compatibility notes shown before writing a standalone profile are listed in the selected language.
- Gamepad Test shows the mouse and keyboard targets in its effective-mapping column in English, and the magnetometer calibration results are translated.
- Gamepad Test asks you to update the ESP32 firmware instead of naming the old S2P-FW 1.0.0.
- The English interface and manuals use US spelling throughout.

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

v0.8.7 隨附的 ESP32-S3 韌體與 v0.8.6 相同，都是 S2P-FW `1.0.11`。已經更新過就不必再刷；`1.0.10` 也仍可正常使用。

### 更新內容

**選擇哪些程式會震動（來源 ▼）**

- **取消勾選的程式會確實保留**：v0.8.6 在 **來源** 清單取消勾選後按 **確定**，程式又會全部恢復勾選，所有程式照樣震動。現在會保持關閉，並存在方案裡。
- **可以排除由 Steam 或其他啟動器開啟的遊戲**：Windows 擷取一個程式時，會連同它開啟的程式一起擷取，所以擷取啟動器時也會聽到遊戲。現在被排除的程式執行期間，開啟它的程式也不會震動；遊戲輸出到其他播放裝置時也一樣。詳見[來源](manual/USER_GUIDE_zh-TW.md#audio-sources)。
- **由多個處理程序一起播放聲音的程式**（例如部分瀏覽器與啟動器），在有其他程式被排除時也會震動；以前會被漏掉。
- 剛開始播放的程式不到一秒就會加入震動，開啟它的擷取時其他程式的震動也不會停頓。啟動器與遊戲互相交接時，聲音不會短暫消失或重複。
- 依程式擷取暫時失敗時（例如正在切換播放裝置），音訊震動會自動重試，並保留你排除的程式，不再改成聽全部聲音直到下次啟動。只有不支援依程式擷取的 Windows 版本才會改聽全部聲音。
- 無法更新程式清單時，震動會沿用目前的清單繼續，console 只提示一次，10 秒後重新開始擷取。
- 拒絕被擷取的程式每 15 秒重試一次，不必等它重新啟動。
- 名稱含有 `%`、`,` 或 `;` 的程式也可以排除。
- 修正 Windows 開啟程式擷取的時間比平常久時，偶爾會當掉的問題。
- 清單裡沒有任何程式時，**全部** 會顯示為勾選。

**Audio 方案改為適合聽音樂的設定**

- **Voice Cut**（人聲抑制）`1.00` → `0.50`：歌聲一樣大幅減少震動，混在正中央的小鼓和貝斯被削掉的較少。用 141 首歌評分，`0.50` 比 `1.00` 更貼近樂器本身。詳見 [Voice Cut](manual/USER_GUIDE_zh-TW.md#voice-cut)。
- **Gate** `0.020` → `0.010`，**Lvl** `0.55` → `0.48`：貝斯進來時震動會逐漸變大，不再從沒有直接跳到最大，最強的震動維持不變。安靜段落會稍微常震一點；覺得太雜時請提高 **Gate**。
- 用 **Audio** 方案玩沒有原生震動的遊戲時，請關閉 **Voice Cut**：開啟後震動會延後約 15 ms，角色說話時置中的遊戲音效也會一起被壓低。
- 從舊版匯入並覆蓋內建方案時，匯入的方案會保留原本的數值。

**設定視窗**

- 按 **Shift+Tab** 會往回跳過隱藏分頁裡的控制項，不再彈回原本的控制項。
- 啟動後其餘分頁載入完成時，視窗不再改變大小。

**英文介面與用詞**

- 方案名稱、匯入設定、映射層與 ESP32 獨立模式的錯誤訊息都有英文，你取的方案、檔案與映射層名稱會照原樣顯示。
- 寫入獨立模式設定前的 ESP32 相容性說明，會依選擇的語言顯示。
- 手把測試的「實際映射」欄位在英文介面會以英文顯示滑鼠與鍵盤目標，磁力計校正結果也有英文。
- 手把測試改為提示更新 ESP32 韌體，不再指定舊的 S2P-FW 1.0.0。
- 中文用詞統一：游標、授權條款、連接埠、自訂、儲存/套用；擴充工具權限「允許提交輸入」改為「允許送出手把輸入」。英文介面與手冊統一使用美式拼法。
